# Setup guide: real YouTube + Cloudflare R2

## A. Google Cloud (YouTube API + OAuth)
1. Go to https://console.cloud.google.com and create a project (e.g. `video-scheduler`).
2. **APIs & Services > Library** > search **YouTube Data API v3** > **Enable**.
3. **APIs & Services > OAuth consent screen** (Google Auth Platform):
   - User type: **External**. App name, support email, developer email.
   - Add scopes: `.../auth/youtube.upload` and `.../auth/youtube.readonly`.
   - Keep publishing status **Testing**. Under **Test users**, add the Gmail account that owns the YouTube channel.
4. **Credentials > Create credentials > OAuth client ID** > type **Web application**.
   - Authorized redirect URI: `http://localhost:8000/youtube/callback/`
     (add your deployed URL too when you deploy, e.g. `https://yourapp.onrender.com/youtube/callback/`).
5. Copy the **Client ID** and **Client secret** into `.env` as `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET`.
   Make sure `YOUTUBE_MOCK` is not set to True.
6. Restart the server. "Connect YouTube" now sends you to Google. Approve the warning screen
   ("Google hasn't verified this app" > Advanced > Continue) since the app is in testing mode.

## B. Cloudflare R2
1. Sign in at https://dash.cloudflare.com > **R2 Object Storage** (a payment method may be requested; the free tier is 10 GB).
2. **Create bucket** (e.g. `product-videos`). Keep it **private**.
3. **R2 > Manage API tokens > Create API token** with **Object Read & Write** for that bucket.
4. Copy into `.env`: `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET_NAME`.
5. Restart. Uploads now go to R2 and the app serves previews with temporary signed links.
   (Check the bucket in the Cloudflare dashboard to confirm files appear.)

## C. Generate secret keys
```bash
python -c "import secrets; print(secrets.token_urlsafe(50))"   # use for DJANGO_SECRET_KEY and TOKEN_ENCRYPTION_KEY
```

## D. Deploy (optional, e.g. Render.com)
- Web service: build `pip install -r requirements.txt && python manage.py migrate`, start `gunicorn config.wsgi`.
- Background worker service: start `python manage.py run_scheduler`.
- Set all `.env` values as environment variables; set `DJANGO_DEBUG=False`, `DJANGO_ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`,
  `GOOGLE_REDIRECT_URI` to the deployed https URL (and add it in Google Cloud).
- Use PostgreSQL (SQLite files are lost on free hosts). Both services must share the same database.
