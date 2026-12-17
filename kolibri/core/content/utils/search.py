import hashlib

from kolibri.core.device.models import ContentCacheKey

try:
    from django.contrib.postgres.aggregates import BitOr
except ImportError:
    BitOr = None

from django.core.exceptions import EmptyResultSet
from django.db import connections
from django.db.models import Aggregate
from django.db.models import Case
from django.db.models import Value
from django.db.models import When
from django.db.models.fields import IntegerField
from le_utils.constants import content_kinds
from le_utils.constants import modalities
from le_utils.constants.labels.accessibility_categories import (
    ACCESSIBILITYCATEGORIESLIST,
)
from le_utils.constants.labels.learning_activities import LEARNINGACTIVITIESLIST
from le_utils.constants.labels.levels import LEVELSLIST
from le_utils.constants.labels.needs import NEEDSLIST
from le_utils.constants.labels.subjects import SUBJECTSLIST

from kolibri.core.content.utils.languages import build_base_language_labels
from kolibri.core.utils.cache import process_cache as cache

metadata_lookup = {
    "learning_activities": LEARNINGACTIVITIESLIST,
    "categories": SUBJECTSLIST,
    "grade_levels": LEVELSLIST,
    "accessibility_labels": ACCESSIBILITYCATEGORIESLIST,
    "learner_needs": NEEDSLIST,
}


empty_labels = {
    "languages": [],
    "base_languages": [],
    "channels": [],
    **{key: [] for key in metadata_lookup},
}


def _build_bitmask_data(labels_by_field):
    bitmasks = {}
    infos_by_field_name = {}
    for key, labels in labels_by_field.items():
        bitmask_lookup = {}
        for i in range(0, len(labels), 64):
            bitmask_field_name = f"{key}_bitmask_{i}"
            infos_by_field_name[bitmask_field_name] = []
            for j, label in enumerate(labels[i : i + 64]):
                info = {
                    "bitmask_field_name": bitmask_field_name,
                    "field_name": key,
                    "bits": 2**j,
                    "label": label,
                }
                bitmask_lookup[label] = info
                infos_by_field_name[bitmask_field_name].append(info)
        bitmasks[key] = bitmask_lookup
    return bitmasks, infos_by_field_name


metadata_bitmasks, bitmask_fieldnames = _build_bitmask_data(metadata_lookup)


def _get_available_languages(base_queryset):
    # Cycle: content.models imports this module.
    from kolibri.core.content.models import Language  # noqa: PLC0415

    langs = Language.objects.filter(
        id__in=base_queryset.exclude(lang=None)
        .values_list("lang_id", flat=True)
        .distinct()
    ).values("id", "lang_name", "lang_code")
    return list(langs)


def _get_available_channels(base_queryset):
    # Cycle: content.models imports this module.
    from kolibri.core.content.models import ChannelMetadata  # noqa: PLC0415

    return list(
        ChannelMetadata.objects.filter(
            id__in=base_queryset.values_list("channel_id", flat=True).distinct()
        ).values("id", "name")
    )


class SQLiteBitwiseORAggregate(Aggregate):
    name = "BitwiseOR"

    def __init__(self, expression, num_bits=None, **extra):
        if not num_bits:
            raise ValueError("num_bits must be a positive integer")
        self.num_bits = num_bits
        super().__init__(expression, output_field=IntegerField(), **extra)

    @property
    def template(self):
        return " + ".join(f"max(%(expressions)s&{2**i})" for i in range(self.num_bits))


def get_available_metadata_labels(  # noqa: C901
    base_queryset, use_deprecated_channels_labels=False
):
    content_cache_key = ContentCacheKey.get_cache_key()
    try:
        cache_key = "search-labels:{}:{}:{}".format(
            content_cache_key,
            hashlib.md5(str(base_queryset.query).encode("utf8")).hexdigest(),
            "with-channels" if use_deprecated_channels_labels else "no-channels",
        )
    except EmptyResultSet:
        return empty_labels
    if cache_key not in cache:
        base_queryset = base_queryset.order_by()
        aggregates = {}
        for field in bitmask_fieldnames:
            field_agg = field + "_agg"
            if connections[base_queryset.db].vendor == "sqlite" or BitOr is None:
                aggregates[field_agg] = SQLiteBitwiseORAggregate(
                    field, num_bits=len(bitmask_fieldnames[field])
                )
            elif connections[base_queryset.db].vendor == "postgresql":
                aggregates[field_agg] = BitOr(field)
        output = {}
        agg = base_queryset.aggregate(**aggregates)
        for field, values in bitmask_fieldnames.items():
            bit_value = agg[field + "_agg"]
            for value in values:
                if value["field_name"] not in output:
                    output[value["field_name"]] = []
                if bit_value is not None and bit_value & value["bits"]:
                    output[value["field_name"]].append(value["label"])
        output["base_languages"] = build_base_language_labels(
            (language["id"], language["lang_code"], language["lang_name"])
            for language in _get_available_languages(
                base_queryset.exclude(kind=content_kinds.TOPIC)
            )
        )
        output["languages"] = [
            {"id": language["id"], "lang_name": language["lang_name"]}
            for language in _get_available_languages(base_queryset)
        ]
        if use_deprecated_channels_labels:
            output["channels"] = _get_available_channels(base_queryset)
        cache.set(cache_key, output, timeout=None)
    return cache.get(cache_key)


def get_all_contentnode_label_metadata():
    # Cycle: content.models imports this module.
    from kolibri.core.content.models import ContentNode  # noqa: PLC0415

    return get_available_metadata_labels(ContentNode.objects.filter(available=True))


def annotate_label_bitmasks(queryset):
    update_statements = {}
    for bitmask_fieldname, label_info in bitmask_fieldnames.items():
        update_statements[bitmask_fieldname] = sum(
            Case(
                When(
                    **{
                        info["field_name"] + "__contains": info["label"],
                        "then": Value(info["bits"]),
                    }
                ),
                default=Value(0),
            )
            for info in label_info
        )
    queryset.update(**update_statements)


def annotate_modality(queryset):
    """Update queryset to annotate `modality` field based on `options.modality`"""
    queryset = queryset.filter(options__contains='"modality":')

    when_statements = [
        When(
            options__contains=f'"modality": "{modality_value}"',
            then=Value(modality_value),
        )
        for modality_value, _ in modalities.choices
    ]

    queryset.update(
        modality=Case(
            *when_statements,
            default=Value(None),
        )
    )
