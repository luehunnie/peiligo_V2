from wagtail.models import Collection

ADMIN_GROUP_NAME = "总管理员"
TECH_GROUP_NAME = "技术维护"
DEPT_GROUP_PREFIX = "dept-"

# 部门组 Django 权限恰一枚：进后台必要条件（矩阵 §3.6；PoC CHECK6 实证
# 部门组权限清单恰为 [wagtailadmin.access_admin]）。
ACCESS_ADMIN_PERMISSION = ("wagtailadmin", "access_admin")

# GPP permission_type 实取 add/change/publish（矩阵 §3.6：不是 edit，
# change 对应 codename change_page）。
PAGE_PERMISSION_TYPES = ("add", "change", "publish")

DEPT_COLLECTION_CODENAMES = (
    ("wagtailimages", "add_image"),
    ("wagtailimages", "change_image"),
    ("wagtailimages", "choose_image"),
    ("wagtaildocs", "add_document"),
    ("wagtaildocs", "change_document"),
    ("wagtaildocs", "choose_document"),
)

ROOT_COLLECTION_CODENAMES = (
    ("wagtailcore", "add_collection"),
    ("wagtailcore", "change_collection"),
    *DEPT_COLLECTION_CODENAMES,
)


def dept_group_name(department) -> str:
    """部门组名（矩阵 §3.2 示例形态 ``dept-<slug>``）。"""
    return f"{DEPT_GROUP_PREFIX}{department.slug}"


def department_media_collections(department):
    # 既有部门组的图片上传权限记录标识初始化时绑定的集合。
    return Collection.objects.filter(
        depth=2,
        group_permissions__group__name=dept_group_name(department),
        group_permissions__permission__content_type__app_label="wagtailimages",
        group_permissions__permission__codename="add_image",
    )


def is_privileged(user) -> bool:
    """删除守卫特权判定：superuser（R3 故障恢复通道，M-G5）或总管理员组成员。

    匿名/未认证一律非特权（fail-closed：守卫只拒绝、从不授权，§3.4）。
    """
    if not getattr(user, "is_authenticated", False):
        return False
    if user.is_superuser:
        return True
    return user.groups.filter(name=ADMIN_GROUP_NAME).exists()
