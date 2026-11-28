from django.db import migrations


def retire_scheduled_publication(apps, schema_editor):
    database = schema_editor.connection.alias
    pages = apps.get_model("wagtailcore", "Page").objects.using(database)
    revisions = apps.get_model("wagtailcore", "Revision").objects.using(database)
    revisions = revisions.filter(
        base_content_type__app_label="wagtailcore", base_content_type__model="page"
    )
    scheduled = revisions.filter(approved_go_live_at__isnull=False)
    pages.filter(pk__in=set(scheduled.values_list("object_id", flat=True))).update(
        has_unpublished_changes=True
    )
    scheduled.update(approved_go_live_at=None)
    pages.exclude(go_live_at=None).update(go_live_at=None)

    updates = []
    for revision in (
        revisions.filter(content__go_live_at__isnull=False)
        .exclude(content__go_live_at=None)
        .iterator(chunk_size=500)
    ):
        revision.content["go_live_at"] = None
        updates.append(revision)
        if len(updates) == 500:
            revisions.bulk_update(updates, ["content"])
            updates.clear()
    if updates:
        revisions.bulk_update(updates, ["content"])


class Migration(migrations.Migration):
    dependencies = [
        ("notices", "0006_articlepage_cover_image_noticepage_cover_image"),
        ("wagtailcore", "0097_baselogentry_uuid_action_timestamp_indexes"),
    ]
    operations = [migrations.RunPython(retire_scheduled_publication, migrations.RunPython.noop)]
