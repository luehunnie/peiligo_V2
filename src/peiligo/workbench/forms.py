from django.core.exceptions import PermissionDenied
from wagtail.admin.forms.auth import LoginForm

from .access import get_workbench_access


class WorkbenchLoginForm(LoginForm):
    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if get_workbench_access(user) is None:
            raise PermissionDenied
