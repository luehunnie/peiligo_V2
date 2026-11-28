from django.urls import path
from django.views.decorators.cache import never_cache
from wagtail.admin.auth import require_admin_access
from wagtail.admin.views.home import HomeView
from wagtail.utils.urlpatterns import decorate_urlpatterns

from . import content, governance, listings, media, views
from .choosers import ExternalLinkChooser, chooser_urls

app_name = "workbench"

urlpatterns = [
    path("", views.home, name="home"),
    path("administrator/", views.administrator, name="administrator"),
    path("teacher/", views.teacher, name="teacher"),
    path("publish/", content.publish, name="publish"),
    path("publish/<slug:kind>/<int:container_id>/", content.create, name="content_create"),
    path("content/", listings.content, name="content"),
    path("department-content/", listings.department_content, name="department_content"),
    path("drafts/", listings.drafts, name="drafts"),
    path("search/", listings.search, name="search"),
    path("content/bulk/", governance.bulk, name="content_bulk"),
    path("content/<int:pk>/delete/", governance.delete, name="content_delete"),
    path("content/<int:pk>/edit/", content.edit, name="content_edit"),
    path("content/<int:pk>/preview/", content.preview, name="content_preview"),
    path("content/<int:pk>/unpublish/", content.unpublish, name="content_unpublish"),
    path("content/<int:pk>/archive/", content.unpublish, {"archive": True}, name="content_archive"),
    path("content/<int:pk>/restore/", content.edit, {"restoring": True}, name="content_restore"),
    path("content/external-link/", ExternalLinkChooser.as_view(), name="content_external_link"),
    *chooser_urls,
    path("account/", views.AccountView.as_view(), name="account"),
    path("account/theme/", views.set_theme, name="set_theme"),
    path("media/", media.home, name="media"),
    path("media/<media_kind:kind>/", media.list_assets, name="media_list"),
    path("media/<media_kind:kind>/add/", media.edit_asset, name="media_add"),
    path("media/<media_kind:kind>/<int:pk>/", media.edit_asset, name="media_edit"),
    path("users-and-permissions/", views.users, name="users"),
    path("system/", views.system, name="system"),
    path("wagtail/", HomeView.as_view(), name="native"),
]

urlpatterns = decorate_urlpatterns(urlpatterns, require_admin_access)
urlpatterns = decorate_urlpatterns(urlpatterns, never_cache)
