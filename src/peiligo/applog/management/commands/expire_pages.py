import logging

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone
from wagtail.models import Page

from peiligo.opsignal.models import OpsHeartbeat

logger = logging.getLogger("peiligo.events")


class Command(BaseCommand):
    help = "自动撤下到达有效期的公开页面。"

    def handle(self, *args, **options):
        try:
            with transaction.atomic():
                due = list(
                    Page.objects.live()
                    .filter(expire_at__lte=timezone.now())
                    .select_for_update(of=("self",))
                    .order_by("pk")
                )
                for page in due:
                    page.unpublish(set_expired=True, log_action="wagtail.unpublish.scheduled")
        except Exception as exc:
            OpsHeartbeat.record("expire_pages", ok=False, error=str(exc))
            raise

        expired = len(due)
        OpsHeartbeat.record("expire_pages", ok=True, expired=expired)
        self.stdout.write(f"expired={expired}")
        logger.info("页面到期处理完成", extra={"event": "expire_pages.run", "expired": expired})
