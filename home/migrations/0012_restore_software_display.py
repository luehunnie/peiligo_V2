from django.db import migrations
from django.db.models import F
from django.utils import timezone
from django.utils.dateparse import parse_datetime


def restore_software_display(apps, schema_editor):
    entry_model = apps.get_model("home", "HomeDisplayEntry")
    entries = entry_model.objects.using(schema_editor.connection.alias)
    skipped = (
        entries.filter(
            page__content_type__app_label="resources",
            page__content_type__model="softwaretoolpage",
            page__live=True,
            page__expired=False,
            removal_reason="legacy",
            removed_at=F("joined_at"),
        )
        .exclude(page__expire_at__lte=timezone.now())
        .select_related("page")
    )

    for slot in ("carousel", "campus_news"):
        queue = list(entries.filter(slot=slot, removed_at__isnull=True))
        page_ids = {entry.page_id for entry in queue}
        original_size = len(queue)
        for entry in skipped.filter(slot=slot):
            if entry.page_id in page_ids or len(queue) >= 5:
                continue
            legacy = entry.legacy
            if slot == "carousel" and legacy["external_url"]:
                continue
            if slot == "campus_news" and not (
                legacy["enabled"]
                and parse_datetime(legacy["start_at"]) <= entry.joined_at
                <= parse_datetime(legacy["end_at"])
            ):
                continue
            entry.removed_at = None
            entry.removal_reason = ""
            entry.expires_at = entry.page.expire_at
            queue.append(entry)
            page_ids.add(entry.page_id)

        if len(queue) > original_size:
            queue.sort(key=lambda entry: (entry.position, -entry.pk))
            for position, entry in enumerate(queue):
                entry.position = position
            entries.bulk_update(queue, ["position", "removed_at", "removal_reason", "expires_at"])


class Migration(migrations.Migration):
    dependencies = [("home", "0011_remove_legacy_display_models")]

    operations = [migrations.RunPython(restore_software_display, migrations.RunPython.noop)]
