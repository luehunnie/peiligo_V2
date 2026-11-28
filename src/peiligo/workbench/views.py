from django.db.models import F, Q
from django.shortcuts import redirect, render
from wagtail.admin.site_summary import SiteSummaryPanel
from wagtail.admin.views.account import (
    AccountView as WagtailAccountView,
)
from wagtail.admin.views.account import (
    ChangePasswordPanel,
    LocaleSettingsPanel,
    ThemeSettingsPanel,
)
from wagtail.users.models import UserProfile

from notices.lifecycle import (
    LIFECYCLE_DRAFT,
    LIFECYCLE_EXPIRED,
    LIFECYCLE_LIVE,
    LIFECYCLE_SCHEDULED,
    LIFECYCLE_UNPUBLISHED,
)

CONTENT_STATUS_LABELS = {
    LIFECYCLE_DRAFT: "草稿",
    LIFECYCLE_EXPIRED: "已过期",
    LIFECYCLE_LIVE: "已发布",
    LIFECYCLE_SCHEDULED: "待发布",
    LIFECYCLE_UNPUBLISHED: "已撤下",
}


def home(request):
    route = "workbench:administrator" if request.workbench.is_admin else "workbench:teacher"
    return redirect(route)


def administrator(request):
    return render(
        request,
        "workbench/administrator.html",
        {"page_title": "管理员工作台", "site_summary": SiteSummaryPanel(request)},
    )


def teacher(request):
    pages = request.workbench.content_pages()
    latest = pages.specific().order_by(F("latest_revision_created_at").desc(nulls_last=True), "-pk")
    items = [
        (page, CONTENT_STATUS_LABELS[page.lifecycle_state])
        for page in latest[:10]
    ]
    drafts = pages.filter(
        Q(live=True, has_unpublished_changes=True)
        | Q(live=False, first_published_at__isnull=True)
    ).count()
    return render(
        request,
        "workbench/teacher.html",
        {"page_title": "教师工作台", "recent_content": items, "draft_count": drafts},
    )


class AccountView(WagtailAccountView):
    template_name = "workbench/account.html"
    page_title = "账号设置"

    def get_panels(self):
        if self.request.workbench.is_admin:
            return [panel for panel in super().get_panels() if panel.name != "name_email"]
        user = self.request.user
        profile = UserProfile.get_for_user(user)
        return [
            panel
            for panel_class in (ThemeSettingsPanel, LocaleSettingsPanel, ChangePasswordPanel)
            if (panel := panel_class(self.request, user, profile)).is_active()
        ]

    def get_menu_items(self):
        return super().get_menu_items() if self.request.workbench.is_admin else []


def users(request):
    return render(
        request,
        "workbench/links.html",
        {
            "page_title": "用户与权限",
            "links": (
                ("用户", "管理账号与密码", "user", "wagtailusers_users:index"),
                ("用户组", "配置部门与后台权限", "group", "wagtailusers_groups:index"),
            ),
        },
    )


def system(request):
    return render(
        request,
        "workbench/links.html",
        {
            "page_title": "系统与审计",
            "links": (
                ("治理审计", "查看用户和权限的操作记录", "history", "govaudit"),
                (
                    "站点历史",
                    "查看站点内容和配置的变更记录",
                    "doc-full",
                    "wagtailadmin_reports:site_history",
                ),
            ),
        },
    )
