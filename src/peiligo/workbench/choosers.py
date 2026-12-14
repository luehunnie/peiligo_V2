from django.conf import settings
from django.shortcuts import get_object_or_404
from django.urls import include, path, reverse
from wagtail.admin.forms.choosers import BaseFilterForm, ExternalLinkChooserForm, SearchFilterMixin
from wagtail.admin.views.chooser import BaseLinkFormView
from wagtail.admin.views.generic.chooser import ChooseResultsView, ChooseView, ChosenView, CreateView
from wagtail.admin.viewsets.chooser import ChooserViewSet
from wagtail.admin.widgets import BaseChooser
from wagtail.images.widgets import AdminImageChooser
from wagtail.log_actions import log

from .media import MEDIA_KINDS, department_media_form, media_queryset, upload_collections


class DepartmentMediaWidget(BaseChooser):
    show_edit_link = False
    queryset = None

    def get_instance(self, value):
        if value and self.queryset is not None:
            return self.queryset.filter(pk=value).first() if str(value).isdigit() else None
        return super().get_instance(value)


class DepartmentImageWidget(DepartmentMediaWidget, AdminImageChooser):
    pass


class MediaSearchForm(SearchFilterMixin, BaseFilterForm):
    pass


class MediaScope:
    kind = None
    filter_form_class = MediaSearchForm
    is_multiple_choice = False
    ordering = "-created_at"

    def get_object_list(self):
        return media_queryset(self.request.workbench, self.kind, action="choose")

    def can_create(self):
        access = self.request.workbench
        if access.is_admin:
            return False
        policy = MEDIA_KINDS[self.kind][3]
        allowed = policy.collections_user_has_permission_for(access.user, "choose")
        return upload_collections(access, self.kind).filter(pk__in=allowed.values("pk")).exists()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        if self.kind == "images":
            for image in self.results:
                image.chosen_url = reverse(self.chosen_url_name, args=[image.pk])
        return context

    def get_chosen_response_data(self, item):
        widget = media_choosers[self.kind].widget_class()
        return {**widget.get_value_data_from_instance(item), "edit_url": ""}


class MediaUpload:
    @property
    def creation_tab_id(self):
        return "upload" if self.kind == "images" else "create"

    def get_creation_form(self):
        form = department_media_form(self.request, self.kind, auto_id="upload_%s")
        del form.fields["tags"]
        form.order_fields(["file", "title"])
        if self.kind == "documents":
            field = form.fields["file"]
            extensions = "、".join(settings.WAGTAILDOCS_EXTENSIONS).upper()
            field.help_text = f"支持 {extensions}，最大 {field.max_upload_size_text}。"
            form.fields["title"].label = "附件名称"
        else:
            form.fields["title"].label = "图片名称"
        return form


class MediaChooseView(MediaScope, MediaUpload, ChooseView):
    pass


class MediaChooseResultsView(MediaScope, ChooseResultsView):
    pass


class MediaChosenView(MediaScope, ChosenView):
    def get_object(self, pk):
        return get_object_or_404(self.get_object_list(), pk=pk)


class MediaCreateView(MediaScope, MediaUpload, CreateView):
    def save_form(self, form):
        asset = form.save()
        log(asset, "wagtail.create")
        return asset


class MediaChooser(ChooserViewSet):
    choose_view_class = MediaChooseView
    choose_results_view_class = MediaChooseResultsView
    chosen_view_class = MediaChosenView
    create_view_class = MediaCreateView
    search_tab_label = "从媒体库选择"
    creation_tab_label = "从本地上传"
    create_action_label = "上传并使用"
    create_action_clicked_label = "正在上传…"
    preserve_url_parameters = []

    def get_common_view_kwargs(self, **kwargs):
        if self.name == "images":
            kwargs["results_template_name"] = "workbench/image_choices.html"
        return super().get_common_view_kwargs(kind=self.name, **kwargs)

    def get_urlpatterns(self):
        return [
            path("", self.choose_view, name="choose"),
            path("results/", self.choose_results_view, name="choose_results"),
            path("chosen/<int:pk>/", self.chosen_view, name="chosen"),
            path("create/", self.create_view, name="create"),
        ]

    def get_url_name(self, view_name):
        return f"workbench:{self.name}_chooser:{view_name}"


media_choosers = {
    kind: MediaChooser(
        kind,
        model=get_model(),
        base_widget_class=DepartmentImageWidget if kind == "images" else DepartmentMediaWidget,
        choose_one_text=f"选择或上传{label}",
        choose_another_text=f"更换{label}",
        icon="image" if kind == "images" else "doc-full",
    )
    for kind, (label, get_model, *_) in MEDIA_KINDS.items()
}


chooser_urls = [
    path(f"content/choose/{kind}/", include((chooser.get_urlpatterns(), f"{kind}_chooser")))
    for kind, chooser in media_choosers.items()
]


class ExternalLinkChooser(BaseLinkFormView):
    form_class = ExternalLinkChooserForm
    form_prefix = "external-link-chooser"
    template_name = "workbench/external_link_chooser.html"
    step_name = "external_link"
    link_url_field_name = "url"
