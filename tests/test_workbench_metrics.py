import gzip
import os
from datetime import UTC, datetime, timedelta
from io import StringIO
from unittest.mock import patch

import pytest
from departments.models import Department, DepartmentContainerPage
from django.core.cache import caches
from django.core.cache.backends.filebased import FileBasedCache
from django.core.management import call_command
from django.utils import timezone
from guides.models import GuideCategory, GuidePage
from home.models import SectionPage
from notices.models import ArticlePage, NoticePage
from resources.models import Discipline, MaterialPage, MaterialType, Platform, SoftwareToolPage
from wagtail.models import PageViewRestriction

from peiligo.workbench.metrics import (
    count_new_content_today,
    count_readable_content,
    read_rolling_pv,
)


@pytest.fixture
def access_log(tmp_path, settings):
    settings.CACHES = {
        "default": {"BACKEND": "django.core.cache.backends.dummy.DummyCache"},
        "workbench_metrics": {
            **settings.CACHES["workbench_metrics"],
            "LOCATION": tmp_path / "cache",
        },
    }
    path = tmp_path / "access.log"
    settings.PEILIGO_ACCESS_LOG_PATH = path
    return path


def _log_entry(at, uri, status=200, method="GET"):
    return f'192.0.2.1 - - [{at}] "{method} {uri} HTTP/2.0" {status} 100 0.001\n'


def test_rolling_pv_counts_public_html_across_rotations(access_log):
    now = datetime(2026, 11, 27, 17, tzinfo=UTC)
    recent = "28/Nov/2026:00:59:59 +0800"
    access_log.write_text(
        _log_entry(recent, "/search/")
        + _log_entry(recent, "/search/")
        + _log_entry(recent, "/guide")
        + _log_entry(recent, "/preview/")
        + _log_entry(recent, "/admin/login/")
        + _log_entry(recent, "/static/css/site.css")
        + _log_entry(recent, "/media/page.html")
        + _log_entry(recent, "/api/v1/home/")
        + _log_entry(recent, "/healthz/")
        + _log_entry(recent, "/readyz/")
        + _log_entry(recent, "/documents/1/attachment/")
        + _log_entry(recent, "/_astro/site.js")
        + _log_entry(recent, "/sitemap.xml")
        + _log_entry(recent, "/chronicle/department/")
        + _log_entry(recent, "/software/department/asset.js")
        + _log_entry(recent, "/guide/", method="HEAD")
        + _log_entry(recent, "/guide/", status=302)
        + _log_entry(recent, "/events/department/missing/", status=404)
        + _log_entry("27/Nov/2026:17:00:01 +0000", "/"),
        encoding="utf-8",
    )
    plain = access_log.with_name("access.log.1")
    plain.write_text(
        _log_entry("27/Nov/2026:05:00:00 -0500", "/chronicle/archive/")
        + _log_entry("27/Nov/2026:13:00:00 +0800", "/link-confirm/"),
        encoding="utf-8",
    )
    compressed = access_log.with_name("access.log.2.gz")
    with gzip.open(compressed, "wt", encoding="utf-8") as log:
        log.write(_log_entry("27/Nov/2026:01:00:00 +0800", "/materials/department/notes/"))
        log.write(_log_entry("26/Nov/2026:16:59:59 +0000", "/"))
    for path in (plain, compressed):
        os.utime(path, (now.timestamp(), now.timestamp()))

    with patch("django.utils.timezone.now", return_value=now):
        result = read_rolling_pv()
    assert result.count == 6
    assert result.last_success_at == now


def test_rolling_pv_recovers_after_unreadable_log(access_log, settings):
    now = datetime(2026, 11, 28, 10, tzinfo=UTC)
    with patch("django.utils.timezone.now", return_value=now):
        missing = read_rolling_pv()
        assert missing.count is None
        assert missing.last_success_at is None
        access_log.write_text(_log_entry("28/Nov/2026:18:00:00 +0800", "/"), encoding="utf-8")
        assert read_rolling_pv().count == 1

    cache_settings = settings.CACHES["workbench_metrics"]
    caches["workbench_metrics"] = FileBasedCache(cache_settings["LOCATION"], cache_settings)

    rotation = access_log.with_name("access.log.1")
    rotation.mkdir()
    os.utime(rotation, (now.timestamp(), now.timestamp()))
    recovered_at = now + timedelta(minutes=1)
    with patch("django.utils.timezone.now", return_value=recovered_at):
        unreadable = read_rolling_pv()
        assert unreadable.count is None
        assert unreadable.last_success_at == now
        rotation.rmdir()
        access_log.write_text("", encoding="utf-8")
        recovered = read_rolling_pv()
        assert recovered.count == 0
        assert recovered.last_success_at == recovered_at


def _add_draft(container, page_class, slug, **fields):
    page = page_class(title=slug, slug=slug, department=container.department, live=False, **fields)
    container.add_child(instance=page)
    return page


@pytest.mark.django_db
def test_content_counts_follow_wagtail_publication_and_shanghai_day():
    midnight = datetime(2026, 11, 27, 16, tzinfo=UTC)
    now = midnight + timedelta(hours=1)
    call_command("bootstrap_sections", stdout=StringIO())
    department = Department.objects.create(name="测试部门", slug="department")
    containers = {}
    for section in SectionPage.objects.all():
        container = DepartmentContainerPage(
            title=department.name, slug=department.slug, department=department
        )
        section.add_child(instance=container)
        containers[section.slug] = container

    body = [("paragraph", "<p>测试正文</p>")]
    chronicle = containers["chronicle"]
    with patch("django.utils.timezone.now", return_value=midnight - timedelta(seconds=1)):
        earlier = _add_draft(chronicle, ArticlePage, "earlier", summary="摘要", body=body)
        earlier.save_revision().publish()

    with patch("django.utils.timezone.now", return_value=midnight):
        notice = _add_draft(
            chronicle, NoticePage, "notice", summary="摘要", body=body, expire_at=now
        )
        event = _add_draft(
            containers["events"],
            ArticlePage,
            "event",
            summary="摘要",
            body=body,
            event_start_at=midnight,
            event_end_at=now,
            event_is_online=True,
        )
        material = _add_draft(
            containers["materials"],
            MaterialPage,
            "material",
            summary="摘要",
            body=body,
            discipline=Discipline.objects.create(name="计算机科学"),
            material_type=MaterialType.objects.create(name="课件"),
        )
        software = _add_draft(
            containers["software"],
            SoftwareToolPage,
            "tool",
            body=body,
            platforms=[Platform.objects.create(name="Windows")],
            source_url="https://example.com/tool",
            license_note="免费使用",
        )
        guide = _add_draft(
            containers["guide"],
            GuidePage,
            "guide",
            category=GuideCategory.objects.create(name="服务地点"),
            location="教学楼",
            opening_hours="工作日",
            contact="010-00000000",
            responsible_party=department.name,
            maintenance_mode="self",
            last_confirmed_on=timezone.localdate(),
        )
        for page in (notice, event, material, software, guide):
            page.save_revision().publish()
        _add_draft(chronicle, ArticlePage, "draft", summary="摘要", body=body).save_revision()

    with timezone.override("UTC"), patch("django.utils.timezone.now", return_value=now):
        earlier.refresh_from_db()
        earlier.unpublish()
        earlier.title = "再次发布"
        earlier.save_revision().publish()
        event.refresh_from_db()
        event.title = "未发布修改"
        event.save_revision()

        assert count_readable_content() == 5
        assert count_new_content_today() == 5
        assert {slug: count_new_content_today(slug) for slug in containers} == {
            "chronicle": 1,
            "events": 1,
            "materials": 1,
            "software": 1,
            "guide": 1,
        }

        notice.refresh_from_db()
        notice.unpublish(set_expired=True)
        assert count_readable_content() == 5

        material.refresh_from_db()
        material.unpublish()
        PageViewRestriction.objects.create(
            page=containers["guide"], restriction_type=PageViewRestriction.LOGIN
        )
        assert count_readable_content() == 3
        assert count_new_content_today() == 4

        containers["events"].unpublish()
        assert count_readable_content() == 2
