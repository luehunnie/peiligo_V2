from django.db.models import Exists, Manager, OuterRef, Q
from search.backends import E1IcontainsSearchBackend
from search.services import SEARCHABLE_PAGE_MODELS
from wagtail.search.backends.database.fallback import DatabaseSearchQueryCompiler
from wagtail.search.index import RelatedFields, SearchField

from .content import PENDING_REVISION


class WorkbenchSearchQueryCompiler(DatabaseSearchQueryCompiler):
    def build_single_term_filter(self, term):
        text_match = super().build_single_term_filter(term)
        model = self.queryset.model
        related_match = Q()
        for relation in model.get_search_fields():
            if isinstance(relation, RelatedFields):
                for field in relation.fields:
                    if isinstance(field, SearchField):
                        lookup = f"{relation.field_name}__{field.field_name}__icontains"
                        related_match |= Q(**{lookup: term})
        if related_match:
            text_match |= Q(Exists(model.objects.filter(related_match, pk=OuterRef("pk"))))
        return text_match


class WorkbenchSearchBackend(E1IcontainsSearchBackend):
    query_compiler_class = WorkbenchSearchQueryCompiler


def searchable_text(obj, fields):
    for field in fields:
        if isinstance(field, SearchField):
            value = field.get_value(obj)
            if isinstance(value, list):
                yield from value
            elif value is not None:
                yield value
        elif isinstance(field, RelatedFields):
            related = field.get_value(obj)
            if isinstance(related, Manager):
                for item in related.all():
                    yield from searchable_text(item, field.fields)
            elif related is not None:
                yield from searchable_text(related, field.fields)


def search_content(pages, query):
    terms = query.casefold().split()
    draft_matches = []
    revisions = pages.filter(PENDING_REVISION).select_related(
        "latest_revision", for_specific_subqueries=True
    )
    for page in revisions.specific():
        draft = page.with_content_json(page.latest_revision.content)
        text = [str(value).casefold() for value in searchable_text(draft, page.get_search_fields())]
        if all(any(term in value for value in text) for term in terms):
            draft_matches.append(page.pk)

    matches = Q(pk__in=draft_matches)
    stored_ids = pages.exclude(PENDING_REVISION).order_by().values("pk")
    backend = WorkbenchSearchBackend({})
    for model in SEARCHABLE_PAGE_MODELS:
        stored = model.objects.filter(pk__in=stored_ids)
        results = backend.search(query, stored, order_by_relevance=False)
        matches |= Q(pk__in=results.get_queryset().order_by().values("pk"))
    return pages.filter(matches)
