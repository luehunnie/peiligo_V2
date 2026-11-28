from dataclasses import dataclass

from django.db.models import Q
from wagtail.models import Page
from wagtail.permissions import page_permission_policy

from departments.models import Department, DepartmentContainerPage
from departments.permissions import ACCESS_ADMIN_PERMISSION, DEPT_GROUP_PREFIX, is_privileged
from search.services import SEARCHABLE_PAGE_MODELS


@dataclass(frozen=True)
class WorkbenchAccess:
    user: object
    department: Department | None = None

    @property
    def is_admin(self):
        return self.department is None

    def containers(self, action="add"):
        allowed = page_permission_policy.instances_user_has_permission_for(self.user, action)
        containers = DepartmentContainerPage.objects.filter(pk__in=allowed.values("pk"))
        if self.department is not None:
            containers = containers.filter(department=self.department)
        return containers

    def content_pages(self, action="change"):
        pages = page_permission_policy.instances_user_has_permission_for(
            self.user, action
        ).type(*SEARCHABLE_PAGE_MODELS)
        if self.department is None:
            return pages
        department_scope = Q(pk__in=[])
        for container in DepartmentContainerPage.objects.filter(department=self.department):
            department_scope |= Page.objects.child_of_q(container)
        return pages.filter(department_scope)


def get_workbench_access(user):
    if not (
        user.is_authenticated
        and user.is_active
        and user.has_perm(".".join(ACCESS_ADMIN_PERMISSION))
    ):
        return None
    if is_privileged(user):
        return WorkbenchAccess(user)

    groups = list(
        user.groups.filter(name__startswith=DEPT_GROUP_PREFIX).values_list("name", flat=True)[:2]
    )
    if len(groups) == 1:
        department = Department.objects.filter(
            slug=groups[0].removeprefix(DEPT_GROUP_PREFIX)
        ).first()
        if department is not None:
            return WorkbenchAccess(user, department)
    return None
