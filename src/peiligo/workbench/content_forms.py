from collections import Counter
from copy import deepcopy

from departments.forms import ParentContextPageForm
from django import forms
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Q
from django.urls import reverse
from home.display import Slot, supports_display
from notices.models import EventFieldsMixin, NoticePage
from wagtail.admin.panels import FieldPanel, ObjectList, TitleFieldPanel
from wagtail.admin.panels.model_utils import expand_panel_list
from wagtail.admin.telepath import register
from wagtail.blocks import StreamBlock
from wagtail.blocks.base import BlockWidget
from wagtail.blocks.stream_block import StreamBlockAdapter
from wagtail.models import Page

from .choosers import media_choosers
from .media import media_queryset

DISPLAY_FIELDS = {Slot.CAROUSEL: "加入轮播图", Slot.CAMPUS_NEWS: "加入校园快讯"}


class AdminStreamBlock(StreamBlock):
    pass


class TeacherStreamBlock(StreamBlock):
    def __init__(self, original_block, original_value, access):
        blocks = deepcopy(original_block.child_blocks)
        external_link_url = reverse("workbench:content_external_link")
        widget = blocks["paragraph"].field.widget
        for entity in widget.options["entityTypes"]:
            entity["chooserUrls"] = dict.fromkeys(entity["chooserUrls"], external_link_url)
        self.media_scope = {}
        for name, kind in (("image", "images"), ("attachment", "documents")):
            if name in blocks:
                blocks[name].widget = media_choosers[kind].widget_class()
                blocks[name].field.widget = blocks[name].widget
                self.media_scope[name] = media_queryset(access, kind, action="choose")
        self.tables = Counter(
            item.id or None for item in original_value if item.block_type == "table"
        )
        self.existing_assets = Counter(
            (item.block_type, item.id, item.value.pk)
            for item in original_value
            if item.block_type in self.media_scope and item.value is not None
        )
        self.page_links = {
            object_id
            for model, object_id, *_ in original_block.extract_references(original_value)
            if model is Page
        }
        super().__init__(list(blocks.items()), min_num=original_block.meta.min_num)

    def clean(self, value):
        if Counter(item.id or None for item in value if item.block_type == "table") - self.tables:
            raise ValidationError("教师可以保留或编辑现有表格。")
        assets = Counter(
            (item.block_type, item.id, item.value.pk)
            for item in value
            if item.block_type in self.media_scope and item.value is not None
        )
        added_assets = assets - self.existing_assets
        for name, scope in self.media_scope.items():
            added = {pk for block_type, _, pk in added_assets if block_type == name}
            if added and added != set(scope.filter(pk__in=added).values_list("pk", flat=True)):
                raise PermissionDenied
        if any(
            model is Page and object_id not in self.page_links
            for model, object_id, *_ in self.extract_references(value)
        ):
            raise PermissionDenied
        return super().clean(value)


class AdminStreamBlockAdapter(StreamBlockAdapter):
    js_constructor = "peiligo.AdminStreamBlock"


class TeacherStreamBlockAdapter(StreamBlockAdapter):
    js_constructor = "peiligo.TeacherStreamBlock"


register(AdminStreamBlockAdapter(), AdminStreamBlock)
register(TeacherStreamBlockAdapter(), TeacherStreamBlock)


class ContentEditorForm(ParentContextPageForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.is_bound and "body" in self.fields and not self.initial["body"]:
            self.initial["body"] = self.fields["body"].block.to_python([("paragraph", "")])
        for name in ("event_start_at", "event_end_at", "expire_at"):
            if name in self.fields:
                self.fields[name].widget = forms.DateTimeInput(
                    attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"
                )
        if "last_confirmed_on" in self.fields:
            self.fields["last_confirmed_on"].widget = forms.DateInput(
                attrs={"type": "date"}, format="%Y-%m-%d"
            )
        if "expire_at" in self.fields:
            self.fields["expire_at"].label = "有效期"
        if isinstance(self.instance, NoticePage):
            self.fields["expire_at"].help_text = "发布通知时必填，请选择未来的时间。"
        if "event_start_at" in self.fields:
            self.fields["event_start_at"].help_text = "发布活动时须填写开始和结束时间，线下活动还须填写地点。"

    def configure_editor(self, access):
        if "summary" in self.fields:
            self.fields["summary"].widget.attrs["rows"] = 3
        if "cover_image" in self.fields:
            self.fields["cover_image"].label = "封面图"
            self.fields["cover_image"].help_text = "显示在正文上方，也用作首页轮播图。推荐 1600 × 600。"
        if "image" in self.fields:
            self.fields["image"].label = "原有配图"
            self.fields["image"].help_text = "仅保留在内容记录中。要在文章中显示，请在正文里插入图片。"
        if "attachments" in self.fields:
            field = self.fields["attachments"]
            field.label = "文末下载附件"
            field.help_text = "读者可以在正文下方下载这些文件。"
            field.widget.attrs["hidden"] = True
        if "body" in self.fields:
            field = self.fields["body"]
            field.help_text = "把光标放到要插图的位置，点「插入图片」。用上下箭头调整顺序。"
            original = self.initial["body"]
            if access.is_admin:
                field.block = AdminStreamBlock(
                    field.block.child_blocks.items(), min_num=field.block.meta.min_num
                )
            else:
                field.block = TeacherStreamBlock(field.block, original, access)
            self.initial["body"] = field.block.to_python(original.get_prep_value())
            field.widget = BlockWidget(field.block)

        if access.is_admin:
            return
        for name in ("discipline", "material_type", "category"):
            if name in self.fields:
                field = self.fields[name]
                field.widget = forms.Select(choices=field.choices)
        for name, kind in (
            ("image", "images"),
            ("cover_image", "images"),
            ("attachments", "documents"),
        ):
            if name not in self.fields:
                continue
            field = self.fields[name]
            scope = media_queryset(access, kind, action="choose")
            value = self.initial[name]
            existing = field.prepare_value(value) if name == "attachments" else (value,)
            field.queryset = field.queryset.filter(
                Q(pk__in=scope.values("pk")) | Q(pk__in=existing)
            )
            if name != "attachments":
                field.widget = media_choosers[kind].widget_class()
                field.widget.queryset = field.queryset

    def _post_clean(self):
        self.instance._workbench_draft = self.is_deferred_validation
        self.save_cluster_m2m()
        super()._post_clean()


def content_panel(page, parent, *, is_admin):
    model = type(page)
    event_fields = parent.get_parent().slug == "events"
    panels = [
        (
            FieldPanel(**FieldPanel.clone_kwargs(panel))
            if isinstance(panel, TitleFieldPanel)
            else panel
        )
        for panel in expand_panel_list(model, model.content_panels)
        if getattr(panel, "field_name", None) != "department"
        and (getattr(panel, "field_name", None) != "image" or page.image_id)
        and (event_fields or panel not in EventFieldsMixin.event_panels)
        and (
            is_admin
            or supports_display(page)
            or getattr(panel, "field_name", None) != "cover_image"
        )
    ]
    if model.settings_panels:
        panels.extend(panel for panel in model.settings_panels if isinstance(panel, FieldPanel))
    return ObjectList(panels, base_form_class=ContentEditorForm).bind_to_model(model)


class DisplaySelectionForm(forms.Form):
    def __init__(self, data, *, status, draft_selection):
        super().__init__(data)
        for slot, label in DISPLAY_FIELDS.items():
            self.fields[slot] = forms.BooleanField(
                label=label, required=False, initial=draft_selection.get(slot, status[slot])
            )
            self.fields[f"{slot}_before"] = forms.BooleanField(
                widget=forms.HiddenInput, required=False, initial=status[slot]
            )

    def selection(self):
        return {
            slot: self.cleaned_data[slot]
            for slot in DISPLAY_FIELDS
            if self.cleaned_data[slot] != self.cleaned_data[f"{slot}_before"]
        }
