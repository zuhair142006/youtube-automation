import time

from django.conf import settings
from django.core.management.base import BaseCommand

from core.services.publisher import process_due_posts


class Command(BaseCommand):
    help = "Background worker: publishes scheduled videos to YouTube when they are due."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true", help="Run a single check and exit.")
        parser.add_argument("--interval", type=int, default=settings.SCHEDULER_POLL_SECONDS)

    def handle(self, *args, **opts):
        mode = "SIMULATED" if settings.YOUTUBE_MOCK else "LIVE"
        self.stdout.write(self.style.SUCCESS(f"Scheduler started ({mode} YouTube mode), checking every {opts['interval']}s"))
        while True:
            try:
                handled = process_due_posts()
                if handled:
                    self.stdout.write(f"Processed {handled} due post(s)")
            except Exception as exc:   # keep the worker alive
                self.stderr.write(f"Scheduler error: {exc}")
            if opts["once"]:
                break
            time.sleep(opts["interval"])
