"""
Answers content node questions through the active search adapter, if there is one.
A question that it cannot answer is redirected to the keyword search.
"""

import logging
from collections import OrderedDict

from django.http import HttpResponseRedirect
from django.urls import reverse
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework.response import Response
from rest_framework.serializers import BooleanField
from rest_framework.serializers import CharField
from rest_framework.serializers import Serializer

from kolibri.core.content.constants import search_levels
from kolibri.core.content.errors import SearchFailedError
from kolibri.core.content.errors import SearchUnavailableError
from kolibri.core.content.hooks import ContentNodeQuestionHook
from kolibri.core.content.hooks import SearchRequest
from kolibri.core.content.models import ContentNode
from kolibri.core.content.utils.cache import get_remote_cache_key
from kolibri.core.content.utils.cache import REMOTE_URL_PARAM
from kolibri.core.content.utils.search import get_available_metadata_labels
from kolibri.core.device.translation import get_language_from_session_or_device
from kolibri.core.mixins import UUIDValidationError
from kolibri.core.mixins import validate_uuids

from .filters import OptionalContentNodePagination
from .filters import search_smart_split

logger = logging.getLogger(__name__)


class _SearchParamsSerializer(Serializer):
    question = CharField(default="", allow_blank=True, trim_whitespace=False)
    elaborate = BooleanField(default=False)


def _can_use_adapter(params):
    return (
        ContentNodeQuestionHook.registered_hook is not None
        and REMOTE_URL_PARAM not in params
        # An answer is a single page, so a cursor means that the list started as a
        # keyword search, and its later pages must stay keyword results.
        and OptionalContentNodePagination.cursor_query_param not in params
        # Without a page size the response is a bare list, with no search_level.
        and params.get(OptionalContentNodePagination.page_size_query_param)
        and search_smart_split(params.get("question", ""))
    )


def get_contentnode_cache_key(request, *args, **kwargs):
    """
    No key, and so no caching, for a question that an adapter could answer. The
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
    language_codes = request.query_params.get("base_languages", "").split(",")
    return SearchRequest(
        text=params["question"],
        candidates=DjangoFilterBackend().filter_queryset(
            request, view.get_queryset(), view
        ),
        language_codes=[code for code in language_codes if code],
        interface_language=get_language_from_session_or_device(request).split("-")[0],
        max_results=view.paginator.get_page_size(request),
        elaborate=params["elaborate"],
    )


def _get_answer(search_request):
    answer = ContentNodeQuestionHook.registered_hook.answer(search_request)
    if answer is None:
        return None
    if answer.level not in (search_levels.VECTOR, search_levels.LM):
        logger.error("Search adapter answered at unknown level %s", answer.level)
        raise SearchFailedError()
    return answer


def _is_uuid(node_id):
    try:
        validate_uuids([node_id])
    except UUIDValidationError:
        return False
    return True


def _build_response(view, answer, search_request):
    # filter_by_uuids matches nothing at all when any one id is malformed
    node_ids = [node_id for node_id in answer.node_ids if _is_uuid(node_id)]
    candidate_ids = set(
        search_request.candidates.filter_by_uuids(node_ids).values_list("id", flat=True)
    )
    ranked_ids = [
        node_id
        for node_id in OrderedDict.fromkeys(node_ids)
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
    response.update(answer.ai_fields)
    return Response(response)


def _redirect_to_keyword_search(request):
    params = request.query_params.copy()
    question = params.pop("question")[-1]
    params.pop("elaborate", None)
    if not search_smart_split(params.get("search", "")):
        params["search"] = question
    return HttpResponseRedirect(
        reverse("kolibri:core:contentnode-list") + "?" + params.urlencode()
    )


def get_adapter_response(view, request):
    """
    :returns: the active adapter's answer to this request, or a redirect to the
        keyword search when it has none. ``None`` when the request is not for an
        adapter.
    """
    if not _can_use_adapter(request.query_params):
        return None
    search_request = _build_search_request(view, request)
    try:
        answer = _get_answer(search_request)
    except SearchUnavailableError:
        # The client already shows an answer, which keyword results must not replace
        if search_request.elaborate:
            raise
        answer = None
    if answer is None:
        return _redirect_to_keyword_search(request)
    return _build_response(view, answer, search_request)
