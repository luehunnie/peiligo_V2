from collections import defaultdict

from django.core.paginator import Paginator
from django.db.models import F, OuterRef, Q, Subquery
from django.db.models.functions import Coalesce
from django.shortcuts import render
from django.views.decorators.http import require_safe
from home.display import Slot, page_display_slots
from home.models import SECTIONS, SectionPage
from notices.lifecycle import (
    LIFECYCLE_DRAFT,
    LIFECYCLE_EXPIRED,
    LIFECYCLE_LIVE,
    LIFECYCLE_UNPUBLISHED,
)
from search.services import LIST_PAGE_SIZE, SECTION_SLUGS, TYPE_IDENTIFIERS, TYPE_LABELS

from .content import (
    ARCHIVE_ACTION,
    CONTENT_STATUS_LABELS,
    DRAFT_CONTENT,
    LIFECYCLE_ARCHIVED,
    NEVER_PUBLISHED,
    content_status,
    draft_pages,
    latest_removal_action,
)
from .metrics import count_new_content_today
from .search import search_content

RECENT_ORDER = (F("latest_revision_created_at").desc(nulls_last=True), "-pk")
PUBLICATION_ORDER = (
    Coalesce("last_published_at", "first_published_at").desc(nulls_last=True),
    "-pk",
)
WITHDRAWN = Q(live=False, expired=False, first_published_at__isnull=False)
STATUS_FILTERS = {
    LIFECYCLE_DRAFT: NEVER_PUBLISHED,
    LIFECYCLE_LIVE: Q(live=True, expired=False),
    LIFECYCLE_UNPUBLISHED: WITHDRAWN
    & (Q(removal_action__isnull=True) | ~Q(removal_action=ARCHIVE_ACTION)),
    LIFECYCLE_ARCHIVED: WITHDRAWN & Q(removal_action=ARCHIVE_ACTION),
    LIFECYCLE_EXPIRED: Q(live=False, expired=True),
}


def listing_pages(pages):
    return (
        pages.annotate(has_draft=DRAFT_CONTENT)
        .defer_streamfields()
        .select_related("department", for_specific_subqueries=True)
        .specific()
    )


def content_rows(pages, access):
    pages = list(pages)
    slots = defaultdict(set)
    if pages:
        for page_id, slot in page_display_slots([page.pk for page in pages]):
            slots[page_id].add(slot)

    rows = []
    for page in pages:
        perms = page.permissions_for_user(access.user)
        is_source = page.alias_of_id is None
        can_publish = is_source and perms.can_publish()
        can_restore = not page.live and page.first_published_at is not None
        rows.append(
            {
                "page": page,
                "status": content_status(page),
                "can_edit": is_source and perms.can_edit(),
                "can_publish": can_publish and page.has_draft and not can_restore,
                "can_unpublish": is_source and perms.can_unpublish(),
                "can_restore": can_publish and can_restore,
                "can_delete": access.is_admin and perms.can_delete(),
                "slots": [slot.label for slot in Slot if slot in slots[page.pk]],
            }
        )
    return rows


def render_list(request, pages, page_title, **context):
    page_obj = Paginator(listing_pages(pages), LIST_PAGE_SIZE).get_page(request.GET.get("page"))
    return render(
        request,
        "workbench/content_list.html",
        {
            "page_title": page_title,
            "page_obj": page_obj,
            "rows": content_rows(page_obj.object_list, request.workbench),
            **context,
        },
    )


def title_and_status(request, pages):
    query = request.GET.get("q", "").strip()
    status = request.GET.get("status", "")
    if query:
        pages = pages.filter(
            Q(draft_title__icontains=query) | Q(draft_title="", title__icontains=query)
        )
    if status in STATUS_FILTERS:
        if status in (LIFECYCLE_UNPUBLISHED, LIFECYCLE_ARCHIVED):
            pages = pages.annotate(removal_action=Subquery(latest_removal_action(OuterRef("pk"))))
        pages = pages.filter(STATUS_FILTERS[status])
    return pages, {
        "query": query,
        "status": status if status in STATUS_FILTERS else "",
        "status_choices": CONTENT_STATUS_LABELS.items(),
    }


@require_safe
def content(request):
    pages, filters = title_and_status(request, request.workbench.content_pages())
    section_slug = request.GET.get("section")
    kind = request.GET.get("type")
    if section_slug in SECTION_SLUGS:
        section = SectionPage.objects.filter(slug=section_slug).first()
        pages = pages.descendant_of(section) if section else pages.none()
    else:
        section_slug = None
    if kind in TYPE_IDENTIFIERS:
        pages = pages.type(TYPE_IDENTIFIERS[kind])
    return render_list(
        request,
        pages.order_by(*PUBLICATION_ORDER),
        "内容管理",
        filters=filters,
        sections=SECTIONS,
        section_slug=section_slug,
        types=TYPE_LABELS.items(),
        kind=kind,
        statistic={"label": "今日新增内容", "value": count_new_content_today(section_slug)},
        bulk=True,
        show_published_at=True,
        empty_text="没有符合条件的内容。",
    )


@require_safe
def department_content(request):
    pages, filters = title_and_status(request, request.workbench.content_pages())
    return render_list(
        request,
        pages.order_by(*RECENT_ORDER),
        "本部门内容",
        filters=filters,
        empty_text="没有符合条件的内容。",
    )


@require_safe
def drafts(request):
    pages, filters = title_and_status(request, draft_pages(request.workbench))
    return render_list(
        request,
        pages.order_by(*RECENT_ORDER),
        "草稿箱",
        filters=filters,
        empty_text="没有符合条件的草稿。",
    )


@require_safe
def search(request):
    query = request.GET.get("q", "").strip()
    pages = request.workbench.content_pages()
    pages = search_content(pages, query) if query else pages.none()
    return render_list(
        request,
        pages.order_by(*RECENT_ORDER),
        "搜索内容",
        search_query=query,
        empty_text="没有找到匹配的内容。" if query else "输入关键词搜索内容。",
    )
