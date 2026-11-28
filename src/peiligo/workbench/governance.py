from django import forms
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import Http404, HttpResponseBadRequest
from django.shortcuts import redirect
from django.urls import reverse
from django.views.decorators.http import require_http_methods
from wagtail.admin.utils import get_valid_next_url_from_request
from wagtail.admin.views.pages.bulk_actions.delete import DeleteBulkAction
from wagtail.admin.views.pages.bulk_actions.page_bulk_action import PageBulkAction
from wagtail.admin.views.pages.bulk_actions.unpublish import UnpublishBulkAction
from wagtail.models import Page

from .content import draft_display_selection, publish_content_revision, unpublish_content


class ConfirmContentActionForm(forms.Form):
    confirm = forms.BooleanField(error_messages={"required": "请确认此操作。"})


class ContentBulkAction(PageBulkAction):
    template_name = "workbench/content_confirmation.html"
    form_class = ConfirmContentActionForm
    permission_action = "publish"

    def __init__(self, request, ids, *, single=False):
        super().__init__(request, Page)
        self.ids = ids
        self.single = single
        if self.next_url == request.path:
            self.next_url = reverse("workbench:content")

    @property
    def aria_label(self):
        return f"批量{self.display_name}内容"

    def get_actionable_objects(self):
        pages = (
            self.request.workbench.content_pages(action=self.permission_action)
            .filter(pk__in=self.ids)
            .order_by("pk")
        )
        if self.request.method == "POST":
            pages = pages.select_for_update(of=("self",))
        selected = list(pages)
        if len(selected) != len(self.ids):
            raise Http404
        allowed, skipped = [], []
        for page in selected:
            (allowed if self.check_perm(page) else skipped).append(page)
        return allowed, {"items_with_no_access": skipped}

    def get_context_data(self, **kwargs):
        heading = f"{self.display_name}内容" if self.single else self.aria_label
        return {
            **super().get_context_data(**kwargs),
            "page_title": heading,
            "active_section": "workbench:content",
            "operation": self.display_name,
            "deleting": self.action_type == "delete",
        }

    def get_success_message(self, num_parent_objects, num_child_objects):
        return f"已{self.display_name} {num_parent_objects} 篇内容。"


class PublishContent(ContentBulkAction):
    display_name = "发布"
    action_type = "publish"

    def check_perm(self, page):
        return not page.alias_of_id and page.permissions_for_user(self.request.user).can_publish()

    def form_valid(self, form):
        try:
            return super().form_valid(form)
        except ValidationError as error:
            form.add_error(None, error)
            return self.form_invalid(form)

    @classmethod
    def execute_action(cls, objects, *, user, **kwargs):
        for page in objects:
            page = page.specific
            slots = draft_display_selection(page)
            restoring = not page.live and page.first_published_at is not None
            try:
                revision = page.get_latest_revision() or page.save_revision(user=user, clean=False)
                publish_content_revision(page, revision, user, slots, restoring=restoring)
            except ValidationError as error:
                raise ValidationError(
                    [f"「{page.get_admin_display_title()}」{message}" for message in error.messages]
                ) from error
        return len(objects), 0


class WithdrawContent(ContentBulkAction, UnpublishBulkAction):
    display_name = "撤下"
    action_type = "unpublish"

    def check_perm(self, page):
        return not page.alias_of_id and super().check_perm(page)

    def get_execution_context(self):
        return {"user": self.request.user}


class ArchiveContent(WithdrawContent):
    display_name = "归档"
    action_type = "archive"

    @classmethod
    def execute_action(cls, objects, *, user, **kwargs):
        for page in objects:
            unpublish_content(page, user, archive=True)
        return len(objects), 0


class DeleteContent(ContentBulkAction, DeleteBulkAction):
    display_name = "永久删除"
    permission_action = "change"


BULK_ACTIONS = {
    action.action_type: action
    for action in (PublishContent, WithdrawContent, ArchiveContent, DeleteContent)
}


@require_http_methods(["GET", "POST"])
@transaction.atomic
def bulk(request):
    action = BULK_ACTIONS.get(request.GET.get("action"))
    if action is None:
        raise Http404
    id_field = forms.IntegerField(min_value=1)
    try:
        ids = {id_field.clean(pk) for pk in request.GET.getlist("id")}
    except ValidationError:
        return HttpResponseBadRequest("请选择要处理的内容。")
    if not ids:
        messages.error(request, "请选择要处理的内容。")
        return redirect(get_valid_next_url_from_request(request) or "workbench:content")
    return action(request, ids).dispatch(request)


@require_http_methods(["GET", "POST"])
@transaction.atomic
def delete(request, pk):
    return DeleteContent(request, {pk}, single=True).dispatch(request)
