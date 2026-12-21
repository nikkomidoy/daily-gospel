"""Sends approved messages: through Meta's APIs, or as a link the user finishes by hand."""

import logging
from urllib.parse import quote

import requests
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .models import Delivery, Destination, Message

logger = logging.getLogger(__name__)

PART_LIMIT = {Destination.Channel.WHATSAPP: 4096, Destination.Channel.FACEBOOK: 2000}


class SendError(Exception):
    """Sending failed; the text is safe to show to the user."""


class NotAllowed(Exception):
    """The message isn't in a state where this action makes sense."""


def split_text(text, limit):
    """Splits at paragraph, line or word breaks so each part fits the limit."""
    parts = []
    text = text.strip()
    while len(text) > limit:
        cut = next(
            (c for sep in ("\n\n", "\n", " ") if (c := text.rfind(sep, 1, limit)) > 0), limit
        )
        parts.append(text[:cut].rstrip())
        text = text[cut:].lstrip()
    return [*parts, text] if text else parts


def share_url(destination, body):
    """Link that opens the chat. WhatsApp fills in the text; Messenger can't, so it's pasted."""
    if destination.channel == Destination.Channel.WHATSAPP:
        # Without a number WhatsApp shows its chat picker, which is the only way into a group.
        phone = destination.address if destination.kind == Destination.Kind.PERSONAL else ""
        return f"https://wa.me/{phone}?text={quote(body, safe='')}"
    return destination.address or "https://www.facebook.com/messages/"


def api_configured(channel):
    if channel == Destination.Channel.WHATSAPP:
        return bool(settings.WHATSAPP_PHONE_NUMBER_ID and settings.WHATSAPP_ACCESS_TOKEN)
    return bool(settings.FACEBOOK_PAGE_ID and settings.FACEBOOK_PAGE_ACCESS_TOKEN)


def _post_part(destination, text):
    if not api_configured(destination.channel):
        raise SendError(
            f"{destination.get_channel_display()} API credentials are not set up on the server."
        )
    if destination.channel == Destination.Channel.WHATSAPP:
        sender, token = settings.WHATSAPP_PHONE_NUMBER_ID, settings.WHATSAPP_ACCESS_TOKEN
        is_group = destination.kind == Destination.Kind.GROUP
        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "group" if is_group else "individual",
            "to": destination.address,
            "type": "text",
            "text": {"body": text},
        }
    else:
        sender, token = settings.FACEBOOK_PAGE_ID, settings.FACEBOOK_PAGE_ACCESS_TOKEN
        payload = {
            "recipient": {"id": destination.address},
            "messaging_type": "RESPONSE",
            "message": {"text": text},
        }
    try:
        response = requests.post(
            f"{settings.GRAPH_API_URL}/{sender}/messages",
            json=payload,
            headers={"Authorization": f"Bearer {token}"},
            timeout=20,
        )
    except requests.ConnectTimeout as exc:
        raise SendError("Meta could not be reached. Nothing was sent.") from exc
    except requests.RequestException as exc:
        raise SendError(
            "The connection to Meta dropped, so this may have been delivered. "
            "Check the chat before trying again."
        ) from exc
    if not response.ok:
        try:
            detail = response.json()["error"]["message"]
        except (ValueError, KeyError, TypeError):
            detail = f"HTTP {response.status_code}"
        raise SendError(f"Meta rejected the message: {detail}")


def send(message_id, destination, user):
    """Sends to one destination, or prepares the share link. Safe against double clicks."""
    # Claim the delivery under a lock, then talk to Meta outside the transaction.
    with transaction.atomic():
        message = Message.objects.select_for_update().get(pk=message_id)
        if message.status != Message.Status.APPROVED:
            raise NotAllowed("Approve the message before sending it.")
        delivery, _ = Delivery.objects.get_or_create(message=message, destination=destination)
        if delivery.status == Delivery.Status.SENT or delivery.in_progress:
            return delivery
        delivery.error = ""
        if destination.mode == Destination.Mode.SHARE:
            delivery.status = Delivery.Status.PENDING
            delivery.save()
            return delivery
        delivery.status = Delivery.Status.SENDING
        delivery.save()

    parts = split_text(message.body, PART_LIMIT[destination.channel])
    try:
        for part in parts[delivery.parts_sent :]:
            _post_part(destination, part)
            delivery.parts_sent += 1
            delivery.save()
    except SendError as exc:
        logger.warning("Delivery %s failed: %s", delivery.pk, exc)
        delivery.status = Delivery.Status.FAILED
        delivery.error = str(exc)
        delivery.save()
        return delivery
    return mark_sent(delivery, user)


def mark_sent(delivery, user):
    delivery.status = Delivery.Status.SENT
    delivery.error = ""
    delivery.sent_by = user
    delivery.sent_at = timezone.now()
    delivery.save()
    return delivery
