import os
import uuid

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils.deconstruct import deconstructible
from django.utils import timezone


@deconstructible
class UniquePath:
    """upload_to helper: <folder>/user_<id>/<random>.<ext> (serializable for migrations)."""
    def __init__(self, folder):
        self.folder = folder

    def __call__(self, instance, filename):
        ext = os.path.splitext(filename)[1].lower()
        return f"{self.folder}/user_{instance.owner_id}/{uuid.uuid4().hex}{ext}"


image_path = UniquePath("product_images")
video_path = UniquePath("videos")
thumb_path = UniquePath("thumbnails")


class Product(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="products")
    name = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("product_detail", args=[self.pk])


class ProductImage(models.Model):
    ANGLES = [
        ("front", "Front"), ("back", "Back"), ("left", "Left side"), ("right", "Right side"),
        ("top", "Top"), ("detail", "Close-up detail"), ("other", "Other"),
    ]
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="images")
    image = models.ImageField(upload_to=image_path)
    angle = models.CharField(max_length=20, choices=ANGLES, default="other")
    uploaded_at = models.DateTimeField(auto_now_add=True)

    @property
    def owner_id(self):
        return self.product.owner_id

    class Meta:
        ordering = ["uploaded_at"]


class Video(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="videos")
    product = models.ForeignKey(Product, null=True, blank=True, on_delete=models.SET_NULL, related_name="videos")
    title = models.CharField(max_length=100)
    description = models.TextField(blank=True, max_length=5000)
    tags = models.CharField(max_length=300, blank=True, help_text="Comma-separated, e.g. lawn suit, eid collection")
    file = models.FileField(upload_to=video_path)
    thumbnail = models.ImageField(upload_to=thumb_path, blank=True)
    size_bytes = models.BigIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.title

    @property
    def tag_list(self):
        return [t.strip() for t in self.tags.split(",") if t.strip()]

    def get_absolute_url(self):
        return reverse("video_detail", args=[self.pk])


class YouTubeAccount(models.Model):
    """A connected YouTube channel. Tokens are stored encrypted."""
    owner = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="youtube_account")
    channel_id = models.CharField(max_length=64)
    channel_title = models.CharField(max_length=200)
    access_token_enc = models.TextField(blank=True)
    refresh_token_enc = models.TextField(blank=True)
    token_expiry = models.DateTimeField(null=True, blank=True)
    is_mock = models.BooleanField(default=False)
    connected_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.channel_title} ({self.owner})"


class ScheduledPost(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Scheduled"
        PROCESSING = "processing", "Publishing"
        SUCCESS = "success", "Published"
        FAILED = "failed", "Failed"

    PRIVACY = [("public", "Public"), ("unlisted", "Unlisted"), ("private", "Private")]

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="posts")
    video = models.ForeignKey(Video, on_delete=models.CASCADE, related_name="posts")
    title = models.CharField(max_length=100)
    description = models.TextField(blank=True, max_length=5000)
    tags = models.CharField(max_length=300, blank=True)
    privacy = models.CharField(max_length=10, choices=PRIVACY, default="public")
    publish_at = models.DateTimeField()
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING, db_index=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    youtube_video_id = models.CharField(max_length=32, blank=True)
    youtube_url = models.URLField(blank=True)
    error_message = models.TextField(blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    published_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["publish_at"]

    def __str__(self):
        return f"{self.title} @ {self.publish_at:%Y-%m-%d %H:%M}"

    @property
    def tag_list(self):
        return [t.strip() for t in self.tags.split(",") if t.strip()]

    @property
    def is_editable(self):
        return self.status in (self.Status.PENDING, self.Status.FAILED)

    @property
    def is_overdue(self):
        return self.status == self.Status.PENDING and self.publish_at < timezone.now()
