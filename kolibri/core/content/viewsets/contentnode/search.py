"""
Answers content node searches through the active search adapter, if there is one.
"""

import logging
from collections import OrderedDict

from django_filters.rest_framework import DjangoFilterBackend
from rest_framework.response import Response
from rest_framework.serializers import BooleanField
from rest_framework.serializers import CharField
from rest_framework.serializers import Serializer

from kolibri.core.content.constants import search_levels
from kolibri.core.content.errors import SearchFailedError
from kolibri.core.content.errors import SearchUnavailableError
from kolibri.core.content.hooks import ContentNodeSearchHook
from kolibri.core.content.hooks import SearchRequest
from kolibri.core.content.models import ContentNode
from kolibri.core.content.utils.cache import get_remote_cache_key
from kolibri.core.content.utils.cache import REMOTE_URL_PARAM
from kolibri.core.content.utils.search import get_available_metadata_labels
from kolibri.core.device.translation import get_language_from_session_or_device

from .filters import AI_FIELDS
from .filters import OptionalContentNodePagination
from .filters import search_smart_split

logger = logging.getLogger(__name__)


class _SearchParamsSerializer(Serializer):
    question = CharField(default="", allow_blank=True, trim_whitespace=False)
    search = CharField(default="", allow_blank=True, trim_whitespace=False)
    elaborate = BooleanField(default=False)


def _can_use_adapter(params):
    return (
        ContentNodeSearchHook.registered_hook is not None
        and REMOTE_URL_PARAM not in params
        # An answer is a single page, so only a declined search has a cursor, and
        # its later pages must stay keyword results.
        and OptionalContentNodePagination.cursor_query_param not in params
        # Without a page size the response is a bare list, with no search_level.
        and params.get(OptionalContentNodePagination.page_size_query_param)
        and any(search_smart_split(params.get(p, "")) for p in ("question", "search"))
    )


def get_contentnode_cache_key(request, *args, **kwargs):
    """
    No key, and so no caching, for a search that an adapter could answer. The
    answer depends on state that the URL and the content cache key do not cover,
    such as the interface language and whether the models are available.
    """
    if _can_use_adapter(request.GET):
        return None
    return get_remote_cache_key(request, *args, **kwargs)


def _build_search_request(view, request):
    serializer = _SearchParamsSerializer(data=request.query_params)
    serializer.is_valid(raise_exception=True)
    params = serializer.validated_data
    is_question = bool(search_smart_split(params["question"]))
    language_codes = request.query_params.get("base_languages", "").split(",")
    return SearchRequest(
        text=params["question"] if is_question else params["search"],
        candidates=DjangoFilterBackend().filter_queryset(
            request, view.get_queryset(), view
        ),
        language_codes=[code for code in language_codes if code],
        interface_language=get_language_from_session_or_device(request).split("-")[0],
        max_results=view.paginator.get_page_size(request),
        elaborate=params["elaborate"],
        allow_language_model=is_question,
    )


def _get_answer(search_request):
    answer = ContentNodeSearchHook.registered_hook.search(search_request)
    if answer is None:
        return None
    allowed_levels = [search_levels.VECTOR]
    if search_request.allow_language_model:
        allowed_levels.append(search_levels.LM)
    if answer.level not in allowed_levels:
        logger.error("Search adapter answered at disallowed level %s", answer.level)
        raise SearchFailedError()
    return answer


def _build_response(view, answer, search_request):
    candidate_ids = set(
        search_request.candidates.filter_by_uuids(answer.node_ids).values_list(
            "id", flat=True
        )
    )
    ranked_ids = [
        node_id
        for node_id in OrderedDict.fromkeys(answer.node_ids)
        if node_id in candidate_ids
    ][: search_request.max_results]
    queryset = ContentNode.objects.filter(id__in=ranked_ids)
    nodes = {node["id"]: node for node in view.serialize(queryset)}
    response = OrderedDict(
        [
            ("more", None),
            ("results", [nodes[node_id] for node_id in ranked_ids]),
            ("labels", get_available_metadata_labels(queryset)),
            ("search_level", answer.level),
        ]
    )
    for field in AI_FIELDS:
        value = getattr(answer, field)
        if value is not None:
            response[field] = value
    return Response(response)


def get_adapter_response(view, request):
    """
    :returns: the active adapter's answer to this request as a ``Response``, or
        ``None`` when the keyword search should run
    """
    if not _can_use_adapter(request.query_params):
        return None
    search_request = _build_search_request(view, request)
    try:
        answer = _get_answer(search_request)
    except SearchUnavailableError:
        if search_request.allow_language_model:
            raise
        return None
    if answer is None:
        return None
    return _build_response(view, answer, search_request)
