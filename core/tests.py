import tempfile
from datetime import timedelta
from unittest import mock

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import Product, ScheduledPost, Video, YouTubeAccount
from .services import crypto, publisher, youtube

TMP_MEDIA = tempfile.mkdtemp()


@override_settings(MEDIA_ROOT=TMP_MEDIA, YOUTUBE_MOCK=True)
class BaseCase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("ali", "ali@example.com", "pass12345!")
        self.other = User.objects.create_user("sara", "sara@example.com", "pass12345!")
        self.client.login(username="ali", password="pass12345!")
        YouTubeAccount.objects.create(owner=self.user, channel_id="x", channel_title="Ali Store", is_mock=True)
        self.video = Video.objects.create(owner=self.user, title="Lawn suit promo",
                                          file=SimpleUploadedFile("a.mp4", b"0" * 2048, content_type="video/mp4"), size_bytes=2048)

    def make_post(self, **kw):
        data = dict(owner=self.user, video=self.video, title="Promo", publish_at=timezone.now() - timedelta(minutes=1))
        data.update(kw)
        return ScheduledPost.objects.create(**data)


class CryptoTests(TestCase):
    def test_roundtrip_and_not_plaintext(self):
        token = crypto.encrypt("refresh-token-123")
        self.assertNotIn("refresh-token-123", token)
        self.assertEqual(crypto.decrypt(token), "refresh-token-123")

    def test_bad_token_returns_empty(self):
        self.assertEqual(crypto.decrypt("garbage"), "")


class AuthTests(BaseCase):
    def test_login_required(self):
        self.client.logout()
        for name in ["dashboard", "product_list", "video_list", "schedule_create", "youtube_settings"]:
            r = self.client.get(reverse(name))
            self.assertEqual(r.status_code, 302, name)
            self.assertIn("/login/", r["Location"])

    def test_register(self):
        self.client.logout()
        r = self.client.post(reverse("register"), {"username": "new", "email": "n@x.com",
                                                    "password1": "Str0ngPass!99", "password2": "Str0ngPass!99"})
        self.assertEqual(r.status_code, 302)
        self.assertTrue(User.objects.filter(username="new").exists())

    def test_users_cannot_see_each_others_data(self):
        post = self.make_post()
        self.client.logout()
        self.client.login(username="sara", password="pass12345!")
        self.assertEqual(self.client.get(reverse("video_detail", args=[self.video.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("schedule_delete", args=[post.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("schedule_edit", args=[post.pk])).status_code, 404)


class ProductTests(BaseCase):
    def test_create_product_with_multiple_images(self):
        from io import BytesIO
        from PIL import Image
        files = []
        for i in range(3):
            buf = BytesIO(); Image.new("RGB", (20, 20), "red").save(buf, "PNG")
            files.append(SimpleUploadedFile(f"{i}.png", buf.getvalue(), content_type="image/png"))
        r = self.client.post(reverse("product_create"), {"name": "Lawn Suit", "description": "d", "angle": "front", "images": files})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(Product.objects.get(name="Lawn Suit").images.count(), 3)

    def test_rejects_non_image(self):
        f = SimpleUploadedFile("x.txt", b"hello", content_type="text/plain")
        r = self.client.post(reverse("product_create"), {"name": "P", "angle": "front", "images": [f]})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Product.objects.filter(name="P").exists())


class VideoTests(BaseCase):
    def test_upload_video(self):
        f = SimpleUploadedFile("v.mp4", b"1" * 4096, content_type="video/mp4")
        r = self.client.post(reverse("video_upload"), {"title": "New", "description": "", "tags": "a,b", "file": f})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(Video.objects.get(title="New").size_bytes, 4096)

    def test_rejects_non_video(self):
        f = SimpleUploadedFile("v.txt", b"1", content_type="text/plain")
        r = self.client.post(reverse("video_upload"), {"title": "Bad", "file": f})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Video.objects.filter(title="Bad").exists())

    def test_cannot_delete_video_with_pending_post(self):
        self.make_post(publish_at=timezone.now() + timedelta(days=1))
        self.client.post(reverse("video_delete", args=[self.video.pk]))
        self.assertTrue(Video.objects.filter(pk=self.video.pk).exists())


class ScheduleTests(BaseCase):
    def _form(self, when):
        return {"video": self.video.pk, "title": "Eid promo", "description": "x", "tags": "eid", "privacy": "public",
                "publish_at": timezone.localtime(when).strftime("%Y-%m-%dT%H:%M")}

    def test_schedule_in_future(self):
        r = self.client.post(reverse("schedule_create"), self._form(timezone.now() + timedelta(hours=2)))
        self.assertEqual(r.status_code, 302)
        self.assertEqual(ScheduledPost.objects.get().status, "pending")

    def test_rejects_past_time(self):
        r = self.client.post(reverse("schedule_create"), self._form(timezone.now() - timedelta(hours=2)))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(ScheduledPost.objects.count(), 0)

    def test_cannot_schedule_other_users_video(self):
        other_video = Video.objects.create(owner=self.other, title="x", file=SimpleUploadedFile("o.mp4", b"1"))
        data = self._form(timezone.now() + timedelta(hours=2)); data["video"] = other_video.pk
        self.client.post(reverse("schedule_create"), data)
        self.assertEqual(ScheduledPost.objects.count(), 0)

    def test_edit_and_delete(self):
        post = self.make_post(publish_at=timezone.now() + timedelta(hours=1))
        r = self.client.post(reverse("schedule_edit", args=[post.pk]), self._form(timezone.now() + timedelta(days=1)))
        self.assertEqual(r.status_code, 302)
        post.refresh_from_db(); self.assertEqual(post.title, "Eid promo")
        self.client.post(reverse("schedule_delete", args=[post.pk]))
        self.assertEqual(ScheduledPost.objects.count(), 0)

    def test_dashboard_filters_and_renders(self):
        self.make_post(); self.make_post(status="failed", error_message="boom")
        r = self.client.get(reverse("dashboard") + "?status=failed")
        self.assertContains(r, "boom")
        self.assertEqual(len(r.context["posts"]), 1)


class PublisherTests(BaseCase):
    def test_due_post_published_and_future_post_untouched(self):
        due = self.make_post()
        future = self.make_post(publish_at=timezone.now() + timedelta(hours=3))
        self.assertEqual(publisher.process_due_posts(), 1)
        due.refresh_from_db(); future.refresh_from_db()
        self.assertEqual(due.status, "success")
        self.assertTrue(due.youtube_url.startswith("https://www.youtube.com/watch?v="))
        self.assertIsNotNone(due.published_at)
        self.assertEqual(future.status, "pending")

    def test_no_double_publish(self):
        post = self.make_post()
        self.assertEqual(publisher.publish_post(post.pk), "success")
        self.assertIsNone(publisher.publish_post(post.pk))   # already published -> not claimed again
        post.refresh_from_db(); self.assertEqual(post.attempts, 1)

    def test_error_retries_then_fails(self):
        post = self.make_post()
        with mock.patch.object(youtube, "upload_post", side_effect=RuntimeError("network down")):
            publisher.publish_post(post.pk)
            post.refresh_from_db()
            self.assertEqual(post.status, "pending")            # will retry
            self.assertGreater(post.publish_at, timezone.now())  # backed off
            for _ in range(5):
                ScheduledPost.objects.filter(pk=post.pk, status="pending").update(publish_at=timezone.now())
                publisher.publish_post(post.pk)
        post.refresh_from_db()
        self.assertEqual(post.status, "failed")
        self.assertEqual(post.attempts, 3)
        self.assertIn("network down", post.error_message)

    def test_auth_error_fails_immediately(self):
        post = self.make_post()
        with mock.patch.object(youtube, "upload_post", side_effect=youtube.YouTubeError("Reconnect your YouTube account.")):
            publisher.publish_post(post.pk)
        post.refresh_from_db(); self.assertEqual(post.status, "failed")

    def test_no_account_fails(self):
        YouTubeAccount.objects.all().delete()
        post = self.make_post()
        publisher.publish_post(post.pk)
        post.refresh_from_db(); self.assertEqual(post.status, "failed")

    def test_stuck_processing_recovered(self):
        post = self.make_post(status="processing", started_at=timezone.now() - timedelta(hours=2))
        publisher.recover_stuck_posts()
        post.refresh_from_db(); self.assertEqual(post.status, "pending")

    def test_retry_view_requeues_failed(self):
        post = self.make_post(status="failed", attempts=3, error_message="x")
        self.client.post(reverse("schedule_retry", args=[post.pk]))
        post.refresh_from_db(); self.assertEqual((post.status, post.attempts), ("pending", 0))

    def test_publish_now_view(self):
        post = self.make_post(publish_at=timezone.now() + timedelta(days=1))
        self.client.post(reverse("schedule_publish_now", args=[post.pk]))
        post.refresh_from_db(); self.assertEqual(post.status, "success")

    def test_management_command_once(self):
        from django.core.management import call_command
        post = self.make_post()
        call_command("run_scheduler", "--once")
        post.refresh_from_db(); self.assertEqual(post.status, "success")


class YouTubeAccountTests(BaseCase):
    def test_mock_connect_and_disconnect(self):
        YouTubeAccount.objects.all().delete()
        self.client.post(reverse("youtube_connect"))
        self.assertTrue(YouTubeAccount.objects.filter(owner=self.user, is_mock=True).exists())
        self.client.post(reverse("youtube_disconnect"))
        self.assertFalse(YouTubeAccount.objects.filter(owner=self.user).exists())

    def test_callback_rejects_bad_state(self):
        r = self.client.get(reverse("youtube_callback") + "?state=evil&code=1")
        self.assertEqual(r.status_code, 400)
