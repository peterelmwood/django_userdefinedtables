from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

from example.apps.core.views import home

urlpatterns = [
    path("admin/", admin.site.urls),
    path("playground/", include("example.apps.userplayground.urls")),
    path("", home, name="home"),
]

# Uploaded pictures. static() adds nothing unless DEBUG is on.
urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
