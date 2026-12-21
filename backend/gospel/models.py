from datetime import timedelta

from django.conf import settings
from django.db import models
from django.utils import timezone


class Destination(models.Model):
    """A person or group chat that messages go to."""

    class Channel(models.TextChoices):
        WHATSAPP = "whatsapp", "WhatsApp"
        FACEBOOK = "facebook", "Facebook Messenger"

    class Kind(models.TextChoices):
        GROUP = "group", "Group"
        PERSONAL = "personal", "Personal"

    class Mode(models.TextChoices):
        SHARE = "share", "Share: open the chat, then press send there"
        API = "api", "API: send automatically through Meta"

    name = models.CharField(max_length=100)
    channel = models.CharField(max_length=10, choices=Channel)
    kind = models.CharField(max_length=10, choices=Kind)
    mode = models.CharField(max_length=10, choices=Mode, default=Mode.SHARE)
    # Phone number, WhatsApp group ID, Messenger PSID or chat link, depending on the above.
    address = models.CharField(max_length=300, blank=True)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} ({self.get_channel_display()})"


class Message(models.Model):
    class Kind(models.TextChoices):
        GOSPEL = "gospel", "Daily gospel"
        CUSTOM = "custom", "Custom"

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        APPROVED = "approved", "Approved"

    kind = models.CharField(max_length=10, choices=Kind)
    # Set only for gospel messages; one per day.
    date = models.DateField(null=True, blank=True, unique=True)
    title = models.CharField(max_length=200)
    reference = models.CharField(max_length=100, blank=True)
    body = models.TextField(max_length=20000)
    status = models.CharField(max_length=10, choices=Status, default=Status.DRAFT)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.title

    @property
    def locked(self):
        """The text can't change once any of it has gone out."""
        return any(
            d.parts_sent or d.status in (Delivery.Status.SENT, Delivery.Status.SENDING)
            for d in self.deliveries.all()
        )


class Delivery(models.Model):
    """One message going to one destination."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        SENDING = "sending", "Sending"
        SENT = "sent", "Sent"
        FAILED = "failed", "Failed"

    STALE_AFTER = timedelta(minutes=2)

    message = models.ForeignKey(Message, on_delete=models.CASCADE, related_name="deliveries")
    destination = models.ForeignKey(
        Destination, on_delete=models.PROTECT, related_name="deliveries"
    )
    status = models.CharField(max_length=10, choices=Status, default=Status.PENDING)
    # Long texts go out in several parts; a retry resumes after the last one that worked.
    parts_sent = models.PositiveSmallIntegerField(default=0)
    error = models.TextField(blank=True)
    sent_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    sent_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = "deliveries"
        constraints = [
            models.UniqueConstraint(
                fields=["message", "destination"], name="one_delivery_per_destination"
            )
        ]

    def __str__(self):
        return f"{self.message} to {self.destination}: {self.status}"

    @property
    def in_progress(self):
        fresh = timezone.now() - self.updated_at < self.STALE_AFTER
        return self.status == self.Status.SENDING and fresh
