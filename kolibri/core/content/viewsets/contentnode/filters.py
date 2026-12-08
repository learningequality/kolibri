import re
from collections import defaultdict
from collections import OrderedDict

from django.db.models import BigIntegerField
from django.db.models import Case
from django.db.models import Exists
from django.db.models import ExpressionWrapper
from django.db.models import F
from django.db.models import OuterRef
from django.db.models import Q
from django.db.models import Value
from django.db.models import When
from django.db.models.functions import Lower
from django.utils.text import smart_split
from django.utils.text import unescape_string_literal
from django_filters.rest_framework import BaseInFilter
from django_filters.rest_framework import BooleanFilter
from django_filters.rest_framework import CharFilter
from django_filters.rest_framework import ChoiceFilter
from django_filters.rest_framework import FilterSet
from django_filters.rest_framework import NumberFilter
from django_filters.rest_framework import UUIDFilter
from le_utils.constants import content_kinds
from le_utils.constants import modalities
from rest_framework import filters
from rest_framework.response import Response
from rest_framework.serializers import CharField

from kolibri.core.content import models
from kolibri.core.content.constants import search_levels
from kolibri.core.content.models import ContentNode
from kolibri.core.content.utils.cache import get_course_ids
from kolibri.core.content.utils.languages import expand_base_language_codes
from kolibri.core.content.utils.languages import regional_variant_tiers
from kolibri.core.content.utils.search import get_available_metadata_labels
from kolibri.core.content.utils.stopwords import stopwords_set
from kolibri.core.utils.pagination import ValuesViewsetCursorPagination


class UUIDInFilter(BaseInFilter, UUIDFilter):
    pass


class CharInFilter(BaseInFilter, CharFilter):
    pass


class ChoiceInFilter(BaseInFilter, ChoiceFilter):
    pass


contentnode_filter_fields = [
    "parent",
    "parent__isnull",
    "modality",
    "prerequisite_for",
    "has_prerequisite",
    "related",
    "exclude_content_ids",
    "ids",
    "content_id",
    "channel_id",
    "kind",
    "include_coach_content",
    "kind_in",
    "contains_quiz",
    "grade_levels",
    "learning_activities",
    "accessibility_labels",
    "categories",
    "learner_needs",
    "channels",
    "languages",
    "base_languages",
    "language_variant",
    "tree_id",
    "lft__gt",
    "rght__lt",
    "exclude_course_ancestry",
]


def language_variant_id_tiers(variant, base_codes):
    tiers = regional_variant_tiers(variant, base_codes)
    ids_by_tag = defaultdict(list)
    for language_id, tag in (
        models.Language.objects.annotate(_lower_id=Lower("id"))
        .filter(_lower_id__in=set().union(*tiers))
        .values_list("id", "_lower_id")
    ):
        ids_by_tag[tag].append(language_id)
    id_tiers = ([i for tag in tags for i in ids_by_tag[tag]] for tags in tiers)
    return [language_ids for language_ids in id_tiers if language_ids]


class ContentNodeFilter(FilterSet):
    ids = UUIDInFilter(method="filter_ids")
    kind = ChoiceFilter(
        method="filter_kind",
        choices=(*content_kinds.choices, ("content", "Resource")),
    )
    exclude_content_ids = CharFilter(method="filter_exclude_content_ids")
    kind_in = CharFilter(method="filter_kind_in")
    parent = UUIDFilter("parent")
    parent__isnull = BooleanFilter(field_name="parent", lookup_expr="isnull")
    include_coach_content = BooleanFilter(method="filter_include_coach_content")
    contains_quiz = BooleanFilter(method="filter_contains_quiz")
    grade_levels = CharFilter(method="bitmask_contains_and")
    learning_activities = CharFilter(method="bitmask_contains_and")
    accessibility_labels = CharFilter(method="bitmask_contains_and")
    categories = CharFilter(method="bitmask_contains_and")
    learner_needs = CharFilter(method="bitmask_contains_and")
    channels = UUIDInFilter(field_name="channel_id")
    languages = CharInFilter(field_name="lang_id")
    base_languages = CharInFilter(method="filter_base_languages")
    language_variant = CharFilter(method="filter_language_variant")
    lft__gt = NumberFilter(field_name="lft", lookup_expr="gt")
    rght__lt = NumberFilter(field_name="rght", lookup_expr="lt")
    authors = CharFilter(method="filter_by_authors")
    tags = CharFilter(method="filter_by_tags")
    descendant_of = UUIDFilter(method="filter_descendant_of")
    exclude_modalities = ChoiceInFilter(
        field_name="modality", choices=modalities.choices, exclude=True
    )
    exclude_course_ancestry = BooleanFilter(method="filter_exclude_course_ancestry")

    class Meta:
        model = models.ContentNode
        fields = contentnode_filter_fields

    def filter_exclude_course_ancestry(self, queryset, name, value):
        """
        Exclude any resources that are descended from a Course.
        :param queryset: ContentNode queryset to filter
        :param name: filter field name
        :param value: boolean indicating whether to apply the exclusion
        :return: filtered queryset excluding course descendants if value is True
        """
        if not value:
            return queryset
        has_course_ancestor = ContentNode.objects.filter(
            id__in=get_course_ids(),
            lft__lt=OuterRef("lft"),
            rght__gt=OuterRef("rght"),
            tree_id=OuterRef("tree_id"),
        )
        return queryset.exclude(Exists(has_course_ancestor))

    def filter_ids(self, queryset, name, value):
        return queryset.filter_by_uuids(value)

    def filter_by_authors(self, queryset, name, value):
        """
        Show content filtered by author

        :param queryset: all content nodes for this channel
        :param value: an array of authors to filter by
        :return: content nodes that match the authors
        """
        authors = value.split(",")
        return queryset.filter(author__in=authors).order_by("lft")

    def filter_by_tags(self, queryset, name, value):
        """
        Show content filtered by tag

        :param queryset: all content nodes for this channel
        :param value: an array of tags to filter by
        :return: content nodes that match the tags
        """
        tags = value.split(",")
        return queryset.filter(tags__tag_name__in=tags).order_by("lft").distinct()

    def filter_descendant_of(self, queryset, name, value):
        """
        Show content that is descendant of the given node

        :param queryset: all content nodes for this channel
        :param value: the root node to filter descendant of
        :return: all descendants content
        """
        try:
            node = models.ContentNode.objects.values("lft", "rght", "tree_id").get(
                pk=value
            )
        except (models.ContentNode.DoesNotExist, ValueError):
            return queryset.none()
        return queryset.filter(
            lft__gt=node["lft"], rght__lt=node["rght"], tree_id=node["tree_id"]
        )

    def filter_kind(self, queryset, name, value):
        """
        Show only content of a given kind.

        :param queryset: all content nodes for this channel
        :param value: 'content' for everything except topics, or one of the content kind constants
        :return: content nodes of the given kind
        """
        if value == "content":
            return queryset.exclude(kind=content_kinds.TOPIC).order_by("lft")
        return queryset.filter(kind=value).order_by("lft")

    def filter_kind_in(self, queryset, name, value):
        """
        Show only content of given kinds.

        :param queryset: all content nodes for this channel
        :param value: A list of content node kinds
        :return: content nodes of the given kinds
        """
        kinds = value.split(",")
        return queryset.filter(kind__in=kinds).order_by("lft")

    def filter_exclude_content_ids(self, queryset, name, value):
        if not value:
            return queryset
        return queryset.exclude_by_content_ids(value.split(","))

    def filter_include_coach_content(self, queryset, name, value):
        if value:
            return queryset
        return queryset.filter(coach_content=False)

    def _visible_descendants(self):
        descendants = ContentNode.objects.filter(
            available=True,
            tree_id=OuterRef("tree_id"),
            lft__gte=OuterRef("lft"),
            lft__lt=OuterRef("rght"),
        )
        if self.form.cleaned_data.get("include_coach_content") is False:
            descendants = descendants.filter(coach_content=False)
        return descendants

    def _in_languages(self, language_ids):
        descendants = (
            self._visible_descendants()
            .filter(lang_id__in=language_ids)
            .exclude(kind=content_kinds.TOPIC)
        )
        topic = Q(kind=content_kinds.TOPIC)
        return (topic & Q(Exists(descendants))) | (~topic & Q(lang_id__in=language_ids))

    def filter_base_languages(self, queryset, name, value):
        language_ids = models.Language.objects.filter(
            lang_code__in=expand_base_language_codes(value)
        ).values("id")
        return queryset.filter(self._in_languages(language_ids))

    def filter_language_variant(self, queryset, name, value):
        tiers = language_variant_id_tiers(
            value, self.form.cleaned_data.get("base_languages") or ()
        )
        if not tiers:
            return queryset
        # The cursor paginator pages on a single field, so fold (tier, lft) into one
        # integer: lft stays below 2**31, so each tier occupies its own range.
        rank = Case(
            *(
                When(
                    self._in_languages(language_ids),
                    then=Value(tier * 2**31),
                )
                for tier, language_ids in enumerate(tiers)
            ),
            default=Value(len(tiers) * 2**31),
        )
        return queryset.alias(
            _variant_lft=ExpressionWrapper(
                F("lft") + rank, output_field=BigIntegerField()
            )
        )

    def filter_contains_quiz(self, queryset, name, value):
        if value:
            # A correlated descendant subquery, not get_ancestors() over the
            # quizzes: the latter made this filter unusably slow (#13267).
            quiz_descendants = self._visible_descendants().filter(
                modality=modalities.QUIZ
            )
            return queryset.alias(_has_quiz=Exists(quiz_descendants)).filter(
                _has_quiz=True
            )
        return queryset

    def bitmask_contains_and(self, queryset, name, value):
        return queryset.has_all_labels(name, value.split(","))


def search_smart_split(search_terms):
    """
    Returns sanitized search terms as a list.
    Vendored and modified from https://github.com/encode/django-rest-framework/blob/main/rest_framework/filters.py#L23
    to add splitting by more punctuation types.
    """
    split_terms = []
    for term in smart_split(search_terms):
        # trim commas to avoid bad matching for quoted phrases
        term = term.strip(",")
        if term.startswith(('"', "'")) and term[0] == term[-1]:
            # quoted phrases are kept together without any other split
            split_terms.append(unescape_string_literal(term))
        else:
            # non-quoted tokens are split by ?.,!;, keeping only non-empty ones
            for sub_term in re.split("[?.,!;:]", term):
                if sub_term:
                    split_terms.append(sub_term.strip())
    return split_terms


class ContentNodeSearchFilter(filters.SearchFilter):
    search_param = "search"

    def get_search_fields(self, view, request):
        return ["title", "description"]

    def is_search(self, request):
        return bool(self.get_search_terms(request))

    def get_cleaned_search_value(self, request):
        value = request.query_params.get(
            self.search_param,
            request.query_params.get(
                "question", request.query_params.get("keywords", "")
            ),
        )
        field = CharField(trim_whitespace=False, allow_blank=True)
        return field.run_validation(value)

    def get_search_terms(self, request):
        """
        Search terms are set by a ?search=... query parameter,
        and may be whitespace delimited.
        For backwards compatibility, we also allow the question and keywords
        parameters, but search will take precedence.
        """
        cleaned_value = self.get_cleaned_search_value(request)
        split_terms = search_smart_split(cleaned_value)
        critical_terms = [w for w in split_terms if w not in stopwords_set]
        return critical_terms if critical_terms else split_terms


class OptionalPagination(ValuesViewsetCursorPagination):
    ordering = ("lft", "id")
    page_size_query_param = "max_results"

    def get_ordering(self, request, queryset, view):
        ordering = super().get_ordering(request, queryset, view)
        if ordering[0] == "lft" and "_variant_lft" in queryset.query.annotations:
            return ("variant_lft", *ordering[1:])
        return ordering

    def paginate_queryset(self, queryset, request, view=None):
        ordered = queryset
        if "_variant_lft" in queryset.query.annotations:
            ordered = queryset.annotate(variant_lft=F("_variant_lft"))
        page = super().paginate_queryset(ordered, request, view=view)
        # get_available_metadata_labels keys its cache on str(queryset.query),
        # which the variant_lft annotation would change.
        self.queryset = queryset
        return page


class OptionalContentNodePagination(OptionalPagination):
    # Local search no longer offers a channel filter, so the channels label set
    # is dead weight here (#12842).
    use_deprecated_channels_labels = False

    def get_paginated_response(self, data):
        response = OrderedDict(
            [
                ("more", self.get_more()),
                ("results", data),
                (
                    "labels",
                    get_available_metadata_labels(
                        self.queryset, self.use_deprecated_channels_labels
                    ),
                ),
            ]
        )
        if ContentNodeSearchFilter().is_search(self.request):
            response["search_level"] = search_levels.KEYWORD
        return Response(response)

    def get_paginated_response_schema(self, schema):
        return {
            "type": "object",
            "properties": {
                "more": {
                    "type": "object",
                    "nullable": True,
                    "example": {
                        "cursor": "asdadshjashjadh",
                    },
                },
                "results": schema,
                "labels": {
                    "type": "object",
                    "example": {"accessibility_labels": ["id1", "id2"]},
                },
                "search_level": {
                    "type": "string",
                    "enum": [
                        search_levels.KEYWORD,
                        search_levels.VECTOR,
                        search_levels.LM,
                    ],
                    "description": (
                        "Present only when search, question, or keywords filters the results."
                    ),
                },
            },
        }


class PublicContentNodePagination(OptionalContentNodePagination):
    # 0.17.x peers browsing this device remotely still offer that filter, so the
    # public endpoint must keep emitting the labels (#12842).
    use_deprecated_channels_labels = True
