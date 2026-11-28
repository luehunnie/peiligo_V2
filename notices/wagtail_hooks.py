from django.http import HttpResponseBadRequest
from wagtail import hooks

from peiligo.workbench.content import ARCHIVE_ACTION, RESTORE_ACTION


@hooks.register("before_create_page")
@hooks.register("before_edit_page")
def reject_scheduled_publication(request, *args):
    if request.method == "POST" and request.POST.get("go_live_at"):
        return HttpResponseBadRequest("请选择保存草稿或立即发布。")


@hooks.register("register_log_actions")
def register_content_log_actions(actions):
    actions.register_action(ARCHIVE_ACTION, "归档", "已归档")
    actions.register_action(RESTORE_ACTION, "恢复发布", "已恢复发布")
