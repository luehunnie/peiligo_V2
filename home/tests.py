from datetime import timedelta
from unittest.mock import patch

from departments.models import Department, DepartmentContainerPage
from departments.permissions import ADMIN_GROUP_NAME
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.exceptions import ValidationError
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone
from guides.models import GuideCategory, GuidePage
from notices.models import ArticlePage, NoticePage
from resources.models import Discipline, MaterialPage, MaterialType, Platform, SoftwareToolPage
from wagtail.models import Page, PageViewRestriction, Site

from .display import Removal, Slot, apply_display_selection, page_display_status, supports_display
from .models import SECTIONS, HomeDisplayEntry, SectionPage


def create_containers(sections):
    home = Site.objects.get(is_default_site=True).root_page.specific
    department = Department.objects.create(name="首页测试", slug="home-test")
    containers = {}
    for spec in sections:
        section = home.add_child(instance=SectionPage(**spec))
        containers[section.slug] = section.add_child(
            instance=DepartmentContainerPage(
                title=department.name, slug=department.slug, department=department
            )
        )
    return containers


def publish(page):
    page.save_revision().publish()
    page.refresh_from_db()
    return page


def create_story(container, slug, *, model=ArticlePage, live=True, **fields):
    page = container.add_child(
        instance=model(
            title=slug,
            slug=slug,
            department=container.department,
            body=[("paragraph", "<p>正文</p>")],
            summary="页面摘要",
            live=False,
            **fields,
        )
    )
    return publish(page) if live else page


class HomeDisplayTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.containers = create_containers(SECTIONS)

    def home(self):
        response = self.client.get("/api/v1/home")
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    def test_explicit_selection_capacity_and_ordinary_publish(self):
        chronicle = self.containers["chronicle"]
        first = create_story(chronicle, "first")
        self.assertEqual(self.home()["campus_news"], [])
        for index in range(6):
            page = first if index == 0 else create_story(chronicle, f"story-{index}")
            apply_display_selection(page, carousel=True, campus_news=True)

        self.assertCountEqual(
            HomeDisplayEntry.objects.filter(page=first).values_list("removal_reason", flat=True),
            [Removal.CAPACITY, Removal.CAPACITY],
        )
        second = ArticlePage.objects.get(slug="story-1")
        second.title = "修订标题"
        second.external_url = "https://example.com/content"
        publish(second)
        apply_display_selection(second, carousel=True)
        data = self.home()
        titles = ["story-5", "story-4", "story-3", "story-2", "修订标题"]
        self.assertEqual([item["title"] for item in data["carousel"]], titles)
        self.assertEqual([item["title"] for item in data["campus_news"]], titles)
        self.assertEqual(data["carousel"][-1]["href"], second.url)
        self.assertEqual(data["carousel"][-1]["summary"], second.summary)
        self.assertEqual(data["carousel"][-1]["section_slug"], "chronicle")
        self.assertIsNone(data["carousel"][-1]["cover"])

        apply_display_selection(second, campus_news=False)
        self.assertEqual(page_display_status(second), {"carousel": True, "campus_news": False})
        apply_display_selection(first, campus_news=True)
        self.assertEqual(self.home()["campus_news"][0]["id"], first.pk)

    def test_expiry_and_unpublish_require_a_new_selection(self):
        chronicle = self.containers["chronicle"]
        deadline = timezone.now() + timedelta(days=1)
        page = create_story(chronicle, "expiring", expire_at=deadline)
        apply_display_selection(page, carousel=True, campus_news=True)

        with patch("django.utils.timezone.now", return_value=deadline):
            data = self.home()
            self.assertEqual(data["carousel"], [])
            self.assertEqual(data["campus_news"], [])
            self.assertEqual(data["section_overviews"], [])
            page.expire_at = deadline + timedelta(days=1)
            publish(page)
            self.assertEqual(self.home()["carousel"], [])
            old_entry = HomeDisplayEntry.objects.get(page=page, slot=Slot.CAROUSEL)
            self.assertEqual(old_entry.removal_reason, Removal.EXPIRED)
            self.assertEqual(old_entry.removed_at, deadline)
            apply_display_selection(page, carousel=True)

        page.unpublish()
        self.assertEqual(self.home()["carousel"], [])
        publish(page)
        self.assertEqual(page_display_status(page), {"carousel": False, "campus_news": False})
        self.assertTrue(
            HomeDisplayEntry.objects.filter(page=page, removal_reason=Removal.UNPUBLISHED).exists()
        )

    def test_overviews_use_first_publication_and_all_five_sections(self):
        chronicle = self.containers["chronicle"]
        first = create_story(chronicle, "first")
        create_story(chronicle, "second")
        notice = create_story(
            chronicle, "notice", model=NoticePage, expire_at=timezone.now() + timedelta(days=1)
        )
        Page.objects.filter(pk=notice.pk).update(last_published_at=None)
        create_story(chronicle, "fourth")
        create_story(chronicle, "draft", live=False)
        private = create_story(chronicle, "private")
        PageViewRestriction.objects.create(page=private, restriction_type=PageViewRestriction.LOGIN)
        publish(first)

        data = self.home()
        self.assertEqual(len(data["sections"]), 5)
        self.assertEqual(
            [group["section"]["slug"] for group in data["section_overviews"]], ["chronicle"]
        )
        chronicle_entries = data["section_overviews"][0]["entries"]
        self.assertEqual(
            [entry["title"] for entry in chronicle_entries], ["fourth", "notice", "second"]
        )

        now = timezone.now()
        create_story(
            self.containers["events"],
            "event",
            event_start_at=now,
            event_end_at=now + timedelta(hours=1),
            event_is_online=True,
        )
        material = self.containers["materials"]
        material_page = MaterialPage(
            title="资料",
            slug="material",
            department=material.department,
            summary="资料摘要",
            body=[("paragraph", "<p>正文</p>")],
            discipline=Discipline.objects.create(name="数学"),
            material_type=MaterialType.objects.create(name="练习"),
            live=False,
        )
        publish(material.add_child(instance=material_page))
        software = self.containers["software"]
        tool = SoftwareToolPage(
            title="工具",
            slug="tool",
            department=software.department,
            body=[("paragraph", "<p>正文</p>")],
            source_url="https://example.com/tool",
            license_note="免费",
            live=False,
        )
        tool.platforms = [Platform.objects.create(name="macOS")]
        publish(software.add_child(instance=tool))
        guide = self.containers["guide"]
        guide_page = GuidePage(
            title="指南",
            slug="guide",
            department=guide.department,
            category=GuideCategory.objects.create(name="服务"),
            location="教学楼",
            opening_hours="工作日",
            contact="校务办公室",
            responsible_party="校办",
            maintenance_mode="self",
            last_confirmed_on=timezone.localdate(),
            live=False,
        )
        publish(guide.add_child(instance=guide_page))
        self.assertFalse(supports_display(tool))
        with self.assertRaises(ValidationError):
            apply_display_selection(tool, carousel=True, campus_news=True)

        data = self.home()
        self.assertEqual(data["campus_news"], [])
        self.assertEqual(
            [
                (group["section"]["slug"], group["entries"][0]["title"])
                for group in data["section_overviews"]
            ],
            [
                ("chronicle", "fourth"),
                ("events", "event"),
                ("materials", "资料"),
                ("software", "工具"),
                ("guide", "指南"),
            ],
        )
        self.assertContains(self.client.get("/"), "分区速览")
        listing = self.client.get("/api/v1/sections/chronicle", {"type": "notice"}).json()
        self.assertEqual([entry["id"] for entry in listing["entries"]], [notice.pk])

    def test_admin_reorders_removes_and_restores_history(self):
        chronicle = self.containers["chronicle"]
        first = create_story(chronicle, "first")
        second = create_story(chronicle, "second")
        apply_display_selection(first, carousel=True)
        apply_display_selection(second, carousel=True)
        entry = HomeDisplayEntry.objects.get(page=first)
        index_url = reverse("home_display_admin")
        action_url = reverse("home_display_admin_change", args=[entry.pk])

        access = Permission.objects.get(
            content_type__app_label="wagtailadmin", codename="access_admin"
        )
        unassigned = get_user_model().objects.create_user("unassigned")
        unassigned.user_permissions.add(access)
        self.client.force_login(unassigned)
        self.assertEqual(self.client.get(index_url).status_code, 403)
        response = self.client.post(action_url, {"action": "remove"})
        self.assertEqual(response.status_code, 403)
        self.assertTrue(page_display_status(first)["carousel"])

        group = Group.objects.create(name=ADMIN_GROUP_NAME)
        group.permissions.add(access)
        admin = get_user_model().objects.create_user("operator")
        admin.groups.add(group)
        self.client.force_login(admin)
        self.assertContains(self.client.get(index_url), first.title)
        self.client.post(action_url, {"action": "up"})
        self.assertEqual([item["title"] for item in self.home()["carousel"]], ["first", "second"])
        self.client.post(action_url, {"action": "remove"})
        self.assertContains(self.client.get(index_url), "提前下架")
        self.client.post(action_url, {"action": "restore"})
        self.assertEqual([item["title"] for item in self.home()["carousel"]], ["first", "second"])
        self.assertEqual(HomeDisplayEntry.objects.filter(page=first).count(), 2)


class LegacyDisplayMigrationTests(TransactionTestCase):
    serialized_rollback = True

    def test_migrates_old_curated_rows_and_can_restore_the_old_tables(self):
        containers = create_containers([SECTIONS[0], SECTIONS[3]])
        chronicle = containers["chronicle"]
        first = create_story(chronicle, "first")
        second = create_story(chronicle, "second")
        draft = create_story(chronicle, "draft", live=False)
        software = containers["software"]
        tool = SoftwareToolPage(
            title="工具",
            slug="tool",
            department=software.department,
            body=[("paragraph", "<p>正文</p>")],
            source_url="https://example.com/tool",
            license_note="免费",
            live=False,
        )
        tool.platforms = [Platform.objects.create(name="macOS")]
        publish(software.add_child(instance=tool))
        old_target = [("home", "0008_carouselitem")]
        new_target = [("home", "0012_restore_software_display")]
        executor = MigrationExecutor(connection)
        executor.migrate(old_target)
        self.addCleanup(lambda: MigrationExecutor(connection).migrate(new_target))
        old_apps = executor.loader.project_state(old_target).apps
        carousel = old_apps.get_model("home", "CarouselItem")
        featured = old_apps.get_model("home", "FeaturedItem")
        carousel.objects.create(internal_page_id=first.pk, sort_order=20)
        carousel.objects.create(internal_page_id=second.pk, sort_order=10)
        carousel.objects.create(internal_page_id=tool.pk, sort_order=15)
        external = carousel.objects.create(external_title="旧外链", external_url="https://example.com")
        featured.objects.create(content_id=first.pk)
        featured.objects.create(content_id=tool.pk)
        featured.objects.create(content_id=draft.pk)
        disabled = featured.objects.create(content_id=second.pk, enabled=False)

        MigrationExecutor(connection).migrate(new_target)
        entries = HomeDisplayEntry.objects.all()
        self.assertEqual(entries.count(), 8)
        active = entries.filter(removed_at__isnull=True)
        self.assertEqual(
            list(active.filter(slot=Slot.CAROUSEL).values_list("page_id", flat=True)),
            [second.pk, tool.pk, first.pk],
        )
        self.assertEqual(
            list(active.filter(slot=Slot.CAMPUS_NEWS).values_list("page_id", flat=True)),
            [first.pk, tool.pk],
        )
        response = self.client.get("/api/v1/home")
        self.assertEqual(response.status_code, 200, response.content)
        data = response.json()
        self.assertEqual([item["href"] for item in data["carousel"]], [second.url, tool.url, first.url])
        self.assertEqual([item["type"] for item in data["campus_news"]], ["article", "software"])
        legacy = entries.get(slot=Slot.CAROUSEL, legacy__id=external.pk)
        self.assertEqual(legacy.title, "旧外链")
        self.assertEqual(legacy.legacy["external_url"], "https://example.com")
        self.assertIsNotNone(legacy.removed_at)
        self.assertEqual(
            entries.get(slot=Slot.CAMPUS_NEWS, legacy__id=disabled.pk).removal_reason,
            Removal.LEGACY,
        )

        MigrationExecutor(connection).migrate(old_target)
        self.assertEqual(carousel.objects.get(pk=external.pk).external_url, "https://example.com")
        self.assertFalse(featured.objects.get(pk=disabled.pk).enabled)
