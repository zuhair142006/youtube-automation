"""YouTube Data API v3 integration: OAuth 2.0 and resumable video upload.

When settings.YOUTUBE_MOCK is True nothing leaves the machine; connecting and
publishing are simulated so the full workflow can be demonstrated offline.
"""
import logging
import os
import tempfile
import uuid
from datetime import timezone as dt_timezone

from django.conf import settings
from django.utils import timezone

from ..models import YouTubeAccount
from . import crypto

log = logging.getLogger(__name__)

CATEGORY_PEOPLE_BLOGS = "22"


class YouTubeError(Exception):
    """Readable error that is safe to show to the user."""


# ------------------------------------------------------------------ OAuth
def _client_config():
    return {
        "web": {
            "client_id": settings.GOOGLE_CLIENT_ID,
            "client_secret": settings.GOOGLE_CLIENT_SECRET,
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
            "redirect_uris": [settings.GOOGLE_REDIRECT_URI],
        }
    }


def build_flow(state=None, code_verifier=None):
    """Build an OAuth flow, preserving PKCE state across the browser redirect.

    A fresh flow is created on the callback, so the original verifier must be
    supplied from the Django session. On the first leg the library generates it.
    """
    from google_auth_oauthlib.flow import Flow
    flow = Flow.from_client_config(
        _client_config(),
        scopes=settings.YOUTUBE_SCOPES,
        state=state,
        code_verifier=code_verifier,
        autogenerate_code_verifier=(code_verifier is None),
    )
    flow.redirect_uri = settings.GOOGLE_REDIRECT_URI
    return flow


def get_authorization_url():
    """Returns (url, state, code_verifier); keeps OAuth PKCE enabled."""
    flow = build_flow()
    url, state = flow.authorization_url(access_type="offline", prompt="consent", include_granted_scopes="true")
    return url, state, flow.code_verifier


def finish_authorization(user, state, authorization_response, code_verifier):
    """Exchange the callback for tokens, read the channel, and store everything encrypted."""
    if not code_verifier:
        raise YouTubeError("The OAuth security verifier was missing from your browser session. Start the connection again.")
    flow = build_flow(state=state, code_verifier=code_verifier)
    flow.fetch_token(authorization_response=authorization_response)
    creds = flow.credentials
    if not creds.refresh_token:
        raise YouTubeError("Google did not return a refresh token. Remove the app from your Google account "
                           "permissions page and connect again.")
    service = _build_service(creds)
    resp = service.channels().list(part="snippet", mine=True).execute()
    items = resp.get("items", [])
    if not items:
        raise YouTubeError("This Google account has no YouTube channel. Create a channel first, then reconnect.")
    channel = items[0]
    expiry = creds.expiry.replace(tzinfo=dt_timezone.utc) if creds.expiry else None
    account, _ = YouTubeAccount.objects.update_or_create(
        owner=user,
        defaults=dict(
            channel_id=channel["id"],
            channel_title=channel["snippet"]["title"],
            access_token_enc=crypto.encrypt(creds.token or ""),
            refresh_token_enc=crypto.encrypt(creds.refresh_token),
            token_expiry=expiry,
            is_mock=False,
        ),
    )
    return account


def connect_mock_account(user):
    account, _ = YouTubeAccount.objects.update_or_create(
        owner=user,
        defaults=dict(channel_id="UC_DEMO_CHANNEL", channel_title="Demo Channel (simulated)", is_mock=True,
                      access_token_enc="", refresh_token_enc=""),
    )
    return account


# -------------------------------------------------------------- Credentials
def _credentials_for(account):
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    refresh = crypto.decrypt(account.refresh_token_enc)
    if not refresh:
        raise YouTubeError("Stored YouTube authorization is missing. Reconnect your YouTube account.")
    expiry = account.token_expiry.astimezone(dt_timezone.utc).replace(tzinfo=None) if account.token_expiry else None
    creds = Credentials(
        token=crypto.decrypt(account.access_token_enc) or None,
        refresh_token=refresh,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=settings.GOOGLE_CLIENT_ID,
        client_secret=settings.GOOGLE_CLIENT_SECRET,
        scopes=settings.YOUTUBE_SCOPES,
        expiry=expiry,
    )
    if not creds.valid:
        try:
            creds.refresh(Request())
        except Exception as exc:  # revoked, expired (7-day testing-mode limit), etc.
            raise YouTubeError("YouTube authorization expired or was revoked. Reconnect your YouTube account.") from exc
        account.access_token_enc = crypto.encrypt(creds.token)
        account.token_expiry = creds.expiry.replace(tzinfo=dt_timezone.utc) if creds.expiry else None
        account.save(update_fields=["access_token_enc", "token_expiry"])
    return creds


def _build_service(creds):
    from googleapiclient.discovery import build
    return build("youtube", "v3", credentials=creds, cache_discovery=False)


# ------------------------------------------------------------------ Upload
def upload_post(post):
    """Upload post.video to the owner's channel. Returns the YouTube video id."""
    try:
        account = post.owner.youtube_account
    except YouTubeAccount.DoesNotExist:
        raise YouTubeError("No YouTube account connected.")

    if account.is_mock or settings.YOUTUBE_MOCK:
        return f"MOCK{uuid.uuid4().hex[:7]}"

    from googleapiclient.errors import HttpError
    from googleapiclient.http import MediaFileUpload

    creds = _credentials_for(account)
    service = _build_service(creds)

    body = {
        "snippet": {
            "title": post.title[:100],
            "description": post.description,
            "tags": post.tag_list,
            "categoryId": CATEGORY_PEOPLE_BLOGS,
        },
        "status": {"privacyStatus": post.privacy, "selfDeclaredMadeForKids": False},
    }

    # Download from storage (R2 or local) to a temp file so the upload can be resumable.
    suffix = os.path.splitext(post.video.file.name)[1] or ".mp4"
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        tmp_path = tmp.name
        post.video.file.open("rb")
        try:
            for chunk in post.video.file.chunks(chunk_size=8 * 1024 * 1024):
                tmp.write(chunk)
        finally:
            post.video.file.close()

    try:
        media = MediaFileUpload(tmp_path, chunksize=8 * 1024 * 1024, resumable=True)
        request = service.videos().insert(part="snippet,status", body=body, media_body=media)
        response = None
        while response is None:
            _status, response = request.next_chunk()
        video_id = response["id"]

        thumb = post.video.thumbnail
        if thumb:
            try:
                with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as t:
                    thumb.open("rb")
                    t.write(thumb.read())
                    thumb.close()
                service.thumbnails().set(videoId=video_id, media_body=MediaFileUpload(t.name)).execute()
                os.unlink(t.name)
            except HttpError as exc:   # custom thumbnails need a verified channel; don't fail the upload
                log.warning("Thumbnail not set: %s", exc)
        return video_id
    except HttpError as exc:
        raise YouTubeError(_explain_http_error(exc)) from exc
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass


def _explain_http_error(exc):
    text = str(exc)
    if "quotaExceeded" in text:
        return "YouTube daily API quota exceeded. It resets at midnight Pacific Time; the post can be retried."
    if "uploadLimitExceeded" in text:
        return "This channel reached YouTube's upload limit. Try again later."
    if "forbidden" in text.lower() or "403" in text:
        return "YouTube refused the upload (permission problem). Check the connected channel and API access."
    return f"YouTube API error: {text[:300]}"


def watch_url(video_id):
    return f"https://www.youtube.com/watch?v={video_id}"
