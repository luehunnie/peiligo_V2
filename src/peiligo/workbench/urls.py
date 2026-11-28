from django.urls import path
from django.views.decorators.cache import never_cache
from wagtail.admin.auth import require_admin_access
from wagtail.admin.views.home import HomeView
from wagtail.utils.urlpatterns import decorate_urlpatterns

from . import media, views

app_name = "workbench"

urlpatterns = [
    path("", views.home, name="home"),
    path("administrator/", views.administrator, name="administrator"),
    path("teacher/", views.teacher, name="teacher"),
    path("account/", views.AccountView.as_view(), name="account"),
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
