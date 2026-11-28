from django.shortcuts import get_object_or_404
from django.urls import include, path
from wagtail.admin.forms.choosers import BaseFilterForm, ExternalLinkChooserForm, SearchFilterMixin
from wagtail.admin.views.chooser import BaseLinkFormView
from wagtail.admin.views.generic.chooser import ChooseResultsView, ChooseView, ChosenView
from wagtail.admin.viewsets.chooser import ChooserViewSet
from wagtail.admin.widgets import BaseChooser

from .media import MEDIA_KINDS, media_queryset


class DepartmentMediaWidget(BaseChooser):
    show_edit_link = False
    queryset = None

    def get_instance(self, value):
        if value and self.queryset is not None:
            return self.queryset.filter(pk=value).first() if str(value).isdigit() else None
        return super().get_instance(value)


class MediaSearchForm(SearchFilterMixin, BaseFilterForm):
    pass


class MediaScope:
    kind = None
    filter_form_class = MediaSearchForm
    is_multiple_choice = False

    def get_object_list(self):
        return media_queryset(self.request.workbench, self.kind, action="choose")


class MediaChooseView(MediaScope, ChooseView):
    def can_create(self):
        return False


class MediaChooseResultsView(MediaScope, ChooseResultsView):
    pass


class MediaChosenView(MediaScope, ChosenView):
    def get_object(self, pk):
        return get_object_or_404(self.get_object_list(), pk=pk)

    def get_edit_item_url(self, instance):
        return ""


class MediaChooser(ChooserViewSet):
    base_widget_class = DepartmentMediaWidget
    choose_view_class = MediaChooseView
    choose_results_view_class = MediaChooseResultsView
    chosen_view_class = MediaChosenView
    preserve_url_parameters = []

    def get_common_view_kwargs(self, **kwargs):
        return super().get_common_view_kwargs(kind=self.name, **kwargs)

    def get_urlpatterns(self):
        return [
            path("", self.choose_view, name="choose"),
            path("results/", self.choose_results_view, name="choose_results"),
            path("chosen/<int:pk>/", self.chosen_view, name="chosen"),
        ]

    def get_url_name(self, view_name):
        return f"workbench:{self.name}_chooser:{view_name}"


media_choosers = {
    kind: MediaChooser(
        kind,
        model=get_model(),
        choose_one_text=f"选择{label}",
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
