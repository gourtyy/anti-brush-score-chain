from django.contrib import admin
from django.urls import include, path

from apps.accounts import views_admin

urlpatterns = [
    path("admin/", admin.site.urls),
    path("accounts/", include("apps.accounts.urls")),
    path("system/", views_admin.system_index, name="system_index"),
    path("", include("apps.core.urls")),
]
