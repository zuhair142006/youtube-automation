# Automated Product Video Scheduling & YouTube Publishing Platform

A Django web app that lets users upload product photos and finished promo videos, connect a YouTube
channel with Google OAuth 2.0, and **automatically publish videos at a scheduled date/time**.

## Features
- Register / log in; each user only sees their own data
- Products with multi-angle image upload (front, back, sides, close-up)
- Video upload with preview, stored in **Cloudflare R2** (local `media/` folder if R2 is not configured)
- YouTube connection via Google OAuth 2.0 (tokens stored **encrypted**)
- Scheduler worker publishes due videos automatically (title, description, tags, privacy, thumbnail)
- Dashboard: Scheduled / Publishing / Published / Failed, YouTube links, edit / delete / retry / publish-now
- Safety: atomic claim (no double publishing), automatic retries (max 3), stuck-job recovery
- **Simulated mode** so the entire workflow can be demonstrated without Google keys

## Architecture
```
Browser ──> Django web app ──> Database (SQLite / PostgreSQL)
                │  └──> Cloudflare R2 (images, videos, thumbnails)
                └──> Google OAuth 2.0 (connect channel)
Scheduler worker (manage.py run_scheduler) ── every 30s ──> finds due posts
                └──> downloads video from R2 ──> YouTube Data API v3 (resumable upload)
```

## Quick start (simulated mode, no external accounts)
```bash
python -m venv venv && source venv/bin/activate      # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                  # Windows: copy .env.example .env
python manage.py migrate
python manage.py createsuperuser                      # optional, for /admin/
python manage.py runserver                            # terminal 1
python manage.py run_scheduler                        # terminal 2 (the background worker)
```
Open http://localhost:8000, register, click **Connect YouTube** (simulated), upload a video, schedule it
for 1-2 minutes ahead and watch it move to **Published**.

## Going live with real YouTube + R2
See the step-by-step setup in `SETUP_GUIDE.md`.

## Tests
```bash
python manage.py test          # 26 tests: auth, isolation, uploads, scheduling, retries, publisher
```

## Known limitations (state these in your report)
- Apps whose Google Cloud project has **not passed YouTube's API compliance audit** publish uploaded videos as
  **private** (YouTube restriction). Fine for a demo; a production service would request the audit.
- OAuth apps in *Testing* status: refresh tokens expire after 7 days and only listed test users can connect.
- Default YouTube API quota is 10,000 units/day; one upload costs ~1,600, so about 6 uploads/day.
- Video generation is out of scope: users create videos with external tools and upload them.
