from departments.permissions import is_privileged
from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST, require_safe

from .display import admin_display, change_display_entry
from .models import HomeDisplayEntry


@require_safe
def home_display_admin(request):
    if not is_privileged(request.user):
        raise PermissionDenied

    now = timezone.now()
    active, history, eligible = admin_display(now)
    queues = {slot: [] for slot in HomeDisplayEntry.Slot.values}
    displayed = set()
    for entry in active:
        queues[entry.slot].append(entry)
        displayed.add((entry.slot, entry.page_id))

    history_page = Paginator(history, 25).get_page(request.GET.get("page"))
    eligible_ids = set(
        eligible.filter(pk__in=[entry.page_id for entry in history_page])
        .values_list("pk", flat=True)
    )
    for entry in history_page:
        entry.can_restore = (
            entry.page_id in eligible_ids and (entry.slot, entry.page_id) not in displayed
        )
        if entry.removed_at:
            entry.history_date = entry.removed_at
            entry.history_reason = entry.get_removal_reason_display()
        elif entry.expires_at and entry.expires_at <= now:
            entry.history_date = entry.expires_at
            entry.history_reason = HomeDisplayEntry.Removal.EXPIRED.label
        else:
            entry.history_reason = HomeDisplayEntry.Removal.UNAVAILABLE.label

    return render(
        request,
        "home/admin_display.html",
        {
            "page_title": "首页运营",
            "queues": [(slot.label, queues[slot]) for slot in HomeDisplayEntry.Slot],
            "history_page": history_page,
        },
    )


@require_POST
def home_display_admin_change(request, entry_id):
    if not is_privileged(request.user):
        raise PermissionDenied
    action = request.POST.get("action")
    if action not in ("up", "down", "remove", "restore"):
        raise Http404
    try:
        change_display_entry(entry_id, action)
    except HomeDisplayEntry.DoesNotExist as error:
        raise Http404 from error
    except ValidationError as error:
        messages.error(request, error.messages[0])
    return redirect("home_display_admin")
