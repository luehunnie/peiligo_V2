import gzip
import re
import zlib
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from departments.models import DepartmentContainerPage
from django.conf import settings
from django.core.cache import caches
from django.db.models import Q
from django.utils import timezone
from home.models import SectionPage
from notices.lifecycle import current_default_pages
from search.services import SEARCHABLE_PAGE_MODELS, SECTION_SLUGS
from wagtail.models import Page

_SHANGHAI = ZoneInfo("Asia/Shanghai")
_LAST_PV_SUCCESS = "workbench:rolling-pv:last-success"
_LOG_PREFIX = re.compile(r"\S+ - .*? \[(?P<timestamp>[^]]+)\] (?P<request>.*)")
_SLIM_REQUEST = re.compile(
    r'"(?P<method>\S*) (?P<uri>[^"]*) [^" ]*" (?P<status>[0-9]{3}) [0-9]+ [0-9]+\.[0-9]+'
)
_PUBLIC_HTML_PATH = re.compile(
    rf"/(?:(?:search|link-confirm)/?|(?:{'|'.join(SECTION_SLUGS)})"
    r"(?:/archive|/[^/.\s?]+/[^/.\s?]+)?/?)?"
)


@dataclass(frozen=True)
class RollingPV:
    count: int | None
    last_success_at: datetime | None


def count_readable_content() -> int:
    pages = (
        current_default_pages()
        .exact_type(*SEARCHABLE_PAGE_MODELS)
        .public()
        .filter(Q(expire_at__isnull=True) | Q(expire_at__gt=timezone.now()))
    )
    # The public detail API also requires a live section and department container.
    for ancestor in Page.objects.not_live().exact_type(SectionPage, DepartmentContainerPage):
        pages = pages.not_descendant_of(ancestor)
    return pages.count()


def count_new_content_today(section_slug: str | None = None) -> int:
    today = timezone.localdate(timezone=_SHANGHAI)
    start = datetime.combine(today, time.min, tzinfo=_SHANGHAI)
    pages = Page.objects.exact_type(*SEARCHABLE_PAGE_MODELS).public().filter(
        first_published_at__gte=start,
        first_published_at__lt=start + timedelta(days=1),
    )
    if section_slug is not None:
        section = SectionPage.objects.filter(slug=section_slug, slug__in=SECTION_SLUGS).first()
        if section is None:
            return 0
        pages = pages.descendant_of(section)
    return pages.count()


def read_rolling_pv() -> RollingPV:
    """Read public HTML PV on demand. A count of None indicates an unavailable source."""
    pv_cache = caches["workbench_metrics"]
    if not settings.PEILIGO_ACCESS_LOG_PATH:
        return RollingPV(None, pv_cache.get(_LAST_PV_SUCCESS))

    active = Path(settings.PEILIGO_ACCESS_LOG_PATH)
    end = timezone.now()
    start = end - timedelta(hours=24)
    try:
        count = sum(_count_log(path, start, end) for path in _log_files(active, start))
    except (OSError, ValueError, EOFError, zlib.error):
        return RollingPV(None, pv_cache.get(_LAST_PV_SUCCESS))

    last_success_at = timezone.now()
    pv_cache.set(_LAST_PV_SUCCESS, last_success_at, timeout=None)
    return RollingPV(count, last_success_at)


def _log_files(active: Path, start: datetime) -> list[Path]:
    rotated = re.compile(rf"{re.escape(active.name)}(?:\.[0-9]+|-[0-9]{{8}})(?:\.gz)?")
    cutoff = start.timestamp()
    return [active] + [
        path
        for path in active.parent.iterdir()
        if rotated.fullmatch(path.name) and path.stat().st_mtime >= cutoff
    ]


def _count_log(path: Path, start: datetime, end: datetime) -> int:
    opener = gzip.open if path.suffix == ".gz" else open
    count = 0
    with opener(path, "rt", encoding="utf-8") as log:
        for line in log:
            entry = _LOG_PREFIX.fullmatch(line.rstrip("\n"))
            if entry is None:
                raise ValueError("Invalid 1Panel access log entry")
            at = datetime.strptime(entry["timestamp"], "%d/%b/%Y:%H:%M:%S %z")
            # Older entries can still use the previous access log format.
            if not start <= at <= end:
                continue

            request = _SLIM_REQUEST.fullmatch(entry["request"])
            if request is None:
                raise ValueError("Expected peiligo_slim access log format")
            if (
                request["method"] == "GET"
                and request["status"] == "200"
                and _PUBLIC_HTML_PATH.fullmatch(request["uri"])
            ):
                count += 1
    return count
