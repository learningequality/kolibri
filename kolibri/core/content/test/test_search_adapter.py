from urllib.parse import parse_qs
from urllib.parse import urlsplit

from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse
from django.utils.translation import LANGUAGE_SESSION_KEY
from le_utils.constants import content_kinds
from parameterized import parameterized
from rest_framework.test import APITestCase

from kolibri.core.auth.test.helpers import clear_process_cache
from kolibri.core.auth.test.helpers import provision_device
from kolibri.core.content.constants import search_levels
from kolibri.core.content.errors import SearchBusyError
from kolibri.core.content.errors import SearchFailedError
from kolibri.core.content.hooks import ContentNodeQuestionHook
from kolibri.core.content.hooks import SearchAnswer
from kolibri.core.content.models import ContentNode
from kolibri.core.content.models import Language
from kolibri.core.content.utils.cache import REMOTE_ETAG_CACHE_KEY
from kolibri.core.content.utils.search import annotate_label_bitmasks
from kolibri.core.content.viewsets.contentnode.filters import (
    OptionalContentNodePagination,
)
from kolibri.core.device.models import ContentCacheKey
from kolibri.core.device.utils import set_device_settings
from kolibri.plugins.hooks import HookSingleInstanceError
from kolibri.plugins.hooks import register_hook

AI_FIELDS = {
    "summary": "Use **c2**.",
    "suggested_filters": [{"key": "categories", "value": "abc"}],
    "explore_groups": [{"query": "c2", "count": 4, "results": [{"id": "x"}]}],
    "related_questions": ["What is c2?"],
    "similar_topics": ["c1"],
}

# The test settings use a dummy cache, which would hide a cached search response.
REAL_CACHES = {
    name: {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": f"test_search_adapter_{name}",
    }
    for name in ("default", "process_cache")
}


def _register_adapter(name="FakeAdapter"):
    """
    Register an adapter that returns, or raises, its ``outcome``, and keeps the
    requests it received.
    """

    class FakeAdapter(ContentNodeQuestionHook):
        def __init__(self):
            self.outcome = None
            self.received = []

        def answer(self, search_request):
            self.received.append(search_request)
            if isinstance(self.outcome, Exception):
                raise self.outcome
            return self.outcome

    FakeAdapter.__name__ = name
    FakeAdapter.__module__ = "test.kolibri_plugin"
    Hook = register_hook(FakeAdapter)
    Hook.add_hook_to_registries()
    return Hook


class SearchAdapterTestCase(APITestCase):
    fixtures = ("content_test.json",)
    databases = "__all__"

    @classmethod
    def setUpTestData(cls):
        provision_device()
        # Every title in the fixture's c2 branch matches the keyword search "c2"
        cls.matches = list(
            ContentNode.objects.filter(available=True, title__contains="c2").order_by(
                "lft", "id"
            )
        )
        cls.match_ids = [node.id for node in cls.matches]

    def setUp(self):
        self.url = reverse("kolibri:core:contentnode-list")
        Hook = _register_adapter()
        self.addCleanup(Hook.remove_hook_from_registries)
        # The tests that set the device language leave it in the process cache
        self.addCleanup(clear_process_cache)
        self.adapter = Hook()
        # Reversed, so that tree order can never pass for the adapter's order
        self.ranked_ids = self.match_ids[::-1]

    def _answer(self, level=search_levels.LM, node_ids=None, **fields):
        self.adapter.outcome = SearchAnswer(
            level=level, node_ids=node_ids or self.ranked_ids, **fields
        )

    def _get(self, **params):
        return self.client.get(self.url, {"max_results": 25, **params})

    def _result_ids(self, response):
        return [node["id"] for node in response.data["results"]]

    def _received(self):
        self.assertEqual(len(self.adapter.received), 1)
        return self.adapter.received[0]

    def _assert_keyword_response(self, response, expected_ids):
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["search_level"], "keyword")
        self.assertEqual(self._result_ids(response), expected_ids)

    def test_second_adapter_rejected(self):
        with self.assertRaises(HookSingleInstanceError):
            _register_adapter("OtherAdapter")

    def _assert_redirect(self, response, **expected_params):
        self.assertEqual(response.status_code, 302)
        # Relative, so that it also works behind a proxy
        location = urlsplit(response["Location"])
        self.assertEqual((location.scheme, location.netloc), ("", ""))
        self.assertEqual(location.path, self.url)
        self.assertEqual(
            parse_qs(location.query),
            {name: [value] for name, value in expected_params.items()},
        )

    # Answers

    def test_question_answer(self):
        self._answer(**AI_FIELDS)
        response = self._get(question="c2")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self._result_ids(response), self.ranked_ids)
        self.assertEqual(response.data["search_level"], "lm")
        self.assertIsNone(response.data["more"])
        for field, value in AI_FIELDS.items():
            self.assertEqual(response.data[field], value)

    def test_unreturned_ai_fields_absent(self):
        self._answer(summary="Only this", related_questions=[])
        response = self._get(question="c2")
        self.assertEqual(
            set(response.data),
            {
                "more",
                "results",
                "labels",
                "search_level",
                "summary",
                "related_questions",
            },
        )

    def test_answer_limited_to_max_results(self):
        self._answer()
        response = self._get(question="c2", max_results=2)
        self.assertEqual(self._result_ids(response), self.ranked_ids[:2])
        self.assertIsNone(response.data["more"])

    def test_answer_keeps_only_candidates(self):
        hidden, *visible = self.ranked_ids
        ContentNode.objects.filter(id=hidden).update(coach_content=True)
        self._answer(node_ids=[hidden, visible[0], visible[0], visible[1]])
        response = self._get(
            question="c2", include_coach_content="false", max_results=2
        )
        self.assertEqual(self._result_ids(response), visible[:2])

    def test_answer_drops_only_malformed_ids(self):
        first, second = self.ranked_ids[:2]
        self._answer(node_ids=[first, "", "not-an-id", None, second])
        response = self._get(question="c2")
        self.assertEqual(self._result_ids(response), [first, second])

    def test_answer_with_no_results(self):
        self.adapter.outcome = SearchAnswer(level=search_levels.LM, node_ids=[])
        response = self._get(question="c2")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["results"], [])
        self.assertEqual(response.data["search_level"], "lm")

    def test_answer_labels_come_from_ranked_resources(self):
        spanish = Language.objects.create(id="es-MX", lang_code="es")
        french = Language.objects.create(id="fr", lang_code="fr")
        resources = ContentNode.objects.filter(id__in=self.match_ids).exclude(
            kind=content_kinds.TOPIC
        )
        ranked, unranked = resources[:2]
        ContentNode.objects.filter(id=ranked.id).update(lang=spanish)
        ContentNode.objects.filter(id=unranked.id).update(lang=french)
        annotate_label_bitmasks(ContentNode.objects.all())
        self._answer(node_ids=[ranked.id])
        response = self._get(question="c2")
        self.assertEqual(
            [label["id"] for label in response.data["labels"]["base_languages"]],
            ["es"],
        )

    def test_question_answered_at_vector_level(self):
        self._answer(level=search_levels.VECTOR)
        response = self._get(question="c2")
        self.assertEqual(self._result_ids(response), self.ranked_ids)
        self.assertEqual(response.data["search_level"], "vector")

    def test_question_answered_when_search_also_sent(self):
        self._answer()
        response = self._get(question="videos about c2", search="c2")
        self.assertEqual(response.data["search_level"], "lm")
        self.assertEqual(self._received().text, "videos about c2")

    # Redirects to the keyword search

    @parameterized.expand(
        [
            ("declined", None),
            ("busy", SearchBusyError()),
            ("failed", SearchFailedError()),
            ("unknown_level", SearchAnswer(level="keyword", node_ids=[])),
        ]
    )
    def test_unanswered_question_redirects_to_search(self, _, outcome):
        self.adapter.outcome = outcome
        response = self._get(question="c2")
        self._assert_redirect(response, search="c2", max_results="25")
        self.assertEqual(len(self.adapter.received), 1)

    def test_redirect_keeps_other_parameters(self):
        folder_id = ContentNode.objects.get(title="c2").id
        response = self._get(
            question="¿Qué es c2 & c3?",
            base_languages="es,sw",
            descendant_of=folder_id,
            kind="content",
            elaborate="false",
        )
        self._assert_redirect(
            response,
            search="¿Qué es c2 & c3?",
            base_languages="es,sw",
            descendant_of=folder_id,
            kind="content",
            max_results="25",
        )

    @parameterized.expand(["https://example.com", "//example.com", "c2\r\nX-Test: 1"])
    def test_redirect_stays_on_this_server(self, question):
        response = self._get(question=question)
        self._assert_redirect(response, search=question, max_results="25")

    def test_redirect_keeps_search_value(self):
        response = self._get(question="nothing matches this", search="c2")
        self._assert_redirect(response, search="c2", max_results="25")

    def test_redirect_replaces_search_value_with_no_terms(self):
        response = self._get(question="c2", search=" ")
        self._assert_redirect(response, search="c2", max_results="25")

    def test_followed_redirect_is_a_paged_keyword_search(self):
        response = self.client.get(
            self.url, {"question": "c2", "max_results": 2}, follow=True
        )
        self._assert_keyword_response(response, self.match_ids[:2])
        # An adapter that becomes able to answer must not take over a list that
        # started as a keyword search.
        self._answer()
        next_page = self.client.get(self.url, response.data["more"])
        self._assert_keyword_response(next_page, self.match_ids[2:4])
        self.assertEqual(len(self.adapter.received), 1)

    # Elaborate

    def test_elaborate_answer(self):
        self._answer(**AI_FIELDS)
        response = self._get(question="c2", elaborate="true")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self._result_ids(response), self.ranked_ids)
        self.assertEqual(response.data["search_level"], "lm")
        for field, value in AI_FIELDS.items():
            self.assertEqual(response.data[field], value)

    @parameterized.expand(
        [("busy", SearchBusyError()), ("failed", SearchFailedError())]
    )
    def test_unavailable_elaborate_is_an_error(self, _, error):
        self.adapter.outcome = error
        response = self._get(question="c2", elaborate="true")
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("results", response.data)

    def test_declined_elaborate_redirects(self):
        response = self._get(question="c2", elaborate="true")
        self._assert_redirect(response, search="c2", max_results="25")

    def test_unexpected_adapter_error_is_not_hidden(self):
        self.adapter.outcome = RuntimeError("adapter bug")
        with self.assertRaisesMessage(RuntimeError, "adapter bug"):
            self._get(question="c2")

    # Requests that never reach the adapter

    @parameterized.expand(["search", "keywords"])
    def test_keyword_search_skips_adapter(self, param):
        self._answer()
        self._assert_keyword_response(self._get(**{param: "c2"}), self.match_ids)
        self.assertEqual(self.adapter.received, [])

    def test_public_endpoint_skips_adapter(self):
        self._answer()
        for param in ("question", "search"):
            response = self.client.get(
                reverse("kolibri:core:publiccontentnode-list"),
                {param: "c2", "max_results": 25},
            )
            self._assert_keyword_response(response, self.match_ids)
        self.assertEqual(self.adapter.received, [])

    def test_other_requests_skip_adapter(self):
        self._answer()
        for params in (
            {"max_results": 25},
            {"max_results": 25, "question": ""},
            {"max_results": 25, "question": "  "},
            {"max_results": 25, "question": "!?,"},
            # Unpaginated responses are a bare list, with no room for an answer
            {"question": "c2"},
            {"question": "c2", "max_results": ""},
        ):
            with self.subTest(params=params):
                response = self.client.get(self.url, params)
                self.assertEqual(response.status_code, 200)
        self.assertEqual(self.adapter.received, [])

    # Inputs

    def test_adapter_inputs(self):
        self._get(question="  What is c2? ", max_results=7, elaborate="true")
        received = self._received()
        self.assertEqual(received.text, "  What is c2? ")
        self.assertEqual(received.max_results, 7)
        self.assertIs(received.elaborate, True)
        self.assertEqual(received.language_codes, [])

    def test_elaborate_defaults_to_false(self):
        self._get(question="c2")
        self.assertIs(self._received().elaborate, False)

    def test_candidates_match_filters_but_not_text(self):
        spanish = Language.objects.create(id="es-MX", lang_code="es")
        swahili = Language.objects.create(id="sw", lang_code="sw")
        french = Language.objects.create(id="fr", lang_code="fr")
        folder = ContentNode.objects.get(title="c2")
        outside = ContentNode.objects.get(title="c1")
        in_folder = list(
            folder.get_descendants()
            .filter(available=True)
            .exclude(kind=content_kinds.TOPIC)
            .order_by("lft")[:3]
        )
        for node, language in (
            (in_folder[0], spanish),
            (in_folder[1], swahili),
            (in_folder[2], french),
            (outside, spanish),
        ):
            ContentNode.objects.filter(id=node.id).update(lang=language)
        self._get(
            question="matches no title",
            base_languages="es,sw",
            descendant_of=folder.id,
            kind="content",
        )
        received = self._received()
        self.assertEqual(received.language_codes, ["es", "sw"])
        self.assertEqual(
            {node.id for node in received.candidates},
            {in_folder[0].id, in_folder[1].id},
        )

    def test_interface_language_from_session(self):
        set_device_settings(language_id="fr-fr")
        session = self.client.session
        session[LANGUAGE_SESSION_KEY] = "es-419"
        session.save()
        self._get(question="c2")
        self.assertEqual(self._received().interface_language, "es")

    def test_interface_language_defaults_to_device_language(self):
        set_device_settings(language_id="fr-fr")
        self._get(question="c2")
        self.assertEqual(self._received().interface_language, "fr")

    # Schema

    def test_schema_lists_optional_ai_fields(self):
        schema = OptionalContentNodePagination().get_paginated_response_schema({})
        self.assertLessEqual(set(AI_FIELDS), set(schema["properties"]))
        self.assertFalse(set(AI_FIELDS) & set(schema.get("required", [])))

    def test_schema_covers_every_field_an_answer_can_add(self):
        self._answer(**AI_FIELDS)
        self.assertEqual(
            set(AI_FIELDS), set(SearchAnswer._fields) - {"level", "node_ids"}
        )
        schema = OptionalContentNodePagination().get_paginated_response_schema({})
        self.assertEqual(set(self._get(question="c2").data), set(schema["properties"]))


@override_settings(CACHES=REAL_CACHES)
class SearchAdapterCacheTestCase(APITestCase):
    fixtures = ("content_test.json",)

    @classmethod
    def setUpTestData(cls):
        provision_device()

    def setUp(self):
        ContentCacheKey.update_cache_key()
        self.url = reverse("kolibri:core:contentnode-list")

    def _get(self, param, **headers):
        return self.client.get(self.url, {param: "c2", "max_results": 25}, **headers)

    def _add_match(self):
        # Leaves the content cache key alone, so only a fresh search can see it
        ContentNode.objects.filter(title="c1").update(title="c2 new")

    def _register(self):
        Hook = _register_adapter()
        self.addCleanup(Hook.remove_hook_from_registries)
        return Hook()

    @parameterized.expand([("declined", None), ("busy", SearchBusyError())])
    def test_redirect_is_not_reused_once_adapter_answers(self, _, outcome):
        adapter = self._register()
        adapter.outcome = outcome
        redirect = self._get("question")
        self.assertEqual(redirect.status_code, 302)
        self.assertIn("no-store", redirect["Cache-Control"])
        self.assertFalse(redirect.has_header("ETag"))
        adapter.outcome = SearchAnswer(level=search_levels.VECTOR, node_ids=[])
        response = self._get("question")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["search_level"], "vector")

    def test_keyword_search_stays_cached_without_adapter(self):
        first = self._get("question")
        self._add_match()
        second = self._get("question")
        self.assertTrue(first.has_header("ETag"))
        self.assertEqual(len(second.data["results"]), len(first.data["results"]))

    def test_question_for_another_device_stays_cached_with_adapter(self):
        self._register()
        baseurl = "http://127.0.0.1:1"
        cache.set(REMOTE_ETAG_CACHE_KEY.format(baseurl), "remote-key")
        # Nothing listens at that address, so only the cache key can answer
        response = self.client.get(
            self.url,
            {"question": "c2", "max_results": 25, "baseurl": baseurl},
            HTTP_IF_NONE_MATCH='"remote-key"',
        )
        self.assertEqual(response.status_code, 304)

    @parameterized.expand(["search", "keywords"])
    def test_keyword_search_stays_cached_with_adapter(self, param):
        self._register()
        first = self._get(param)
        self._add_match()
        second = self._get(param)
        self.assertTrue(first.has_header("ETag"))
        self.assertEqual(len(second.data["results"]), len(first.data["results"]))
