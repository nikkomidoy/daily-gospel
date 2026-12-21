from django.contrib import admin
from django.urls import include, path

from gospel.views import app_shell

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", include("gospel.urls")),
    path("", app_shell),
]
