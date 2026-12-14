from django import forms
from django.conf import settings
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User
from django.utils import timezone

from .models import Product, ProductImage, ScheduledPost, Video


class RegisterForm(UserCreationForm):
    email = forms.EmailField(required=True)

    class Meta:
        model = User
        fields = ("username", "email", "password1", "password2")

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data["email"]
        if commit:
            user.save()
        return user


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleImageField(forms.FileField):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("widget", MultipleFileInput(attrs={"accept": "image/*"}))
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        files = data if isinstance(data, (list, tuple)) else [data] if data else []
        cleaned = []
        for f in files:
            f = super().clean(f, initial)
            if not (f.content_type or "").startswith("image/"):
                raise forms.ValidationError(f"{f.name} is not an image.")
            if f.size > settings.MAX_IMAGE_SIZE:
                raise forms.ValidationError(f"{f.name} is larger than 10 MB.")
            cleaned.append(f)
        return cleaned


class ProductForm(forms.ModelForm):
    images = MultipleImageField(required=False, help_text="Select several photos at once (front, back, sides, details).")
    angle = forms.ChoiceField(choices=ProductImage.ANGLES, required=False, initial="front",
                              label="Angle for these photos")

    class Meta:
        model = Product
        fields = ["name", "description"]
        widgets = {"description": forms.Textarea(attrs={"rows": 4})}


class VideoForm(forms.ModelForm):
    class Meta:
        model = Video
        fields = ["product", "title", "description", "tags", "file", "thumbnail"]
        widgets = {"description": forms.Textarea(attrs={"rows": 5}),
                   "file": forms.ClearableFileInput(attrs={"accept": "video/*"}),
                   "thumbnail": forms.ClearableFileInput(attrs={"accept": "image/*"})}

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["product"].queryset = Product.objects.filter(owner=user) if user else Product.objects.none()
        self.fields["product"].required = False

    def clean_file(self):
        f = self.cleaned_data["file"]
        if hasattr(f, "content_type") and not (f.content_type or "").startswith("video/"):
            raise forms.ValidationError("Please upload a video file (MP4, MOV, WebM...).")
        if f.size > settings.MAX_VIDEO_SIZE:
            raise forms.ValidationError(f"Video is larger than {settings.MAX_VIDEO_SIZE // (1024 * 1024)} MB.")
        return f


class ScheduleForm(forms.ModelForm):
    publish_at = forms.DateTimeField(
        label="Publish at",
        input_formats=["%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M"],
        widget=forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
        help_text=f"Time zone: {settings.TIME_ZONE}",
    )

    class Meta:
        model = ScheduledPost
        fields = ["video", "title", "description", "tags", "privacy", "publish_at"]
        widgets = {"description": forms.Textarea(attrs={"rows": 5})}

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["video"].queryset = Video.objects.filter(owner=user) if user else Video.objects.none()

    def clean_publish_at(self):
        when = self.cleaned_data["publish_at"]
        if when < timezone.now() and (not self.instance.pk or "publish_at" in self.changed_data):
            raise forms.ValidationError("Choose a date and time in the future.")
        return when
