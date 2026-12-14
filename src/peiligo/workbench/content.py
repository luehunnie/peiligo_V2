from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import F, Q
from django.http import Http404, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_safe
from home.display import apply_display_selection, page_display_status, supports_display
from notices.lifecycle import (
    LIFECYCLE_DRAFT,
    LIFECYCLE_EXPIRED,
    LIFECYCLE_LIVE,
    LIFECYCLE_UNPUBLISHED,
)
from search.services import TYPE_IDENTIFIERS, TYPE_LABELS, type_identifier
from wagtail.models import PageLogEntry

from .content_forms import DISPLAY_FIELDS, DisplaySelectionForm, content_panel

ARCHIVE_ACTION = "workbench.archive"
RESTORE_ACTION = "workbench.restore"
DISPLAY_SELECTION_KEY = "workbench_display_selection"
TYPE_ICONS = {
    "notice": "mail",
    "article": "doc-full",
    "material": "folder-open-inverse",
    "software": "desktop",
    "guide": "help",
}
LIFECYCLE_ARCHIVED = "archived"
CONTENT_STATUS_LABELS = {
    LIFECYCLE_DRAFT: "草稿",
    LIFECYCLE_LIVE: "已发布",
    LIFECYCLE_UNPUBLISHED: "已撤下",
    LIFECYCLE_ARCHIVED: "已归档",
    LIFECYCLE_EXPIRED: "已过期",
}

NEVER_PUBLISHED = Q(live=False, expired=False, first_published_at__isnull=True)
# Wagtail marks a page as having changes even when unpublishing its current revision.
PENDING_REVISION = Q(has_unpublished_changes=True, latest_revision__isnull=False) & (
    Q(live=True)
    | Q(last_published_at__isnull=True)
    | Q(latest_revision_created_at__gt=F("last_published_at"))
)
DRAFT_CONTENT = NEVER_PUBLISHED | PENDING_REVISION


def draft_pages(access):
    pages = access.content_pages().filter(DRAFT_CONTENT)
    if access.is_admin:
        pages = pages.filter(latest_revision__user=access.user)
    return pages


def latest_removal_action(page_id):
    return (
        PageLogEntry.objects.filter(
            page_id=page_id, action__in=(ARCHIVE_ACTION, "wagtail.unpublish")
        )
        .order_by("-timestamp", "-pk")
        .values("action")[:1]
    )


def creation_choices(request, model):
    for container in request.workbench.containers().filter(department__is_active=True):
        section = container.get_parent()
        if section.slug in model.ALLOWED_SECTIONS and model.can_create_at(container):
            yield container, section


@require_safe
def publish(request):
    kind = request.GET.get("type", "notice")
    if kind not in TYPE_IDENTIFIERS:
        raise Http404
    drafts = draft_pages(request.workbench).order_by("-latest_revision_created_at", "-pk")
    return render(
        request,
        "workbench/publish.html",
        {
            "page_title": "内容发布",
            "types": [
                (key, label.removesuffix("页"), TYPE_ICONS[key])
                for key, label in TYPE_LABELS.items()
            ],
            "kind": kind,
            "type_label": TYPE_LABELS[kind].removesuffix("页"),
            "choices": creation_choices(request, TYPE_IDENTIFIERS[kind]),
            "drafts": drafts[:5],
        },
    )


def scoped_page(request, pk, *, action="change"):
    pages = request.workbench.content_pages(action=action)
    if request.method == "POST":
        pages = pages.select_for_update(of=("self",))
    page = get_object_or_404(pages, pk=pk).specific
    if page.alias_of_id:
        raise PermissionDenied
    return page


def content_status(page):
    state = page.lifecycle_state
    if state == LIFECYCLE_UNPUBLISHED:
        removal = latest_removal_action(page.pk).values_list("action", flat=True).first()
        if removal == ARCHIVE_ACTION:
            state = LIFECYCLE_ARCHIVED
    return CONTENT_STATUS_LABELS[state]


def draft_display_selection(page):
    if (
        page
        and page.has_unpublished_changes
        and page.latest_revision_id
        and (
            page.last_published_at is None
            or page.latest_revision_created_at > page.last_published_at
        )
    ):
        saved = page.latest_revision.content.get(DISPLAY_SELECTION_KEY, {})
        if saved.get("state") == page.lifecycle_state:
            return saved["slots"]
    return {}


@require_http_methods(["GET", "POST"])
@transaction.atomic
def create(request, kind, container_id):
    if kind not in TYPE_IDENTIFIERS:
        raise Http404
    model = TYPE_IDENTIFIERS[kind]
    parent = get_object_or_404(
        request.workbench.containers().filter(department__is_active=True), pk=container_id
    )
    perms = parent.permissions_for_user(request.user)
    if not (
        perms.can_add_subpage()
        and model.can_create_at(parent)
        and parent.get_parent().slug in model.ALLOWED_SECTIONS
    ):
        raise PermissionDenied
    draft = model(
        owner=request.user, locale=parent.locale, department=parent.department, live=False
    )
    return editor(request, draft, parent, can_publish=perms.can_publish_subpage())


@require_http_methods(["GET", "POST"])
@transaction.atomic
def edit(request, pk, restoring=False):
    page = scoped_page(request, pk)
    perms = page.permissions_for_user(request.user)
    if not perms.can_edit() or (lock := page.get_lock()) and lock.for_user(request.user):
        raise PermissionDenied
    can_publish = perms.can_publish()
    can_restore = not page.live and page.first_published_at is not None
    if restoring and not (can_publish and can_restore):
        raise PermissionDenied
    return editor(
        request,
        page.get_latest_revision_as_object(),
        page.get_parent().specific,
        page=page,
        can_publish=can_publish,
        can_restore=can_restore,
        restoring=restoring,
    )


def editor(request, draft, parent, *, page=None, can_publish, can_restore=False, restoring=False):
    access = request.workbench
    submitted = request.method == "POST"
    action = request.POST.get("action") if submitted else None
    if submitted:
        if action not in {"draft", "preview", "publish"} or "go_live_at" in request.POST:
            return HttpResponseBadRequest("请选择保存草稿、预览或立即发布。")
        if action == "publish" and not can_publish:
            raise PermissionDenied
        if not access.is_admin and any(
            field in request.POST for field in ("department", "slug", "parent_page", "path")
        ):
            raise PermissionDenied

    panel = content_panel(draft, parent, is_admin=access.is_admin)
    form = panel.get_form_class()(
        request.POST if submitted else None,
        request.FILES if submitted else None,
        instance=draft,
        parent_page=parent,
        for_user=request.user,
    )
    if not access.is_admin:
        form.scope_for_teacher(access)
    display = None
    if supports_display(draft):
        display = DisplaySelectionForm(
            request.POST if submitted else None,
            status=page_display_status(draft),
            draft_selection=draft_display_selection(page),
        )
    elif submitted and DISPLAY_FIELDS.keys() & request.POST.keys():
        return HttpResponseBadRequest("该内容类型无法加入首页展示。")

    if action in {"draft", "preview"}:
        form.defer_required_fields()
    if submitted and form.is_valid() and (display is None or display.is_valid()):
        edited = form.save(commit=False)
        if action == "preview":
            return edited.make_preview_request(request, edited.default_preview_mode)
        slots = display.selection() if display else {}
        try:
            with transaction.atomic():
                revision = save_revision(request, edited, parent, page, action, slots, can_restore)
        except ValidationError as error:
            form.add_error(None, error)
        else:
            title = {"draft": "已保存草稿", "publish": "已恢复发布" if can_restore else "已发布"}[
                action
            ]
            messages.success(request, f"{title}「{edited.title}」")
            return redirect("workbench:content_edit", pk=revision.object_id)
    if submitted:
        form.restore_required_fields()

    kind = type_identifier(type(draft))
    action_label = "恢复发布" if restoring else ("编辑" if page else "新建")
    return render(
        request,
        "workbench/content_editor.html",
        {
            "page_title": action_label + TYPE_LABELS[kind].removesuffix("页"),
            "active_section": "workbench:publish",
            "page": page,
            "status": content_status(page) if page else None,
            "parent": parent,
            "section": parent.get_parent(),
            "kind": kind,
            "editor": panel.get_bound_panel(instance=draft, request=request, form=form),
            "form": form,
            "display": display,
            "media": form.media,
            "can_publish": can_publish,
            "can_restore": can_publish and can_restore,
            "can_unpublish": bool(page and page.permissions_for_user(request.user).can_unpublish()),
        },
    )


def save_revision(request, edited, parent, page, action, slots, can_restore):
    if page is None:
        parent.add_child(instance=edited)
    revision = edited.save_revision(user=request.user, log_action=True, clean=False)
    if action == "publish":
        publish_content_revision(edited, revision, request.user, slots, restoring=can_restore)
    elif slots:
        revision.content[DISPLAY_SELECTION_KEY] = {"state": edited.lifecycle_state, "slots": slots}
        revision.save(update_fields=["content"])
    return revision


def publish_content_revision(page, revision, user, slots, *, restoring):
    revision.publish(user=user, log_action=RESTORE_ACTION if restoring else True)
    if slots:
        apply_display_selection(page, **slots)


def unpublish_content(page, user, *, archive):
    page.unpublish(user=user, log_action=ARCHIVE_ACTION if archive else True)


@require_safe
def preview(request, pk):
    page = scoped_page(request, pk)
    if not page.permissions_for_user(request.user).can_edit():
        raise PermissionDenied
    draft = page.get_latest_revision_as_object()
    return draft.make_preview_request(request, draft.default_preview_mode)


@require_http_methods(["GET", "POST"])
@transaction.atomic
def unpublish(request, pk, archive=False):
    page = scoped_page(request, pk, action="publish")
    if not page.permissions_for_user(request.user).can_unpublish():
        raise PermissionDenied
    label = "归档" if archive else "撤下"
    if request.method == "POST":
        unpublish_content(page, request.user, archive=archive)
        messages.success(request, f"已{label}「{page.title}」")
        return redirect("workbench:content_edit", pk=pk)
    return render(
        request,
        "workbench/content_unpublish.html",
        {
            "page_title": label + "内容",
            "active_section": "workbench:publish",
            "page": page,
            "label": label,
        },
    )
