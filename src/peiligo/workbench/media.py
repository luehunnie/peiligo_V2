from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import register_converter
from django.views.decorators.http import require_http_methods, require_safe
from wagtail.documents import get_document_model
from wagtail.documents.forms import get_document_form
from wagtail.documents.permissions import permission_policy as document_permissions
from wagtail.images import get_image_model
from wagtail.images.forms import get_image_form
from wagtail.images.permissions import permission_policy as image_permissions
from wagtail.log_actions import log

from departments.permissions import department_media_collections

MEDIA_KINDS = {
    "images": ("图片", get_image_model, get_image_form, image_permissions, "wagtailimages"),
    "documents": ("文档", get_document_model, get_document_form, document_permissions, "wagtaildocs"),
}


class MediaKindConverter:
    regex = "images|documents"

    def to_python(self, value):
        return value

    def to_url(self, value):
        return value


register_converter(MediaKindConverter, "media_kind")


def media_queryset(access, kind, action="change"):
    policy = MEDIA_KINDS[kind][3]
    assets = policy.instances_user_has_permission_for(access.user, action)
    if access.department is not None:
        assets = assets.filter(collection__in=department_media_collections(access.department))
    return assets


def upload_collections(access, kind):
    allowed = MEDIA_KINDS[kind][3].collections_user_has_permission_for(access.user, "add")
    return department_media_collections(access.department).filter(pk__in=allowed.values("pk"))


def admin_media_links(user):
    for kind, (label, _, _, policy, namespace) in MEDIA_KINDS.items():
        if policy.user_has_any_permission(user, ["add", "change", "delete"]):
            icon = "image" if kind == "images" else "doc-full"
            yield label, policy, icon, f"{namespace}:index"


@require_safe
def home(request):
    if not request.workbench.is_admin:
        return redirect("workbench:media_list", kind="images")
    return render(
        request,
        "workbench/links.html",
        {
            "page_title": "媒体资源",
            "links": [
                (label, f"管理全站{label}", icon, route)
                for label, _, icon, route in admin_media_links(request.user)
            ],
        },
    )


@require_safe
def list_assets(request, kind):
    label, _, _, _, native_url = MEDIA_KINDS[kind]
    access = request.workbench
    if access.is_admin:
        return redirect(f"{native_url}:index")

    assets = media_queryset(access, kind).order_by("-created_at", "-pk")
    query = request.GET.get("q", "").strip()
    if query:
        assets = assets.filter(title__icontains=query)
    return render(
        request,
        "workbench/media_list.html",
        {
            "page_title": "媒体资源",
            "active_section": "workbench:media",
            "kind": kind,
            "label": label,
            "query": query,
            "assets": Paginator(assets, 20).get_page(request.GET.get("page")),
            "can_add": upload_collections(access, kind).exists(),
        },
    )


def department_media_form(request, kind, pk=None, *, auto_id="id_%s"):
    _, get_model, get_form, *_ = MEDIA_KINDS[kind]
    access = request.workbench
    adding = pk is None
    model = get_model()
    if adding:
        collection = get_object_or_404(upload_collections(access, kind))
        asset = model(collection=collection, uploaded_by_user=access.user)
    else:
        asset = get_object_or_404(media_queryset(access, kind).select_related("collection"), pk=pk)

    submitted = request.method == "POST"
    if submitted and request.POST.get("collection", str(asset.collection_id)) != str(
        asset.collection_id
    ):
        raise PermissionDenied

    form = get_form(model)(
        request.POST if submitted else None,
        request.FILES if submitted else None,
        user=access.user,
        instance=asset,
        auto_id=auto_id,
    )
    # Wagtail's save uses the single allowed collection when the form omits that field.
    form.collections = (asset.collection,)
    fields = {"title", "tags", "default_alt_text", "file"} if adding else {
        "title", "tags", "default_alt_text"
    }
    for field in form.fields.keys() - fields:
        del form.fields[field]
    return form


@require_http_methods(["GET", "POST"])
def edit_asset(request, kind, pk=None):
    label, _, _, _, native_url = MEDIA_KINDS[kind]
    if request.workbench.is_admin:
        if pk is None:
            return redirect(f"{native_url}:add")
        return redirect(f"{native_url}:edit", pk)

    try:
        form = department_media_form(request, kind, pk)
    except PermissionDenied:
        return HttpResponseForbidden()
    if form.is_valid():
        asset = form.save()
        log(asset, "wagtail.create" if pk is None else "wagtail.edit")
        messages.success(request, f"已保存{label}「{asset.title}」")
        return redirect("workbench:media_list", kind=kind)

    return render(
        request,
        "workbench/media_form.html",
        {
            "page_title": f"{'上传' if pk is None else '编辑'}{label}",
            "active_section": "workbench:media",
            "kind": kind,
            "asset": form.instance,
            "form": form,
            "media": form.media,
        },
    )
