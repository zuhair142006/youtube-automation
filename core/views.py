import secrets

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.db.models import Count
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .forms import ProductForm, RegisterForm, ScheduleForm, VideoForm
from .models import Product, ProductImage, ScheduledPost, Video, YouTubeAccount
from .services import publisher, youtube


def register(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    form = RegisterForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user)
        messages.success(request, "Welcome! Start by connecting your YouTube account.")
        return redirect("youtube_settings")
    return render(request, "registration/register.html", {"form": form})


# ---------------------------------------------------------------- Dashboard
@login_required
def dashboard(request):
    posts = ScheduledPost.objects.filter(owner=request.user)
    counts = {row["status"]: row["n"] for row in posts.values("status").annotate(n=Count("id"))}
    pipeline = [(label, counts.get(key, 0), key) for key, label in ScheduledPost.Status.choices]
    status = request.GET.get("status", "")
    shown = posts.filter(status=status) if status in ScheduledPost.Status.values else posts
    shown = shown.select_related("video")
    return render(request, "core/dashboard.html", {
        "pipeline": pipeline, "total": sum(c for _, c, _ in pipeline), "posts": shown, "status": status,
        "upcoming": posts.filter(status="pending").select_related("video").first(),
        "published": posts.filter(status="success").select_related("video").order_by("-published_at")[:5],
        "account": YouTubeAccount.objects.filter(owner=request.user).first(),
        "video_count": Video.objects.filter(owner=request.user).count(),
        "product_count": Product.objects.filter(owner=request.user).count(),
    })


# ----------------------------------------------------------------- Products
@login_required
def product_list(request):
    return render(request, "core/product_list.html",
                  {"products": Product.objects.filter(owner=request.user).prefetch_related("images")})


@login_required
def product_create(request):
    form = ProductForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        product = form.save(commit=False)
        product.owner = request.user
        product.save()
        _save_images(product, request.FILES.getlist("images"), form.cleaned_data.get("angle") or "other")
        messages.success(request, f"Product “{product.name}” created.")
        return redirect(product)
    return render(request, "core/product_form.html", {"form": form, "title": "New product"})


def _save_images(product, files, angle):
    for f in files:
        ProductImage.objects.create(product=product, image=f, angle=angle)


@login_required
def product_detail(request, pk):
    product = get_object_or_404(Product, pk=pk, owner=request.user)
    if request.method == "POST":   # add more images
        files = request.FILES.getlist("images")
        angle = request.POST.get("angle", "other")
        if files:
            _save_images(product, files, angle)
            messages.success(request, f"{len(files)} image(s) added.")
        return redirect(product)
    return render(request, "core/product_detail.html",
                  {"product": product, "angles": ProductImage.ANGLES, "videos": product.videos.all()})


@login_required
def product_edit(request, pk):
    product = get_object_or_404(Product, pk=pk, owner=request.user)
    form = ProductForm(request.POST or None, request.FILES or None, instance=product)
    if request.method == "POST" and form.is_valid():
        form.save()
        _save_images(product, request.FILES.getlist("images"), form.cleaned_data.get("angle") or "other")
        messages.success(request, "Product updated.")
        return redirect(product)
    return render(request, "core/product_form.html", {"form": form, "title": f"Edit {product.name}"})


@login_required
@require_POST
def product_delete(request, pk):
    product = get_object_or_404(Product, pk=pk, owner=request.user)
    for img in product.images.all():
        img.image.delete(save=False)
    product.delete()
    messages.success(request, "Product deleted.")
    return redirect("product_list")


@login_required
@require_POST
def image_delete(request, pk):
    img = get_object_or_404(ProductImage, pk=pk, product__owner=request.user)
    product = img.product
    img.image.delete(save=False)
    img.delete()
    return redirect(product)


# ------------------------------------------------------------------- Videos
@login_required
def video_list(request):
    return render(request, "core/video_list.html", {"videos": Video.objects.filter(owner=request.user).select_related("product")})


@login_required
def video_upload(request):
    form = VideoForm(request.POST or None, request.FILES or None, user=request.user,
                     initial={"product": request.GET.get("product")})
    if request.method == "POST" and form.is_valid():
        video = form.save(commit=False)
        video.owner = request.user
        video.size_bytes = request.FILES["file"].size
        video.save()
        messages.success(request, "Video uploaded. You can now schedule it.")
        return redirect(video)
    return render(request, "core/video_form.html", {"form": form, "title": "Upload video"})


@login_required
def video_detail(request, pk):
    video = get_object_or_404(Video, pk=pk, owner=request.user)
    return render(request, "core/video_detail.html", {"video": video, "posts": video.posts.all()})


@login_required
def video_edit(request, pk):
    video = get_object_or_404(Video, pk=pk, owner=request.user)
    form = VideoForm(request.POST or None, request.FILES or None, instance=video, user=request.user)
    form.fields["file"].required = False
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Video details updated.")
        return redirect(video)
    return render(request, "core/video_form.html", {"form": form, "title": f"Edit {video.title}", "editing": True})


@login_required
@require_POST
def video_delete(request, pk):
    video = get_object_or_404(Video, pk=pk, owner=request.user)
    if video.posts.filter(status__in=["pending", "processing"]).exists():
        messages.error(request, "This video has scheduled posts. Delete or cancel those first.")
        return redirect(video)
    video.file.delete(save=False)
    if video.thumbnail:
        video.thumbnail.delete(save=False)
    video.delete()
    messages.success(request, "Video deleted.")
    return redirect("video_list")


# ---------------------------------------------------------------- Scheduling
@login_required
def schedule_create(request):
    initial = {}
    vid = request.GET.get("video")
    if vid and Video.objects.filter(pk=vid, owner=request.user).exists():
        v = Video.objects.get(pk=vid)
        initial = {"video": v, "title": v.title, "description": v.description, "tags": v.tags}
    form = ScheduleForm(request.POST or None, user=request.user, initial=initial)
    account = YouTubeAccount.objects.filter(owner=request.user).first()
    if request.method == "POST" and form.is_valid():
        if not account:
            messages.error(request, "Connect your YouTube account before scheduling.")
            return redirect("youtube_settings")
        post = form.save(commit=False)
        post.owner = request.user
        post.save()
        messages.success(request, "Scheduled. It will be published automatically at the chosen time.")
        return redirect("dashboard")
    return render(request, "core/schedule_form.html", {"form": form, "title": "Schedule a video", "account": account})


@login_required
def schedule_edit(request, pk):
    post = get_object_or_404(ScheduledPost, pk=pk, owner=request.user)
    if not post.is_editable:
        messages.error(request, "Only scheduled or failed posts can be edited.")
        return redirect("dashboard")
    form = ScheduleForm(request.POST or None, instance=post, user=request.user)
    if request.method == "POST" and form.is_valid():
        post = form.save(commit=False)
        if post.status == ScheduledPost.Status.FAILED:   # editing a failed post re-queues it
            post.status = ScheduledPost.Status.PENDING
            post.attempts = 0
            post.error_message = ""
        post.save()
        messages.success(request, "Schedule updated.")
        return redirect("dashboard")
    return render(request, "core/schedule_form.html", {"form": form, "title": "Edit scheduled post", "post": post,
                                                       "account": YouTubeAccount.objects.filter(owner=request.user).first()})


@login_required
@require_POST
def schedule_delete(request, pk):
    post = get_object_or_404(ScheduledPost, pk=pk, owner=request.user)
    if post.status == ScheduledPost.Status.PROCESSING:
        messages.error(request, "This post is being published right now and cannot be deleted.")
    else:
        post.delete()
        messages.success(request, "Scheduled post removed.")
    return redirect("dashboard")


@login_required
@require_POST
def schedule_retry(request, pk):
    post = get_object_or_404(ScheduledPost, pk=pk, owner=request.user, status=ScheduledPost.Status.FAILED)
    post.status = ScheduledPost.Status.PENDING
    post.attempts = 0
    post.error_message = ""
    post.publish_at = timezone.now()
    post.save()
    messages.success(request, "Re-queued. The scheduler will pick it up within a minute.")
    return redirect("dashboard")


@login_required
@require_POST
def schedule_publish_now(request, pk):
    """Run the publisher immediately (handy for demos, without waiting for the worker)."""
    post = get_object_or_404(ScheduledPost, pk=pk, owner=request.user, status=ScheduledPost.Status.PENDING)
    post.publish_at = timezone.now()
    post.save(update_fields=["publish_at"])
    result = publisher.publish_post(post.pk)
    post.refresh_from_db()
    if result == ScheduledPost.Status.SUCCESS:
        messages.success(request, "Published to YouTube.")
    else:
        messages.error(request, post.error_message or "Publishing did not complete.")
    return redirect("dashboard")


# ------------------------------------------------------------------ YouTube
@login_required
def youtube_settings(request):
    return render(request, "core/youtube_settings.html", {
        "account": YouTubeAccount.objects.filter(owner=request.user).first(),
        "mock": settings.YOUTUBE_MOCK,
    })


@login_required
@require_POST
def youtube_connect(request):
    if settings.YOUTUBE_MOCK:
        youtube.connect_mock_account(request.user)
        messages.success(request, "Demo channel connected (simulated mode).")
        return redirect("youtube_settings")
    url, state, code_verifier = youtube.get_authorization_url()
    request.session["yt_oauth_state"] = state
    request.session["yt_oauth_code_verifier"] = code_verifier
    return redirect(url)


@login_required
def youtube_callback(request):
    state = request.session.pop("yt_oauth_state", None)
    code_verifier = request.session.pop("yt_oauth_code_verifier", None)
    if request.GET.get("error"):
        messages.error(request, "Google authorization was cancelled or denied.")
        return redirect("youtube_settings")
    if not state or state != request.GET.get("state"):
        return HttpResponseBadRequest("Invalid OAuth state. Please start the connection again.")
    try:
        account = youtube.finish_authorization(
            request.user, state, request.build_absolute_uri(), code_verifier
        )
        messages.success(request, f"Connected to “{account.channel_title}”.")
    except youtube.YouTubeError as exc:
        messages.error(request, str(exc))
    except Exception as exc:
        messages.error(request, f"Could not complete the connection: {exc}")
    return redirect("youtube_settings")


@login_required
@require_POST
def youtube_disconnect(request):
    YouTubeAccount.objects.filter(owner=request.user).delete()
    messages.success(request, "YouTube account disconnected and stored tokens deleted.")
    return redirect("youtube_settings")
