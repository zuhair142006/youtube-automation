"""Finds due scheduled posts and publishes them. Used by the scheduler command."""
import logging
from datetime import timedelta

from django.conf import settings
from django.db.models import F
from django.utils import timezone

from ..models import ScheduledPost
from . import youtube

log = logging.getLogger(__name__)


def recover_stuck_posts():
    """Posts left 'processing' by a crashed worker go back to the queue."""
    cutoff = timezone.now() - timedelta(minutes=settings.SCHEDULER_STUCK_MINUTES)
    return ScheduledPost.objects.filter(status=ScheduledPost.Status.PROCESSING, started_at__lt=cutoff).update(
        status=ScheduledPost.Status.PENDING)


def _claim(post_id):
    """Atomically move one post pending -> processing. Prevents double publishing."""
    return ScheduledPost.objects.filter(pk=post_id, status=ScheduledPost.Status.PENDING).update(
        status=ScheduledPost.Status.PROCESSING, started_at=timezone.now(), attempts=F("attempts") + 1)


def publish_post(post_id):
    """Publish a single post. Returns the final status string."""
    if not _claim(post_id):
        return None   # someone else has it, or it is no longer pending
    post = ScheduledPost.objects.select_related("owner", "video").get(pk=post_id)
    try:
        video_id = youtube.upload_post(post)
    except youtube.YouTubeError as exc:
        return _fail(post, str(exc), retry=False if "Reconnect" in str(exc) or "No YouTube" in str(exc) else True)
    except Exception as exc:   # network error, storage error, etc.
        log.exception("Unexpected publish error for post %s", post_id)
        return _fail(post, f"Unexpected error: {exc}", retry=True)

    post.status = ScheduledPost.Status.SUCCESS
    post.youtube_video_id = video_id
    post.youtube_url = youtube.watch_url(video_id)
    post.published_at = timezone.now()
    post.error_message = ""
    post.save()
    log.info("Published post %s -> %s", post.pk, post.youtube_url)
    return post.status


def _fail(post, message, retry):
    """Failed attempts are retried (back to pending, 5 min later) until the limit is reached."""
    post.error_message = message
    if retry and post.attempts < settings.SCHEDULER_MAX_ATTEMPTS:
        post.status = ScheduledPost.Status.PENDING
        post.publish_at = max(post.publish_at, timezone.now() + timedelta(minutes=5))
    else:
        post.status = ScheduledPost.Status.FAILED
    post.save()
    return post.status


def process_due_posts():
    """One scheduler tick. Returns the number of posts handled."""
    recover_stuck_posts()
    due_ids = list(ScheduledPost.objects.filter(
        status=ScheduledPost.Status.PENDING, publish_at__lte=timezone.now()).values_list("pk", flat=True))
    for pid in due_ids:
        publish_post(pid)
    return len(due_ids)
