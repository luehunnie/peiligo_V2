from departments.models import DepartmentContainerPage
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F
from django.db.models.functions import Coalesce, Substr
from django.dispatch import receiver
from django.utils import timezone
from django.utils.text import Truncator
from notices.lifecycle import current_default_pages
from resources.models import SoftwareToolPage
from search.services import SEARCHABLE_PAGE_MODELS, SECTION_SLUGS
from wagtail.models import Page, Site
from wagtail.signals import page_published, page_unpublished

from .models import SECTIONS, HomeDisplayEntry, HomePage, SectionPage, _content_summary

DISPLAY_MODELS = tuple(model for model in SEARCHABLE_PAGE_MODELS if model is not SoftwareToolPage)
SLOT_LIMIT = 5
OVERVIEW_LIMIT = 3
Slot = HomeDisplayEntry.Slot
Removal = HomeDisplayEntry.Removal


def supports_display(page):
    """发布表单可以在保存前用此函数判断是否显示两个展示位选项。"""
    return isinstance(page.specific, DISPLAY_MODELS)


def _home_querysets(home, now):
    visible = current_default_pages().descendant_of(home).public().exclude(expire_at__lte=now)
    if not home.live:
        visible = visible.none()
    sections = visible.child_of(home).type(SectionPage).filter(slug__in=SECTION_SLUGS)
    # URL 逐级经过板块与部门容器，两级都须可公开访问。
    containers = (
        visible.type(DepartmentContainerPage)
        .alias(section_path=Substr("path", 1, (home.depth + 1) * Page.steplen))
        .filter(depth=home.depth + 2, section_path__in=sections.values("path"))
    )
    pages = (
        visible.type(*SEARCHABLE_PAGE_MODELS)
        .alias(container_path=Substr("path", 1, (home.depth + 2) * Page.steplen))
        .filter(depth=home.depth + 3, container_path__in=containers.values("path"))
    )
    return sections, pages


def _default_home(*, lock=False):
    root_id = Site.objects.get(is_default_site=True).root_page_id
    homes = HomePage.objects.all()
    if lock:
        # 两个队列共用首页行作为写入锁，防止同时加入时突破容量。
        homes = homes.select_for_update(of=("self",))
    return homes.get(pk=root_id)


def _open_entries():
    return HomeDisplayEntry.objects.filter(removed_at__isnull=True)


def active_entries(readable, now):
    return (
        _open_entries()
        .filter(page__in=readable.type(*DISPLAY_MODELS))
        .exclude(expires_at__lte=now)
    )


def page_display_status(page):
    """返回 carousel 和 campus_news 两个当前展示状态。"""
    status = dict.fromkeys(Slot.values, False)
    if not page.pk or not supports_display(page):
        return status
    for _, slot in page_display_slots([page.pk]):
        status[slot] = True
    return status


def page_display_slots(page_ids):
    now = timezone.now()
    _, readable = _home_querysets(_default_home(), now)
    return active_entries(readable, now).filter(page_id__in=page_ids).values_list("page_id", "slot")


def _archive_elapsed(entries, now):
    entries.filter(expires_at__lte=now).update(
        removed_at=F("expires_at"), removal_reason=Removal.EXPIRED
    )


def _clean_open_entries(readable, now):
    entries = _open_entries()
    _archive_elapsed(entries, now)
    entries.exclude(page__in=readable.type(*DISPLAY_MODELS)).update(
        removed_at=now, removal_reason=Removal.UNAVAILABLE
    )
    return entries


def _read_display_target(readable, page_id):
    page = readable.type(*DISPLAY_MODELS).filter(pk=page_id).first()
    if page is None:
        raise ValidationError("仅当前可读的通知、文章、学习资料和校园指南可加入首页展示。")
    return page


def _join_slot(entries, slot, page, now):
    queue = entries.filter(slot=slot)
    if queue.filter(page=page).exists():
        return
    overflow = list(
        queue.order_by("-joined_at", "-pk").values_list("pk", flat=True)[SLOT_LIMIT - 1 :]
    )
    queue.filter(pk__in=overflow).update(removed_at=now, removal_reason=Removal.CAPACITY)
    queue.update(position=F("position") + 1)
    HomeDisplayEntry.objects.create(
        slot=slot, page=page, title=page.title, joined_at=now, expires_at=page.expire_at
    )


@transaction.atomic
def apply_display_selection(page, *, carousel=None, campus_news=None):
    """在同一事务内完成 Wagtail 立即发布后调用。True 加入，False 取消，None 保持。"""
    if carousel is None and campus_news is None:
        return
    home = _default_home(lock=True)
    now = timezone.now()
    _, readable = _home_querysets(home, now)
    if carousel or campus_news:
        page = _read_display_target(readable, page.pk)
    entries = _clean_open_entries(readable, now)
    for slot, selected in ((Slot.CAROUSEL, carousel), (Slot.CAMPUS_NEWS, campus_news)):
        if selected is True:
            _join_slot(entries, slot, page, now)
        elif selected is False:
            entries.filter(slot=slot, page=page).update(
                removed_at=now, removal_reason=Removal.MANUAL
            )


@receiver(page_published)
@transaction.atomic
def update_display_expiry(sender, instance, **kwargs):
    if not instance.live or sender not in DISPLAY_MODELS:
        return
    _default_home(lock=True)
    entries = _open_entries().filter(page=instance)
    # 重新发布可以改有效期，但已经过期的那次加入须保留为历史。
    _archive_elapsed(entries, instance.last_published_at)
    entries.update(expires_at=instance.expire_at)


@receiver(page_unpublished)
@transaction.atomic
def archive_unpublished_display(sender, instance, **kwargs):
    _default_home(lock=True)
    now = timezone.now()
    entries = _open_entries().filter(page__path__startswith=instance.path)
    _archive_elapsed(entries, now)
    entries.update(
        removed_at=now,
        removal_reason=Removal.EXPIRED if instance.expired else Removal.UNPUBLISHED,
    )


def home_content(home, now):
    sections, readable = _home_querysets(home, now)
    children = {page.slug: page for page in sections}
    ordered_sections = [children[spec["slug"]] for spec in SECTIONS if spec["slug"] in children]

    entries = list(active_entries(readable, now))
    queued_pages = readable.filter(pk__in=[entry.page_id for entry in entries])
    pages_by_id = {page.pk: page for page in queued_pages.defer_streamfields().specific()}
    queues = {slot: [] for slot in Slot.values}
    for entry in entries:
        if entry.page_id in pages_by_id:
            queues[entry.slot].append(pages_by_id[entry.page_id])

    latest = readable.annotate(published_at=Coalesce("last_published_at", "first_published_at"))
    latest = latest.order_by(F("published_at").desc(nulls_last=True), "-pk")
    overviews = []
    for section in ordered_sections:
        pages = list(latest.descendant_of(section)[:OVERVIEW_LIMIT])
        if pages:
            overviews.append((section, pages))
    return ordered_sections, queues, overviews


def display_item(page, summary_length):
    return {
        "title": page.title,
        "href": page.url,
        "cover": page.cover_image,
        "summary": Truncator(_content_summary(page)).chars(summary_length),
        "section_slug": page.section_slug,
        "department": str(page.department),
        "date": page.first_published_at,
        "event_status": getattr(page, "event_status", None),
    }


def admin_display(now):
    _, readable = _home_querysets(_default_home(), now)
    active = active_entries(readable, now)
    history = (
        HomeDisplayEntry.objects.exclude(pk__in=active.values("pk"))
        .select_related("page")
        .order_by("-removed_at", "-pk")
    )
    return active.select_related("page"), history, readable.type(*DISPLAY_MODELS)


@transaction.atomic
def change_display_entry(entry_id, action):
    home = _default_home(lock=True)
    entry = HomeDisplayEntry.objects.get(pk=entry_id)
    now = timezone.now()
    _, readable = _home_querysets(home, now)
    entries = _clean_open_entries(readable, now)
    if action == "restore":
        page = _read_display_target(readable, entry.page_id)
        _join_slot(entries, entry.slot, page, now)
        return

    queue = list(entries.filter(slot=entry.slot))
    if entry not in queue:
        raise ValidationError("该条目已下架。")
    if action == "remove":
        entries.filter(pk=entry_id).update(removed_at=now, removal_reason=Removal.MANUAL)
        return

    index = queue.index(entry)
    destination = index + (-1 if action == "up" else 1)
    if 0 <= destination < len(queue):
        queue[index], queue[destination] = queue[destination], queue[index]
        for position, item in enumerate(queue):
            item.position = position
        HomeDisplayEntry.objects.bulk_update(queue, ["position"])
