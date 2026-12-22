from django.urls import include, path
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter(trailing_slash=False)
router.include_root_view = False
router.register("messages", views.MessageViewSet, basename="message")
router.register("destinations", views.DestinationViewSet)

urlpatterns = [
    path("session", views.session),
    path("login", views.LoginView.as_view()),
    path("logout", views.logout_view),
    path("week", views.WeekView.as_view()),
    path("whatsapp-groups", views.whatsapp_groups),
    path("deliveries/<int:pk>/mark-sent", views.mark_sent),
    path("", include(router.urls)),
]
