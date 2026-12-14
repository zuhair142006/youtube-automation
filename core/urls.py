from django.contrib.auth import views as auth_views
from django.urls import path

from . import views

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("register/", views.register, name="register"),
    path("login/", auth_views.LoginView.as_view(), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),

    path("products/", views.product_list, name="product_list"),
    path("products/new/", views.product_create, name="product_create"),
    path("products/<int:pk>/", views.product_detail, name="product_detail"),
    path("products/<int:pk>/edit/", views.product_edit, name="product_edit"),
    path("products/<int:pk>/delete/", views.product_delete, name="product_delete"),
    path("images/<int:pk>/delete/", views.image_delete, name="image_delete"),

    path("videos/", views.video_list, name="video_list"),
    path("videos/upload/", views.video_upload, name="video_upload"),
    path("videos/<int:pk>/", views.video_detail, name="video_detail"),
    path("videos/<int:pk>/edit/", views.video_edit, name="video_edit"),
    path("videos/<int:pk>/delete/", views.video_delete, name="video_delete"),

    path("schedule/new/", views.schedule_create, name="schedule_create"),
    path("schedule/<int:pk>/edit/", views.schedule_edit, name="schedule_edit"),
    path("schedule/<int:pk>/delete/", views.schedule_delete, name="schedule_delete"),
    path("schedule/<int:pk>/retry/", views.schedule_retry, name="schedule_retry"),
    path("schedule/<int:pk>/publish-now/", views.schedule_publish_now, name="schedule_publish_now"),

    path("youtube/", views.youtube_settings, name="youtube_settings"),
    path("youtube/connect/", views.youtube_connect, name="youtube_connect"),
    path("youtube/callback/", views.youtube_callback, name="youtube_callback"),
    path("youtube/disconnect/", views.youtube_disconnect, name="youtube_disconnect"),
]
