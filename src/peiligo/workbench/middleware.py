from django.core.exceptions import PermissionDenied
from wagtail.admin.auth import reject_request

from .access import get_workbench_access

PUBLIC_ADMIN_VIEWS = {
    "wagtailadmin_javascript_catalog",
    "wagtailadmin_login",
    "wagtailadmin_logout",
    "wagtailadmin_password_reset",
    "wagtailadmin_password_reset_complete",
    "wagtailadmin_password_reset_confirm",
    "wagtailadmin_password_reset_done",
    "wagtailadmin_sprite",
}

ADMIN_ONLY_WORKBENCH_VIEWS = {
    "administrator", "content", "content_bulk", "content_delete", "native", "system", "users"
}


def admin_section(match):
    if match.view_name == "home_display_admin":
        return match.view_name
    if match.namespace in {"wagtailimages", "wagtaildocs"}:
        return "workbench:media"
    if match.namespace in {"wagtailusers_users", "wagtailusers_groups"}:
        return "workbench:users"
    if match.view_name.startswith(("wagtailadmin_explore", "wagtailadmin_pages:")):
        return "workbench:content"
    if match.view_name == "wagtail_bulk_action":
        return {
            "image": "workbench:media",
            "document": "workbench:media",
            "user": "workbench:users",
            "page": "workbench:content",
        }.get(match.kwargs["model_name"], "workbench:system")
    return "workbench:system"


class WorkbenchAccessMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view, args, kwargs):
        match = request.resolver_match
        if not match.route.startswith("admin/") or match.view_name in PUBLIC_ADMIN_VIEWS:
            return
        if not request.user.is_authenticated:
            return reject_request(request)

        access = get_workbench_access(request.user)
        if access is None:
            raise PermissionDenied
        request.workbench = access

        if match.namespaces[:1] == ["workbench"]:
            if not access.is_admin and match.url_name in ADMIN_ONLY_WORKBENCH_VIEWS:
                raise PermissionDenied
            if access.is_admin and match.url_name in {"teacher", "department_content"}:
                raise PermissionDenied
        elif not access.is_admin and match.view_name != "passwordgate_change":
            raise PermissionDenied
        elif access.is_admin:
            request.workbench_section = admin_section(match)
