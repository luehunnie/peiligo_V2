from django.http import HttpResponseBadRequest, JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST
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

from .content import draft_pages
from .listings import RECENT_ORDER, content_rows, listing_pages
from .metrics import count_new_content_today, count_readable_content, read_rolling_pv


def home(request):
    route = "workbench:administrator" if request.workbench.is_admin else "workbench:teacher"
    return redirect(route)


def administrator(request):
    pv = read_rolling_pv()
    pv_card = {"label": "滚动 24 小时 PV", "value": pv.count}
    if pv.count is None:
        recent = (
            timezone.localtime(pv.last_success_at).strftime("%Y-%m-%d %H:%M")
            if pv.last_success_at
            else "暂无记录"
        )
        pv_card.update(value="数据暂不可用", detail=f"最近成功读取 {recent}")
    return render(
        request,
        "workbench/administrator.html",
        {
            "page_title": "管理员工作台",
            "summary_cards": [
                pv_card,
                {"label": "当前可读内容", "value": count_readable_content()},
                {"label": "今日新增内容", "value": count_new_content_today()},
            ],
            "site_summary": SiteSummaryPanel(request),
        },
    )


def teacher(request):
    access = request.workbench
    latest = listing_pages(access.content_pages().order_by(*RECENT_ORDER))[:10]
    return render(
        request,
        "workbench/teacher.html",
        {
            "page_title": "教师工作台",
            "rows": content_rows(latest, access),
            "draft_count": draft_pages(access).count(),
            "empty_text": "本部门还没有内容。",
        },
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


VALID_THEMES = {"light", "dark", "system"}


@require_POST
def set_theme(request):
    theme = request.POST.get("theme", "")
    if theme not in VALID_THEMES:
        return HttpResponseBadRequest("Invalid theme")
    profile = UserProfile.get_for_user(request.user)
    if profile.theme != theme:
        profile.theme = theme
        profile.save(update_fields=["theme"])
    if "application/json" in request.headers.get("Accept", ""):
        return JsonResponse({"theme": theme})
    next_url = request.POST.get("next") or request.META.get("HTTP_REFERER") or ""
    if next_url and url_has_allowed_host_and_scheme(
        next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return redirect(next_url)
    return redirect("workbench:home")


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
