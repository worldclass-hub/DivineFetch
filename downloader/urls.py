from django.urls import path
from . import views

urlpatterns = [
    path("", views.index, name="index"),
    path("api/get-options/", views.get_download_options, name="get_download_options"),
    path("api/get-audio/", views.get_audio_formats, name="get_audio_formats"),
    path("api/download/", views.download_video, name="download_video"),
]