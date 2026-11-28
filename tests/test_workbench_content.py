import json
from datetime import timedelta
from io import StringIO
from tempfile import TemporaryDirectory

from departments.models import Department, DepartmentContainerPage
from departments.permissions import ADMIN_GROUP_NAME, department_media_collections, dept_group_name
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from guides.models import GuideCategory
from home.display import page_display_status
from home.models import SECTIONS, HomeDisplayEntry, SectionPage
from notices.blocks import RICHTEXT_FEATURES
from notices.models import ArticlePage
from resources.models import Discipline, MaterialType, Platform
from search.services import TYPE_IDENTIFIERS
from wagtail.admin.rich_text.editors.draftail import DraftailRichTextArea
from wagtail.images import get_image_model
from wagtail.models import Page, PageLogEntry

from peiligo.workbench.content import ARCHIVE_ACTION, RESTORE_ACTION
from tests.test_workbench import media_upload


def stream_data(*blocks):
    data = {"body-count": len(blocks)}
    for index, (kind, value, block_id) in enumerate(blocks):
        data.update(
            {
                f"body-{index}-type": kind,
                f"body-{index}-value": value,
                f"body-{index}-id": block_id,
                f"body-{index}-order": index,
                f"body-{index}-deleted": "",
            }
        )
    return data


def article_data(title, action):
    paragraph = DraftailRichTextArea(features=RICHTEXT_FEATURES).format_value("<p>文章正文</p>")
    return {
        "title": title,
        "summary": "文章摘要",
        "action": action,
        **stream_data(("paragraph", paragraph, "")),
    }


class WorkbenchContentTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.departments = [
            Department.objects.create(name="教务处", slug="teaching"),
            Department.objects.create(name="学生处", slug="students"),
        ]
        call_command("bootstrap_sections", stdout=StringIO())
        cls.containers = {}
        for section in SectionPage.objects.filter(slug__in=[spec["slug"] for spec in SECTIONS]):
            for dept in cls.departments:
                container = section.add_child(
                    instance=DepartmentContainerPage(
                        title=dept.name,
                        slug=dept.slug,
                        department=dept,
                    )
                )
                cls.containers[section.slug, dept.slug] = container
        call_command("init_permissions", stdout=StringIO())
        user_model = get_user_model()
        cls.teacher = user_model.objects.create_user("teacher")
        cls.teacher.groups.add(Group.objects.get(name=dept_group_name(cls.departments[0])))
        cls.admin = user_model.objects.create_user("admin")
        cls.admin.groups.add(Group.objects.get(name=ADMIN_GROUP_NAME))

    def create_url(self, kind="article", section="chronicle", department="teaching"):
        return reverse(
            "workbench:content_create", args=[kind, self.containers[section, department].pk]
        )

    def test_teacher_draft_preview_publish_and_restore(self):
        self.client.force_login(self.teacher)
        create = self.create_url()
        preview = self.client.post(create, article_data("预览中的文章", "preview"))
        self.assertTemplateUsed(preview, "notices/article_page.html")
        self.assertContains(preview, "预览中的文章")
        self.assertFalse(ArticlePage.objects.exists())

        response = self.client.post(
            create,
            {
                **article_data("第一版文章", "draft"),
                "carousel": "on",
                "campus_news": "on",
            },
        )
        page = ArticlePage.objects.get()
        edit = reverse("workbench:content_edit", args=[page.pk])
        preview = reverse("workbench:content_preview", args=[page.pk])
        self.assertRedirects(response, edit)
        self.assertEqual(page.department, self.departments[0])
        self.assertFalse(page.live)
        self.assertFalse(HomeDisplayEntry.objects.exists())
        self.assertContains(self.client.get(edit), 'id="id_carousel" checked')
        self.assertContains(self.client.get(preview), "第一版文章")
        self.assertEqual(self.client.get(page.url).status_code, 404)

        self.assertRedirects(
            self.client.post(
                edit,
                {
                    **article_data("第一版文章", "publish"),
                    "carousel": "on",
                    "campus_news": "on",
                },
            ),
            edit,
        )
        self.assertContains(self.client.get(page.url), "第一版文章")
        self.assertEqual(page_display_status(page), {"carousel": True, "campus_news": True})
        original_entries = set(HomeDisplayEntry.objects.values_list("pk", "joined_at"))

        self.assertRedirects(
            self.client.post(
                edit,
                {
                    **article_data("第二版草稿", "draft"),
                    "carousel_before": "True",
                    "campus_news_before": "True",
                    "carousel": "on",
                    "campus_news": "on",
                },
            ),
            edit,
        )
        self.assertContains(self.client.get(preview), "第二版草稿")
        self.assertContains(self.client.get(page.url), "第一版文章")
        self.assertRedirects(
            self.client.post(
                edit,
                {
                    **article_data("第二版公开", "publish"),
                    "carousel_before": "True",
                    "campus_news_before": "True",
                    "carousel": "on",
                    "campus_news": "on",
                },
            ),
            edit,
        )
        self.assertEqual(
            set(HomeDisplayEntry.objects.values_list("pk", "joined_at")), original_entries
        )

        unpublish = reverse("workbench:content_unpublish", args=[page.pk])
        archive = reverse("workbench:content_archive", args=[page.pk])
        restore = reverse("workbench:content_restore", args=[page.pk])
        self.assertContains(self.client.get(unpublish), "确认撤下")
        self.assertRedirects(self.client.post(unpublish), edit)
        self.assertEqual(self.client.get(page.url).status_code, 404)
        self.assertEqual(page_display_status(page), {"carousel": False, "campus_news": False})
        self.assertNotContains(self.client.get(restore), 'id="id_carousel" checked')
        self.assertRedirects(
            self.client.post(restore, article_data("恢复后的文章", "publish")), edit
        )
        self.assertContains(self.client.get(page.url), "恢复后的文章")
        self.assertEqual(page_display_status(page), {"carousel": False, "campus_news": False})

        self.assertRedirects(self.client.post(archive), edit)
        self.assertContains(self.client.get(edit), "已归档")
        self.assertRedirects(
            self.client.post(
                restore,
                {
                    **article_data("归档后恢复", "publish"),
                    "campus_news": "on",
                },
            ),
            edit,
        )
        self.assertEqual(page_display_status(page), {"carousel": False, "campus_news": True})
        self.assertTrue(
            PageLogEntry.objects.filter(
                page=page, user=self.teacher, action=ARCHIVE_ACTION
            ).exists()
        )
        self.assertEqual(
            PageLogEntry.objects.filter(
                page=page, user=self.teacher, action=RESTORE_ACTION
            ).count(),
            2,
        )

    def test_forms_follow_content_types_and_section(self):
        self.client.force_login(self.teacher)
        discipline = Discipline.objects.create(name="外语")
        material_type = MaterialType.objects.create(name="讲义")
        platform = Platform.objects.create(name="Linux")
        category = GuideCategory.objects.create(name="场馆")
        tomorrow = timezone.localtime(timezone.now() + timedelta(days=1)).strftime("%Y-%m-%d %H:%M")
        for kind, section, title, fields in (
            (
                "notice",
                "events",
                "活动通知",
                {
                    "expire_at": tomorrow,
                    "event_start_at": tomorrow,
                    "event_end_at": tomorrow,
                    "event_location": "礼堂",
                },
            ),
            ("article", "chronicle", "校园文章", {}),
            (
                "material",
                "materials",
                "课程讲义",
                {
                    "discipline": discipline.pk,
                    "material_type": material_type.pk,
                },
            ),
            (
                "software",
                "software",
                "软件指南",
                {
                    "platforms": [platform.pk],
                    "source_url": "https://example.com/tool",
                    "license_note": "免费",
                },
            ),
            (
                "guide",
                "guide",
                "礼堂指南",
                {
                    "category": category.pk,
                    "location": "一楼",
                    "opening_hours": "全天",
                    "contact": "值班室",
                    "responsible_party": "教务处",
                    "maintenance_mode": "self",
                    "last_confirmed_on": "2026-11-25",
                },
            ),
        ):
            with self.subTest(kind=kind):
                url = self.create_url(kind, section)
                response = self.client.get(url)
                self.assertNotContains(response, 'name="department"')
                self.assertNotContains(response, 'name="slug"')
                self.assertNotContains(response, 'name="go_live_at"')
                for field in fields:
                    self.assertContains(response, f'name="{field}"')
                if section != "events":
                    self.assertNotContains(response, 'name="event_start_at"')
                if kind == "software":
                    self.assertNotContains(response, 'name="carousel"')
                data = {**article_data(title, "publish"), **fields}
                result = self.client.post(url, data)
                self.assertEqual(
                    result.status_code, 302, result.context and result.context["form"].errors
                )
                page = TYPE_IDENTIFIERS[kind].objects.get(title=title, live=True)
                self.assertContains(self.client.get(page.url), title)

    def test_department_authorization_and_existing_admin_blocks(self):
        media_root = self.enterContext(TemporaryDirectory())
        self.enterContext(override_settings(MEDIA_ROOT=media_root))
        images = [
            get_image_model().objects.create(
                collection=department_media_collections(dept).get(),
                title=f"{dept.name}图片",
                file=media_upload("images"),
            )
            for dept in self.departments
        ]
        create = self.create_url()
        foreign_create = self.create_url(department="students")
        table_value = json.dumps({"data": [["既有表格"]], "table_header_choice": "neither"})
        table = ("table", table_value, "")
        self.client.force_login(self.admin)
        admin_draft = self.client.post(
            create,
            {
                **article_data("管理员草稿", "draft"),
                **stream_data(table, ("image", images[1].pk, "")),
            },
        )
        self.assertEqual(admin_draft.status_code, 302)
        page = ArticlePage.objects.get()
        original = list(page.get_latest_revision_as_object().body)
        self.assertContains(self.client.get(reverse("workbench:publish")), page.title)
        foreign_draft = self.client.post(foreign_create, article_data("学生处草稿", "draft"))
        self.assertEqual(foreign_draft.status_code, 302)
        foreign_page = ArticlePage.objects.get(title="学生处草稿")

        self.client.force_login(self.teacher)
        ajax = {"X-Requested-With": "XMLHttpRequest"}
        for route in (
            "content_edit",
            "content_preview",
            "content_unpublish",
            "content_archive",
            "content_restore",
        ):
            self.assertEqual(
                self.client.get(reverse(f"workbench:{route}", args=[foreign_page.pk])).status_code,
                404,
            )
        self.assertEqual(self.client.get(foreign_create).status_code, 404)
        self.assertEqual(
            self.client.post(
                self.create_url(section="guide"), article_data("错板块", "draft"), headers=ajax
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                create,
                {**article_data("跨部门", "draft"), "department": self.departments[1].pk},
                headers=ajax,
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                create, {**article_data("预约", "publish"), "go_live_at": "2099-01-01 00:00"}
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.post(create, article_data("非法动作", "schedule")).status_code, 400
        )

        result = self.client.get(reverse("workbench:images_chooser:choose"))
        self.assertEqual(result.status_code, 200)
        self.assertIn(images[0].title, result.json()["html"])
        self.assertNotIn(images[1].title, result.json()["html"])
        self.assertEqual(
            self.client.get(
                reverse("workbench:images_chooser:chosen", args=[images[1].pk])
            ).status_code,
            404,
        )
        self.assertEqual(self.client.get(reverse("wagtailimages_chooser:choose")).status_code, 403)
        forbidden = {
            **article_data("越部门正文图片", "draft"),
            **stream_data(("image", images[1].pk, "")),
        }
        self.assertEqual(self.client.post(create, forbidden, headers=ajax).status_code, 403)

        edit = reverse("workbench:content_edit", args=[page.pk])
        editor = self.client.get(edit)
        self.assertEqual(editor.status_code, 200)
        self.assertIn(json.dumps("既有表格")[1:-1], editor.content.decode())
        self.assertContains(editor, "peiligo.TeacherStreamBlock")
        self.assertRedirects(
            self.client.post(
                edit,
                {
                    **article_data("教师接续编辑", "draft"),
                    **stream_data(
                        ("table", table_value, original[0].id),
                        ("image", images[1].pk, original[1].id),
                    ),
                },
            ),
            edit,
        )
        page.refresh_from_db()
        body = list(page.get_latest_revision_as_object().body)
        self.assertEqual(body[0].value["data"], [["既有表格"]])
        self.assertEqual(body[1].value, images[1])

    def test_automatic_expiry_keeps_the_article_readable_and_removes_display(self):
        self.client.force_login(self.teacher)
        expiry = timezone.localtime(timezone.now() + timedelta(days=1)).strftime("%Y-%m-%d %H:%M")
        response = self.client.post(
            self.create_url(),
            {
                **article_data("到期文章", "publish"),
                "expire_at": expiry,
                "carousel": "on",
            },
        )
        self.assertEqual(response.status_code, 302)
        page = ArticlePage.objects.get()
        due = timezone.now() - timedelta(seconds=1)
        Page.objects.filter(pk=page.pk).update(expire_at=due)
        HomeDisplayEntry.objects.filter(page=page).update(expires_at=due)
        output = StringIO()
        call_command("expiry_scheduler", "--once", stdout=output)
        self.assertIn("expired=1", output.getvalue())
        page.refresh_from_db()
        self.assertFalse(page.live)
        self.assertTrue(page.expired)
        self.assertContains(self.client.get(page.url), "到期文章")
        self.assertEqual(HomeDisplayEntry.objects.get(page=page).removal_reason, "expired")
        restore = reverse("workbench:content_restore", args=[page.pk])
        self.assertNotContains(self.client.get(restore), 'id="id_carousel" checked')
        self.assertRedirects(
            self.client.post(
                restore,
                {
                    **article_data("到期后恢复", "publish"),
                    "expire_at": expiry,
                    "campus_news": "on",
                },
            ),
            reverse("workbench:content_edit", args=[page.pk]),
        )
        self.assertEqual(page_display_status(page), {"carousel": False, "campus_news": True})

    def test_scheduled_revisions_become_drafts_and_keep_public_content(self):
        before = ("notices", "0006_articlepage_cover_image_noticepage_cover_image")
        after = ("notices", "0007_retire_scheduled_publication")
        MigrationExecutor(connection).migrate([before])

        self.client.force_login(self.teacher)
        self.client.post(self.create_url(), article_data("现有公开版", "publish"))
        self.client.post(self.create_url(), article_data("从未发布的预约", "draft"))
        public = ArticlePage.objects.get(live=True)
        first_draft = ArticlePage.objects.get(live=False)
        live_revision = public.live_revision_id
        self.client.post(
            reverse("workbench:content_edit", args=[public.pk]), article_data("预约的修订", "draft")
        )
        public.refresh_from_db()
        schedule = timezone.now() + timedelta(hours=1)
        for page in (first_draft, public):
            revision = page.latest_revision
            revision.approved_go_live_at = schedule
            revision.content["go_live_at"] = schedule.isoformat()
            revision.save(update_fields=["approved_go_live_at", "content"])
            Page.objects.filter(pk=page.pk).update(
                go_live_at=schedule, has_unpublished_changes=False
            )

        MigrationExecutor(connection).migrate([after])
        for page in (first_draft, public):
            page.refresh_from_db()
            self.assertIsNone(page.go_live_at)
            self.assertIsNone(page.latest_revision.approved_go_live_at)
            self.assertIsNone(page.get_latest_revision_as_object().go_live_at)
            self.assertTrue(page.has_unpublished_changes)
        self.assertEqual(public.live_revision_id, live_revision)
        self.assertContains(self.client.get(public.url), "现有公开版")
        self.assertContains(
            self.client.get(reverse("workbench:content_preview", args=[public.pk])), "预约的修订"
        )
        self.assertEqual(self.client.get(first_draft.url).status_code, 404)
