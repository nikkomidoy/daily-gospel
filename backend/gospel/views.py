from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.exceptions import APIException
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from . import sending
from .models import Delivery, Destination, Message
from .readings import QUESTION_BLANK, REFLECTION_BLANK, prepare_week, week_dates
from .serializers import DestinationSerializer, MessageSerializer


class Conflict(APIException):
    status_code = status.HTTP_409_CONFLICT


class BadGateway(APIException):
    status_code = status.HTTP_502_BAD_GATEWAY


@ensure_csrf_cookie
def app_shell(request):
    index = settings.FRONTEND_DIST / "index.html"
    if not index.is_file():
        return HttpResponse("The frontend has not been built. Run: npm run build", status=503)
    response = HttpResponse(index.read_bytes())
    response["Cache-Control"] = "no-cache"
    return response


def session_data(request):
    user = request.user
    return {
        "username": user.username if user.is_authenticated else None,
        "api_configured": {c: sending.api_configured(c) for c in Destination.Channel.values},
    }


@api_view(["GET"])
@permission_classes([AllowAny])
@ensure_csrf_cookie
def session(request):
    return Response(session_data(request))


# DRF only checks CSRF for signed-in users, so the login itself needs it spelled out.
@method_decorator(csrf_protect, name="dispatch")
class LoginView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    def post(self, request):
        user = authenticate(
            request,
            username=str(request.data.get("username", "")),
            password=str(request.data.get("password", "")),
        )
        if user is None:
            raise serializers.ValidationError({"detail": "Wrong username or password."})
        login(request, user)
        return Response(session_data(request))


@api_view(["POST"])
def logout_view(request):
    logout(request)
    return Response(status=status.HTTP_204_NO_CONTENT)


class DaySerializer(serializers.Serializer):
    start = serializers.DateField()


def week_data(day, errors=None):
    errors = errors or {}
    dates = week_dates(day)
    messages = {m.date: m for m in message_queryset().filter(date__in=dates)}
    return {
        "days": [
            {
                "date": d,
                "message": MessageSerializer(messages[d]).data if d in messages else None,
                "error": errors.get(d),
            }
            for d in dates
        ]
    }


class WeekView(APIView):
    """GET shows a week, POST drafts whatever is missing from it."""

    def get(self, request):
        params = DaySerializer(data=request.query_params)
        params.is_valid(raise_exception=True)
        return Response(week_data(params.validated_data["start"]))

    def post(self, request):
        params = DaySerializer(data=request.data)
        params.is_valid(raise_exception=True)
        day = params.validated_data["start"]
        return Response(week_data(day, prepare_week(day)))


def message_queryset():
    return Message.objects.select_related("approved_by").prefetch_related(
        "deliveries__destination", "deliveries__message"
    )


class SendSerializer(serializers.Serializer):
    destination = serializers.PrimaryKeyRelatedField(
        queryset=Destination.objects.filter(active=True)
    )


class MessageViewSet(viewsets.ModelViewSet):
    """Listing covers custom messages; gospel messages come from the week endpoint."""

    serializer_class = MessageSerializer
    http_method_names = ["get", "post", "patch", "delete"]

    def get_queryset(self):
        if self.action == "list":
            return message_queryset().filter(kind=Message.Kind.CUSTOM)[:50]
        return message_queryset()

    def respond(self, pk):
        return Response(self.get_serializer(self.get_queryset().get(pk=pk)).data)

    def lock_unsent(self, pk):
        message = get_object_or_404(Message.objects.select_for_update(), pk=pk)
        if message.locked:
            raise Conflict("This message has already gone out, so it can't be changed.")
        return message

    def perform_create(self, serializer):
        serializer.save(kind=Message.Kind.CUSTOM)

    def partial_update(self, request, pk=None):
        with transaction.atomic():
            message = self.lock_unsent(pk)
            serializer = self.get_serializer(message, data=request.data, partial=True)
            serializer.is_valid(raise_exception=True)
            # An approval covers the exact text that was approved.
            serializer.save(status=Message.Status.DRAFT, approved_by=None, approved_at=None)
        return self.respond(pk)

    def destroy(self, request, pk=None):
        with transaction.atomic():
            self.lock_unsent(pk).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        # The reviewer sends back the text they saw, so a concurrent edit can't slip through.
        with transaction.atomic():
            message = get_object_or_404(Message.objects.select_for_update(), pk=pk)
            if request.data.get("body") != message.body:
                raise Conflict("The text changed since you opened it. Review it again.")
            if QUESTION_BLANK in message.body or REFLECTION_BLANK in message.body:
                raise Conflict("Fill in the parts in [brackets] before approving.")
            if message.status != Message.Status.APPROVED:
                message.status = Message.Status.APPROVED
                message.approved_by = request.user
                message.approved_at = timezone.now()
                message.save()
        return self.respond(pk)

    @action(detail=True, methods=["post"])
    def unapprove(self, request, pk=None):
        with transaction.atomic():
            message = self.lock_unsent(pk)
            message.status = Message.Status.DRAFT
            message.approved_by = message.approved_at = None
            message.save()
        return self.respond(pk)

    @action(detail=True, methods=["post"])
    def send(self, request, pk=None):
        params = SendSerializer(data=request.data)
        params.is_valid(raise_exception=True)
        message = self.get_object()
        try:
            sending.send(message.pk, params.validated_data["destination"], request.user)
        except sending.NotAllowed as exc:
            raise Conflict(str(exc)) from exc
        return self.respond(message.pk)


@api_view(["POST"])
def mark_sent(request, pk):
    """The user confirms they pressed send in WhatsApp or Messenger."""
    with transaction.atomic():
        delivery = get_object_or_404(Delivery, pk=pk)
        # Same lock order as edits and sends: the message row first.
        message = Message.objects.select_for_update().get(pk=delivery.message_id)
        delivery.refresh_from_db()
        if message.status != Message.Status.APPROVED:
            raise Conflict("Approve the message before sending it.")
        if delivery.in_progress:
            raise Conflict("This message is still being sent.")
        if delivery.status != Delivery.Status.SENT:
            sending.mark_sent(delivery, request.user)
    return Response(MessageSerializer(message_queryset().get(pk=message.pk)).data)


@api_view(["GET"])
def whatsapp_groups(request):
    """Groups the WhatsApp business number made through the Groups API, to pick from."""
    try:
        return Response({"groups": sending.whatsapp_groups()})
    except sending.MetaError as exc:
        raise BadGateway(str(exc)) from exc


class DestinationViewSet(viewsets.ModelViewSet):
    serializer_class = DestinationSerializer
    queryset = Destination.objects.filter(active=True)
    http_method_names = ["get", "post", "patch", "delete"]

    def perform_update(self, serializer):
        destination = serializer.save()
        # A half-sent message must start over if it now goes somewhere else.
        destination.deliveries.exclude(
            status__in=[Delivery.Status.SENT, Delivery.Status.SENDING]
        ).update(parts_sent=0)

    def perform_destroy(self, destination):
        # Keep the record so the sending history stays readable.
        destination.deliveries.filter(status=Delivery.Status.PENDING, parts_sent=0).delete()
        destination.active = False
        destination.save()
