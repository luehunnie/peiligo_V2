from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from guides.models import GuidePage
from notices.models import ArticlePage, NoticePage
from resources.models import MaterialPage, SoftwareToolPage
from search import services as search_services
from wagtail.admin.panels import FieldPanel
from wagtail.contrib.settings.models import BaseSiteSetting
from wagtail.contrib.settings.registry import register_setting
from wagtail.models import Page


# 五板块冻结清单（IA §2，中文名与 PRD §6 一字不差；slug 为 §4.3 默认值，
# B 阶段可微调并留痕）。旧站 3 个不一致命名的具体字面量见 IA §2（禁复入），
# 此处不重复书写。
SECTIONS = [
    {"title": "校园纪事", "slug": "chronicle"},
    {"title": "校园活动", "slug": "events"},
    {"title": "学习资料", "slug": "materials"},
    {"title": "软件与工具", "slug": "software"},
    {"title": "校园指南", "slug": "guide"},
]


def _active_alert(site_settings, now):
    """紧急提示展示判定（IA §7.1 层 1；CONTENT_MODEL §13.4 同口径）。

    ``alert_text`` 空（含纯空白）＝无提示；起止成对，双空＝不限期，成对
    填写时须 ``起 ≤ now ≤ 止`` 才展示。
    """
    text = (site_settings.alert_text or "").strip()
    if not text:
        return None
    start, end = site_settings.alert_start_at, site_settings.alert_end_at
    if start is not None and end is not None and not (start <= now <= end):
        return None
    return {"text": text}


def _content_summary(specific):
    if isinstance(specific, (NoticePage, ArticlePage, MaterialPage)):
        return (specific.summary or "").strip()
    if isinstance(specific, SoftwareToolPage):
        return (specific.license_note or "").strip()
    if isinstance(specific, GuidePage):
        return (specific.location or "").strip()
    return ""


class HomePage(Page):
    """首页（第 1 层，全站唯一实例；挂载约束 IA §5）。"""

    # M5.1 admin 中文化：后台展示层类型名（列表/新建选择器/历史）。
    class Meta:
        verbose_name = "首页"
        verbose_name_plural = "首页"

    parent_page_types = ["wagtailcore.Page"]  # 仅站点根（Wagtail Root）
    subpage_types = ["home.SectionPage"]  # 仅五个一级板块页

    def get_context(self, request, *args, **kwargs):
        from .display import display_item, home_content

        context = super().get_context(request, *args, **kwargs)
        now = timezone.now()
        sections, queues, overviews = home_content(self, now)
        context["section_entries"] = sections
        context["alert"] = _active_alert(SiteSettings.for_request(request), now)
        context["carousel_items"] = [
            display_item(page, 60) for page in queues[HomeDisplayEntry.Slot.CAROUSEL]
        ]
        context["campus_news"] = [
            display_item(page, 50) for page in queues[HomeDisplayEntry.Slot.CAMPUS_NEWS]
        ]
        context["section_overviews"] = overviews
        return context


class SectionPage(Page):
    """一级板块页（第 2 层，×5，每板块一页；IA §2/§5）。

    类型名为工作名，正式类型清单与命名由 M3.1 终判（IA §5 表头注）。
    """

    # M5.1 admin 中文化：后台展示层类型名（列表/新建选择器/历史）。
    class Meta:
        verbose_name = "板块页"
        verbose_name_plural = "板块页"

    parent_page_types = ["home.HomePage"]  # 仅首页
    subpage_types = ["departments.DepartmentContainerPage"]  # 仅部门容器

    def get_context(self, request, *args, **kwargs):
        """板块列表页（IA §6.2＋§9）：默认列表与筛选态共用同一过滤层。

        默认列表＝本板块内容页（第 4 层叶子，容器不是列表项）按发布时间
        倒序；M3.4 起 q/dept/type/tag 四参数生效（§9.1 板块页生效参数），
        ``?section=`` 一律忽略（板块维度由路径唯一决定）。查询委托
        ``search.services``——CURRENT_DEFAULT_SEARCH 可见性（§21.5＝
        §16.4 live∧¬expired 同谓词）、逐类型入口（§20.0 事实 3）、
        filter-first＋保序（§21.6）与 /search/ 完全同层。Phase 8B 起共享
        分页（search.services.paginate_entries，与 /search/ 同一实现；
        content_entries 键名不变，值＝当前页条目）。
        """
        context = super().get_context(request, *args, **kwargs)
        filters = search_services.resolve_section_filters(request.GET, self)
        entries = search_services.search_pages(filters)
        page_obj, page_links = search_services.paginate_entries(entries, request.GET.get("page"))
        context["content_entries"] = page_obj.object_list
        context["total_entries"] = page_obj.paginator.count
        context["page_obj"] = page_obj
        context["page_links"] = page_links
        stripped = request.GET.copy()
        stripped.pop("page", None)
        context["querystring"] = stripped.urlencode()
        context["search_filters"] = filters
        context["filter_active"] = filters.filter_active
        return context


def _featured_default_end():
    # 旧推荐位迁移引用此字段默认值。
    return timezone.now() + timedelta(days=30)


class HomeDisplayEntry(models.Model):
    class Slot(models.TextChoices):
        CAROUSEL = "carousel", "首页轮播"
        CAMPUS_NEWS = "campus_news", "校园快讯"

    class Removal(models.TextChoices):
        CAPACITY = "capacity", "队列已满，自动下架"
        MANUAL = "manual", "提前下架"
        UNPUBLISHED = "unpublished", "内容已撤下或归档"
        EXPIRED = "expired", "内容已过期"
        UNAVAILABLE = "unavailable", "内容不可公开访问"
        LEGACY = "legacy", "旧展示位记录"

    slot = models.CharField(max_length=16, choices=Slot.choices)
    page = models.ForeignKey("wagtailcore.Page", null=True, on_delete=models.SET_NULL)
    title = models.CharField(max_length=255)
    joined_at = models.DateTimeField(default=timezone.now)
    position = models.PositiveIntegerField(default=0)
    expires_at = models.DateTimeField(null=True, blank=True)
    removed_at = models.DateTimeField(null=True, blank=True)
    removal_reason = models.CharField(max_length=16, choices=Removal.choices, blank=True)
    legacy = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ("position", "-pk")
        constraints = [
            models.UniqueConstraint(
                fields=("slot", "page"),
                condition=models.Q(removed_at__isnull=True),
                name="home_one_open_entry_per_slot_and_page",
            ),
        ]


@register_setting
class SiteSettings(BaseSiteSetting):
    """站点设置单例（CONTENT_MODEL §13.4；ADR-0005 #14）。

    编辑权限收归总管理员侧（ADR-0004 决策 3 的账号分组与 ADR-0005 替代
    方案 3 遗留要求，权限矩阵 M4.3 落实）。前台消费按区渲染（IA §7.1 层 1
    等）；正式消费切换在 B 阶段前台任务中落实，本模型先落字段与校验。
    """

    alert_text = models.TextField(
        "紧急提示文案", blank=True, help_text="空＝无提示不展示（首页层 1，IA §7.1）"
    )
    alert_start_at = models.DateTimeField("紧急提示起", null=True, blank=True)
    alert_end_at = models.DateTimeField("紧急提示止", null=True, blank=True)
    feedback_email = models.EmailField(
        "统一反馈邮箱",
        help_text="每页反馈链接（自动带内容标题与页面地址）与指南投稿邮箱同源单值",
    )
    redirect_notice_text = models.TextField(
        "跳转页声明文案",
        blank=True,
        help_text="空＝仅渲染 §11.4 四要素结构化信息（域名/来源/时间/变化声明）",
    )

    panels = [
        FieldPanel("alert_text"),
        FieldPanel("alert_start_at"),
        FieldPanel("alert_end_at"),
        FieldPanel("feedback_email"),
        FieldPanel("redirect_notice_text"),
    ]

    def clean(self):
        super().clean()
        # §13.4：提示起止与止同时填/同时空，且止 ≥ 起。
        start, end = self.alert_start_at, self.alert_end_at
        if (start is None) != (end is None):
            raise ValidationError("紧急提示起止时间必须同时填写或同时留空（CONTENT_MODEL §13.4）")
        if start is not None and end < start:
            raise ValidationError({"alert_end_at": ["紧急提示止不得早于起（CONTENT_MODEL §13.4）"]})
