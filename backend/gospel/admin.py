from django.contrib import admin

from .models import Delivery, Destination, Message


@admin.register(Destination)
class DestinationAdmin(admin.ModelAdmin):
    list_display = ["name", "channel", "kind", "mode", "active"]
    list_filter = ["channel", "kind", "mode", "active"]


@admin.register(Message)
class MessageAdmin(admin.ModelAdmin):
    list_display = ["title", "kind", "date", "status", "approved_by"]
    list_filter = ["kind", "status"]


@admin.register(Delivery)
class DeliveryAdmin(admin.ModelAdmin):
    list_display = ["message", "destination", "status", "sent_by", "sent_at"]
    list_filter = ["status"]
