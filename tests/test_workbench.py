from io import BytesIO, StringIO
from secrets import token_urlsafe
from tempfile import TemporaryDirectory

from bs4 import BeautifulSoup
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image as PillowImage
from wagtail.documents import get_document_model
from wagtail.images import get_image_model
from wagtail.models import Site
from wagtail.users.models import UserProfile

from departments.models import Department, DepartmentContainerPage
from departments.permissions import ADMIN_GROUP_NAME, department_media_collections, dept_group_name
from home.models import SectionPage
from notices.models import ArticlePage
from peiligo.passwordgate.models import PasswordState

PASSWORD = token_urlsafe(24)


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class WorkbenchTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        home = Site.objects.get(is_default_site=True).root_page.specific
        section = home.add_child(instance=SectionPage(title="校园纪事", slug="chronicle"))
        cls.departments = [
            Department.objects.create(name="教务处", slug="teaching"),
            Department.objects.create(name="学生处", slug="students"),
        ]
        for department in cls.departments:
            container = section.add_child(
                instance=DepartmentContainerPage(
                    title=department.name, slug=department.slug, department=department
                )
            )
            article = container.add_child(
                instance=ArticlePage(
                    title=f"{department.name}的文章",
                    live=False,
                    department=department,
                    summary="摘要",
                    body=[("paragraph", "<p>正文</p>")],
                )
            )
            article.save_revision()

        call_command("init_permissions", stdout=StringIO())
        cls.accounts = {
            "admin": ADMIN_GROUP_NAME,
            "teacher-a": dept_group_name(cls.departments[0]),
            "teacher-b": dept_group_name(cls.departments[1]),
        }
        for username, group in cls.accounts.items():
            user = get_user_model().objects.create_user(username=username, password=PASSWORD)
            user.groups.add(Group.objects.get(name=group))

    def sign_in(self, username):
        self.client.logout()
        return self.client.post(
            reverse("wagtailadmin_login"), {"username": username, "password": PASSWORD}
        )

    def test_sign_in_routes_and_department_content(self):
        self.assertRedirects(self.client.get("/admin/"), "/admin/login/?next=/admin/")
        self.assertRedirects(self.sign_in("admin"), "/admin/", fetch_redirect_response=False)
        self.assertRedirects(self.client.get("/admin/"), reverse("workbench:administrator"))
        self.assertContains(self.client.get(reverse("workbench:administrator")), "站点概览")

        for i, username in enumerate(("teacher-a", "teacher-b")):
            with self.subTest(teacher=username):
                self.assertRedirects(self.sign_in(username), "/admin/", fetch_redirect_response=False)
                self.assertRedirects(self.client.get("/admin/"), reverse("workbench:teacher"))
                page = self.client.get(reverse("workbench:teacher"))
                self.assertContains(page, f"{self.departments[i].name}的文章")
                self.assertNotContains(page, f"{self.departments[1 - i].name}的文章")
                self.assertNotContains(page, "用户与权限")

    def test_admin_summary_and_management_pages_share_navigation(self):
        self.sign_in("admin")
        home = self.client.get(reverse("workbench:administrator"))
        summary = BeautifulSoup(home.content, "html.parser").select(".plg-site-summary a")
        routes = ("workbench:content", "wagtailimages:index", "wagtaildocs:index")
        self.assertEqual(
            [link["href"] for link in summary],
            [reverse(route) for route in routes],
        )
        for route, section in (
            ("wagtailimages:index", "workbench:media"),
            ("wagtailusers_users:add", "workbench:users"),
            ("wagtailadmin_reports:site_history", "workbench:system"),
        ):
            with self.subTest(route=route):
                page = self.client.get(reverse(route))
                self.assertTemplateUsed(page, "workbench/shell.html")
                dom = BeautifulSoup(page.content, "html.parser")
                self.assertEqual(len(dom.select(".plg-sidebar-toggle")), 1)
                self.assertIsNone(dom.select_one("[data-wagtail-sidebar]"))
                active = dom.select_one('#plg-nav [aria-current="page"]')
                self.assertEqual(active["href"], reverse(section))

    def test_role_gate_for_unassigned_accounts_and_native_routes(self):
        unassigned = get_user_model().objects.create_user("unassigned", password=PASSWORD)
        unassigned.user_permissions.add(Permission.objects.get(codename="access_admin"))
        self.assertEqual(self.sign_in("unassigned").status_code, 403)
        self.client.force_login(unassigned)
        self.assertEqual(self.client.get("/admin/").status_code, 403)
        self.assertEqual(self.client.get(reverse("workbench:media")).status_code, 403)

        native = reverse("workbench:native")
        for username in ("teacher-a", "teacher-b"):
            self.sign_in(username)
            for route in (
                "workbench:native",
                "workbench:administrator",
                "wagtailadmin_explore_root",
                "wagtailusers_users:index",
                "govaudit",
            ):
                self.assertEqual(self.client.get(reverse(route)).status_code, 403, route)
            self.assertNotContains(self.client.get(reverse("workbench:account")), native)

        self.sign_in("admin")
        self.assertContains(self.client.get(reverse("workbench:account")), native)
        self.assertTemplateUsed(self.client.get(native), "wagtailadmin/home.html")
        self.assertContains(self.client.get(reverse("workbench:system")), reverse("govaudit"))
        self.assertContains(
            self.client.get(reverse("workbench:users")), reverse("wagtailusers_groups:index")
        )

        get_user_model().objects.create_superuser("recovery", password=PASSWORD)
        self.assertRedirects(self.sign_in("recovery"), "/admin/", fetch_redirect_response=False)
        self.assertEqual(self.client.get(native).status_code, 200)

    def test_account_preferences_and_forced_password_change(self):
        account = reverse("workbench:account")
        teacher = get_user_model().objects.get(username="teacher-a")
        PasswordState.objects.create(user=teacher)
        self.sign_in("teacher-a")
        change = reverse("passwordgate_change")
        self.assertRedirects(self.client.get("/admin/"), change)
        self.assertRedirects(self.client.get(account), change, fetch_redirect_response=False)
        self.assertContains(self.client.get(change), "设置新密码")
        catalog = self.client.get(reverse("wagtailadmin_javascript_catalog"))
        self.assertEqual(catalog.status_code, 200)
        sprite = self.client.get(reverse("wagtailadmin_sprite"), {"h": "test"})
        self.assertContains(sprite, "<svg")
        new_password = token_urlsafe(24)
        self.assertRedirects(
            self.client.post(
                change,
                {
                    "old_password": PASSWORD,
                    "new_password1": new_password,
                    "new_password2": new_password,
                },
            ),
            "/admin/",
            fetch_redirect_response=False,
        )
        for theme in ("light", "dark", "system"):
            response = self.client.post(
                account,
                {"theme-theme": theme, "theme-contrast": "system", "theme-density": "default"},
            )
            self.assertRedirects(response, account)
            self.assertEqual(UserProfile.objects.get(user=teacher).theme, theme)
            self.assertContains(self.client.get(reverse("workbench:teacher")), f"w-theme-{theme}")

        self.sign_in("teacher-b")
        self.assertContains(self.client.get(account), "w-theme-system")
        self.sign_in("admin")
        self.assertRedirects(
            self.client.post(
                account,
                {"theme-theme": "dark", "theme-contrast": "system", "theme-density": "default"},
            ),
            account,
        )
        self.assertContains(self.client.get(reverse("workbench:administrator")), "w-theme-dark")

    def test_login_page_renders_brand_loader_assets(self):
        response = self.client.get(reverse("wagtailadmin_login"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "peiligo-admin-logo-light.svg")
        self.assertContains(response, "peiligo-admin-logo-dark.svg")
        self.assertContains(response, "data-plg-login-loader")
        self.assertContains(response, "正在进入工作台…")
        self.assertContains(response, "js/login-loader.js")

    def test_quick_theme_toggle_and_branding_logo(self):
        toggle_url = reverse("workbench:set_theme")
        teacher = get_user_model().objects.get(username="teacher-a")
        admin = get_user_model().objects.get(username="admin")

        credit_assets = (
            "培黎星火科技社开发",
            "data-plg-credit",
            "spark-club-logo-light.svg",
            "spark-club-logo-dark.svg",
            "spark-club-logo-light-animated.svg",
            "spark-club-logo-dark-animated.svg",
        )

        self.sign_in("teacher-a")
        page = self.client.get(reverse("workbench:teacher"))
        self.assertContains(page, toggle_url)
        self.assertContains(page, "peiligo-admin-logo-light.svg")
        self.assertContains(page, "peiligo-admin-logo-dark.svg")
        self.assertContains(page, "data-plg-splash")
        self.assertNotContains(page, "data-splash-home")
        for token in credit_assets:
            self.assertContains(page, token)
        self.assertEqual(self.client.get(toggle_url).status_code, 405)
        self.assertEqual(self.client.post(toggle_url, {"theme": "invalid"}).status_code, 400)

        for theme in ("dark", "light"):
            response = self.client.post(
                toggle_url,
                {"theme": theme},
                HTTP_ACCEPT="application/json",
            )
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), {"theme": theme})
            self.assertEqual(UserProfile.objects.get(user=teacher).theme, theme)
            self.assertContains(self.client.get(reverse("workbench:teacher")), f"w-theme-{theme}")

        self.sign_in("admin")
        response = self.client.post(
            toggle_url,
            {"theme": "light", "next": reverse("workbench:administrator")},
        )
        self.assertRedirects(response, reverse("workbench:administrator"))
        self.assertEqual(UserProfile.objects.get(user=admin).theme, "light")
        admin_page = self.client.get(reverse("workbench:administrator"))
        self.assertContains(admin_page, "peiligo-admin-logo-light.svg")
        self.assertContains(admin_page, "peiligo-admin-logo-dark.svg")
        self.assertContains(admin_page, "data-plg-splash")
        self.assertNotContains(admin_page, "data-splash-home")
        for token in credit_assets:
            self.assertContains(admin_page, token)

    def test_media_upload_edit_and_delete_boundaries(self):
        media_root = self.enterContext(TemporaryDirectory())
        self.enterContext(override_settings(MEDIA_ROOT=media_root))
        collections = [department_media_collections(dept).get() for dept in self.departments]
        for kind, model, native in (
            ("images", get_image_model(), "wagtailimages"),
            ("documents", get_document_model(), "wagtaildocs"),
        ):
            with self.subTest(kind=kind):
                upload_url = reverse("workbench:media_add", args=[kind])
                index_url = reverse("workbench:media_list", args=[kind])
                assets = []
                for i, teacher in enumerate(("teacher-a", "teacher-b")):
                    self.sign_in(teacher)
                    title = f"{teacher}的媒体"
                    self.assertRedirects(
                        self.client.post(upload_url, {"title": title, "file": media_upload(kind)}),
                        index_url,
                    )
                    asset = model.objects.get(title=title, collection=collections[i])
                    assets.append(asset)
                    change_url = reverse("workbench:media_edit", args=[kind, asset.pk])
                    self.assertContains(self.client.get(change_url), title)
                    self.assertRedirects(
                        self.client.post(change_url, {"title": f"{title}已编辑"}), index_url
                    )
                    asset.refresh_from_db()
                    self.assertEqual(asset.title, f"{title}已编辑")

                for i, teacher in enumerate(("teacher-a", "teacher-b")):
                    self.sign_in(teacher)
                    own, foreign = assets[i], assets[1 - i]
                    index = self.client.get(index_url, {"collection_id": foreign.collection_id})
                    self.assertContains(index, own.title)
                    self.assertNotContains(index, foreign.title)
                    foreign_edit = reverse("workbench:media_edit", args=[kind, foreign.pk])
                    self.assertEqual(self.client.get(foreign_edit).status_code, 404)
                    self.assertEqual(self.client.post(foreign_edit, {"title": "改名"}).status_code, 404)
                    own_edit = reverse("workbench:media_edit", args=[kind, own.pk])
                    self.assertEqual(
                        self.client.post(own_edit, {"collection": foreign.collection_id}).status_code,
                        403,
                    )
                    self.assertEqual(
                        self.client.post(
                            upload_url, {"collection": foreign.collection_id, "title": "越权上传"}
                        ).status_code,
                        403,
                    )
                    self.assertEqual(self.client.delete(own_edit).status_code, 405)
                    delete_url = reverse(f"{native}:delete", args=[own.pk])
                    self.assertEqual(self.client.post(delete_url).status_code, 403)
                    self.assertEqual(
                        self.client.post(
                            reverse(
                                "wagtail_bulk_action",
                                args=[model._meta.app_label, model._meta.model_name, "delete"],
                            ),
                            query_params={"id": own.pk},
                        ).status_code,
                        403,
                    )
                    own.refresh_from_db()
                    self.assertEqual(own.collection_id, collections[i].pk)

                self.sign_in("admin")
                index = self.client.get(reverse(f"{native}:index"))
                for asset in assets:
                    self.assertContains(index, asset.title)
                    response = self.client.post(reverse(f"{native}:delete", args=[asset.pk]))
                    self.assertEqual(response.status_code, 302)
                    self.assertFalse(model.objects.filter(pk=asset.pk).exists())


def media_upload(kind):
    if kind == "documents":
        return SimpleUploadedFile("sample.pdf", b"%PDF-1.5\n%%EOF\n", "application/pdf")
    image = BytesIO()
    PillowImage.new("RGB", (4, 4)).save(image, format="PNG")
    return SimpleUploadedFile("sample.png", image.getvalue(), "image/png")
