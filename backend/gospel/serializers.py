import re
from urllib.parse import urlsplit

from rest_framework import serializers

from .models import Delivery, Destination, Message
from .sending import share_url

FACEBOOK_HOSTS = {"facebook.com", "www.facebook.com", "m.facebook.com", "messenger.com",
                  "www.messenger.com", "m.me"}  # fmt: skip


class DestinationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Destination
        fields = ["id", "name", "channel", "kind", "mode", "address"]

    def validate(self, attrs):
        def value(name):
            return attrs.get(name, getattr(self.instance, name, ""))

        whatsapp = value("channel") == Destination.Channel.WHATSAPP
        group = value("kind") == Destination.Kind.GROUP
        api = value("mode") == Destination.Mode.API
        address = value("address").strip()

        def fail(text):
            raise serializers.ValidationError({"address": text})

        if whatsapp and not group:
            address = re.sub(r"[\s()+.-]", "", address)
            if not re.fullmatch(r"[1-9]\d{7,14}", address):
                fail("Enter the phone number with its country code, for example +1 555 010 0123.")
        elif whatsapp and api:
            if not address:
                fail("Enter the group ID that the WhatsApp Groups API returned.")
        elif whatsapp:
            address = ""  # WhatsApp has no link to a specific group; the user picks it
        elif api:
            if group:
                raise serializers.ValidationError(
                    {"mode": "Meta has no API for Messenger group chats. Use Share instead."}
                )
            if not re.fullmatch(r"\d+", address):
                fail("Enter the person's page-scoped ID (PSID), which is all digits.")
        elif address:
            url = urlsplit(address)
            if url.scheme != "https" or url.netloc not in FACEBOOK_HOSTS:
                fail("Paste the chat's https:// link from facebook.com, messenger.com or m.me.")
        attrs["address"] = address
        return attrs


class DeliverySerializer(serializers.ModelSerializer):
    destination = DestinationSerializer()
    share_url = serializers.SerializerMethodField()
    in_progress = serializers.BooleanField()

    class Meta:
        model = Delivery
        fields = ["id", "destination", "status", "error", "sent_at", "share_url", "in_progress"]

    def get_share_url(self, delivery):
        waiting = delivery.status != Delivery.Status.SENT
        if waiting and delivery.destination.mode == Destination.Mode.SHARE:
            return share_url(delivery.destination, delivery.message.body)
        return None


class MessageSerializer(serializers.ModelSerializer):
    deliveries = DeliverySerializer(many=True, read_only=True)
    locked = serializers.BooleanField(read_only=True)
    approved_by = serializers.CharField(source="approved_by.username", default=None, read_only=True)

    class Meta:
        model = Message
        fields = ["id", "kind", "date", "title", "reference", "body", "status", "approved_by",
                  "approved_at", "locked", "deliveries"]  # fmt: skip
        read_only_fields = ["kind", "date", "reference", "status", "approved_at"]
