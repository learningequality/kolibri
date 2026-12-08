from le_utils.constants.languages import getlang
from le_utils.constants.languages import LANGUAGELIST

# Keep in sync with contentLanguageCodes in packages/kolibri/utils/i18n.js.
_CONTENT_LANGUAGE_CODES = {
    "ff": ("ful", "fuv"),
    "ny": ("nya",),
    "sw": ("swa",),
    "yo": ("yor",),
}


_BASE_CODES_BY_ALIAS = {
    alias: base_code
    for base_code, aliases in _CONTENT_LANGUAGE_CODES.items()
    for alias in aliases
}


# CLDR parentLocales groups, root first, as Babel 2.18 ships them in
# babel.core.get_global("parent_exceptions"): only the groups that contain a
# language in kolibri/locale/language_info.json whose base code is the group
# root's.
_REGION_GROUPS = (
    frozenset(
        (
            "es-419",
            "es-ar",
            "es-bo",
            "es-br",
            "es-bz",
            "es-cl",
            "es-co",
            "es-cr",
            "es-cu",
            "es-do",
            "es-ec",
            "es-gt",
            "es-hn",
            "es-jp",
            "es-mx",
            "es-ni",
            "es-pa",
            "es-pe",
            "es-pr",
            "es-py",
            "es-sv",
            "es-us",
            "es-uy",
            "es-ve",
        )
    ),
    frozenset(
        (
            "pt-pt",
            "pt-ao",
            "pt-ch",
            "pt-cv",
            "pt-fr",
            "pt-gq",
            "pt-gw",
            "pt-lu",
            "pt-mo",
            "pt-mz",
            "pt-st",
            "pt-tl",
        )
    ),
)


_REGION_GROUP_BY_TAG = {tag: group for group in _REGION_GROUPS for tag in group}


# CLDR likelySubtags for the le-utils Chinese tags that name a region but no script.
_SCRIPTED_TAGS = {
    "zh-cn": "zh-hans-cn",
    "zh-tw": "zh-hant-tw",
}


_SCRIPTED_TAG_CODES = tuple(
    (_SCRIPTED_TAGS.get(code, code), code)
    for code in (language.code.lower() for language in LANGUAGELIST)
)


def expand_base_language_codes(base_codes):
    return {
        code
        for base_code in base_codes
        for code in (base_code, *_CONTENT_LANGUAGE_CODES.get(base_code, ()))
    }


def regional_variant_tiers(variant, base_codes):
    exact = variant.lower()
    base_code, _, subtag = exact.partition("-")
    if not subtag or base_code not in expand_base_language_codes(base_codes):
        return []
    extensions = {
        code
        for scripted_tag, code in _SCRIPTED_TAG_CODES
        if scripted_tag.startswith(f"{exact}-")
    }
    same_group = _REGION_GROUP_BY_TAG.get(exact, frozenset()) - {exact}
    return [tags for tags in ({exact}, extensions, same_group) if tags]


def build_base_language_labels(languages):
    names_by_code = {}
    for _, code, name in sorted(languages, key=lambda language: language[0]):
        base_code = _BASE_CODES_BY_ALIAS.get(code, code)
        if not names_by_code.get(base_code):
            names_by_code[base_code] = name

    labels = []
    for code, fallback_name in sorted(names_by_code.items()):
        language = getlang(code)
        name = language.native_name if language else fallback_name or code
        labels.append({"id": code, "lang_name": name})
    return labels
