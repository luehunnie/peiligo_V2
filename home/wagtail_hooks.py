from django.templatetags.static import static
from django.urls import path
from django.utils.html import format_html
from wagtail import hooks

from . import admin_views


@hooks.register("register_admin_urls")
def register_home_display_urls():
    return [
        path("home-display/", admin_views.home_display_admin, name="home_display_admin"),
        path(
            "home-display/<int:entry_id>/",
            admin_views.home_display_admin_change,
            name="home_display_admin_change",
        ),
    ]


@hooks.register("insert_global_admin_css", order=100)
def global_admin_css():
    """注入 admin 专属样式（仅 /admin/ 页面，前台零影响）。"""
    return format_html('<link rel="stylesheet" href="{}">', static("css/admin.css"))
