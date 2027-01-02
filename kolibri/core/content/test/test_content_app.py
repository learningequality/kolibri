"""
To run this test, type this in command line <kolibri manage test -- kolibri.core.content>
"""

import datetime
import re
import time
import unittest
import uuid
from base64 import urlsafe_b64decode
from collections import Counter
from typing import ClassVar
from unittest import mock

import pytz
from django.apps import apps
from django.conf import settings
from django.core.cache import cache
from django.db import connection
from django.test import LiveServerTestCase
from django.test import override_settings
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from le_utils.constants import content_kinds
from le_utils.constants import library as library_constants
from le_utils.constants import modalities
from rest_framework import status

from kolibri.core import error_constants
from kolibri.core.auth.models import Classroom
from kolibri.core.auth.models import Facility
from kolibri.core.auth.models import FacilityUser
from kolibri.core.auth.models import LearnerGroup
from kolibri.core.auth.test.helpers import create_superuser
from kolibri.core.auth.test.helpers import KolibriAPITestCase as APITestCase
from kolibri.core.auth.test.helpers import provision_device
from kolibri.core.bookmarks.models import Bookmark
from kolibri.core.content import models as content
from kolibri.core.content.test.helpers import CHANNEL_METADATA_FIELDS
from kolibri.core.content.test.helpers import ChannelBuilder
from kolibri.core.content.utils.annotation import calculate_included_languages
from kolibri.core.content.utils.paths import get_v2_channel_lookup_url
from kolibri.core.content.utils.search import get_available_metadata_labels
from kolibri.core.content.viewsets.channel_metadata import ChannelMetadataFilter
from kolibri.core.content.viewsets.contentnode.base import ContentNodeViewset
from kolibri.core.content.viewsets.contentnode.filters import ContentNodeFilter
from kolibri.core.content.viewsets.contentnode.tree import NUM_CHILDREN
from kolibri.core.device.models import ContentCacheKey
from kolibri.core.device.models import DevicePermissions
from kolibri.core.device.models import DeviceSettings
from kolibri.core.discovery.models import NetworkLocation
from kolibri.core.discovery.utils.network.client import NetworkClient
from kolibri.core.discovery.utils.network.errors import NetworkLocationConnectionFailure
from kolibri.core.discovery.utils.network.errors import NetworkLocationResponseFailure
from kolibri.core.discovery.utils.network.errors import NetworkLocationResponseTimeout
from kolibri.core.lessons.models import Lesson
from kolibri.core.lessons.models import LessonAssignment
from kolibri.core.logger.models import AttemptLog
from kolibri.core.logger.models import ContentSessionLog
from kolibri.core.logger.models import ContentSummaryLog
from kolibri.core.logger.models import MasteryLog
from kolibri.core.upgrade import run_upgrades
from kolibri.core.utils.cache import process_cache
from kolibri.core.utils.test.helpers import encode_cursor
from kolibri.utils.tests.helpers import override_option
from kolibri.utils.time_utils import local_now

DUMMY_PASSWORD = "password"


def follow_more(test, url, max_pages, **params):
    ids = []
    for _ in range(max_pages):
        response = test.client.get(url, data=params)
        test.assertEqual(response.status_code, 200)
        ids.extend(node["id"] for node in response.data["results"])
        params = response.data["more"]
        if params is None:
            return ids
    raise test.failureException(f"more did not end within {max_pages} pages")


class ContentNodeTestBase:
    """
    Basecase for content metadata methods
    """

    databases = "__all__"

    def test_get_prerequisites_for(self):
        """
        test the directional characteristic of prerequisite relationship
        """

        c1 = content.ContentNode.objects.get(title="c1")
        root = content.ContentNode.objects.get(title="root")
        # if root is the prerequisite of c1
        expected_output = content.ContentNode.objects.filter(title__in=["root"])
        actual_output = content.ContentNode.objects.filter(prerequisite_for=c1)
        self.assertEqual(set(expected_output), set(actual_output))
        # then c1 should not be the prerequisite of root
        unexpected_output = content.ContentNode.objects.filter(title__in=["c1"])
        actual_output = content.ContentNode.objects.filter(prerequisite_for=root)
        self.assertNotEqual(set(actual_output), set(unexpected_output))

    def test_get_has_prerequisites(self):
        """
        test the directional characteristic of prerequisite relationship
        """

        c1 = content.ContentNode.objects.get(title="c1")
        root = content.ContentNode.objects.get(title="root")
        # if root is the prerequisite of c1
        expected_output = content.ContentNode.objects.filter(title__in=["c1"])
        actual_output = content.ContentNode.objects.filter(has_prerequisite=root)
        self.assertEqual(set(expected_output), set(actual_output))
        # then c1 should not be the prerequisite of root
        unexpected_output = content.ContentNode.objects.filter(title__in=["root"])
        actual_output = content.ContentNode.objects.filter(has_prerequisite=c1)
        self.assertNotEqual(set(actual_output), set(unexpected_output))

    def test_get_all_related(self):
        """
        test the nondirectional characteristic of related relationship
        """

        c1 = content.ContentNode.objects.get(title="c1")
        c2 = content.ContentNode.objects.get(title="c2")
        # if c1 is related to c2
        expected_output = content.ContentNode.objects.filter(title__in=["c2"])
        actual_output = content.ContentNode.objects.filter(related=c1)
        self.assertEqual(set(expected_output), set(actual_output))
        # then c2 should be related to c1
        expected_output = content.ContentNode.objects.filter(title__in=["c1"])
        actual_output = content.ContentNode.objects.filter(related=c2)
        self.assertEqual(set(expected_output), set(actual_output))

    def test_descendants_of_kind(self):
        p = content.ContentNode.objects.get(title="root")
        expected_output = content.ContentNode.objects.filter(title__in=["c1"])
        actual_output = p.get_descendants(include_self=False).filter(
            kind=content_kinds.VIDEO
        )
        self.assertEqual(set(expected_output), set(actual_output))

    def test_get_top_level_topics(self):
        p = content.ContentNode.objects.get(title="root")
        expected_output = content.ContentNode.objects.filter(
            parent=p, kind=content_kinds.TOPIC
        )
        actual_output = (
            content.ContentNode.objects.get(title="root")
            .get_children()
            .filter(kind=content_kinds.TOPIC)
        )
        self.assertEqual(set(expected_output), set(actual_output))

    def test_tag_str(self):
        # test for ContentTag __str__
        p = content.ContentTag.objects.get(tag_name="tag_2")
        self.assertEqual(str(p), "tag_2")

    def test_lang_str(self):
        # test for Language __str__
        p = content.Language.objects.get(lang_code="en")
        self.assertEqual(str(p), "English-Test")

    def test_channelmetadata_str(self):
        # test for ChannelMetadata __str__
        p = content.ChannelMetadata.objects.get(name="testing")
        self.assertEqual(str(p), "testing")

    def test_tags(self):
        root_tag_count = content.ContentNode.objects.get(title="root").tags.count()
        self.assertEqual(root_tag_count, 3)

        c1_tag_count = content.ContentNode.objects.get(title="c1").tags.count()
        self.assertEqual(c1_tag_count, 1)

        c2_tag_count = content.ContentNode.objects.get(title="c2").tags.count()
        self.assertEqual(c2_tag_count, 1)

        c2c1_tag_count = content.ContentNode.objects.get(title="c2c1").tags.count()
        self.assertEqual(c2c1_tag_count, 0)

    def test_local_files(self):
        self.assertTrue(
            content.LocalFile.objects.filter(
                id="9f9438fe6b0d42dd8e913d7d04cfb2b2"
            ).exists()
        )
        self.assertTrue(
            content.LocalFile.objects.filter(
                id="725257a0570044acbd59f8cf6a68b2be"
            ).exists()
        )
        self.assertTrue(
            content.LocalFile.objects.filter(
                id="e00699f859624e0f875ac6fe1e13d648"
            ).exists()
        )
        self.assertTrue(
            content.LocalFile.objects.filter(
                id="4c30dc7619f74f97ae2ccd4fffd09bf2"
            ).exists()
        )
        self.assertTrue(
            content.LocalFile.objects.filter(
                id="8ad3fffedf144cba9492e16daec1e39a"
            ).exists()
        )

    def test_delete_tree(self):
        channel = content.ChannelMetadata.objects.first()
        channel_id = channel.id
        channel.delete_content_tree_and_files()
        self.assertFalse(
            content.ContentNode.objects.filter(channel_id=channel_id).exists()
        )
        self.assertFalse(content.File.objects.all().exists())


class ContentNodeQuerysetTestCase(TestCase):
    fixtures: ClassVar[list] = ["content_test.json"]
    the_channel_id = "6199dde695db4ee4ab392222d5af1e5c"

    @classmethod
    def setUpTestData(cls):
        provision_device()
        cls.facility = Facility.objects.create(name="facility")
        cls.admin = FacilityUser.objects.create(username="admin", facility=cls.facility)
        cls.admin.set_password(DUMMY_PASSWORD)
        cls.admin.save()
        cls.facility.add_admin(cls.admin)

    def test_filter_uuid(self):
        content_ids = content.ContentNode.objects.values_list("id", flat=True)
        self.assertEqual(
            content.ContentNode.objects.filter_by_uuids(content_ids).count(),
            len(content_ids),
        )

    def test_filter_uuid_bad_uuid(self):
        content_ids = list(content.ContentNode.objects.values_list("id", flat=True))
        content_ids[0] = '7d1bOR"1"="1"d08e29c36115f1af3da99'
        self.assertEqual(
            content.ContentNode.objects.filter_by_uuids(content_ids).count(), 0
        )


kind_activity_map = {
    content_kinds.EXERCISE: "practice",
    content_kinds.VIDEO: "watch",
    content_kinds.AUDIO: "listen",
    content_kinds.DOCUMENT: "read",
    content_kinds.HTML5: "explore",
}


def infer_learning_activity(kind):
    activity = kind_activity_map.get(kind)
    if activity:
        return [activity]
    return []


class PeerBaseLanguageLabelsTestCase(TestCase):
    def test_backfills_older_peer_labels(self):
        labels = {
            "languages": [
                {"id": "es-MX", "lang_name": "Spanish (Mexico)"},
                {"id": "es-419", "lang_name": "Spanish (Latin America)"},
                {"id": "fuv", "lang_name": "Nigerian Fulfulde"},
                {"id": "qaa-ZZ", "lang_name": "Later name"},
                {"id": "qaa-AA", "lang_name": "First name"},
                {"id": "qab"},
            ]
        }
        data = ContentNodeViewset().update_data(
            {"more": None, "results": [], "labels": labels}, "http://peer"
        )
        self.assertEqual(
            data["labels"].get("base_languages"),
            [
                {"id": "es", "lang_name": "Español"},
                {"id": "ff", "lang_name": "Fulfulde, Pulaar, Pular"},
                {"id": "qaa", "lang_name": "First name"},
                {"id": "qab", "lang_name": "qab"},
            ],
        )

    def test_preserves_peer_base_language_labels(self):
        labels = {
            "languages": [{"id": "es-MX", "lang_name": "Spanish (Mexico)"}],
            "base_languages": [{"id": "ff", "lang_name": "Fulfulde, Pulaar, Pular"}],
        }
        data = ContentNodeViewset().update_data(
            {"more": None, "results": [], "labels": labels}, "http://peer"
        )
        self.assertEqual(
            data["labels"]["base_languages"],
            [{"id": "ff", "lang_name": "Fulfulde, Pulaar, Pular"}],
        )

    def test_bare_list_passes_through(self):
        self.assertEqual(ContentNodeViewset().update_data([], "http://peer"), [])

    def test_backfills_null_peer_languages_as_empty(self):
        data = ContentNodeViewset().update_data(
            {"more": None, "results": [], "labels": {"languages": None}},
            "http://peer",
        )
        self.assertEqual(data["labels"], {"languages": None, "base_languages": []})


class ContentNodeAPIBase:
    fixtures: ClassVar[list] = ["content_test.json"]
    the_channel_id = "6199dde695db4ee4ab392222d5af1e5c"
    baseurl = None

    @classmethod
    def setUpTestData(cls):
        provision_device()
        cls.facility = Facility.objects.create(name="facility")
        cls.admin = FacilityUser.objects.create(username="admin", facility=cls.facility)
        cls.admin.set_password(DUMMY_PASSWORD)
        cls.admin.save()
        cls.facility.add_admin(cls.admin)

    def setUp(self):
        self.client_cache = {}

    def _get(self, *args, **kwargs):
        return self.client.get(*args, **kwargs)

    def _cached_get(self, path, *args, **kwargs):
        cached_resp = self.client_cache.get(path)
        if cached_resp:
            self.assertTrue(cached_resp.has_header("ETag"))
            kwargs["HTTP_IF_NONE_MATCH"] = cached_resp["ETag"]
        resp = self.client.get(path, *args, **kwargs)
        if resp.status_code == 200:
            if resp.has_header("ETag"):
                self.client_cache[path] = resp
            else:
                self.client_cache.pop(path, None)
        return resp

    def map_language(self, lang):
        if lang:
            return {
                f: getattr(lang, f)
                for f in [
                    "id",
                    "lang_code",
                    "lang_subcode",
                    "lang_name",
                    "lang_direction",
                ]
            }
        return None

    def _assert_node(self, actual, expected, with_admin_imported=True):
        assessmentmetadata = (
            expected.assessmentmetadata.all()
            .values(
                "assessment_item_ids",
                "number_of_assessments",
                "mastery_model",
                "randomize",
                "is_manipulable",
                "contentnode",
            )
            .first()
        )
        thumbnail = None
        files = []
        for f in expected.files.all():
            file = {}
            for field in [
                "id",
                "priority",
                "preset",
                "supplementary",
                "thumbnail",
            ]:
                file[field] = getattr(f, field)
            file["checksum"] = f.local_file_id
            for field in [
                "available",
                "file_size",
                "extension",
            ]:
                file[field] = getattr(f.local_file, field)
            file["lang"] = self.map_language(f.lang)
            file["storage_url"] = f.get_storage_url()
            if self.baseurl and file["storage_url"]:
                file["storage_url"] += f"?baseurl={self.baseurl}"
            files.append(file)
            if f.thumbnail:
                thumbnail = f.get_storage_url()
                if self.baseurl and thumbnail:
                    thumbnail += f"?baseurl={self.baseurl}"
        files = sorted(files, key=lambda x: x["id"])
        actual["files"] = sorted(actual["files"], key=lambda x: x["id"])
        actual["tags"] = sorted(actual["tags"])
        expected_data = {
            "id": expected.id,
            "available": expected.available,
            "author": expected.author,
            "channel_id": expected.channel_id,
            "coach_content": expected.coach_content,
            "content_id": expected.content_id,
            "description": expected.description,
            "duration": expected.duration,
            "learning_activities": (
                expected.learning_activities.split(",")
                if expected.learning_activities
                else []
            ),
            "learner_needs": (
                expected.learner_needs.split(",") if expected.learner_needs else []
            ),
            "grade_levels": (
                expected.grade_levels.split(",") if expected.grade_levels else []
            ),
            "resource_types": (
                expected.resource_types.split(",") if expected.resource_types else []
            ),
            "accessibility_labels": (
                expected.accessibility_labels.split(",")
                if expected.accessibility_labels
                else []
            ),
            "categories": (
                expected.categories.split(",") if expected.categories else []
            ),
            "kind": expected.kind,
            "lang": self.map_language(expected.lang),
            "license_description": expected.license_description,
            "license_name": expected.license_name,
            "license_owner": expected.license_owner,
            "num_coach_contents": expected.num_coach_contents,
            "on_device_resources": expected.on_device_resources,
            "options": expected.options,
            "parent": expected.parent_id,
            "sort_order": expected.sort_order,
            "title": expected.title,
            "lft": expected.lft,
            "rght": expected.rght,
            "tree_id": expected.tree_id,
            "ancestors": [],
            # ContentTag has no ordering, so neither does the rendered list.
            "tags": sorted(expected.tags.all().values_list("tag_name", flat=True)),
            "thumbnail": thumbnail,
            "assessmentmetadata": assessmentmetadata,
            "is_leaf": expected.kind != "topic",
            "files": files,
            "modality": expected.modality,
        }
        if with_admin_imported:
            expected_data["admin_imported"] = bool(expected.admin_imported)
        self.assertEqual(actual, expected_data)

    def _assert_nodes(self, data, nodes, with_admin_imported=True):
        for actual, expected in zip(
            sorted(data, key=lambda x: x["id"]), sorted(nodes, key=lambda x: x.id)
        ):
            self._assert_node(actual, expected, with_admin_imported=with_admin_imported)

    def test_contentnode_list(self):
        root = content.ContentNode.objects.get(title="root")
        nodes = root.get_descendants(include_self=True).filter(available=True)
        expected_output = len(nodes)
        response = self._get(reverse("kolibri:core:contentnode-list"))
        self.assertEqual(len(response.data), expected_output)
        self._assert_nodes(response.data, nodes)

    def _assert_paginated_search_levels(self, get, url):
        for params in (
            {"search": "fractions"},
            {"question": "fractions"},
            {"keywords": "fractions"},
        ):
            with self.subTest(params=params):
                response = get(url, data={"max_results": 5, **params})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.data.get("search_level"), "keyword")
        for params in (
            {},
            {"search": ""},
            {"search": "   "},
            {"search": "!?,"},
        ):
            with self.subTest(params=params):
                response = get(url, data={"max_results": 5, **params})
                self.assertEqual(response.status_code, 200)
                self.assertNotIn("search_level", response.data)

    def test_contentnode_paginated_search_levels(self):
        self._assert_paginated_search_levels(
            self._get, reverse("kolibri:core:contentnode-list")
        )

    def test_contentnode_base_language_labels(self):
        spanish = content.Language.objects.create(id="es-MX", lang_code="es")
        french = content.Language.objects.create(id="fr", lang_code="fr")
        content.ContentNode.objects.filter(title="c1").update(lang=spanish)
        content.ContentNode.objects.filter(title="c2c2").update(lang=french)
        response = self._get(
            reverse("kolibri:core:contentnode-list"),
            data={"search": "c1", "max_results": 5},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data["labels"]["base_languages"],
            [{"id": "es", "lang_name": "Español"}],
        )

    def test_contentnode_channel_metadata_label_absent_in_internal_api(self):
        response = self._get(
            reverse("kolibri:core:contentnode-list"), data={"max_results": 5}
        )
        self.assertEqual(response.status_code, 200)
        if not self.baseurl:
            self.assertNotIn("channels", response.data.get("labels"))
        else:
            self.assertIn("channels", response.data.get("labels"))

    def test_contentnode_channel_metadata_label_present_in_public_api(self):
        response = self._get(
            reverse("kolibri:core:publiccontentnode-list"), data={"max_results": 5}
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("channels", response.data.get("labels"))

    def test_contentnode_etag(self):
        root = content.ContentNode.objects.get(title="root")
        nodes = root.get_descendants(include_self=True).filter(available=True)
        expected_len = len(nodes)
        url = reverse("kolibri:core:contentnode-list")

        # A new response should be received with no cached response.
        self.assertNotIn(url, self.client_cache)
        cache_key = str(ContentCacheKey.get_cache_key())
        expected_etag = f'"{cache_key}"'
        response = self._cached_get(url)
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("HTTP_IF_NONE_MATCH", response.request)
        self.assertEqual(len(response.data), expected_len)
        self.assertEqual(response.headers["ETag"], expected_etag)
        self.assertIn(url, self.client_cache)
        cached_response = self.client_cache[url]
        self.assertEqual(len(cached_response.data), expected_len)

        # 304 Not Modified should be returned when the content cache key
        # ETag hasn't changed.
        response = self._cached_get(url)
        self.assertEqual(response.status_code, 304)
        self.assertIn("HTTP_IF_NONE_MATCH", response.request)
        self.assertEqual(response.request["HTTP_IF_NONE_MATCH"], expected_etag)
        self.assertEqual(response.content, b"")
        self.assertEqual(response.headers["ETag"], f'"{cache_key}"')

        # Update the content cache key to get a new response.
        time.sleep(0.01)
        ContentCacheKey.update_cache_key()
        cache_key = str(ContentCacheKey.get_cache_key())
        old_expected_etag = expected_etag
        expected_etag = f'"{cache_key}"'
        response = self._cached_get(url)
        self.assertEqual(response.status_code, 200)
        self.assertIn("HTTP_IF_NONE_MATCH", response.request)
        self.assertEqual(response.request["HTTP_IF_NONE_MATCH"], old_expected_etag)
        self.assertEqual(len(response.data), expected_len)
        self.assertEqual(response.headers["ETag"], f'"{cache_key}"')
        old_cached_response = cached_response
        cached_response = self.client_cache[url]
        self.assertEqual(len(cached_response.data), expected_len)
        self.assertNotEqual(cached_response, old_cached_response)

        # 304 Not Modified should be returned again since the content
        # cache key hasn't changed.
        response = self._cached_get(url)
        self.assertEqual(response.status_code, 304)
        self.assertIn("HTTP_IF_NONE_MATCH", response.request)
        self.assertEqual(response.request["HTTP_IF_NONE_MATCH"], expected_etag)
        self.assertEqual(response.content, b"")
        self.assertEqual(response.headers["ETag"], f'"{cache_key}"')

    def _recurse_and_assert(
        self, data, nodes, recursion_depth=0, with_admin_imported=True
    ):
        recursion_depths = []
        nodes_by_id = {n.id: n for n in nodes}
        for actual in data:
            expected = nodes_by_id[actual["id"]]
            children = actual.pop("children", None)
            self._assert_node(actual, expected, with_admin_imported=with_admin_imported)
            if children:
                child_nodes = content.ContentNode.objects.filter(
                    available=True, parent=expected
                ).order_by("lft")
                if children["more"] is None:
                    self.assertEqual(len(child_nodes), len(children["results"]))
                else:
                    self.assertGreater(len(child_nodes), len(children["results"]))
                    self.assertEqual(children["more"]["id"], expected.id)
                    self.assertEqual(
                        children["more"]["params"]["next__gt"], child_nodes[11].rght
                    )
                    self.assertEqual(
                        children["more"]["params"]["depth"], 2 - recursion_depth
                    )
                    if self.baseurl:
                        self.assertEqual(
                            children["more"]["params"]["baseurl"], self.baseurl
                        )
                recursion_depths.append(
                    self._recurse_and_assert(
                        children["results"],
                        child_nodes,
                        recursion_depth=recursion_depth + 1,
                        with_admin_imported=with_admin_imported,
                    )
                )
        return recursion_depth if not recursion_depths else max(recursion_depths)

    def test_contentnode_tree(self):
        root = content.ContentNode.objects.get(title="root")
        response = self._get(
            reverse("kolibri:core:contentnode_tree-detail", kwargs={"pk": root.id})
        )
        self._recurse_and_assert([response.data], [root])

    def test_contentnode_tree_filtered_queryset_node(self):
        root = content.ContentNode.objects.get(title="root")
        response = self.client.get(
            reverse("kolibri:core:contentnode_tree-detail", kwargs={"pk": root.id})
            + f"?parent={uuid.uuid4().hex}"
        )
        self.assertEqual(response.status_code, 404)

    def test_contentnode_tree_none_pk(self):
        response = self.client.get("/api/content/contentnode_tree/")
        self.assertEqual(response.status_code, 404)

    def test_contentnode_tree_bad_pk(self):
        response = self.client.get(
            reverse(
                "kolibri:core:contentnode_tree-detail",
                kwargs={"pk": "this is not UUID"},
            )
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["error"], "Invalid UUID format.")

    @unittest.skipIf(
        settings.DATABASES["default"]["ENGINE"] == "django.db.backends.postgresql",
        "Skipping postgres as not as vulnerable to large queries and large insertions are less performant",
    )
    def test_contentnode_tree_long(self):
        # One past a page triggers the "more" marker at both root and child levels.
        builder = ChannelBuilder(levels=2, num_children=NUM_CHILDREN + 1)
        builder.insert_into_default_db()
        content.ContentNode.objects.all().update(available=True)
        root = content.ContentNode.objects.get(id=builder.root_node["id"])
        response = self._get(
            reverse("kolibri:core:contentnode_tree-detail", kwargs={"pk": root.id})
        )
        self._recurse_and_assert([response.data], [root])

    def test_contentnode_tree_depth_1(self):
        root = content.ContentNode.objects.get(title="root")
        response = self._get(
            reverse("kolibri:core:contentnode_tree-detail", kwargs={"pk": root.id}),
            data={"depth": 1},
        )
        self._recurse_and_assert([response.data], [root])

    @unittest.skipIf(
        settings.DATABASES["default"]["ENGINE"] == "django.db.backends.postgresql",
        "Skipping postgres as not as vulnerable to large queries and large insertions are less performant",
    )
    def test_contentnode_tree_next__gt(self):
        # A page plus a partial second page, so paging past the first returns
        # the remainder with no further "more" marker.
        remainder = 5
        builder = ChannelBuilder(levels=2, num_children=NUM_CHILDREN + remainder)
        builder.insert_into_default_db()
        content.ContentNode.objects.all().update(available=True)
        root = content.ContentNode.objects.get(id=builder.root_node["id"])
        next__gt = content.ContentNode.objects.filter(parent=root)[
            NUM_CHILDREN - 1
        ].rght
        response = self._get(
            reverse("kolibri:core:contentnode_tree-detail", kwargs={"pk": root.id}),
            data={"next__gt": next__gt},
        )
        self.assertEqual(len(response.data["children"]["results"]), remainder)
        self.assertIsNone(response.data["children"]["more"])
        first_node = content.ContentNode.objects.filter(parent=root)[NUM_CHILDREN]
        self._recurse_and_assert(
            [response.data["children"]["results"][0]], [first_node], recursion_depth=1
        )

    @unittest.skipIf(
        settings.DATABASES["default"]["ENGINE"] == "django.db.backends.postgresql",
        "Skipping postgres as not as vulnerable to large queries and large insertions are less performant",
    )
    def test_contentnode_tree_more(self):
        # A page plus a partial second page, so following the "more" marker
        # returns the remainder with no further marker.
        remainder = 5
        builder = ChannelBuilder(levels=2, num_children=NUM_CHILDREN + remainder)
        builder.insert_into_default_db()
        content.ContentNode.objects.all().update(available=True)
        root = content.ContentNode.objects.get(id=builder.root_node["id"])
        response = self._get(
            reverse("kolibri:core:contentnode_tree-detail", kwargs={"pk": root.id})
        )
        first_child = response.data["children"]["results"][0]
        self.assertEqual(first_child["children"]["more"]["params"]["depth"], 1)
        nested_page_response = self._get(
            reverse(
                "kolibri:core:contentnode_tree-detail",
                kwargs={"pk": first_child["children"]["more"]["id"]},
            ),
            data=first_child["children"]["more"]["params"],
        )
        self.assertEqual(
            len(nested_page_response.data["children"]["results"]), remainder
        )
        self.assertIsNone(nested_page_response.data["children"]["more"])

    def test_contentnode_tree_singleton_path(self):
        builder = ChannelBuilder(levels=5, num_children=1)
        builder.insert_into_default_db()
        content.ContentNode.objects.all().update(available=True)
        root = content.ContentNode.objects.get(id=builder.root_node["id"])
        response = self._get(
            reverse("kolibri:core:contentnode_tree-detail", kwargs={"pk": root.id})
        )
        max_depth = self._recurse_and_assert([response.data], [root])
        # Should recurse all the way down the tree through a total of 6 levels
        # including the root.
        self.assertEqual(max_depth, 6)

    def test_contentnode_tree_singleton_child(self):
        builder = ChannelBuilder(levels=5, num_children=2)
        builder.insert_into_default_db()
        content.ContentNode.objects.all().update(available=True)
        root = content.ContentNode.objects.get(id=builder.root_node["id"])
        first_child = root.children.first()
        first_child.available = False
        first_child.save()
        response = self._get(
            reverse("kolibri:core:contentnode_tree-detail", kwargs={"pk": root.id})
        )
        max_depth = self._recurse_and_assert([response.data], [root])
        # Should recurse an extra level to find multiple descendants under the first grandchild.
        self.assertEqual(max_depth, 3)

    def test_contentnode_tree_singleton_grandchild(self):
        builder = ChannelBuilder(levels=5, num_children=2)
        builder.insert_into_default_db()
        content.ContentNode.objects.all().update(available=True)
        root = content.ContentNode.objects.get(id=builder.root_node["id"])
        first_grandchild = root.children.first().children.first()
        first_grandchild.available = False
        first_grandchild.save()
        response = self._get(
            reverse("kolibri:core:contentnode_tree-detail", kwargs={"pk": root.id})
        )
        max_depth = self._recurse_and_assert([response.data], [root])
        # Should recurse an extra level to find multiple descendants under the first child.
        self.assertEqual(max_depth, 3)


class ContentNodeGranularAPITestCase(APITestCase):
    fixtures: ClassVar[list] = ["content_test.json"]

    databases = "__all__"

    maxDiff = None

    @classmethod
    def setUpTestData(cls):
        provision_device()
        cls.facility = Facility.objects.create(name="facility")
        cls.admin = FacilityUser.objects.create(username="admin", facility=cls.facility)
        cls.admin.set_password(DUMMY_PASSWORD)
        cls.admin.save()
        cls.facility.add_admin(cls.admin)
        cls.content_manager = FacilityUser.objects.create(
            username="content_manager", facility=cls.facility
        )
        cls.content_manager.set_password(DUMMY_PASSWORD)
        cls.content_manager.save()
        DevicePermissions.objects.create(
            user=cls.content_manager, can_manage_content=True
        )

    def setUp(self):
        self.client.login(
            username=self.content_manager.username, password=DUMMY_PASSWORD
        )

    def _granular_url(self):
        root_id = content.ContentNode.objects.get(title="root").id
        return reverse(
            "kolibri:core:contentnode_granular-detail", kwargs={"pk": root_id}
        )

    @mock.patch(
        "kolibri.core.content.viewsets.contentnode.granular.get_channel_stats_from_studio"
    )
    def test_contentnode_granular_anonymous_forbidden(self, stats_mock):
        stats_mock.return_value = {}
        self.client.logout()
        response = self.client.get(self._granular_url())
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        stats_mock.assert_not_called()

    @mock.patch(
        "kolibri.core.content.viewsets.contentnode.granular.get_channel_stats_from_studio"
    )
    def test_contentnode_granular_facility_admin_forbidden(self, stats_mock):
        stats_mock.return_value = {}
        self.client.logout()
        self.client.login(username=self.admin.username, password=DUMMY_PASSWORD)
        response = self.client.get(self._granular_url())
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        stats_mock.assert_not_called()

    @mock.patch(
        "kolibri.core.content.viewsets.contentnode.granular.get_channel_stats_from_studio"
    )
    def test_contentnode_granular_network_import(self, stats_mock):
        c1 = content.ContentNode.objects.get(title="root")
        c1_id = c1.id
        c2_id = content.ContentNode.objects.get(title="c1").id
        c3_id = content.ContentNode.objects.get(title="c2").id
        content.ContentNode.objects.all().update(available=False)
        stats = {
            c1_id: {
                "total_resources": 2,
                "coach_content": False,
                "num_coach_contents": 0,
            },
            c2_id: {
                "total_resources": 1,
                "coach_content": False,
                "num_coach_contents": 0,
            },
            c3_id: {
                "total_resources": 1,
                "coach_content": False,
                "num_coach_contents": 0,
            },
        }
        stats_mock.return_value = stats
        response = self.client.get(
            reverse("kolibri:core:contentnode_granular-detail", kwargs={"pk": c1_id})
        )

        self.assertEqual(
            response.data,
            {
                "id": c1_id,
                "title": "root",
                "kind": "topic",
                "modality": None,
                "is_leaf": False,
                "available": False,
                "total_resources": 2,
                "on_device_resources": 0,
                "coach_content": False,
                "importable": True,
                "num_coach_contents": 0,
                "new_resource": False,
                "num_new_resources": 0,
                "updated_resource": False,
                "ancestors": list(c1.get_ancestors().values("id", "title")),
                "children": [
                    {
                        "id": c2_id,
                        "title": "c1",
                        "kind": "video",
                        "modality": None,
                        "is_leaf": True,
                        "available": False,
                        "total_resources": 1,
                        "on_device_resources": 0,
                        "importable": True,
                        "coach_content": False,
                        "num_coach_contents": 0,
                        "new_resource": False,
                        "num_new_resources": 0,
                        "updated_resource": False,
                    },
                    {
                        "id": c3_id,
                        "title": "c2",
                        "kind": "topic",
                        "modality": None,
                        "is_leaf": False,
                        "available": False,
                        "total_resources": 1,
                        "on_device_resources": 0,
                        "importable": True,
                        "coach_content": False,
                        "num_coach_contents": 0,
                        "new_resource": False,
                        "num_new_resources": 0,
                        "updated_resource": False,
                    },
                ],
            },
        )

    @mock.patch(
        "kolibri.core.content.viewsets.contentnode.granular.get_channel_stats_from_disk"
    )
    def test_contentnode_granular_local_import(self, stats_mock):
        content.LocalFile.objects.update(available=False)
        content.ContentNode.objects.update(available=False)

        c1 = content.ContentNode.objects.get(title="root")
        c1_id = c1.id
        c2_id = content.ContentNode.objects.get(title="c1").id
        c3_id = content.ContentNode.objects.get(title="c2").id

        stats = {
            c1_id: {
                "total_resources": 1,
                "coach_content": False,
                "num_coach_contents": 0,
            },
            c3_id: {
                "total_resources": 1,
                "coach_content": False,
                "num_coach_contents": 0,
            },
        }
        stats_mock.return_value = stats

        response = self.client.get(
            reverse("kolibri:core:contentnode_granular-detail", kwargs={"pk": c1_id}),
            {"importing_from_drive_id": "123"},
        )
        self.assertEqual(
            response.data,
            {
                "id": c1_id,
                "title": "root",
                "kind": "topic",
                "modality": None,
                "is_leaf": False,
                "available": False,
                "total_resources": 1,
                "on_device_resources": 0,
                "importable": True,
                "coach_content": False,
                "num_coach_contents": 0,
                "new_resource": False,
                "num_new_resources": 0,
                "updated_resource": False,
                "ancestors": list(c1.get_ancestors().values("id", "title")),
                "children": [
                    {
                        "id": c2_id,
                        "title": "c1",
                        "kind": "video",
                        "modality": None,
                        "is_leaf": True,
                        "available": False,
                        "total_resources": 0,
                        "on_device_resources": 0,
                        "importable": False,
                        "coach_content": False,
                        "num_coach_contents": 0,
                        "new_resource": False,
                        "num_new_resources": 0,
                        "updated_resource": False,
                    },
                    {
                        "id": c3_id,
                        "title": "c2",
                        "kind": "topic",
                        "modality": None,
                        "is_leaf": False,
                        "available": False,
                        "total_resources": 1,
                        "on_device_resources": 0,
                        "importable": True,
                        "coach_content": False,
                        "num_coach_contents": 0,
                        "new_resource": False,
                        "num_new_resources": 0,
                        "updated_resource": False,
                    },
                ],
            },
        )

    @mock.patch(
        "kolibri.core.content.viewsets.contentnode.granular.get_channel_stats_from_peer"
    )
    def test_contentnode_granular_remote_import(self, stats_mock):
        content.LocalFile.objects.update(available=False)
        content.ContentNode.objects.update(available=False)

        c1 = content.ContentNode.objects.get(title="root")
        c1_id = c1.id
        c2_id = content.ContentNode.objects.get(title="c1").id
        c3_id = content.ContentNode.objects.get(title="c2").id
        stats = {
            c1_id: {
                "total_resources": 1,
                "coach_content": False,
                "num_coach_contents": 0,
            },
            c3_id: {
                "total_resources": 1,
                "coach_content": False,
                "num_coach_contents": 0,
            },
        }
        stats_mock.return_value = stats

        response = self.client.get(
            reverse("kolibri:core:contentnode_granular-detail", kwargs={"pk": c1_id}),
            {"importing_from_peer_id": "test"},
        )
        self.assertEqual(
            response.data,
            {
                "id": c1_id,
                "title": "root",
                "kind": "topic",
                "modality": None,
                "is_leaf": False,
                "available": False,
                "total_resources": 1,
                "on_device_resources": 0,
                "importable": True,
                "coach_content": False,
                "num_coach_contents": 0,
                "new_resource": False,
                "num_new_resources": 0,
                "updated_resource": False,
                "ancestors": list(c1.get_ancestors().values("id", "title")),
                "children": [
                    {
                        "id": c2_id,
                        "title": "c1",
                        "kind": "video",
                        "modality": None,
                        "is_leaf": True,
                        "available": False,
                        "total_resources": 0,
                        "on_device_resources": 0,
                        "importable": False,
                        "coach_content": False,
                        "num_coach_contents": 0,
                        "new_resource": False,
                        "num_new_resources": 0,
                        "updated_resource": False,
                    },
                    {
                        "id": c3_id,
                        "title": "c2",
                        "kind": "topic",
                        "modality": None,
                        "is_leaf": False,
                        "available": False,
                        "total_resources": 1,
                        "on_device_resources": 0,
                        "importable": True,
                        "coach_content": False,
                        "num_coach_contents": 0,
                        "new_resource": False,
                        "num_new_resources": 0,
                        "updated_resource": False,
                    },
                ],
            },
        )

    def test_contentnode_granular_export_available(self):
        c1 = content.ContentNode.objects.get(title="c1")
        c1_id = c1.id
        content.ContentNode.objects.filter(title="c1").update(on_device_resources=1)
        response = self.client.get(
            reverse("kolibri:core:contentnode_granular-detail", kwargs={"pk": c1_id}),
            data={"for_export": True},
        )
        self.assertEqual(
            response.data,
            {
                "id": c1_id,
                "title": "c1",
                "kind": "video",
                "modality": None,
                "is_leaf": True,
                "available": True,
                "total_resources": 1,
                "on_device_resources": 1,
                "importable": None,
                "children": [],
                "coach_content": False,
                "num_coach_contents": 0,
                "new_resource": None,
                "num_new_resources": None,
                "updated_resource": None,
                "ancestors": list(c1.get_ancestors().values("id", "title")),
            },
        )

    def test_contentnode_granular_export_unavailable(self):
        c1 = content.ContentNode.objects.get(title="c1")
        c1_id = c1.id
        content.ContentNode.objects.filter(title="c1").update(available=False)
        response = self.client.get(
            reverse("kolibri:core:contentnode_granular-detail", kwargs={"pk": c1_id}),
            data={"for_export": True},
        )
        self.assertEqual(
            response.data,
            {
                "id": c1_id,
                "title": "c1",
                "kind": "video",
                "modality": None,
                "is_leaf": True,
                "available": False,
                "total_resources": 0,
                "on_device_resources": 0,
                "importable": None,
                "children": [],
                "coach_content": False,
                "num_coach_contents": 0,
                "new_resource": None,
                "num_new_resources": None,
                "updated_resource": None,
                "ancestors": list(c1.get_ancestors().values("id", "title")),
            },
        )

    def test_contentnode_granular_includes_modality(self):
        c1 = content.ContentNode.objects.get(title="c1")
        content.ContentNode.objects.filter(pk=c1.pk).update(modality="COURSE")
        response = self.client.get(
            reverse("kolibri:core:contentnode_granular-detail", kwargs={"pk": c1.id}),
            data={"for_export": True},
        )
        self.assertEqual(response.data["modality"], "COURSE")

    def test_contentnode_granular_rejects_multiple_import_sources(self):
        c1_id = content.ContentNode.objects.get(title="root").id
        response = self.client.get(
            reverse("kolibri:core:contentnode_granular-detail", kwargs={"pk": c1_id}),
            {"importing_from_drive_id": "123", "for_export": "true"},
        )
        self.assertEqual(response.status_code, 400)

    def test_contentnode_granular_rejects_unknown_peer(self):
        c1_id = content.ContentNode.objects.get(title="root").id
        response = self.client.get(
            reverse("kolibri:core:contentnode_granular-detail", kwargs={"pk": c1_id}),
            {"importing_from_peer_id": "4d17b9f3d5a34c8f9e9ad1d9a4d4b4d1"},
        )
        self.assertEqual(response.status_code, 400)


class ContentNodeAPITestCase(ContentNodeAPIBase, APITestCase):
    """
    Testcase for content API methods
    """

    databases = "__all__"

    maxDiff = None

    def test_revalidates_cached_search_after_base_language_upgrade(self):
        language = content.Language.objects.create(id="es-MX", lang_code="es")
        content.ContentNode.objects.filter(title="c1").update(lang=language)
        url = reverse("kolibri:core:contentnode-list")
        params = {"search": "c1", "max_results": 5}
        before = self.client.get(url, params)
        self.assertEqual(before.status_code, 200)
        etag = before["ETag"]
        self.assertEqual(
            self.client.get(url, params, HTTP_IF_NONE_MATCH=etag).status_code, 304
        )

        run_upgrades("0.20.0", "0.21.0", app_configs=[apps.get_app_config("content")])

        after = self.client.get(url, params, HTTP_IF_NONE_MATCH=etag)
        self.assertEqual(after.status_code, 200)
        self.assertNotEqual(after["ETag"], etag)
        self.assertEqual(
            after.data["labels"]["base_languages"],
            [{"id": "es", "lang_name": "Español"}],
        )

    def test_base_language_proxy_uses_local_import_flags_for_returned_nodes(self):
        root = content.ContentNode.objects.get(title="root")
        spanish = content.Language.objects.create(id="es-MX", lang_code="es")
        french = content.Language.objects.create(id="fr", lang_code="fr")
        spanish_resource = content.ContentNode.objects.get(title="c1")
        french_resource = content.ContentNode.objects.get(title="c2c2")
        content.ContentNode.objects.filter(pk=root.pk).update(admin_imported=True)
        content.ContentNode.objects.filter(pk=spanish_resource.pk).update(
            lang=spanish, admin_imported=True
        )
        content.ContentNode.objects.filter(pk=french_resource.pk).update(
            lang=french, admin_imported=True
        )
        tree_kwargs = {"pk": root.pk}
        peer_tree = self.client.get(
            reverse("kolibri:core:publiccontentnode_tree-detail", kwargs=tree_kwargs),
            {"base_languages": "es"},
        ).json()
        peer_list = self.client.get(
            reverse("kolibri:core:publiccontentnode-list"),
            {"ids": f"{root.pk},{french_resource.pk}", "max_results": 5},
        ).json()
        content.ContentNode.objects.filter(pk=spanish_resource.pk).update(
            available=False
        )

        with mock.patch.object(NetworkClient, "build_for_address") as build_client:
            peer_client = build_client.return_value
            peer_response = peer_client.get.return_value
            peer_response.status_code = 200
            peer_response.headers = {}
            params = {"base_languages": "es", "baseurl": "http://peer"}

            peer_response.json.return_value = peer_tree
            tree = self.client.get(
                reverse("kolibri:core:contentnode_tree-detail", kwargs=tree_kwargs),
                params,
            )
            with self.subTest(endpoint="tree"):
                self.assertEqual(tree.status_code, 200)
                children = tree.data["children"]["results"]
                self.assertEqual(
                    {
                        node["id"]: node["admin_imported"]
                        for node in [tree.data, *children]
                    },
                    {root.pk: True, spanish_resource.pk: False},
                )

            peer_response.json.return_value = peer_list
            result = self.client.get(
                reverse("kolibri:core:contentnode-list"), {**params, "max_results": 5}
            )
            with self.subTest(endpoint="list"):
                self.assertEqual(result.status_code, 200)
                self.assertEqual(
                    {
                        node["id"]: node["admin_imported"]
                        for node in result.data["results"]
                    },
                    {root.pk: True, french_resource.pk: True},
                )

    def test_proxied_tree_uses_local_import_flags_when_root_not_local(self):
        root = content.ContentNode.objects.get(title="root")
        child = content.ContentNode.objects.get(title="c1")
        content.ContentNode.objects.filter(pk=child.pk).update(admin_imported=True)
        tree_kwargs = {"pk": root.pk}
        peer_tree = self.client.get(
            reverse("kolibri:core:publiccontentnode_tree-detail", kwargs=tree_kwargs)
        ).json()
        content.ContentNode.objects.filter(pk=root.pk).update(available=False)

        with mock.patch.object(NetworkClient, "build_for_address") as build_client:
            peer_client = build_client.return_value
            peer_response = peer_client.get.return_value
            peer_response.status_code = 200
            peer_response.headers = {}
            peer_response.json.return_value = peer_tree
            tree = self.client.get(
                reverse("kolibri:core:contentnode_tree-detail", kwargs=tree_kwargs),
                {"baseurl": "http://peer"},
            )

        self.assertEqual(tree.status_code, 200)
        admin_imported = {
            node["id"]: node["admin_imported"]
            for node in tree.data["children"]["results"]
        }
        self.assertIs(admin_imported[child.pk], True)

    def test_prerequisite_for_filter(self):
        c1_id = content.ContentNode.objects.get(title="c1").id
        response = self.client.get(
            reverse("kolibri:core:contentnode-list"), data={"prerequisite_for": c1_id}
        )
        self.assertEqual(response.data[0]["title"], "root")

    def test_has_prerequisite_filter(self):
        root_id = content.ContentNode.objects.get(title="root").id
        response = self.client.get(
            reverse("kolibri:core:contentnode-list"), data={"has_prerequisite": root_id}
        )
        self.assertEqual(response.data[0]["title"], "c1")

    def test_contentnode_list_invalid_max_results(self):
        for max_results in ("99999999999999999999", "101", "0", "abc", "-1"):
            with self.subTest(max_results=max_results):
                response = self.client.get(
                    reverse("kolibri:core:contentnode-list"),
                    data={"max_results": max_results},
                )
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.data[0]["metadata"]["field"], "max_results")

    def test_contentnode_list_max_results_at_maximum(self):
        response = self.client.get(
            reverse("kolibri:core:contentnode-list"), data={"max_results": 100}
        )
        self.assertEqual(response.status_code, 200)

    def test_contentnode_list_invalid_cursor_position(self):
        for position in ("abc", "", "99999999999999999999", "2147483648", "-1"):
            with self.subTest(position=position):
                response = self.client.get(
                    reverse("kolibri:core:contentnode-list"),
                    data={"max_results": 2, "cursor": encode_cursor(p=position)},
                )
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.data[0]["metadata"]["field"], "cursor")

    def test_contentnode_list_invalid_cursor_without_max_results(self):
        response = self.client.get(
            reverse("kolibri:core:contentnode-list"),
            data={"cursor": encode_cursor(p="abc")},
        )
        self.assertEqual(response.status_code, 200)
        self.assertIsInstance(response.data, list)

    def test_contentnode_list_follows_more_to_last_page(self):
        expected_ids = set(
            content.ContentNode.objects.filter(available=True).values_list(
                "id", flat=True
            )
        )
        seen_ids = follow_more(
            self,
            reverse("kolibri:core:contentnode-list"),
            len(expected_ids) + 1,
            max_results=3,
        )
        self.assertEqual(len(seen_ids), len(set(seen_ids)))
        self.assertSetEqual(set(seen_ids), expected_ids)

    def test_related_filter(self):
        c1_id = content.ContentNode.objects.get(title="c1").id
        response = self.client.get(
            reverse("kolibri:core:contentnode-list"), data={"related": c1_id}
        )
        self.assertEqual(response.data[0]["title"], "c2")

    def test_contentnode_retrieve(self):
        c1_id = content.ContentNode.objects.get(title="c1").id
        response = self.client.get(
            reverse("kolibri:core:contentnode-detail", kwargs={"pk": c1_id})
        )
        self.assertEqual(response.data["id"], c1_id.__str__())

    def test_contentnode_descendants_assessments_exercise_node(self):
        c1 = content.ContentNode.objects.filter(kind=content_kinds.EXERCISE).first()
        c1_id = c1.id
        response = self.client.get(
            reverse("kolibri:core:contentnode-descendants-assessments"),
            data={"ids": c1_id},
        )
        self.assertEqual(
            next(
                item["num_assessments"] for item in response.data if item["id"] == c1_id
            ),
            c1.assessmentmetadata.first().number_of_assessments,
        )

    def test_contentnode_descendants_assessments_exercise_parent(self):
        c1 = content.ContentNode.objects.filter(kind=content_kinds.EXERCISE).first()
        parent = c1.parent
        parent_id = parent.id
        response = self.client.get(
            reverse("kolibri:core:contentnode-descendants-assessments"),
            data={"ids": parent_id},
        )
        self.assertEqual(
            next(
                item["num_assessments"]
                for item in response.data
                if item["id"] == parent_id
            ),
            c1.assessmentmetadata.first().number_of_assessments,
        )

    def test_contentnode_descendants_assessments_exercise_root(self):
        c1 = content.ContentNode.objects.filter(kind=content_kinds.EXERCISE).first()
        root = content.ContentNode.objects.get(parent__isnull=True)
        root_id = root.id
        response = self.client.get(
            reverse("kolibri:core:contentnode-descendants-assessments"),
            data={"ids": root_id},
        )
        self.assertEqual(
            next(
                item["num_assessments"]
                for item in response.data
                if item["id"] == root_id
            ),
            c1.assessmentmetadata.first().number_of_assessments,
        )

    def test_contentnode_descendants_assessments_exercise_parent_sum_siblings(self):
        c1 = content.ContentNode.objects.filter(kind=content_kinds.EXERCISE).first()
        parent = c1.parent
        parent_id = parent.id
        sibling = content.ContentNode.objects.create(
            pk="6a406ac66b224106aa2e93f73a94333d",
            channel_id=c1.channel_id,
            content_id="ded4a083e75f4689b386fd2b706e792a",
            kind=content_kinds.EXERCISE,
            parent=parent,
            title="sibling exercise",
            available=True,
        )
        sibling_assessment_metadata = content.AssessmentMetaData.objects.create(
            id="6a406ac66b224106aa2e93f73a94333d",
            contentnode=sibling,
            number_of_assessments=5,
        )
        response = self.client.get(
            reverse("kolibri:core:contentnode-descendants-assessments"),
            data={"ids": parent_id},
        )
        self.assertEqual(
            next(
                item["num_assessments"]
                for item in response.data
                if item["id"] == parent_id
            ),
            c1.assessmentmetadata.first().number_of_assessments
            + sibling_assessment_metadata.number_of_assessments,
        )

    def test_contentnode_descendants_assessments_exercise_parent_sum_siblings_one_unavailable(
        self,
    ):
        c1 = content.ContentNode.objects.filter(kind=content_kinds.EXERCISE).first()
        c1.available = False
        c1.save()
        parent = c1.parent
        parent_id = parent.id
        sibling = content.ContentNode.objects.create(
            pk="6a406ac66b224106aa2e93f73a94333d",
            channel_id=c1.channel_id,
            content_id="ded4a083e75f4689b386fd2b706e792a",
            kind=content_kinds.EXERCISE,
            parent=parent,
            title="sibling exercise",
            available=True,
        )
        sibling_assessment_metadata = content.AssessmentMetaData.objects.create(
            id="6a406ac66b224106aa2e93f73a94333d",
            contentnode=sibling,
            number_of_assessments=5,
        )
        response = self.client.get(
            reverse("kolibri:core:contentnode-descendants-assessments"),
            data={"ids": parent_id},
        )
        self.assertEqual(
            next(
                item["num_assessments"]
                for item in response.data
                if item["id"] == parent_id
            ),
            sibling_assessment_metadata.number_of_assessments,
        )

    def test_contentnode_descendants_assessments_surveys_not_included(self):
        c1 = content.ContentNode.objects.filter(kind=content_kinds.EXERCISE).first()
        parent = c1.parent
        parent_id = parent.id
        sibling_survey = content.ContentNode.objects.create(
            pk="6a406ac66b224106aa2e93f73a94333d",
            channel_id=c1.channel_id,
            content_id="ded4a083e75f4689b386fd2b706e792a",
            kind=content_kinds.EXERCISE,
            parent=parent,
            title="sibling survey",
            available=True,
            modality=modalities.SURVEY,
        )
        content.AssessmentMetaData.objects.create(
            id="6a406ac66b224106aa2e93f73a94333d",
            contentnode=sibling_survey,
            # These should not be counted
            number_of_assessments=5,
        )
        sibling_non_survey = content.ContentNode.objects.create(
            pk="6a406ac66b224106aa2e93f73a94333e",
            channel_id=c1.channel_id,
            content_id="ded4a083e75f4689b386fd2b706e792b",
            kind=content_kinds.EXERCISE,
            parent=parent,
            title="sibling exercise",
            available=True,
        )
        sibling_non_survey_assessment_metadata = (
            content.AssessmentMetaData.objects.create(
                id="6a406ac66b224106aa2e93f73a94333e",
                contentnode=sibling_non_survey,
                number_of_assessments=3,
            )
        )

        response = self.client.get(
            reverse("kolibri:core:contentnode-descendants-assessments"),
            data={"ids": parent_id},
        )
        self.assertEqual(
            next(
                item["num_assessments"]
                for item in response.data
                if item["id"] == parent_id
            ),
            # Number of assesments for survey sibling should not be taken into account
            c1.assessmentmetadata.first().number_of_assessments
            + sibling_non_survey_assessment_metadata.number_of_assessments,
        )

    def test_contentnode_recommendations(self):
        node_id = content.ContentNode.objects.get(title="c2c2").id
        response = self.client.get(
            reverse(
                "kolibri:core:contentnode-recommendations-for", kwargs={"pk": node_id}
            )
        )
        self.assertEqual(len(response.data), 2)

    def test_contentnode_recommendations_does_error_for_unavailable_node(self):
        node = content.ContentNode.objects.get(title="c2c2")
        node.available = False
        node.save()
        node_id = node.id
        response = self.client.get(
            reverse(
                "kolibri:core:contentnode-recommendations-for", kwargs={"pk": node_id}
            )
        )
        self.assertEqual(response.status_code, 404)

    def test_contentnode_ids(self):
        titles = ["c2c2", "c2c3"]
        nodes = [content.ContentNode.objects.get(title=title) for title in titles]
        response = self.client.get(
            reverse("kolibri:core:contentnode-list"),
            data={"ids": ",".join([n.id for n in nodes])},
        )
        self.assertEqual(len(response.data), 2)
        for i in range(len(titles)):
            self.assertEqual(response.data[i]["title"], titles[i])

    def test_contentnode_content_id(self):
        node = content.ContentNode.objects.get(title="c2c2")
        response = self.client.get(
            reverse("kolibri:core:contentnode-list"),
            data={"content_id": node.content_id},
        )
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["title"], node.title)

    def test_contentnode_bad_content_id(self):
        response = self.client.get(
            reverse("kolibri:core:contentnode-list"),
            data={"content_id": "this is not a uuid"},
        )
        self.assertEqual(response.status_code, 400)

    def test_contentnode_parent(self):
        parent = content.ContentNode.objects.get(title="c2")
        children = parent.get_children()
        response = self.client.get(
            reverse("kolibri:core:contentnode-list"),
            data={"parent": parent.id, "include_coach_content": False},
        )
        self.assertEqual(len(response.data), children.count())
        for i in range(len(children)):
            self.assertEqual(response.data[i]["title"], children[i].title)

    def test_contentnode_tags(self):
        expected = {
            "root": ["tag_1", "tag_2", "tag_3"],
            "c1": ["tag_1"],
            "c2": ["tag_2"],
        }
        for title, tags in expected.items():
            node = content.ContentNode.objects.get(title=title)
            response = self.client.get(
                reverse("kolibri:core:contentnode-detail", kwargs={"pk": node.id})
            )
            self.assertEqual(set(response.data["tags"]), set(tags))

    def test_channelmetadata_list(self):
        response = self.client.get(reverse("kolibri:core:channel-list", kwargs={}))
        self.assertEqual(response.data[0]["name"], "testing")

    def test_channelmetadata_retrieve(self):
        data = content.ChannelMetadata.objects.values()[0]
        response = self.client.get(
            reverse("kolibri:core:channel-detail", kwargs={"pk": data["id"]})
        )
        self.assertEqual(response.data["name"], "testing")

    def test_channelmetadata_langfield(self):
        data = content.ChannelMetadata.objects.first()
        root_lang = content.Language.objects.get(pk=1)
        data.root.lang = root_lang
        data.root.save()

        response = self.client.get(
            reverse("kolibri:core:channel-detail", kwargs={"pk": data.id})
        )
        self.assertEqual(response.data["lang_code"], root_lang.lang_code)
        self.assertEqual(response.data["lang_name"], root_lang.lang_name)

    def test_channelmetadata_langfield_none(self):
        data = content.ChannelMetadata.objects.first()

        response = self.client.get(
            reverse("kolibri:core:channel-detail", kwargs={"pk": data.id})
        )
        self.assertEqual(response.data["lang_code"], None)
        self.assertEqual(response.data["lang_name"], None)

    def _channel_list_item(self, channel_id):
        response = self.client.get(reverse("kolibri:core:channel-list"))
        return next(
            channel for channel in response.json() if channel["id"] == channel_id
        )

    def test_channelmetadata_included_label_fields_split_to_lists(self):
        channel = content.ChannelMetadata.objects.get(id=self.the_channel_id)
        channel.included_categories = "cat1,cat2"
        channel.included_grade_levels = ""
        channel.save()

        data = self._channel_list_item(self.the_channel_id)
        self.assertEqual(data["included_categories"], ["cat1", "cat2"])
        self.assertEqual(data["included_grade_levels"], [])

        channel.included_categories = None
        channel.included_grade_levels = None
        channel.save()

        data = self._channel_list_item(self.the_channel_id)
        self.assertEqual(data["included_categories"], [])
        self.assertEqual(data["included_grade_levels"], [])

    def test_channelmetadata_included_languages_are_flat_ids_in_added_order(self):
        data = self._channel_list_item(self.the_channel_id)
        self.assertEqual(data["included_languages"], [])

        channel = content.ChannelMetadata.objects.get(id=self.the_channel_id)
        # Neither alphabetical nor primary key order, so that only the order
        # the languages were added in satisfies the assertion.
        for lang_id in ["sw", "ar", "en"]:
            channel.included_languages.add(
                content.Language.objects.create(id=lang_id, lang_code=lang_id)
            )

        data = self._channel_list_item(self.the_channel_id)
        self.assertEqual(data["included_languages"], ["sw", "ar", "en"])

    def test_channelmetadata_last_published_matches_last_updated(self):
        channel = content.ChannelMetadata.objects.get(id=self.the_channel_id)
        channel.last_updated = datetime.datetime(
            2023, 4, 5, 10, 7, 8, tzinfo=pytz.utc
        ).astimezone(pytz.timezone("America/New_York"))
        channel.save()
        stored = content.ChannelMetadata.objects.get(
            id=self.the_channel_id
        ).last_updated

        data = self._channel_list_item(self.the_channel_id)
        self.assertEqual(data["last_updated"], stored.isoformat())
        self.assertEqual(data["last_published"], data["last_updated"])

    def test_channelmetadata_list_is_ordered_by_order_column(self):
        channel = content.ChannelMetadata.objects.get(id=self.the_channel_id)
        second_channel = content.ChannelMetadata.objects.create(
            id=uuid.uuid4().hex,
            # Sorts after the fixture channel's "testing" by name, so a fallback
            # to name ordering does not satisfy the assertion by coincidence.
            name="zzz",
            min_schema_version=1,
            root=channel.root,
        )
        channel.order = 2
        channel.save()
        second_channel.order = 1
        second_channel.save()

        response = self.client.get(reverse("kolibri:core:channel-list"))
        self.assertEqual(
            [item["id"] for item in response.json()],
            [second_channel.id, self.the_channel_id],
        )

    def test_channelmetadata_thumbnail_is_a_url(self):
        data = self._channel_list_item(self.the_channel_id)
        self.assertEqual(data["thumbnail"], "")

        channel = content.ChannelMetadata.objects.get(id=self.the_channel_id)
        channel.thumbnail = "data:image/png;base64,abcd"
        channel.save()

        data = self._channel_list_item(self.the_channel_id)
        self.assertEqual(
            data["thumbnail"],
            reverse("kolibri:core:channel-thumbnail", args=[self.the_channel_id]),
        )

    def test_channelmetadata_response_fields(self):
        data = self._channel_list_item(self.the_channel_id)
        self.assertEqual(set(data.keys()), CHANNEL_METADATA_FIELDS)

    def test_channelmetadata_content_available_param_filter_lowercase_true(self):
        response = self.client.get(
            reverse("kolibri:core:channel-list"), {"available": "true"}
        )
        self.assertEqual(response.data[0]["id"], "6199dde695db4ee4ab392222d5af1e5c")

    def test_channelmetadata_content_available_param_filter_uppercase_true(self):
        response = self.client.get(
            reverse("kolibri:core:channel-list"), {"available": True}
        )
        self.assertEqual(response.data[0]["id"], "6199dde695db4ee4ab392222d5af1e5c")

    def test_channelmetadata_content_unavailable_param_filter_false(self):
        content.ContentNode.objects.filter(title="root").update(available=False)
        response = self.client.get(
            reverse("kolibri:core:channel-list"), {"available": False}
        )
        self.assertEqual(response.data[0]["id"], "6199dde695db4ee4ab392222d5af1e5c")

    def test_channelmetadata_content_available_field_true(self):
        response = self.client.get(reverse("kolibri:core:channel-list"))
        self.assertEqual(response.data[0]["available"], True)

    def test_channelmetadata_content_available_field_false(self):
        content.ContentNode.objects.filter(title="root").update(available=False)
        response = self.client.get(reverse("kolibri:core:channel-list"))
        self.assertEqual(response.data[0]["available"], False)

    def test_channelmetadata_contains_exercise_filter(self):
        # Has nothing else for that matter...
        no_exercise_channel = content.ContentNode.objects.create(
            pk="6a406ac66b224106aa2e93f73a94333d",
            channel_id="f8ec4a5d14cd4716890999da596032d2",
            content_id="ded4a083e75f4689b386fd2b706e792a",
            kind="topic",
            title="no exercise channel",
        )
        content.ChannelMetadata.objects.create(
            id="63acff41781543828861ade41dbdd7ff",
            name="no exercise channel metadata",
            root=no_exercise_channel,
        )
        no_filter_response = self.client.get(reverse("kolibri:core:channel-list"))
        self.assertEqual(len(no_filter_response.data), 2)
        with_filter_response = self.client.get(
            reverse("kolibri:core:channel-list"), {"contains_exercise": True}
        )
        self.assertEqual(len(with_filter_response.data), 1)
        self.assertEqual(with_filter_response.data[0]["name"], "testing")

    def test_channelmetadata_ids_filter(self):
        other_root = content.ContentNode.objects.create(
            pk="6a406ac66b224106aa2e93f73a94333d",
            channel_id="f8ec4a5d14cd4716890999da596032d2",
            content_id="ded4a083e75f4689b386fd2b706e792a",
            kind="topic",
            title="other channel",
        )
        content.ChannelMetadata.objects.create(
            id="63acff41781543828861ade41dbdd7ff",
            name="other channel metadata",
            root=other_root,
        )
        response = self.client.get(
            reverse("kolibri:core:channel-list"),
            {"ids": f"{self.the_channel_id},63acff41781543828861ade41dbdd7ff"},
        )
        self.assertEqual(
            {channel["id"] for channel in response.data},
            {self.the_channel_id, "63acff41781543828861ade41dbdd7ff"},
        )
        response = self.client.get(
            reverse("kolibri:core:channel-list"), {"ids": self.the_channel_id}
        )
        self.assertEqual(
            [channel["id"] for channel in response.data], [self.the_channel_id]
        )

    def test_channelmetadata_contains_quiz_filter(self):
        no_quiz_channel = content.ContentNode.objects.create(
            pk="7b406ac66b224106aa2e93f73a94344d",
            channel_id=uuid.uuid4().hex,
            content_id=uuid.uuid4().hex,
            kind="topic",
            title="no quiz channel",
        )
        no_quiz_metadata_id = no_quiz_channel.channel_id
        content.ChannelMetadata.objects.create(
            id=no_quiz_metadata_id,
            name="no quiz channel metadata",
            root=no_quiz_channel,
        )
        content.ContentNode.objects.create(
            id=uuid.uuid4().hex,
            channel_id=no_quiz_channel.channel_id,
            content_id=uuid.uuid4().hex,
            kind=content_kinds.EXERCISE,
            title="exercise but not quiz",
            parent=no_quiz_channel,
            available=True,
            modality=modalities.SURVEY,
        )

        quiz_channel_id = uuid.uuid4().hex
        quiz_root = content.ContentNode.objects.create(
            pk=uuid.uuid4().hex,
            channel_id=quiz_channel_id,
            content_id=uuid.uuid4().hex,
            kind="topic",
            title="quiz root",
        )
        content.ChannelMetadata.objects.create(
            id=quiz_channel_id,
            name="quiz channel metadata",
            root=quiz_root,
        )
        content.ContentNode.objects.create(
            content_id=uuid.uuid4().hex,
            channel_id=quiz_channel_id,
            description="Quiz content",
            id=uuid.uuid4().hex,
            license_name="GNU",
            license_owner="",
            license_description=None,
            lang_id=None,
            author="",
            title="quiz node",
            parent_id=quiz_root.id,
            kind=content_kinds.EXERCISE,
            coach_content=False,
            available=True,
            modality=modalities.QUIZ,
        )

        no_filter_response = self.client.get(reverse("kolibri:core:channel-list"))
        self.assertGreaterEqual(len(no_filter_response.data), 3)

        with_filter_response = self.client.get(
            reverse("kolibri:core:channel-list"), {"contains_quiz": True}
        )
        self.assertEqual(len(with_filter_response.data), 1)
        returned_ids = {ch["id"] for ch in with_filter_response.data}
        self.assertIn(quiz_channel_id, returned_ids)

    def test_channelmetadata_include_coach_content_filter(self):
        for name, coach_content in (("coach only", True), ("learner", False)):
            root = self._make_variant_node(
                name, content_kinds.TOPIC, None, coach_content=coach_content
            )
            content.ChannelMetadata.objects.create(
                id=root.channel_id, name=name, root=root, public=True
            )
        for prefix in ("", "public"):
            url = reverse(f"kolibri:core:{prefix}channel-list")
            for params, expected in (
                ({}, {"coach only", "learner"}),
                ({"include_coach_content": "true"}, {"coach only", "learner"}),
                ({"include_coach_content": "false"}, {"learner"}),
            ):
                with self.subTest(url=url, params=params):
                    response = self.client.get(url, params)
                    names = {channel["name"] for channel in response.data}
                    self.assertEqual(names & {"coach only", "learner"}, expected)

    def test_base_languages_partial_index(self):
        table = content.ContentNode._meta.db_table
        index = "contentnode_tree_lang_lft_idx"
        with connection.cursor() as cursor:
            constraints = connection.introspection.get_constraints(cursor, table)
            self.assertEqual(
                constraints[index]["columns"], ["tree_id", "lang_id", "lft"]
            )
            if connection.vendor == "postgresql":
                cursor.execute(
                    "SELECT indexdef FROM pg_indexes "
                    "WHERE schemaname = current_schema() AND tablename = %s AND indexname = %s",
                    [table, index],
                )
            else:
                cursor.execute(
                    "SELECT sql FROM sqlite_master WHERE type = 'index' AND name = %s",
                    [index],
                )
            (definition,) = cursor.fetchone()
        self.assertRegex(definition, r' WHERE \(?"?available"?\)?$')

    @unittest.skipUnless(connection.vendor == "sqlite", "SQLite query plans")
    def test_base_languages_topic_index_seek(self):
        queryset = ContentNodeFilter(
            {"base_languages": "es"}, queryset=content.ContentNode.objects.all()
        ).qs
        self.assertIn(
            "USING INDEX contentnode_tree_lang_lft_idx "
            "(tree_id=? AND lang_id=? AND lft>? AND lft<?)",
            queryset.explain(),
        )

    @unittest.skipUnless(connection.vendor == "sqlite", "SQLite query plans")
    def test_base_languages_channel_index_seek(self):
        queryset = ChannelMetadataFilter(
            {"base_languages": "es", "include_coach_content": "false"},
            queryset=content.ChannelMetadata.objects.all(),
        ).qs
        self.assertIn(
            "USING INDEX contentnode_tree_lang_lft_idx (tree_id=? AND lang_id=?)",
            queryset.explain(),
        )

    @unittest.skipUnless(connection.vendor == "sqlite", "SQLite query plans")
    def test_contains_quiz_channel_modality_index_seek(self):
        for include_coach_content in ("true", "false"):
            with self.subTest(include_coach_content=include_coach_content):
                queryset = ChannelMetadataFilter(
                    {
                        "contains_quiz": "true",
                        "include_coach_content": include_coach_content,
                    },
                    queryset=content.ChannelMetadata.objects.all(),
                ).qs
                self.assertIn(
                    "USING INDEX content_con_modalit_b33128_idx (modality=?)",
                    queryset.explain(),
                )

    def _node_query_plan_accesses(self, url, params):
        table = content.ContentNode._meta.db_table
        cache.clear()
        process_cache.clear()
        queries = []

        def capture(execute, sql, params, many, context):
            if sql.startswith("SELECT") and f'"{table}"' in sql:
                queries.append((sql, params))
            return execute(sql, params, many, context)

        with connection.execute_wrapper(capture):
            response = self.client.get(url, params)
        self.assertEqual(response.status_code, 200)

        accesses = Counter()
        with connection.cursor() as cursor:
            for sql, params in queries:
                if sql.startswith('SELECT "content_language".'):
                    accesses["language_labels"] += 1
                aliases = {table}
                aliases.update(
                    re.findall(rf'(?:FROM|JOIN) "{table}" ([A-Z]+[0-9]+)\b', sql)
                )
                cursor.execute("EXPLAIN QUERY PLAN " + sql, params)
                for _, _, _, detail in cursor.fetchall():
                    match = re.match(r"(SCAN|SEARCH) (?:TABLE )?(\w+)", detail)
                    if match:
                        accesses[f"{match[1]} any table"] += 1
                        if match[2] in aliases:
                            accesses[match[1]] += 1
        return accesses

    @unittest.skipUnless(connection.vendor == "sqlite", "SQLite query plans")
    def test_base_languages_endpoint_query_plans(self):
        language, _ = content.Language.objects.get_or_create(
            id="es-MX", defaults={"lang_code": "es"}
        )
        channel_id = uuid.uuid4().hex
        root = content.ContentNode.objects.create(
            id=uuid.uuid4().hex,
            content_id=uuid.uuid4().hex,
            channel_id=channel_id,
            kind=content_kinds.TOPIC,
            available=True,
        )
        content.ContentNode.objects.create(
            id=uuid.uuid4().hex,
            content_id=uuid.uuid4().hex,
            channel_id=channel_id,
            parent=root,
            kind=content_kinds.VIDEO,
            lang=language,
            available=True,
        )
        content.ChannelMetadata.objects.create(id=channel_id, root=root, public=True)

        for prefix in ("", "public"):
            for endpoint, kwargs, params in (
                ("contentnode-list", {}, {}),
                ("contentnode-list", {}, {"max_results": 5}),
                ("contentnode_tree-detail", {"pk": root.id}, {}),
                ("channel-list", {}, {}),
            ):
                url = reverse(f"kolibri:core:{prefix}{endpoint}", kwargs=kwargs)
                with self.subTest(endpoint=url, params=params):
                    baseline = self._node_query_plan_accesses(url, params)
                    filtered = self._node_query_plan_accesses(
                        url, {**params, "base_languages": "es"}
                    )
                    self.assertLessEqual(filtered["SCAN"], baseline["SCAN"])
                    if params:
                        self.assertGreater(baseline["language_labels"], 0)
                        self.assertEqual(
                            filtered["language_labels"], baseline["language_labels"]
                        )
            for endpoint, params in (
                ("contentnode-list", {"base_languages": "es", "max_results": 5}),
                ("channel-list", {"base_languages": "es"}),
            ):
                url = reverse(f"kolibri:core:{prefix}{endpoint}")
                with self.subTest(endpoint=url, language_variant="es-419"):
                    unranked = self._node_query_plan_accesses(url, params)
                    ranked = self._node_query_plan_accesses(
                        url, {**params, "language_variant": "es-419"}
                    )
                    self.assertLessEqual(
                        ranked["SCAN any table"], unranked["SCAN any table"]
                    )

    def test_base_languages_endpoints(self):
        languages = {
            "es": "es",
            "es-ES": "es",
            "es-MX": "es",
            "es-419": "es",
            "en": "en",
            "fr": "fr",
            "ful": "ful",
            "fuv": "fuv",
            "nya": "nya",
            "swa": "swa",
            "yor": "yor",
        }
        for language_id, code in languages.items():
            content.Language.objects.get_or_create(
                id=language_id, defaults={"lang_code": code}
            )

        def make_node(channel_id, kind, language_id, parent=None, available=True):
            return content.ContentNode.objects.create(
                id=uuid.uuid4().hex,
                channel_id=channel_id,
                content_id=uuid.uuid4().hex,
                title=language_id or "No language",
                kind=kind,
                lang_id=language_id,
                parent=parent,
                available=available,
            )

        channel_id = uuid.uuid4().hex
        root = make_node(channel_id, content_kinds.TOPIC, "en")
        channel = content.ChannelMetadata.objects.create(
            id=channel_id, name="Language variants", root=root, public=True
        )
        resources = {
            language_id: make_node(channel_id, content_kinds.VIDEO, language_id, root)
            for language_id in (*languages, None)
        }
        other_id = uuid.uuid4().hex
        other_root = make_node(other_id, content_kinds.TOPIC, "en")
        content.ChannelMetadata.objects.create(
            id=other_id, name="English resources", root=other_root, public=True
        )
        make_node(other_id, content_kinds.VIDEO, "en", other_root)
        unavailable = make_node(channel_id, content_kinds.TOPIC, None, root)
        unavailable_resource = make_node(
            channel_id, content_kinds.VIDEO, "es", unavailable, available=False
        )

        spanish = ("es", "es-ES", "es-MX", "es-419")
        for prefix in ("", "public"):
            nodes_url = reverse(f"kolibri:core:{prefix}contentnode-list")
            for codes, expected in (
                ("es", spanish),
                ("es,fr", (*spanish, "fr")),
                ("ff", ("ful", "fuv")),
                ("ny", ("nya",)),
                ("sw", ("swa",)),
                ("yo", ("yor",)),
            ):
                with self.subTest(endpoint=nodes_url, codes=codes):
                    response = self.client.get(
                        nodes_url,
                        {
                            "base_languages": codes,
                            "channels": f"{channel_id},{other_id}",
                        },
                    )
                    self.assertEqual(response.status_code, 200)
                    self.assertCountEqual(
                        [node["id"] for node in response.data],
                        [root.id, *(resources[code].id for code in expected)],
                    )
            response = self.client.get(
                nodes_url,
                {
                    "base_languages": "es",
                    "channels": channel_id,
                    "no_available_filtering": "true",
                },
            )
            self.assertEqual(response.status_code, 200)
            self.assertCountEqual(
                [node["id"] for node in response.data],
                [
                    root.id,
                    unavailable_resource.id,
                    *(resources[code].id for code in spanish),
                ],
            )

            response = self.client.get(
                nodes_url, {"languages": "es", "channels": channel_id}
            )
            self.assertEqual(response.status_code, 200)
            self.assertEqual(
                [node["id"] for node in response.data], [resources["es"].id]
            )

            tree_url = reverse(
                f"kolibri:core:{prefix}contentnode_tree-detail", kwargs={"pk": root.id}
            )
            with self.subTest(endpoint=tree_url):
                response = self.client.get(tree_url, {"base_languages": "fr"})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.data["id"], root.id)
                self.assertEqual(
                    [child["id"] for child in response.data["children"]["results"]],
                    [resources["fr"].id],
                )
                response = self.client.get(tree_url, {"base_languages": "de"})
                self.assertEqual(response.status_code, 404)

            channels_url = reverse(f"kolibri:core:{prefix}channel-list")
            with self.subTest(endpoint=channels_url):
                response = self.client.get(channels_url, {"base_languages": "es,fr"})
                self.assertEqual(response.status_code, 200)
                self.assertEqual([item["id"] for item in response.data], [channel.id])

    def _make_variant_node(self, title, kind, language_id, parent=None, **fields):
        if language_id:
            content.Language.objects.get_or_create(
                id=language_id, defaults={"lang_code": language_id.split("-")[0]}
            )
        return content.ContentNode.objects.create(
            id=uuid.uuid4().hex,
            channel_id=parent.channel_id if parent else uuid.uuid4().hex,
            content_id=uuid.uuid4().hex,
            title=title,
            kind=kind,
            lang_id=language_id,
            parent=parent,
            available=True,
            **fields,
        )

    def _make_variant_channel(self, resources, **channel_fields):
        root = self._make_variant_node("root", content_kinds.TOPIC, None)
        content.ChannelMetadata.objects.create(
            id=root.channel_id,
            name="Variants",
            root=root,
            public=True,
            **channel_fields,
        )
        nodes = {"root": root}
        for title, language_id in resources:
            nodes[title] = self._make_variant_node(
                title, content_kinds.VIDEO, language_id, root
            )
        return nodes

    VARIANT_RESOURCES = (
        ("es-1", "es"),
        ("es-ES-1", "es-ES"),
        ("fr-1", "fr"),
        ("en-1", "en"),
        ("es-AR-1", "es-AR"),
        ("es-419-1", "es-419"),
        ("es-MX-1", "es-MX"),
        ("es-ES-2", "es-ES"),
        ("es-MX-2", "es-MX"),
        ("es-419-2", "es-419"),
        ("pt-BR-1", "pt-BR"),
        ("pt-PT-1", "pt-PT"),
        ("zh-Hant-1", "zh-Hant"),
        ("zh-Hans-CN-1", "zh-Hans-CN"),
        ("zh-Hans-1", "zh-Hans"),
        ("zh-TW-1", "zh-TW"),
        ("zh-CN-1", "zh-CN"),
    )

    def test_language_variant_orders_lists_by_rank_across_pages(self):
        nodes = self._make_variant_channel(self.VARIANT_RESOURCES)
        channel_id = nodes["root"].channel_id
        for variant, base_languages, expected in (
            (
                "es-MX",
                "es",
                "root es-MX-1 es-MX-2 es-AR-1 es-419-1 es-419-2 es-1 es-ES-1 es-ES-2",
            ),
            (
                "es-419",
                "es",
                "root es-419-1 es-419-2 es-AR-1 es-MX-1 es-MX-2 es-1 es-ES-1 es-ES-2",
            ),
            (
                "es-es",
                "es",
                "root es-ES-1 es-ES-2 es-1 es-AR-1 es-419-1 es-MX-1 es-MX-2 es-419-2",
            ),
            ("pt-mz", "pt", "root pt-PT-1 pt-BR-1"),
            (
                "zh-hans",
                "zh",
                "root zh-Hans-1 zh-Hans-CN-1 zh-CN-1 zh-Hant-1 zh-TW-1",
            ),
            ("en", "en,fr", "root fr-1 en-1"),
        ):
            for prefix in ("", "public"):
                url = reverse(f"kolibri:core:{prefix}contentnode-list")
                with self.subTest(url=url, variant=variant):
                    ids = follow_more(
                        self,
                        url,
                        max_pages=10,
                        base_languages=base_languages,
                        language_variant=variant,
                        channels=channel_id,
                        max_results=2,
                    )
                    self.assertEqual(
                        ids, [nodes[title].id for title in expected.split()]
                    )

    def test_language_variant_ranks_topics_by_visible_descendants(self):
        nodes = self._make_variant_channel(())
        root = nodes["root"]
        for topic, resources in (
            ("spain", (("spain-es-ES", "es-ES", False),)),
            ("mexico", (("mexico-es-MX", "es-MX", False),)),
            (
                "coach",
                (("coach-es-MX", "es-MX", True), ("coach-es-ES", "es-ES", False)),
            ),
        ):
            nodes[topic] = self._make_variant_node(
                topic, content_kinds.TOPIC, None, root
            )
            for title, language_id, coach_content in resources:
                nodes[title] = self._make_variant_node(
                    title,
                    content_kinds.VIDEO,
                    language_id,
                    nodes[topic],
                    coach_content=coach_content,
                )
        ids = follow_more(
            self,
            reverse("kolibri:core:contentnode-list"),
            max_pages=10,
            base_languages="es",
            language_variant="es-MX",
            include_coach_content="false",
            channels=root.channel_id,
            max_results=2,
        )
        self.assertEqual(
            ids,
            [
                nodes[title].id
                for title in (
                    "root",
                    "mexico",
                    "mexico-es-MX",
                    "spain",
                    "spain-es-ES",
                    "coach",
                    "coach-es-ES",
                )
            ],
        )

    def test_language_variant_ignored_outside_its_base_language(self):
        nodes = self._make_variant_channel(self.VARIANT_RESOURCES)
        for topic, language_ids in (("english", ("en",)), ("mixed", ("en", "es-MX"))):
            parent = self._make_variant_node(
                topic, content_kinds.TOPIC, None, nodes["root"]
            )
            for language_id in language_ids:
                self._make_variant_node(
                    f"{topic}-{language_id}", content_kinds.VIDEO, language_id, parent
                )
        url = reverse("kolibri:core:contentnode-list")
        for params in ({}, {"base_languages": "en"}):
            params = {**params, "channels": nodes["root"].channel_id, "max_results": 2}
            with self.subTest(params=params):
                self.assertEqual(
                    follow_more(self, url, 20, language_variant="es-MX", **params),
                    follow_more(self, url, 20, **params),
                )

    def _login_with_variant_logs(self, nodes):
        start = local_now()
        for index, node in enumerate(nodes.values()):
            if node.kind != content_kinds.TOPIC:
                ContentSummaryLog.objects.create(
                    user=self.admin,
                    content_id=node.content_id,
                    channel_id=node.channel_id,
                    kind=node.kind,
                    progress=0.5,
                    start_timestamp=start,
                    end_timestamp=start + datetime.timedelta(minutes=index),
                )
        self.client.login(
            username=self.admin.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )

    def test_language_variant_progress_matches_content_pages(self):
        nodes = self._make_variant_channel(self.VARIANT_RESOURCES)
        self._login_with_variant_logs(nodes)
        content_ids = {node.id: node.content_id for node in nodes.values()}
        for search in ({}, {"question": "1"}):
            params = {
                "base_languages": "es",
                "language_variant": "es-MX",
                "channels": nodes["root"].channel_id,
                "max_results": 2,
                **search,
            }
            with self.subTest(search=search):
                for _ in range(10):
                    page = self.client.get(
                        reverse("kolibri:core:contentnode-list"), params
                    )
                    progress = self.client.get(
                        reverse("kolibri:core:contentnodeprogress-list"), params
                    )
                    self.assertEqual(progress.status_code, 200)
                    self.assertCountEqual(
                        [log["content_id"] for log in progress.data],
                        [
                            content_ids[node["id"]]
                            for node in page.data["results"]
                            if node["kind"] != content_kinds.TOPIC
                        ],
                    )
                    params = page.data["more"]
                    if params is None:
                        break
                else:
                    raise self.failureException("more did not end within 10 pages")

    def test_language_variant_keeps_requested_progress_ordering(self):
        last_interacted_rank_2 = (("es-ES-3", "es-ES"), ("es-3", "es"))
        resources = (*self.VARIANT_RESOURCES, *last_interacted_rank_2)
        nodes = self._make_variant_channel(resources)
        self._login_with_variant_logs(nodes)
        response = self.client.get(
            reverse("kolibri:core:contentnodeprogress-list"),
            {
                "base_languages": "es",
                "language_variant": "es-MX",
                "channels": nodes["root"].channel_id,
                "max_results": 2,
                "kind": content_kinds.VIDEO,
                "ordering": "-last_interacted",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertCountEqual(
            [log["content_id"] for log in response.data],
            [nodes["es-ES-3"].content_id, nodes["es-3"].content_id],
        )

    def test_language_variant_reuses_labels_cache_key(self):
        nodes = self._make_variant_channel(self.VARIANT_RESOURCES)
        url = reverse("kolibri:core:contentnode-list")
        params = {
            "base_languages": "es",
            "channels": nodes["root"].channel_id,
            "max_results": 2,
        }
        cache.clear()
        process_cache.clear()
        unranked = self.client.get(url, params)
        self._make_variant_node("es-CO-1", content_kinds.VIDEO, "es-CO", nodes["root"])
        ranked = self.client.get(url, {**params, "language_variant": "es-MX"})
        self.assertEqual(ranked.data["labels"], unranked.data["labels"])

    @unittest.skipUnless(connection.vendor == "sqlite", "SQLite query plans")
    def test_language_variant_topic_index_seeks(self):
        for language_id in ("es-419", "es-MX"):
            content.Language.objects.get_or_create(
                id=language_id, defaults={"lang_code": "es"}
            )
        queryset = ContentNodeFilter(
            {"base_languages": "es", "language_variant": "es-419"},
            queryset=content.ContentNode.objects.all(),
        ).qs.order_by("_variant_lft")
        self.assertEqual(
            queryset.explain().count(
                "USING INDEX contentnode_tree_lang_lft_idx "
                "(tree_id=? AND lang_id=? AND lft>? AND lft<?)"
            ),
            3,
        )

    def _make_variant_channels(self, resources_by_name):
        return {
            name: self._make_variant_channel(resources, order=order, description=name)[
                "root"
            ].channel_id
            for order, (name, resources) in enumerate(resources_by_name)
        }

    def _make_ordered_variant_channels(self):
        channels = self._make_variant_channels(
            (
                ("coach", (("coach-es-419", "es-419"), ("coach-es-ES", "es-ES"))),
                ("es", (("es-1", "es"), ("es-en", "en"))),
                ("es-ES", (("es-ES-1", "es-ES"),)),
                ("es-MX", (("es-MX-1", "es-MX"),)),
                ("es-419", (("es-419-1", "es-419"), ("es-419-en", "en"))),
            )
        )
        content.ContentNode.objects.filter(title="coach-es-419").update(
            coach_content=True
        )
        return channels

    def _listed_variant_channels(self, url, channels, params):
        response = self.client.get(url, params)
        self.assertEqual(response.status_code, 200)
        names = {channel_id: name for name, channel_id in channels.items()}
        return [names[item["id"]] for item in response.data if item["id"] in names]

    def test_language_variant_orders_channel_lists_by_rank(self):
        channels = self._make_ordered_variant_channels()
        for prefix in ("", "public"):
            url = reverse(f"kolibri:core:{prefix}channel-list")
            for include_coach_content, expected in (
                ("true", "coach es-419 es-MX es es-ES"),
                ("false", "es-419 es-MX coach es es-ES"),
            ):
                params = {
                    "base_languages": "es",
                    "language_variant": "es-419",
                    "include_coach_content": include_coach_content,
                }
                with self.subTest(url=url, params=params):
                    self.assertEqual(
                        self._listed_variant_channels(url, channels, params),
                        expected.split(),
                    )

    def test_language_variant_without_matching_languages_keeps_channel_order(self):
        channels = self._make_variant_channels(
            # Postgres reads a bare integer in ORDER BY as a column position, so a
            # constant rank sorts by a selected column.
            (
                ("Zeta", (("es-1", "es"),)),
                ("Yankee", (("es-ES-1", "es-ES"),)),
                ("Xray", (("es-2", "es"),)),
                ("Alpha", (("es-ES-2", "es-ES"),)),
            )
        )
        for prefix in ("", "public"):
            url = reverse(f"kolibri:core:{prefix}channel-list")
            with self.subTest(url=url):
                self.assertEqual(
                    self._listed_variant_channels(
                        url,
                        channels,
                        {"base_languages": "es", "language_variant": "es-419"},
                    ),
                    ["Zeta", "Yankee", "Xray", "Alpha"],
                )

    def test_language_variant_orders_channel_lists_filtered_by_contents(self):
        channels = self._make_ordered_variant_channels()
        content.ContentNode.objects.exclude(kind=content_kinds.TOPIC).update(
            kind=content_kinds.EXERCISE, modality=modalities.QUIZ
        )
        for prefix in ("", "public"):
            url = reverse(f"kolibri:core:{prefix}channel-list")
            for content_filter in (
                "contains_exercise",
                "has_exercise",
                "contains_quiz",
            ):
                params = {
                    "base_languages": "es",
                    "language_variant": "es-419",
                    content_filter: "true",
                }
                with self.subTest(url=url, params=params):
                    self.assertEqual(
                        self._listed_variant_channels(url, channels, params),
                        ["coach", "es-419", "es-MX", "es", "es-ES"],
                    )

    def test_language_variant_ignored_in_channel_lists_outside_its_base_language(
        self,
    ):
        channels = self._make_ordered_variant_channels()
        url = reverse("kolibri:core:channel-list")
        for params, expected in (
            ({}, "coach es es-ES es-MX es-419"),
            ({"base_languages": "en"}, "es es-419"),
        ):
            with self.subTest(params=params):
                self.assertEqual(
                    self._listed_variant_channels(
                        url, channels, {**params, "language_variant": "es-419"}
                    ),
                    expected.split(),
                )

    def test_language_variant_ranks_channels_extending_the_variant(self):
        channels = self._make_variant_channels(
            (language_id, ((language_id, language_id),))
            for language_id in ("zh-Hant", "zh-Hans-CN", "zh-Hans")
        )
        self.assertEqual(
            self._listed_variant_channels(
                reverse("kolibri:core:channel-list"),
                channels,
                {"base_languages": "zh", "language_variant": "zh-hans"},
            ),
            ["zh-Hans", "zh-Hans-CN", "zh-Hant"],
        )

    def test_language_variant_without_subtag_keeps_channel_order(self):
        channels = self._make_variant_channels(
            (language_id, ((language_id, language_id),)) for language_id in ("fr", "en")
        )
        self.assertEqual(
            self._listed_variant_channels(
                reverse("kolibri:core:channel-list"),
                channels,
                {"base_languages": "en,fr", "language_variant": "en"},
            ),
            ["fr", "en"],
        )

    @unittest.skipUnless(connection.vendor == "sqlite", "SQLite query plans")
    def test_language_variant_channel_index_seeks(self):
        for language_id in ("es-419", "es-MX"):
            content.Language.objects.get_or_create(
                id=language_id, defaults={"lang_code": "es"}
            )
        queryset = ChannelMetadataFilter(
            {
                "base_languages": "es",
                "language_variant": "es-419",
                "include_coach_content": "false",
            },
            queryset=content.ChannelMetadata.objects.all(),
        ).qs
        self.assertEqual(
            queryset.explain().count(
                "USING INDEX contentnode_tree_lang_lft_idx (tree_id=? AND lang_id=?)"
            ),
            3,
        )

    def _assert_channel_listed_only_when_its_tree_matches(
        self, tagged_title, tagged_fields, listed_by_coach, counted_in_channel=True
    ):
        cache.clear()
        process_cache.clear()
        root = content.ContentNode.objects.get(title="root")
        spanish = content.Language.objects.create(id="es-MX", lang_code="es")
        english = content.Language.objects.create(id="en", lang_code="en")
        root.get_descendants().exclude(kind=content_kinds.TOPIC).update(lang=english)
        content.ContentNode.objects.filter(title=tagged_title).update(
            lang=spanish, **tagged_fields
        )
        channel = content.ChannelMetadata.objects.get(pk=root.channel_id)
        calculate_included_languages(channel)
        if counted_in_channel:
            self.assertIn(spanish, channel.included_languages.all())
        for prefix in ("", "public"):
            for include_coach_content, listed in listed_by_coach.items():
                params = {
                    "base_languages": "es",
                    "include_coach_content": include_coach_content,
                }
                with self.subTest(prefix=prefix, params=params):
                    channels = self.client.get(
                        reverse(f"kolibri:core:{prefix}channel-list"), params
                    )
                    self.assertEqual(channels.status_code, 200)
                    self.assertEqual(
                        channel.pk in [item["id"] for item in channels.data],
                        listed,
                    )
                    tree = self.client.get(
                        reverse(
                            f"kolibri:core:{prefix}contentnode_tree-detail",
                            kwargs={"pk": root.pk},
                        ),
                        params,
                    )
                    self.assertEqual(tree.status_code, 200 if listed else 404)

    def test_base_language_channel_unlisted_when_only_topic_tagged(self):
        self._assert_channel_listed_only_when_its_tree_matches(
            "root",
            {},
            {"true": False, "false": False},
        )

    def test_base_language_channel_unlisted_for_learners_when_only_coach_content(self):
        self._assert_channel_listed_only_when_its_tree_matches(
            "c1",
            {"coach_content": True},
            {"true": True, "false": False},
        )

    def test_base_language_channel_unlisted_when_only_unavailable(self):
        self._assert_channel_listed_only_when_its_tree_matches(
            "c1",
            {"available": False},
            {"true": False, "false": False},
            counted_in_channel=False,
        )

    def test_proxied_list_rejects_invalid_params_before_contacting_peer(self):
        with mock.patch.object(
            NetworkClient,
            "build_for_address",
            side_effect=NetworkLocationConnectionFailure,
        ) as build_client:
            response = self.client.get(
                reverse("kolibri:core:contentnode-list"),
                {"channels": "invalid", "baseurl": "http://example.com/"},
            )
        self.assertEqual(response.status_code, 400)
        build_client.assert_not_called()

    def test_contentnode_contains_quiz_filter(self):
        quiz_channel_id = uuid.uuid4().hex
        quiz_root = content.ContentNode.objects.create(
            pk=uuid.uuid4().hex,
            channel_id=quiz_channel_id,
            content_id=uuid.uuid4().hex,
            kind="topic",
            title="quiz root",
            available=True,
        )
        content.ChannelMetadata.objects.create(
            id=uuid.uuid4().hex,
            name="quiz channel metadata",
            root=quiz_root,
        )

        quiz_node = content.ContentNode.objects.create(
            content_id=uuid.uuid4().hex,
            channel_id=quiz_channel_id,
            description="Blah",
            id=uuid.uuid4().hex,
            license_name="GNU",
            license_owner="",
            license_description=None,
            lang_id=None,
            author="",
            title="quiz node",
            parent_id=quiz_root.id,
            kind=content_kinds.EXERCISE,
            coach_content=False,
            available=True,
            modality=modalities.QUIZ,
        )

        response = self.client.get(
            reverse("kolibri:core:contentnode-list"),
            data={"contains_quiz": True, "channels": quiz_channel_id},
        )
        returned_ids = {n["id"] for n in response.data}
        self.assertIn(quiz_node.id, returned_ids)

    def test_contentnode_contains_quiz_filter_excludes_coach_only_quizzes(self):
        quiz_channel_id = uuid.uuid4().hex
        quiz_root = content.ContentNode.objects.create(
            pk=uuid.uuid4().hex,
            channel_id=quiz_channel_id,
            content_id=uuid.uuid4().hex,
            kind=content_kinds.TOPIC,
            title="quiz root",
            available=True,
        )
        content.ContentNode.objects.create(
            id=uuid.uuid4().hex,
            content_id=uuid.uuid4().hex,
            channel_id=quiz_channel_id,
            title="coach quiz",
            parent_id=quiz_root.id,
            kind=content_kinds.EXERCISE,
            coach_content=True,
            available=True,
            modality=modalities.QUIZ,
        )

        for include_coach_content, expected_ids in (
            ("true", {quiz_root.id}),
            ("false", set()),
        ):
            with self.subTest(include_coach_content=include_coach_content):
                response = self.client.get(
                    reverse("kolibri:core:contentnode-list"),
                    data={
                        "contains_quiz": True,
                        "channels": quiz_channel_id,
                        "kind": content_kinds.TOPIC,
                        "include_coach_content": include_coach_content,
                    },
                )
                self.assertEqual({n["id"] for n in response.data}, expected_ids)

    def test_channelmetadata_contains_quiz_filter_excludes_coach_only_quizzes(self):
        quiz_root = content.ContentNode.objects.create(
            pk=uuid.uuid4().hex,
            channel_id=uuid.uuid4().hex,
            content_id=uuid.uuid4().hex,
            kind=content_kinds.TOPIC,
            title="quiz root",
            available=True,
        )
        channel = content.ChannelMetadata.objects.create(
            id=quiz_root.channel_id,
            name="coach quiz channel",
            root=quiz_root,
            public=True,
        )
        content.ContentNode.objects.create(
            id=uuid.uuid4().hex,
            content_id=uuid.uuid4().hex,
            channel_id=quiz_root.channel_id,
            title="coach quiz",
            parent=quiz_root,
            kind=content_kinds.EXERCISE,
            coach_content=True,
            available=True,
            modality=modalities.QUIZ,
        )

        for prefix in ("", "public"):
            for include_coach_content, listed in (("true", True), ("false", False)):
                params = {
                    "contains_quiz": "true",
                    "include_coach_content": include_coach_content,
                }
                with self.subTest(prefix=prefix, params=params):
                    channels = self.client.get(
                        reverse(f"kolibri:core:{prefix}channel-list"), params
                    )
                    self.assertEqual(channels.status_code, 200)
                    self.assertEqual(
                        channel.pk in [item["id"] for item in channels.data], listed
                    )
                    tree = self.client.get(
                        reverse(
                            f"kolibri:core:{prefix}contentnode_tree-detail",
                            kwargs={"pk": quiz_root.pk},
                        ),
                        params,
                    )
                    self.assertEqual(tree.status_code, 200 if listed else 404)

    def test_channelmetadata_contains_quiz_filter_false(self):
        quiz_channel_id = uuid.uuid4().hex
        quiz_root = content.ContentNode.objects.create(
            pk=uuid.uuid4().hex,
            channel_id=quiz_channel_id,
            content_id=uuid.uuid4().hex,
            kind=content_kinds.TOPIC,
            title="quiz channel root",
            available=True,
        )
        content.ChannelMetadata.objects.create(
            id=quiz_channel_id, name="quiz channel", root=quiz_root
        )
        content.ContentNode.objects.create(
            id=uuid.uuid4().hex,
            content_id=uuid.uuid4().hex,
            channel_id=quiz_channel_id,
            kind=content_kinds.EXERCISE,
            title="quiz node",
            parent=quiz_root,
            available=True,
            modality=modalities.QUIZ,
            license_name="GNU",
            license_owner="",
        )

        no_quiz_channel_id = uuid.uuid4().hex
        no_quiz_root = content.ContentNode.objects.create(
            pk=uuid.uuid4().hex,
            channel_id=no_quiz_channel_id,
            content_id=uuid.uuid4().hex,
            kind=content_kinds.TOPIC,
            title="no quiz channel root",
            available=True,
        )
        content.ChannelMetadata.objects.create(
            id=no_quiz_channel_id, name="no quiz channel", root=no_quiz_root
        )
        content.ContentNode.objects.create(
            id=uuid.uuid4().hex,
            content_id=uuid.uuid4().hex,
            channel_id=no_quiz_channel_id,
            kind=content_kinds.VIDEO,
            title="non quiz node",
            parent=no_quiz_root,
            available=True,
            license_name="GNU",
            license_owner="",
        )

        baseline = self.client.get(reverse("kolibri:core:channel-list"))
        self.assertEqual(baseline.status_code, 200)
        baseline_ids = {c["id"] for c in baseline.data}

        # contains_quiz=false should behave like baseline (no filtering)
        false_response = self.client.get(
            reverse("kolibri:core:channel-list"), {"contains_quiz": "false"}
        )
        self.assertEqual(false_response.status_code, 200)
        false_ids = {c["id"] for c in false_response.data}

        self.assertEqual(baseline_ids, false_ids)

        # Check that both channels are in the unfiltered response
        self.assertIn(quiz_channel_id, baseline_ids)
        self.assertIn(no_quiz_channel_id, baseline_ids)

    def test_modality_filter(self):
        # Create a node with a specific modality
        lesson_topic = content.ContentNode.objects.filter(
            kind=content_kinds.TOPIC
        ).first()
        course_topic = content.ContentNode.objects.filter(
            kind=content_kinds.TOPIC
        ).last()

        # Just making sure our fixtures are different so our future assertions are strong
        self.assertNotEqual(lesson_topic.id, course_topic.id)
        self.assertGreater(content.ContentNode.objects.count(), 2)

        lesson_topic.modality = modalities.LESSON
        course_topic.modality = modalities.COURSE

        # Filters will only return available nodes so just to be sure
        lesson_topic.available = True
        course_topic.available = True

        lesson_topic.save()
        course_topic.save()

        response = self.client.get(
            reverse("kolibri:core:contentnode-list"),
            data={"modality": modalities.LESSON},
        )

        self.assertEqual(response.data[0]["id"], str(lesson_topic.id))

        response = self.client.get(
            reverse("kolibri:core:contentnode-list"),
            data={"modality": modalities.COURSE},
        )

        self.assertEqual(response.data[0]["id"], str(course_topic.id))

    def test_exclude_modalities_filter(self):
        # Create a node with a specific modality
        lesson_topic = content.ContentNode.objects.filter(
            kind=content_kinds.TOPIC
        ).first()
        course_topic = content.ContentNode.objects.filter(
            kind=content_kinds.TOPIC
        ).last()

        # Just making sure our fixtures are different so our future assertions are strong
        self.assertNotEqual(lesson_topic.id, course_topic.id)
        self.assertGreater(content.ContentNode.objects.count(), 2)

        lesson_topic.modality = modalities.LESSON
        course_topic.modality = modalities.COURSE

        # Filters will only return available nodes so just to be sure
        lesson_topic.available = True
        course_topic.available = True

        lesson_topic.save()
        course_topic.save()

        response = self.client.get(
            reverse("kolibri:core:contentnode-list"),
            data={"exclude_modalities": f"{modalities.LESSON}"},
        )

        self.assertNotIn(str(lesson_topic.id), [node["id"] for node in response.data])
        self.assertIn(str(course_topic.id), [node["id"] for node in response.data])

    def test_exclude_modalities_filter_multiple(self):
        # Create a node with a specific modality
        lesson_topic = content.ContentNode.objects.filter(
            kind=content_kinds.TOPIC
        ).first()
        course_topic = content.ContentNode.objects.filter(
            kind=content_kinds.TOPIC
        ).last()

        # Just making sure our fixtures are different so our future assertions are strong
        self.assertNotEqual(lesson_topic.id, course_topic.id)
        self.assertGreater(content.ContentNode.objects.count(), 2)

        lesson_topic.modality = modalities.LESSON
        course_topic.modality = modalities.COURSE

        # Filters will only return available nodes so just to be sure
        lesson_topic.available = True
        course_topic.available = True

        lesson_topic.save()
        course_topic.save()

        response = self.client.get(
            reverse("kolibri:core:contentnode-list"),
            data={"exclude_modalities": f"{modalities.LESSON},{modalities.COURSE}"},
        )

        self.assertNotIn(str(lesson_topic.id), [node["id"] for node in response.data])
        self.assertNotIn(str(course_topic.id), [node["id"] for node in response.data])

    def test_exclude_course_ancestry_filter(self):
        # Mark c2 (a topic with children) as a Course
        course_node = content.ContentNode.objects.get(title="c2")
        course_node.modality = modalities.COURSE
        course_node.available = True
        course_node.save()

        # Get the descendants of the course node
        descendant_ids = {
            str(pk)
            for pk in content.ContentNode.objects.filter(
                tree_id=course_node.tree_id,
                lft__gt=course_node.lft,
                rght__lt=course_node.rght,
            )
            .filter(available=True)
            .values_list("id", flat=True)
        }
        self.assertGreater(len(descendant_ids), 0)

        response = self.client.get(
            reverse("kolibri:core:contentnode-list"),
            data={"exclude_course_ancestry": True},
        )

        result_ids = {node["id"] for node in response.data}

        # Course descendants should be excluded
        self.assertTrue(descendant_ids.isdisjoint(result_ids))

        # The course node itself should still be present
        self.assertIn(str(course_node.id), result_ids)

    def test_exclude_course_ancestry_filter_false(self):
        # Mark c2 as a Course
        course_node = content.ContentNode.objects.get(title="c2")
        course_node.modality = modalities.COURSE
        course_node.available = True
        course_node.save()

        descendant_ids = {
            str(pk)
            for pk in content.ContentNode.objects.filter(
                tree_id=course_node.tree_id,
                lft__gt=course_node.lft,
                rght__lt=course_node.rght,
            )
            .filter(available=True)
            .values_list("id", flat=True)
        }

        response = self.client.get(
            reverse("kolibri:core:contentnode-list"),
            data={"exclude_course_ancestry": False},
        )

        result_ids = {node["id"] for node in response.data}

        # With false, descendants should NOT be excluded
        self.assertTrue(descendant_ids.issubset(result_ids))

    def _setup_contentnode_progress(self):
        # set up data for testing progress_fraction field on content node endpoint
        facility = Facility.objects.create(name="MyFac")
        user = FacilityUser.objects.create(username="learner", facility=facility)
        user.set_password("pass")
        user.save()
        root = content.ContentNode.objects.get(title="root")
        c1 = content.ContentNode.objects.get(title="c1")
        c2 = content.ContentNode.objects.get(title="c2")
        c2c1 = content.ContentNode.objects.get(title="c2c1")
        c2c3 = content.ContentNode.objects.get(title="c2c3")
        for node, progress in [(c2c1, 0.7), (c2c3, 0.5)]:
            ContentSummaryLog.objects.create(
                user=user,
                content_id=node.content_id,
                progress=progress,
                channel_id=self.the_channel_id,
                start_timestamp=local_now(),
            )

        return facility, root, c1, c2, c2c1, c2c3

    def test_contentnode_progress_list_endpoint(self):
        facility, _root, _c1, _c2, c2c1, _c2c3 = self._setup_contentnode_progress()

        response = self.client.get(reverse("kolibri:core:contentnodeprogress-list"))

        def get_progress_fraction(node):
            return next(
                filter(lambda x: x["content_id"] == node.content_id, response.data)
            )["progress"]

        # check that there is no progress when not logged in
        self.assertEqual(len(response.data), 0)

        # check that progress is calculated appropriately when user is logged in
        self.client.login(username="learner", password="pass", facility=facility)

        response = self.client.get(reverse("kolibri:core:contentnodeprogress-list"))

        self.assertEqual(get_progress_fraction(c2c1), 0.7)

        self.assertEqual(
            set(response.data[0].keys()),
            {
                "content_id",
                "progress",
                "num_question_answered",
                "num_question_answered_correctly",
                "total_questions",
            },
        )

    def _get_contentnode_question_counts(self, attempts):
        facility, _root, _c1, _c2, c2c1, _c2c3 = self._setup_contentnode_progress()
        summarylog = ContentSummaryLog.objects.get(content_id=c2c1.content_id)
        sessionlog = ContentSessionLog.objects.create(
            user=summarylog.user,
            content_id=c2c1.content_id,
            channel_id=self.the_channel_id,
            kind=content_kinds.EXERCISE,
            start_timestamp=summarylog.start_timestamp,
        )
        try_log = MasteryLog.objects.create(
            user=summarylog.user,
            summarylog=summarylog,
            start_timestamp=summarylog.start_timestamp,
            end_timestamp=summarylog.start_timestamp + datetime.timedelta(hours=1),
            mastery_level=-1,
        )
        for attempt_index, (item, correct) in enumerate(attempts):
            end_timestamp = try_log.start_timestamp + datetime.timedelta(
                minutes=attempt_index
            )
            AttemptLog.objects.create(
                masterylog=try_log,
                sessionlog=sessionlog,
                user=summarylog.user,
                item=item,
                start_timestamp=end_timestamp,
                end_timestamp=end_timestamp,
                completion_timestamp=end_timestamp,
                correct=correct,
            )
        self.client.login(username="learner", password="pass", facility=facility)
        response = self.client.get(reverse("kolibri:core:contentnodeprogress-list"))
        progress = next(
            log for log in response.data if log["content_id"] == c2c1.content_id
        )
        return (
            progress["num_question_answered"],
            progress["num_question_answered_correctly"],
        )

    def test_contentnode_progress_counts_each_item_once(self):
        self.assertEqual(
            (3, 2),
            self._get_contentnode_question_counts(
                [("a", 1), ("a", 0), ("b", 1), ("c", 1), ("c", 1)]
            ),
        )

    def test_contentnode_progress_adds_partial_credit(self):
        self.assertEqual(
            (2, 1.5),
            self._get_contentnode_question_counts([("a", 0.5), ("b", 1)]),
        )

    def test_contentnode_progress_try_without_attempts_counts_zero(self):
        self.assertEqual((0, 0), self._get_contentnode_question_counts([]))

    def test_filtering_coach_content_anon(self):
        response = self.client.get(
            reverse("kolibri:core:contentnode-list"),
            data={"include_coach_content": False},
        )
        # TODO make content_test.json fixture more organized. Here just, hardcoding the correct count
        self.assertEqual(len(response.data), 7)

    def test_filtering_coach_content_admin(self):
        self.client.login(username=self.admin.username, password=DUMMY_PASSWORD)
        response = self.client.get(
            reverse("kolibri:core:contentnode-list"),
            data={"include_coach_content": True},
        )
        expected_output = content.ContentNode.objects.exclude(
            available=False
        ).count()  # coach_content node should be returned
        self.assertEqual(len(response.data), expected_output)

    def test_contentnode_list_search_title(self):
        response = self.client.get(
            reverse("kolibri:core:contentnode-list"), data={"search": "root"}
        )
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["title"], "root")

    def test_contentnode_list_search_description(self):
        response = self.client.get(
            reverse("kolibri:core:contentnode-list"), data={"search": "balbla1"}
        )
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["title"], "root")

    def test_contentnode_list_search_multiple_terms_all_must_match(self):
        # Each term must match somewhere in title or description.
        response = self.client.get(
            reverse("kolibri:core:contentnode-list"), data={"search": "root balbla1"}
        )
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["title"], "root")
        response = self.client.get(
            reverse("kolibri:core:contentnode-list"), data={"search": "root balbla2"}
        )
        self.assertEqual(len(response.data), 0)

    def test_contentnode_list_search_quoted_phrase(self):
        # A quoted phrase must match verbatim rather than term by term.
        response = self.client.get(
            reverse("kolibri:core:contentnode-list"), data={"search": '"root balbla1"'}
        )
        self.assertEqual(len(response.data), 0)

    def test_contentnode_list_search_drops_stopwords(self):
        response = self.client.get(
            reverse("kolibri:core:contentnode-list"), data={"search": "the root"}
        )
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["title"], "root")

    def test_contentnode_list_search_question_param(self):
        # The question parameter is treated as a keyword search.
        response = self.client.get(
            reverse("kolibri:core:contentnode-list"), data={"question": "root"}
        )
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["title"], "root")

    def test_contentnode_list_search_keywords_param(self):
        # The legacy keywords parameter is still supported.
        response = self.client.get(
            reverse("kolibri:core:contentnode-list"), data={"keywords": "root"}
        )
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["title"], "root")

    def test_contentnode_list_search_param_precedence(self):
        # search takes precedence over question and keywords.
        response = self.client.get(
            reverse("kolibri:core:contentnode-list"),
            data={"search": "root", "question": "c2c1", "keywords": "c2c2"},
        )
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["title"], "root")

    def test_contentnode_list_search_no_usable_tokens_returns_unfiltered(self):
        # A search that yields no usable tokens (only punctuation) falls back to
        # the unfiltered list rather than returning zero results, matching DRF
        # SearchFilter behaviour. This differs from the removed search viewset,
        # which returned no results for such input.
        unfiltered = self.client.get(reverse("kolibri:core:contentnode-list"))
        self.assertGreater(len(unfiltered.data), 0)
        response = self.client.get(
            reverse("kolibri:core:contentnode-list"), data={"search": "!?,"}
        )
        self.assertEqual(len(response.data), len(unfiltered.data))

    def test_contentnode_list_resource_types_param_is_ignored(self):
        # resource_types has no metadata bitmasks, so it is not a filter.
        unfiltered = self.client.get(reverse("kolibri:core:contentnode-list"))
        self.assertGreater(len(unfiltered.data), 0)
        response = self.client.get(
            reverse("kolibri:core:contentnode-list"),
            data={"resource_types": "OqyPqhxW"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), len(unfiltered.data))

    def test_publiccontentnode_list(self):
        # The public payload is the internal one minus admin_imported, which is
        # device-local state a peer has no business seeing.
        root = content.ContentNode.objects.get(title="root")
        nodes = root.get_descendants(include_self=True).filter(available=True)
        response = self.client.get(reverse("kolibri:core:publiccontentnode-list"))
        self.assertEqual(len(response.data), len(nodes))
        self._assert_nodes(response.data, nodes, with_admin_imported=False)

    def test_publiccontentnode_retrieve(self):
        node = content.ContentNode.objects.get(title="root")
        response = self.client.get(
            reverse("kolibri:core:publiccontentnode-detail", kwargs={"pk": node.id})
        )
        self._assert_node(response.data, node, with_admin_imported=False)

    def test_publiccontentnode_tree(self):
        root = content.ContentNode.objects.get(title="root")
        response = self.client.get(
            reverse(
                "kolibri:core:publiccontentnode_tree-detail", kwargs={"pk": root.id}
            )
        )
        self._recurse_and_assert([response.data], [root], with_admin_imported=False)

    def test_contentnode_tree_bad_pk_not_proxied(self):
        # An unreachable peer 404s, so a 400 proves the pk was rejected locally.
        response = self.client.get(
            reverse(
                "kolibri:core:contentnode_tree-detail", kwargs={"pk": "not-a-uuid"}
            ),
            {"baseurl": "http://127.0.0.1:1"},
        )
        self.assertEqual(response.status_code, 400)

    def test_publiccontentnode_tree_bad_pk(self):
        response = self.client.get(
            reverse(
                "kolibri:core:publiccontentnode_tree-detail",
                kwargs={"pk": "not-a-uuid"},
            )
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["error"], "Invalid UUID format.")

    def test_publiccontentnode_paginated_search_levels(self):
        self._assert_paginated_search_levels(
            self.client.get, reverse("kolibri:core:publiccontentnode-list")
        )

    def test_paginated_empty_search_ignores_later_search_params(self):
        for endpoint in ("contentnode-list", "publiccontentnode-list"):
            with self.subTest(endpoint=endpoint):
                response = self.client.get(
                    reverse(f"kolibri:core:{endpoint}"),
                    data={"max_results": 5, "search": "", "question": "fractions"},
                )
                self.assertEqual(response.status_code, 200)
                self.assertNotIn("search_level", response.data)

    def test_paginated_search_preserves_results_and_more(self):
        language = content.Language.objects.create(
            id="sw", lang_code="sw", lang_name="Swahili"
        )
        language_label = {"id": language.id, "lang_name": language.lang_name}
        for endpoint in ("contentnode-list", "publiccontentnode-list"):
            with self.subTest(endpoint=endpoint):
                url = reverse(f"kolibri:core:{endpoint}")
                unpaginated = self.client.get(url, data={"search": "c2"})
                self.assertEqual(unpaginated.status_code, 200)
                matching_nodes = content.ContentNode.objects.filter(
                    id__in=[node["id"] for node in unpaginated.data]
                ).order_by("lft", "id")
                expected_ids = list(matching_nodes.values_list("id", flat=True))
                self.assertGreater(len(expected_ids), 2)
                matching_nodes.filter(id=expected_ids[2]).update(lang=language)
                expected_labels = get_available_metadata_labels(
                    matching_nodes, endpoint == "publiccontentnode-list"
                )
                params = {"search": "c2", "max_results": 2}
                for offset in range(0, len(expected_ids), 2):
                    response = self.client.get(url, data=params)
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(
                        set(response.data),
                        {"more", "results", "labels", "search_level"},
                    )
                    self.assertEqual(response.data["search_level"], "keyword")
                    if offset == 0:
                        self.assertIn(
                            language_label, response.data["labels"]["languages"]
                        )
                    self.assertEqual(response.data["labels"], expected_labels)
                    self.assertEqual(
                        [node["id"] for node in response.data["results"]],
                        expected_ids[offset : offset + 2],
                    )
                    params = response.data["more"]
                    if offset + 2 < len(expected_ids):
                        self.assertIsNotNone(params)
                    else:
                        self.assertIsNone(params)

    def test_publiccontentnode_list_search(self):
        # The search filter lives on BaseContentNodeMixin so the public endpoint
        # supports it too: remote peers proxy keyword search to this endpoint.
        response = self.client.get(
            reverse("kolibri:core:publiccontentnode-list"), data={"search": "root"}
        )
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["title"], "root")

    def test_publiccontentnode_list_search_keywords_param(self):
        # Older remotes proxy keyword search via ?keywords=; the public endpoint
        # must keep honouring it for backwards compatibility.
        response = self.client.get(
            reverse("kolibri:core:publiccontentnode-list"), data={"keywords": "root"}
        )
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["title"], "root")

    def test_publiccontentnode_list_excludes_unlisted_channel(self):
        # A peer only lists public channels, so its content endpoints must not
        # surface nodes from unlisted (public=False) channels — otherwise a
        # search returns resources the peer cannot browse to.
        content.ChannelMetadata.objects.filter(id=self.the_channel_id).update(
            public=False
        )
        response = self.client.get(
            reverse("kolibri:core:publiccontentnode-list"), data={"search": "root"}
        )
        self.assertEqual(len(response.data), 0)
        # The internal endpoint is unaffected: locally you browse your own
        # unlisted channels.
        response = self.client.get(
            reverse("kolibri:core:contentnode-list"), data={"search": "root"}
        )
        self.assertEqual(len(response.data), 1)

    @mock.patch(
        "kolibri.core.content.viewsets.contentnode.base.allow_peer_unlisted_channel_import",
        return_value=True,
    )
    def test_publiccontentnode_list_includes_unlisted_when_allowed(self, _mock):
        # With unlisted import allowed the peer lists unlisted channels, so their
        # nodes are searchable too.
        content.ChannelMetadata.objects.filter(id=self.the_channel_id).update(
            public=False
        )
        response = self.client.get(
            reverse("kolibri:core:publiccontentnode-list"), data={"search": "root"}
        )
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["title"], "root")

    def _create_session_logs(self):
        content_ids = (
            "f2332710c2fd483386cdeb5ecbdda81f",
            "ce603df7c46b424b934348995e1b05fb",
            "481e1bda1faa445d801ceb2afbd2f42f",
        )
        channel_id = "6199dde695db4ee4ab392222d5af1e5c"
        [
            ContentSessionLog.objects.create(
                channel_id=channel_id,
                content_id=content_ids[0],
                start_timestamp=timezone.now(),
                kind="audio",
            )
            for _ in range(50)
        ]
        [
            ContentSessionLog.objects.create(
                channel_id=channel_id,
                content_id=content_ids[1],
                start_timestamp=timezone.now(),
                kind="exercise",
            )
            for _ in range(25)
        ]
        [
            ContentSessionLog.objects.create(
                channel_id=channel_id,
                content_id=content_ids[2],
                start_timestamp=timezone.now(),
                kind="document",
            )
            for _ in range(1)
        ]

        # create log for non existent content id
        # should not show up in api response
        ContentSessionLog.objects.create(
            channel_id=uuid.uuid4().hex,
            content_id=uuid.uuid4().hex,
            start_timestamp=timezone.now(),
            kind="content",
        )
        return content_ids

    def test_popular(self):
        expected_content_ids = self._create_session_logs()
        response = self.client.get(
            reverse("kolibri:core:usercontentnode-list"), data={"popular": True}
        )
        response_content_ids = {node["content_id"] for node in response.json()}
        self.assertSetEqual(set(expected_content_ids), response_content_ids)

    def test_popular_no_coach_content(self):
        expected_content_ids = self._create_session_logs()
        node = content.ContentNode.objects.get(content_id=expected_content_ids[0])
        node.coach_content = True
        node.save()
        expected_content_ids = expected_content_ids[1:]
        response = self.client.get(
            reverse("kolibri:core:usercontentnode-list"),
            data={"popular": True, "include_coach_content": False},
        )
        response_content_ids = {node["content_id"] for node in response.json()}
        self.assertSetEqual(set(expected_content_ids), response_content_ids)

    def test_popular_coach_has_coach_content(self):
        coach = FacilityUser.objects.create(username="coach", facility=self.facility)
        coach.set_password(DUMMY_PASSWORD)
        coach.save()
        self.facility.add_coach(coach)
        expected_content_ids = self._create_session_logs()
        node = content.ContentNode.objects.get(content_id=expected_content_ids[0])
        node.coach_content = True
        node.save()
        self.client.login(username="coach", password=DUMMY_PASSWORD)
        response = self.client.get(
            reverse("kolibri:core:usercontentnode-list"),
            data={"popular": True, "include_coach_content": True},
        )
        response_content_ids = {node["content_id"] for node in response.json()}
        self.assertSetEqual(set(expected_content_ids), response_content_ids)

    @override_settings(
        CACHES={
            **settings.CACHES,
            "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"},
        }
    )
    def test_popular_ranks_and_caches_per_base_languages(self):
        cache.clear()
        views = {f"en-{i}": 3 for i in range(20)}
        views.update({"en-least": 2, "es-MX-1": 1, "fr-1": 1})
        nodes = self._make_variant_channel(
            [(title, title.rpartition("-")[0]) for title in views]
        )
        for title, count in views.items():
            for _ in range(count):
                ContentSessionLog.objects.create(
                    channel_id=nodes[title].channel_id,
                    content_id=nodes[title].content_id,
                    start_timestamp=timezone.now(),
                    kind=content_kinds.VIDEO,
                )
        most_viewed = {f"en-{i}" for i in range(20)}
        for params, expected in (
            ({}, most_viewed),
            ({"base_languages": "fr"}, {"fr-1"}),
            ({"base_languages": "es"}, {"es-MX-1"}),
            ({"base_languages": "fr,es"}, {"es-MX-1", "fr-1"}),
            ({"base_languages": "en"}, most_viewed),
        ):
            with self.subTest(params=params):
                response = self.client.get(
                    reverse("kolibri:core:usercontentnode-list"),
                    data={"popular": True, **params},
                )
                self.assertEqual({node["title"] for node in response.json()}, expected)
        cache.clear()

    def _create_summary_logs(self):
        facility = Facility.objects.create(name="MyFac")
        user = FacilityUser.objects.create(username="user", facility=facility)
        content_ids = ("f2332710c2fd483386cdeb5ecbdda81f",)
        channel_id = "6199dde695db4ee4ab392222d5af1e5c"
        ContentSummaryLog.objects.create(
            channel_id=channel_id,
            content_id=content_ids[0],
            user_id=user.id,
            start_timestamp=timezone.now(),
            kind="audio",
            progress=0.5,
        )
        # create log with progress of 1
        # should not show up in api response
        ContentSummaryLog.objects.create(
            channel_id=channel_id,
            content_id="ce603df7c46b424b934348995e1b05fb",
            user_id=user.id,
            progress=1,
            start_timestamp=timezone.now(),
            kind="audio",
        )

        # create log for non existent content id
        # should not show up in api response
        ContentSummaryLog.objects.create(
            channel_id=uuid.uuid4().hex,
            content_id=uuid.uuid4().hex,
            user_id=user.id,
            start_timestamp=timezone.now(),
            kind="content",
            progress=0.5,
        )
        user.set_password(DUMMY_PASSWORD)
        user.save()
        return user, content_ids

    def test_resume(self):
        user, expected_content_ids = self._create_summary_logs()
        self.client.login(username=user.username, password=DUMMY_PASSWORD)
        response = self.client.get(
            reverse("kolibri:core:usercontentnode-list"), data={"resume": True}
        )
        response_content_ids = {node["content_id"] for node in response.json()}
        self.assertSetEqual(set(expected_content_ids), response_content_ids)

    def test_resume_zero_cache(self):
        user, _expected_content_ids = self._create_summary_logs()
        self.client.login(username=user.username, password=DUMMY_PASSWORD)
        response = self.client.get(
            reverse("kolibri:core:usercontentnode-list"), data={"resume": True}
        )
        self.assertEqual(response.headers["Cache-Control"], "max-age=0")

    def _create_resumable_logs(self):
        facility = Facility.objects.create(name="MyFac")
        user = FacilityUser.objects.create(username="user", facility=facility)
        user.set_password(DUMMY_PASSWORD)
        user.save()
        content_ids = list(
            content.ContentNode.objects.filter(available=True)
            .exclude(kind=content_kinds.TOPIC)
            .order_by("content_id")
            .values_list("content_id", flat=True)
            .distinct()[:3]
        )
        now = local_now()
        for index, content_id in enumerate(content_ids):
            ContentSummaryLog.objects.create(
                channel_id=self.the_channel_id,
                content_id=content_id,
                user_id=user.id,
                start_timestamp=now,
                end_timestamp=now - datetime.timedelta(minutes=index),
                kind="audio",
                progress=0.5,
            )
        self.client.login(username=user.username, password=DUMMY_PASSWORD)
        return set(
            content.ContentNode.objects.filter(
                available=True, content_id__in=content_ids
            ).values_list("id", flat=True)
        )

    RESUME_PARAMS: ClassVar[dict] = {
        "resume": True,
        "ordering": "-last_interacted",
        "max_results": 1,
    }

    def test_resume_follows_more_to_last_page(self):
        with timezone.override(pytz.utc):
            expected_ids = self._create_resumable_logs()
            seen_ids = follow_more(
                self,
                reverse("kolibri:core:usercontentnode-list"),
                len(expected_ids) + 1,
                **self.RESUME_PARAMS,
            )
        self.assertEqual(len(seen_ids), len(set(seen_ids)))
        self.assertSetEqual(set(seen_ids), expected_ids)

    def test_resume_follows_more_to_last_page_outside_utc(self):
        with timezone.override(pytz.timezone("Africa/Nairobi")):
            expected_ids = self._create_resumable_logs()
            seen_ids = follow_more(
                self,
                reverse("kolibri:core:usercontentnode-list"),
                len(expected_ids) + 1,
                **self.RESUME_PARAMS,
            )
        self.assertEqual(len(seen_ids), len(set(seen_ids)))
        self.assertSetEqual(set(seen_ids), expected_ids)

    def test_resume_invalid_cursor_position(self):
        self._create_resumable_logs()
        for position in ("abc", "", "5", "None", "0001-01-01 00:00:00+14:00"):
            with self.subTest(position=position):
                response = self.client.get(
                    reverse("kolibri:core:usercontentnode-list"),
                    data={**self.RESUME_PARAMS, "cursor": encode_cursor(p=position)},
                )
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.data[0]["metadata"]["field"], "cursor")

    def test_resume_out_of_range_cursor_position_outside_utc(self):
        self._create_resumable_logs()
        for zone, position in (
            ("Africa/Nairobi", "0001-01-01 00:00:00"),
            ("Africa/Nairobi", "0001-01-01T00:00:00"),
            ("Asia/Kolkata", "0001-01-01 00:00:00"),
            ("America/Los_Angeles", "9999-12-31 23:59:59"),
            ("Etc/GMT-3", "0001-01-01 00:00:00"),
            ("Etc/GMT+12", "9999-12-31 23:59:59"),
        ):
            for url_name in ("usercontentnode-list", "contentnodeprogress-list"):
                with self.subTest(
                    zone=zone, position=position, url_name=url_name
                ), timezone.override(pytz.timezone(zone)):
                    response = self.client.get(
                        reverse(f"kolibri:core:{url_name}"),
                        data={
                            **self.RESUME_PARAMS,
                            "cursor": encode_cursor(p=position),
                        },
                    )
                    self.assertEqual(response.status_code, 400)
                    self.assertEqual(response.data[0]["metadata"]["field"], "cursor")

    def test_next_steps_prereq(self):
        facility = Facility.objects.create(name="MyFac")
        user = FacilityUser.objects.create(username="user", facility=facility)
        root = content.ContentNode.objects.get(title="root")
        ContentSummaryLog.objects.create(
            channel_id=root.channel_id,
            content_id=root.content_id,
            user_id=user.id,
            progress=1,
            start_timestamp=timezone.now(),
            kind="audio",
        )
        user.set_password(DUMMY_PASSWORD)
        user.save()
        self.client.login(username=user.username, password=DUMMY_PASSWORD)
        post_req = root.prerequisite_for.first()
        expected_content_ids = (post_req.content_id,)
        response = self.client.get(
            reverse("kolibri:core:usercontentnode-list"), data={"next_steps": True}
        )
        response_content_ids = {node["content_id"] for node in response.json()}
        self.assertSetEqual(set(expected_content_ids), response_content_ids)

    def test_next_steps_prereq_zero_cache(self):
        facility = Facility.objects.create(name="MyFac")
        user = FacilityUser.objects.create(username="user", facility=facility)
        root = content.ContentNode.objects.get(title="root")
        ContentSummaryLog.objects.create(
            channel_id=root.channel_id,
            content_id=root.content_id,
            user_id=user.id,
            progress=1,
            start_timestamp=timezone.now(),
            kind="audio",
        )
        user.set_password(DUMMY_PASSWORD)
        user.save()
        self.client.login(username=user.username, password=DUMMY_PASSWORD)
        response = self.client.get(
            reverse("kolibri:core:usercontentnode-list"), data={"next_steps": True}
        )
        self.assertEqual(response.headers["Cache-Control"], "max-age=0")

    def test_next_steps_prereq_in_progress(self):
        facility = Facility.objects.create(name="MyFac")
        user = FacilityUser.objects.create(username="user", facility=facility)
        root = content.ContentNode.objects.get(title="root")
        ContentSummaryLog.objects.create(
            channel_id=root.channel_id,
            content_id=root.content_id,
            user_id=user.id,
            progress=1,
            start_timestamp=timezone.now(),
            kind="audio",
        )
        user.set_password(DUMMY_PASSWORD)
        user.save()
        self.client.login(username=user.username, password=DUMMY_PASSWORD)
        post_req = root.prerequisite_for.first()
        ContentSummaryLog.objects.create(
            channel_id=post_req.channel_id,
            content_id=post_req.content_id,
            user_id=user.id,
            progress=0.5,
            start_timestamp=timezone.now(),
            kind="audio",
        )
        expected_content_ids = []
        response = self.client.get(
            reverse("kolibri:core:usercontentnode-list"), data={"next_steps": True}
        )
        response_content_ids = {node["content_id"] for node in response.json()}
        self.assertSetEqual(set(expected_content_ids), response_content_ids)

    def test_next_steps_prereq_coach_content_not_coach(self):
        facility = Facility.objects.create(name="MyFac")
        user = FacilityUser.objects.create(username="user", facility=facility)
        root = content.ContentNode.objects.get(title="root")
        ContentSummaryLog.objects.create(
            channel_id=root.channel_id,
            content_id=root.content_id,
            user_id=user.id,
            progress=1,
            start_timestamp=timezone.now(),
            kind="audio",
        )
        user.set_password(DUMMY_PASSWORD)
        user.save()
        self.client.login(username=user.username, password=DUMMY_PASSWORD)
        post_req = root.prerequisite_for.first()
        post_req.coach_content = True
        post_req.save()
        response = self.client.get(
            reverse("kolibri:core:usercontentnode-list"), data={"next_steps": True}
        )
        response_content_ids = {node["content_id"] for node in response.json()}
        self.assertSetEqual(set(), response_content_ids)

    def test_next_steps_prereq_coach_content_coach(self):
        facility = Facility.objects.create(name="MyFac")
        user = FacilityUser.objects.create(username="user", facility=facility)
        facility.add_coach(user)
        root = content.ContentNode.objects.get(title="root")
        ContentSummaryLog.objects.create(
            channel_id=root.channel_id,
            content_id=root.content_id,
            user_id=user.id,
            progress=1,
            start_timestamp=timezone.now(),
            kind="audio",
        )
        user.set_password(DUMMY_PASSWORD)
        user.save()
        self.client.login(username=user.username, password=DUMMY_PASSWORD)
        post_req = root.prerequisite_for.first()
        post_req.coach_content = True
        post_req.save()
        expected_content_ids = (post_req.content_id,)
        response = self.client.get(
            reverse("kolibri:core:usercontentnode-list"), data={"next_steps": True}
        )
        response_content_ids = {node["content_id"] for node in response.json()}
        self.assertSetEqual(set(expected_content_ids), response_content_ids)

    def test_next_steps_sibling(self):
        facility = Facility.objects.create(name="MyFac")
        user = FacilityUser.objects.create(username="user", facility=facility)
        node = content.ContentNode.objects.get(
            content_id="ce603df7c46b424b934348995e1b05fb"
        )
        ContentSummaryLog.objects.create(
            channel_id=node.channel_id,
            content_id=node.content_id,
            user_id=user.id,
            progress=1,
            start_timestamp=timezone.now(),
            kind="audio",
        )
        user.set_password(DUMMY_PASSWORD)
        user.save()
        self.client.login(username=user.username, password=DUMMY_PASSWORD)
        sibling = node.get_next_sibling()
        expected_content_ids = (sibling.content_id,)
        spanish, _ = content.Language.objects.get_or_create(
            id="es", defaults={"lang_code": "es"}
        )
        content.ContentNode.objects.filter(pk=node.pk).update(lang=spanish)
        content.ContentNode.objects.filter(pk=sibling.pk).update(
            lang=spanish, kind=content_kinds.EXERCISE, modality=modalities.QUIZ
        )
        for params in ({}, {"base_languages": "es"}, {"contains_quiz": "true"}):
            with self.subTest(params=params):
                response = self.client.get(
                    reverse("kolibri:core:usercontentnode-list"),
                    data={"next_steps": True, **params},
                )
                self.assertEqual(response.status_code, 200)
                if "contains_quiz" not in params:
                    response_content_ids = {
                        node["content_id"] for node in response.json()
                    }
                    self.assertSetEqual(set(expected_content_ids), response_content_ids)

    def test_next_steps_unlocked_by_completion_in_another_language(self):
        nodes = self._make_variant_channel(
            (("en-1", "en"), ("es-1", "es"), ("en-2", "en"), ("fr-1", "fr"))
        )
        nodes["es-1"].has_prerequisite.add(nodes["en-2"])
        user = FacilityUser.objects.create(username="user", facility=self.facility)
        user.set_password(DUMMY_PASSWORD)
        user.save()
        self.client.login(username=user.username, password=DUMMY_PASSWORD)
        for completed in ("en-1", "en-2"):
            with self.subTest(completed=completed):
                ContentSummaryLog.objects.all().delete()
                ContentSummaryLog.objects.create(
                    channel_id=nodes[completed].channel_id,
                    content_id=nodes[completed].content_id,
                    user_id=user.id,
                    progress=1,
                    start_timestamp=timezone.now(),
                    kind=content_kinds.VIDEO,
                )
                response = self.client.get(
                    reverse("kolibri:core:usercontentnode-list"),
                    data={"next_steps": True, "base_languages": "es"},
                )
                self.assertEqual([node["title"] for node in response.json()], ["es-1"])

    def test_next_steps_sibling_in_progress(self):
        facility = Facility.objects.create(name="MyFac")
        user = FacilityUser.objects.create(username="user", facility=facility)
        node = content.ContentNode.objects.get(
            content_id="ce603df7c46b424b934348995e1b05fb"
        )
        ContentSummaryLog.objects.create(
            channel_id=node.channel_id,
            content_id=node.content_id,
            user_id=user.id,
            progress=1,
            start_timestamp=timezone.now(),
            kind="audio",
        )
        user.set_password(DUMMY_PASSWORD)
        user.save()
        self.client.login(username=user.username, password=DUMMY_PASSWORD)
        sibling = node.get_next_sibling()
        ContentSummaryLog.objects.create(
            channel_id=sibling.channel_id,
            content_id=sibling.content_id,
            user_id=user.id,
            progress=0.5,
            start_timestamp=timezone.now(),
            kind="audio",
        )
        expected_content_ids = []
        response = self.client.get(
            reverse("kolibri:core:usercontentnode-list"), data={"next_steps": True}
        )
        response_content_ids = {node["content_id"] for node in response.json()}
        self.assertSetEqual(set(expected_content_ids), response_content_ids)

    def test_next_steps_sibling_coach_content_not_coach(self):
        facility = Facility.objects.create(name="MyFac")
        user = FacilityUser.objects.create(username="user", facility=facility)
        node = content.ContentNode.objects.get(
            content_id="ce603df7c46b424b934348995e1b05fb"
        )
        ContentSummaryLog.objects.create(
            channel_id=node.channel_id,
            content_id=node.content_id,
            user_id=user.id,
            progress=1,
            start_timestamp=timezone.now(),
            kind="audio",
        )
        user.set_password(DUMMY_PASSWORD)
        user.save()
        self.client.login(username=user.username, password=DUMMY_PASSWORD)
        sibling = node.get_next_sibling()
        sibling.coach_content = True
        sibling.save()
        response = self.client.get(
            reverse("kolibri:core:usercontentnode-list"), data={"next_steps": True}
        )
        response_content_ids = {node["content_id"] for node in response.json()}
        self.assertSetEqual(set(), response_content_ids)

    def test_next_steps_sibling_coach_content_coach(self):
        facility = Facility.objects.create(name="MyFac")
        user = FacilityUser.objects.create(username="user", facility=facility)
        facility.add_coach(user)
        node = content.ContentNode.objects.get(
            content_id="ce603df7c46b424b934348995e1b05fb"
        )
        ContentSummaryLog.objects.create(
            channel_id=node.channel_id,
            content_id=node.content_id,
            user_id=user.id,
            progress=1,
            start_timestamp=timezone.now(),
            kind="audio",
        )
        user.set_password(DUMMY_PASSWORD)
        user.save()
        self.client.login(username=user.username, password=DUMMY_PASSWORD)
        sibling = node.get_next_sibling()
        sibling.coach_content = True
        sibling.save()
        expected_content_ids = (sibling.content_id,)
        response = self.client.get(
            reverse("kolibri:core:usercontentnode-list"), data={"next_steps": True}
        )
        response_content_ids = {node["content_id"] for node in response.json()}
        self.assertSetEqual(set(expected_content_ids), response_content_ids)

    def test_next_steps_sibling_with_prerequisites_listed_once(self):
        facility = Facility.objects.create(name="MyFac")
        user = FacilityUser.objects.create(username="user", facility=facility)
        node = content.ContentNode.objects.get(
            content_id="ce603df7c46b424b934348995e1b05fb"
        )
        ContentSummaryLog.objects.create(
            channel_id=node.channel_id,
            content_id=node.content_id,
            user_id=user.id,
            progress=1,
            start_timestamp=timezone.now(),
            kind="audio",
        )
        user.set_password(DUMMY_PASSWORD)
        user.save()
        self.client.login(username=user.username, password=DUMMY_PASSWORD)
        sibling = node.get_next_sibling()
        # Two prerequisites, neither completed: the sibling must still be
        # listed once, not once per prerequisite.
        prerequisites = list(
            content.ContentNode.objects.exclude(pk__in=[node.pk, sibling.pk])
            .exclude(kind=content_kinds.TOPIC)
            .exclude(lft=node.rght + 1)
            .exclude(has_prerequisite=node)[:2]
        )
        self.assertEqual(len(prerequisites), 2)
        sibling.has_prerequisite.add(*prerequisites)
        response = self.client.get(
            reverse("kolibri:core:usercontentnode-list"), data={"next_steps": True}
        )
        # Compare as a list: a set would hide a repeated node.
        self.assertEqual([node["id"] for node in response.json()], [sibling.id])

    def test_next_steps_sibling_from_completed_channel_only(self):
        def make_node(channel_id, kind, parent=None):
            return content.ContentNode.objects.create(
                id=uuid.uuid4().hex,
                channel_id=channel_id,
                content_id=uuid.uuid4().hex,
                title=kind,
                kind=kind,
                parent=parent,
                available=True,
            )

        def make_channel():
            channel_id = uuid.uuid4().hex
            root = make_node(channel_id, content_kinds.TOPIC)
            content.ChannelMetadata.objects.create(
                id=channel_id, name=channel_id, root=root, public=True
            )
            return [make_node(channel_id, content_kinds.VIDEO, root) for _ in range(3)]

        a_first, a_second, _ = make_channel()
        _, b_second, b_third = make_channel()
        self.assertEqual(b_second.lft, a_first.rght + 1)

        facility = Facility.objects.create(name="MyFac")
        user = FacilityUser.objects.create(username="user", facility=facility)
        user.set_password(DUMMY_PASSWORD)
        user.save()
        self.client.login(username=user.username, password=DUMMY_PASSWORD)

        def complete(node):
            ContentSummaryLog.objects.create(
                channel_id=node.channel_id,
                content_id=node.content_id,
                user_id=user.id,
                progress=1,
                start_timestamp=timezone.now(),
                kind=node.kind,
            )

        def next_step_ids():
            response = self.client.get(
                reverse("kolibri:core:usercontentnode-list"),
                data={"next_steps": True},
            )
            self.assertEqual(response.status_code, 200)
            return [node["id"] for node in response.json()]

        complete(a_first)
        self.assertEqual(next_step_ids(), [a_second.id])

        complete(b_second)
        self.assertEqual(next_step_ids(), [a_second.id, b_third.id])

    def test_lesson_filter(self):
        classroom = Classroom.objects.create(name="classroom", parent=self.facility)
        user = FacilityUser.objects.create(username="user", facility=self.facility)
        classroom.add_member(user)
        node = content.ContentNode.objects.get(
            content_id="ce603df7c46b424b934348995e1b05fb"
        )

        resources = [
            {
                "contentnode_id": node.id,
                "content_id": node.content_id,
                "channel_id": node.channel_id,
            }
        ]

        own_lesson = Lesson.objects.create(
            title="Lesson",
            collection=classroom,
            created_by=self.admin,
            is_active=True,
            resources=resources,
        )
        LessonAssignment.objects.create(
            lesson=own_lesson, assigned_by=self.admin, collection=classroom
        )
        user.set_password(DUMMY_PASSWORD)
        user.save()
        self.client.login(username=user.username, password=DUMMY_PASSWORD)
        response = self.client.get(
            reverse("kolibri:core:usercontentnode-list"), data={"lesson": own_lesson.id}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["content_id"], node.content_id)

    def test_lesson_filter_not_own_lesson(self):
        classroom = Classroom.objects.create(name="classroom", parent=self.facility)
        user = FacilityUser.objects.create(username="user", facility=self.facility)
        node = content.ContentNode.objects.get(
            content_id="ce603df7c46b424b934348995e1b05fb"
        )

        resources = [
            {
                "contentnode_id": node.id,
                "content_id": node.content_id,
                "channel_id": node.channel_id,
            }
        ]

        own_lesson = Lesson.objects.create(
            title="Lesson",
            collection=classroom,
            created_by=self.admin,
            is_active=True,
            resources=resources,
        )
        LessonAssignment.objects.create(
            lesson=own_lesson, assigned_by=self.admin, collection=classroom
        )
        user.set_password(DUMMY_PASSWORD)
        user.save()
        self.client.login(username=user.username, password=DUMMY_PASSWORD)
        response = self.client.get(
            reverse("kolibri:core:usercontentnode-list"), data={"lesson": own_lesson.id}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 0)

    def test_lesson_filter_multiple_assignment(self):
        classroom = Classroom.objects.create(name="classroom", parent=self.facility)
        user = FacilityUser.objects.create(username="user", facility=self.facility)
        classroom.add_member(user)
        node = content.ContentNode.objects.get(
            content_id="ce603df7c46b424b934348995e1b05fb"
        )

        resources = [
            {
                "contentnode_id": node.id,
                "content_id": node.content_id,
                "channel_id": node.channel_id,
            }
        ]

        own_lesson = Lesson.objects.create(
            title="Lesson",
            collection=classroom,
            created_by=self.admin,
            is_active=True,
            resources=resources,
        )
        LessonAssignment.objects.create(
            lesson=own_lesson, assigned_by=self.admin, collection=classroom
        )
        user.set_password(DUMMY_PASSWORD)
        user.save()
        self.client.login(username=user.username, password=DUMMY_PASSWORD)
        group = LearnerGroup.objects.create(name="Own Group", parent=classroom)
        group.add_member(user)
        LessonAssignment.objects.create(
            lesson=own_lesson, assigned_by=self.admin, collection=group
        )
        self.client.login(username=user.username, password=DUMMY_PASSWORD)
        response = self.client.get(
            reverse("kolibri:core:usercontentnode-list"), data={"lesson": own_lesson.id}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["content_id"], node.content_id)

    def test_remote_content_node_missing_attributes(self):
        with mock.patch("kolibri.core.content.viewsets.remote.NetworkClient") as nc:
            mock_response = mock.Mock()
            mock_response.headers = {}
            mock_response.status_code = 200
            expected = content.ContentNode.objects.get(title="c2c2")
            assessmentmetadata = (
                expected.assessmentmetadata.all()
                .values(
                    "assessment_item_ids",
                    "number_of_assessments",
                    "mastery_model",
                    "randomize",
                    "is_manipulable",
                    "contentnode",
                )
                .first()
            )
            thumbnail = None
            files = []

            for f in expected.files.all():
                file = {}
                for field in [
                    "id",
                    "priority",
                    "preset",
                    "supplementary",
                    "thumbnail",
                ]:
                    file[field] = getattr(f, field)
                file["checksum"] = f.local_file_id
                for field in [
                    "available",
                    "file_size",
                    "extension",
                ]:
                    file[field] = getattr(f.local_file, field)
                file["lang"] = self.map_language(f.lang)
                file["storage_url"] = f.get_storage_url()
                if self.baseurl and file["storage_url"]:
                    file["storage_url"] += f"?baseurl={self.baseurl}"
                files.append(file)
                if f.thumbnail:
                    thumbnail = f.get_storage_url()
                    if self.baseurl and thumbnail:
                        thumbnail += f"?baseurl={self.baseurl}"

            expected_modality = modalities.COURSE
            expected_old_data = {
                "id": expected.id,
                "available": expected.available,
                "author": expected.author,
                "channel_id": expected.channel_id,
                "coach_content": expected.coach_content,
                "content_id": expected.content_id,
                "description": expected.description,
                "duration": expected.duration,
                "learning_activities": (
                    expected.learning_activities.split(",")
                    if expected.learning_activities
                    else []
                ),
                "grade_levels": (
                    expected.grade_levels.split(",") if expected.grade_levels else []
                ),
                "resource_types": (
                    expected.resource_types.split(",")
                    if expected.resource_types
                    else []
                ),
                "accessibility_labels": (
                    expected.accessibility_labels.split(",")
                    if expected.accessibility_labels
                    else []
                ),
                "categories": (
                    expected.categories.split(",") if expected.categories else []
                ),
                "kind": expected.kind,
                "lang": self.map_language(expected.lang),
                "license_description": expected.license_description,
                "license_name": expected.license_name,
                "license_owner": expected.license_owner,
                "num_coach_contents": expected.num_coach_contents,
                "options": {
                    "modality": expected_modality,
                },
                "parent": expected.parent_id,
                "sort_order": expected.sort_order,
                "title": expected.title,
                "lft": expected.lft,
                "rght": expected.rght,
                "tree_id": expected.tree_id,
                "ancestors": [],
                "tags": list(
                    expected.tags.all()
                    .order_by("tag_name")
                    .values_list("tag_name", flat=True)
                ),
                "thumbnail": thumbnail,
                "assessmentmetadata": assessmentmetadata,
                "is_leaf": expected.kind != "topic",
                "files": files,
                "admin_imported": bool(expected.admin_imported),
            }
            mock_response.json.return_value = expected_old_data
            mock_client = mock.MagicMock()
            mock_client.get.return_value = mock_response
            nc.build_for_address.return_value = mock_client
            response = self.client.get(
                reverse("kolibri:core:contentnode-detail", kwargs={"pk": expected.id}),
                data={"baseurl": "http://example.com/"},
            )
            self.assertEqual(response.data["learner_needs"], [])
            self.assertEqual(response.data["on_device_resources"], None)
            self.assertEqual(response.data["modality"], modalities.COURSE)

    def test_remote_content_node_missing_modality(self):
        with mock.patch("kolibri.core.content.viewsets.remote.NetworkClient") as nc:
            mock_response = mock.Mock()
            mock_response.headers = {}
            mock_response.status_code = 200
            expected = content.ContentNode.objects.get(title="c2c2")
            assessmentmetadata = (
                expected.assessmentmetadata.all()
                .values(
                    "assessment_item_ids",
                    "number_of_assessments",
                    "mastery_model",
                    "randomize",
                    "is_manipulable",
                    "contentnode",
                )
                .first()
            )
            thumbnail = None
            files = []

            for f in expected.files.all():
                file = {}
                for field in [
                    "id",
                    "priority",
                    "preset",
                    "supplementary",
                    "thumbnail",
                ]:
                    file[field] = getattr(f, field)
                file["checksum"] = f.local_file_id
                for field in [
                    "available",
                    "file_size",
                    "extension",
                ]:
                    file[field] = getattr(f.local_file, field)
                file["lang"] = self.map_language(f.lang)
                file["storage_url"] = f.get_storage_url()
                if self.baseurl and file["storage_url"]:
                    file["storage_url"] += f"?baseurl={self.baseurl}"
                files.append(file)
                if f.thumbnail:
                    thumbnail = f.get_storage_url()
                    if self.baseurl and thumbnail:
                        thumbnail += f"?baseurl={self.baseurl}"

            expected_old_data = {
                "id": expected.id,
                "available": expected.available,
                "author": expected.author,
                "channel_id": expected.channel_id,
                "coach_content": expected.coach_content,
                "content_id": expected.content_id,
                "description": expected.description,
                "duration": expected.duration,
                "learning_activities": (
                    expected.learning_activities.split(",")
                    if expected.learning_activities
                    else []
                ),
                "grade_levels": (
                    expected.grade_levels.split(",") if expected.grade_levels else []
                ),
                "resource_types": (
                    expected.resource_types.split(",")
                    if expected.resource_types
                    else []
                ),
                "accessibility_labels": (
                    expected.accessibility_labels.split(",")
                    if expected.accessibility_labels
                    else []
                ),
                "categories": (
                    expected.categories.split(",") if expected.categories else []
                ),
                "kind": expected.kind,
                "lang": self.map_language(expected.lang),
                "license_description": expected.license_description,
                "license_name": expected.license_name,
                "license_owner": expected.license_owner,
                "num_coach_contents": expected.num_coach_contents,
                # options is empty, no modality provided
                "options": {},
                "parent": expected.parent_id,
                "sort_order": expected.sort_order,
                "title": expected.title,
                "lft": expected.lft,
                "rght": expected.rght,
                "tree_id": expected.tree_id,
                "ancestors": [],
                "tags": list(
                    expected.tags.all()
                    .order_by("tag_name")
                    .values_list("tag_name", flat=True)
                ),
                "thumbnail": thumbnail,
                "assessmentmetadata": assessmentmetadata,
                "is_leaf": expected.kind != "topic",
                "files": files,
                "admin_imported": bool(expected.admin_imported),
            }
            mock_response.json.return_value = expected_old_data
            mock_client = mock.MagicMock()
            mock_client.get.return_value = mock_response
            nc.build_for_address.return_value = mock_client
            response = self.client.get(
                reverse("kolibri:core:contentnode-detail", kwargs={"pk": expected.id}),
                data={"baseurl": "http://example.com/"},
            )
            self.assertEqual(response.data["learner_needs"], [])
            self.assertEqual(response.data["on_device_resources"], None)
            self.assertEqual(response.data["modality"], None)

    def _proxied_search_params(self, device_info, query_param="search"):
        # Issue a proxied search to a remote with the given device_info and
        # return the query params we actually forwarded to it.
        with mock.patch("kolibri.core.content.viewsets.remote.NetworkClient") as nc:
            mock_response = mock.Mock()
            mock_response.headers = {}
            mock_response.status_code = 200
            mock_response.json.return_value = []
            mock_client = mock.MagicMock()
            mock_client.get.return_value = mock_response
            mock_client.device_info = device_info
            nc.build_for_address.return_value = mock_client
            self.client.get(
                reverse("kolibri:core:contentnode-list"),
                data={"baseurl": "http://example.com/", query_param: "root"},
            )
            return mock_client.get.call_args[1]["params"]

    def test_proxied_search_param_preserved_for_new_remote(self):
        # A remote new enough to expose ?search= receives the request unchanged.
        params = self._proxied_search_params(
            {"application": "kolibri", "kolibri_version": "0.20.0"}
        )
        self.assertEqual(params["search"], "root")
        self.assertNotIn("keywords", params)

    def test_proxied_search_param_rewritten_for_old_remote(self):
        # A remote predating ?search= gets the legacy ?keywords= it understands.
        params = self._proxied_search_params(
            {"application": "kolibri", "kolibri_version": "0.19.0"}
        )
        self.assertEqual(params["keywords"], "root")
        self.assertNotIn("search", params)

    def test_proxied_search_param_rewritten_for_unknown_remote(self):
        # When the remote version/application is unknown, fall back to the
        # universally-understood ?keywords= param.
        params = self._proxied_search_params(
            {"application": "studio", "kolibri_version": ""}
        )
        self.assertEqual(params["keywords"], "root")
        self.assertNotIn("search", params)

    def test_proxied_search_param_rewritten_for_unparseable_version(self):
        # A non-empty but unparseable version (e.g. a development build) falls
        # back to ?keywords= rather than raising an unhandled error.
        params = self._proxied_search_params(
            {"application": "kolibri", "kolibri_version": "dev"}
        )
        self.assertEqual(params["keywords"], "root")

    def test_proxied_question_param_preserved_for_new_remote(self):
        # Full-text search sends ?question=; a remote new enough to expose it
        # receives the request unchanged.
        params = self._proxied_search_params(
            {"application": "kolibri", "kolibri_version": "0.20.0"},
            query_param="question",
        )
        self.assertEqual(params["question"], "root")
        self.assertNotIn("keywords", params)

    def test_proxied_question_param_rewritten_for_old_remote(self):
        # A remote predating ?question= gets the legacy ?keywords= it
        # understands, so full-text search still filters instead of returning
        # every node unfiltered.
        params = self._proxied_search_params(
            {"application": "kolibri", "kolibri_version": "0.19.0"},
            query_param="question",
        )
        self.assertEqual(params["keywords"], "root")
        self.assertNotIn("question", params)
        self.assertNotIn("search", params)

    def tearDown(self):
        """
        clean up files/folders created during the test
        """
        cache.clear()
        super().tearDown()


class ContentNodeBookmarksAPITestCase(APITestCase):
    fixtures: ClassVar[list] = ["content_test.json"]
    databases = "__all__"

    @classmethod
    def setUpTestData(cls):
        provision_device()
        cls.facility = Facility.objects.create(name="facility")
        cls.learner = FacilityUser.objects.create(
            username="learner", facility=cls.facility
        )
        cls.learner.set_password(DUMMY_PASSWORD)
        cls.learner.save()
        cls.node = content.ContentNode.objects.filter(available=True).first()
        cls.bookmark = Bookmark.objects.create(
            contentnode_id=cls.node.id,
            content_id=cls.node.content_id,
            channel_id=cls.node.channel_id,
            user=cls.learner,
        )

    # DEBUG is what turns an output field the serializer does not declare into
    # an error, so it is what fails if `bookmark` is dropped from the serializer.
    @override_settings(DEBUG=True)
    def test_bookmarks_list_carries_the_bookmark(self):
        self.client.login(username="learner", password=DUMMY_PASSWORD)
        response = self.client.get(reverse("kolibri:core:contentnode_bookmarks-list"))
        self.assertEqual(len(response.data), 1)
        result = response.data[0]
        self.assertEqual(result["id"], self.node.id)
        self.assertEqual(set(result["bookmark"]), {"id", "contentnode_id", "created"})
        self.assertEqual(result["bookmark"]["id"], self.bookmark.id)

    def test_bookmarks_list_limit_above_maximum(self):
        self.client.login(username="learner", password=DUMMY_PASSWORD)
        for limit in ("99999999999999999999", "101"):
            with self.subTest(limit=limit):
                response = self.client.get(
                    reverse("kolibri:core:contentnode_bookmarks-list"),
                    data={"limit": limit},
                )
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.data[0]["metadata"]["field"], "limit")

    def test_bookmarks_list_limit_at_maximum(self):
        self.client.login(username="learner", password=DUMMY_PASSWORD)
        response = self.client.get(
            reverse("kolibri:core:contentnode_bookmarks-list"), data={"limit": 100}
        )
        self.assertEqual(response.status_code, 200)


class V2ChannelLookupUrlTestCase(TestCase):
    def test_returns_v2_channel_url_with_identifier(self):
        url = get_v2_channel_lookup_url("abc123")
        self.assertEqual(url, "/api/public/v2/channel/abc123?public=false")


def mock_patch_decorator(func):
    def wrapper(*args, **kwargs):
        mock_object = mock.Mock()
        mock_object.json.return_value = [{"id": 1, "name": "studio"}]
        with mock.patch.object(NetworkClient, "get", return_value=mock_object):
            return func(*args, **kwargs)

    return wrapper


class ChannelMetadataLibraryFieldTestCase(TestCase):
    databases = "__all__"

    def setUp(self):
        builder = ChannelBuilder()
        builder.insert_into_default_db()

    def test_library_field_defaults_to_null(self):
        channel = content.ChannelMetadata.objects.first()
        self.assertIsNone(channel.library)

    def test_library_field_accepts_community(self):
        channel = content.ChannelMetadata.objects.first()
        channel.library = library_constants.COMMUNITY
        channel.save()
        channel.refresh_from_db()
        self.assertEqual(channel.library, library_constants.COMMUNITY)


class KolibriStudioAPITestCase(APITestCase):
    databases = "__all__"

    @classmethod
    def setUpTestData(cls):
        DeviceSettings.objects.create(is_provisioned=True)
        cls.facility = Facility.objects.create(name="facility")
        superuser = FacilityUser.objects.create(
            username="superuser", facility=cls.facility
        )
        superuser.set_password(DUMMY_PASSWORD)
        superuser.save()
        cls.superuser = superuser
        DevicePermissions.objects.create(user=superuser, is_superuser=True)

    def setUp(self):
        self.client.login(username=self.superuser.username, password=DUMMY_PASSWORD)

    @mock_patch_decorator
    def test_channel_list(self):
        response = self.client.get(
            reverse("kolibri:core:remotechannel-list"), format="json"
        )
        self.assertEqual(response.data[0]["id"], 1)

    @mock_patch_decorator
    def test_no_permission_non_superuser_channel_list(self):
        user = FacilityUser.objects.create(username="user", facility=self.facility)
        user.set_password(DUMMY_PASSWORD)
        user.save()
        self.client.logout()
        self.client.login(username=user.username, password=DUMMY_PASSWORD)
        response = self.client.get(
            reverse("kolibri:core:remotechannel-list"), format="json"
        )
        self.assertEqual(response.status_code, 403)

    @mock_patch_decorator
    def test_channel_retrieve(self):
        response = self.client.get(
            reverse("kolibri:core:remotechannel-detail", kwargs={"pk": "abc"}),
            format="json",
        )
        self.assertEqual(response.data["name"], "studio")

    @mock.patch.object(
        NetworkClient,
        "get",
        side_effect=NetworkLocationResponseFailure(response=mock.Mock(status_code=404)),
    )
    def test_channel_info_404(self, mock_get):
        response = self.client.get(
            reverse("kolibri:core:remotechannel-detail", kwargs={"pk": "abc"}),
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    @mock.patch.object(
        NetworkClient, "get", side_effect=NetworkLocationConnectionFailure
    )
    def test_channel_info_offline(self, mock_get):
        response = self.client.get(
            reverse("kolibri:core:remotechannel-detail", kwargs={"pk": "abc"}),
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertEqual(response.json()["status"], "offline")

    @mock.patch.object(
        NetworkClient, "get", side_effect=NetworkLocationConnectionFailure
    )
    def test_channel_list_offline(self, mock_get):
        response = self.client.get(
            reverse("kolibri:core:remotechannel-list"), format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertEqual(response.json()["status"], "offline")

    @mock.patch.object(
        NetworkClient,
        "get",
        side_effect=NetworkLocationResponseFailure(response=None),
    )
    def test_channel_list_response_failure_without_response(self, mock_get):
        response = self.client.get(
            reverse("kolibri:core:remotechannel-list"), format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertEqual(response.json()["status"], "offline")

    @mock.patch.object(
        NetworkClient,
        "get",
        side_effect=NetworkLocationResponseFailure(response=None),
    )
    def test_channel_retrieve_response_failure_without_response(self, mock_get):
        response = self.client.get(
            reverse("kolibri:core:remotechannel-detail", kwargs={"pk": "abc"}),
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertEqual(response.json()["status"], "offline")

    @mock.patch.object(
        NetworkClient,
        "get",
        side_effect=NetworkLocationResponseFailure(response=mock.Mock(status_code=502)),
    )
    def test_channel_list_upstream_error(self, mock_get):
        response = self.client.get(
            reverse("kolibri:core:remotechannel-list"), format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertEqual(response.json()["status"], "offline")

    @mock.patch.object(
        NetworkClient,
        "get",
        side_effect=NetworkLocationResponseFailure(response=mock.Mock(status_code=502)),
    )
    def test_channel_retrieve_upstream_error(self, mock_get):
        response = self.client.get(
            reverse("kolibri:core:remotechannel-detail", kwargs={"pk": "abc"}),
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertEqual(response.json()["status"], "offline")

    @mock.patch.object(NetworkClient, "get", side_effect=NetworkLocationResponseTimeout)
    def test_channel_list_timeout(self, mock_get):
        response = self.client.get(
            reverse("kolibri:core:remotechannel-list"), format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertEqual(response.json()["status"], "offline")

    @mock.patch.object(NetworkClient, "get", side_effect=NetworkLocationResponseTimeout)
    def test_channel_retrieve_timeout(self, mock_get):
        response = self.client.get(
            reverse("kolibri:core:remotechannel-detail", kwargs={"pk": "abc"}),
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertEqual(response.json()["status"], "offline")

    def _create_community_channel(self):
        builder = ChannelBuilder()
        builder.insert_into_default_db()
        channel = content.ChannelMetadata.objects.get(id=builder.channel["id"])
        channel.library = library_constants.COMMUNITY
        channel.save()
        return channel.id

    def test_community_channel_retrieve_response_failure_without_response(self):
        channel_id = self._create_community_channel()
        with mock.patch.object(
            NetworkClient,
            "get",
            side_effect=NetworkLocationResponseFailure(response=None),
        ):
            response = self.client.get(
                reverse(
                    "kolibri:core:remotechannel-detail",
                    kwargs={"pk": str(channel_id)},
                ),
                format="json",
            )
        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertEqual(response.json()["status"], "offline")

    def test_community_channel_retrieve_upstream_error(self):
        channel_id = self._create_community_channel()
        with mock.patch.object(
            NetworkClient,
            "get",
            side_effect=NetworkLocationResponseFailure(
                response=mock.Mock(status_code=502)
            ),
        ):
            response = self.client.get(
                reverse(
                    "kolibri:core:remotechannel-detail",
                    kwargs={"pk": str(channel_id)},
                ),
                format="json",
            )
        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertEqual(response.json()["status"], "offline")

    def test_community_channel_retrieve_uses_v2_api(self):
        """retrieve() queries v2 API when the installed channel is COMMUNITY."""
        builder = ChannelBuilder()
        builder.insert_into_default_db()
        channel = content.ChannelMetadata.objects.get(id=builder.channel["id"])
        channel.library = library_constants.COMMUNITY
        channel.save()
        channel_id = channel.id

        v2_response = {
            "id": str(channel_id),
            "name": "community channel",
            "version": 7,
            "description": "",
            "language": None,
            "included_languages": [],
            "icon_encoding": None,
            "public": False,
            "total_resource_count": 0,
            "published_size": 0,
            "last_published": None,
            "version_notes": "",
            "tagline": None,
        }
        mock_response = mock.Mock()
        mock_response.json.return_value = v2_response
        with mock.patch.object(
            NetworkClient, "get", return_value=mock_response
        ) as mock_get:
            response = self.client.get(
                reverse(
                    "kolibri:core:remotechannel-detail",
                    kwargs={"pk": str(channel_id)},
                ),
                format="json",
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["version"], 7)
        called_url = mock_get.call_args[0][0]
        self.assertIn("/v2/channel/", called_url)
        self.assertIn("public=false", called_url)
        self.assertNotIn("/v1/channels/", called_url)

    def test_non_community_channel_retrieve_uses_v1_api(self):
        """retrieve() queries v1 API for channels without COMMUNITY library."""
        builder = ChannelBuilder()
        builder.insert_into_default_db()
        channel = content.ChannelMetadata.objects.get(id=builder.channel["id"])
        # library is NULL (default) — should fall through to v1
        channel_id = channel.id

        v1_response = [
            {
                "id": str(channel_id),
                "name": "regular channel",
                "version": 3,
                "description": "",
                "language": None,
                "included_languages": [],
                "icon_encoding": None,
                "public": True,
                "total_resource_count": 0,
                "published_size": 0,
                "last_published": None,
                "version_notes": "",
                "tagline": None,
            }
        ]
        mock_response = mock.Mock()
        mock_response.json.return_value = v1_response
        with mock.patch.object(
            NetworkClient, "get", return_value=mock_response
        ) as mock_get:
            response = self.client.get(
                reverse(
                    "kolibri:core:remotechannel-detail",
                    kwargs={"pk": str(channel_id)},
                ),
                format="json",
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["version"], 3)
        called_url = mock_get.call_args[0][0]
        self.assertIn("/v1/channels/", called_url)

    def test_uninstalled_channel_retrieve_uses_v1_api(self):
        """retrieve() falls back to v1 API when channel is not installed."""
        uninstalled_id = uuid.uuid4().hex
        v1_response = [
            {
                "id": uninstalled_id,
                "name": "uninstalled channel",
                "version": 1,
                "description": "",
                "language": None,
                "included_languages": [],
                "icon_encoding": None,
                "public": True,
                "total_resource_count": 0,
                "published_size": 0,
                "last_published": None,
                "version_notes": "",
                "tagline": None,
            }
        ]
        mock_response = mock.Mock()
        mock_response.json.return_value = v1_response
        with mock.patch.object(
            NetworkClient, "get", return_value=mock_response
        ) as mock_get:
            response = self.client.get(
                reverse(
                    "kolibri:core:remotechannel-detail",
                    kwargs={"pk": uninstalled_id},
                ),
                format="json",
            )
        self.assertEqual(response.status_code, 200)
        called_url = mock_get.call_args[0][0]
        self.assertIn("/v1/channels/", called_url)

    def test_retrieve_with_token_uses_token_as_studio_identifier(self):
        """retrieve() uses the token (not pk) as the Studio lookup identifier when provided."""
        channel_id = uuid.uuid4().hex
        v1_response = [
            {
                "id": channel_id,
                "name": "draft channel",
                "version": 1,
                "description": "",
                "language": None,
                "included_languages": [],
                "icon_encoding": None,
                "public": False,
                "total_resource_count": 0,
                "published_size": 0,
                "last_published": None,
                "version_notes": "",
                "tagline": None,
            }
        ]
        mock_response = mock.Mock()
        mock_response.json.return_value = v1_response
        with mock.patch.object(
            NetworkClient, "get", return_value=mock_response
        ) as mock_get:
            response = self.client.get(
                reverse(
                    "kolibri:core:remotechannel-detail",
                    kwargs={"pk": channel_id},
                ),
                data={"token": "draft-token-xyz"},
                format="json",
            )
        self.assertEqual(response.status_code, 200)
        called_url = mock_get.call_args[0][0]
        self.assertIn("draft-token-xyz", called_url)
        self.assertNotIn(channel_id, called_url)

    def test_community_channel_with_baseurl_uses_v1_api(self):
        """retrieve() uses v1 API for COMMUNITY channels when a custom baseurl is provided."""
        builder = ChannelBuilder()
        builder.insert_into_default_db()
        channel = content.ChannelMetadata.objects.get(id=builder.channel["id"])
        channel.library = library_constants.COMMUNITY
        channel.save()
        channel_id = channel.id

        v1_response = [
            {
                "id": str(channel_id),
                "name": "community channel",
                "version": 5,
                "description": "",
                "language": None,
                "included_languages": [],
                "icon_encoding": None,
                "public": True,
                "total_resource_count": 0,
                "published_size": 0,
                "last_published": None,
                "version_notes": "",
                "tagline": None,
            }
        ]
        mock_response = mock.Mock()
        mock_response.json.return_value = v1_response
        with mock.patch.object(
            NetworkClient,
            "build_for_address",
            return_value=mock.Mock(get=mock.Mock(return_value=mock_response)),
        ) as mock_build:
            response = self.client.get(
                reverse(
                    "kolibri:core:remotechannel-detail",
                    kwargs={"pk": str(channel_id)},
                ),
                data={"baseurl": "http://otherstudio.example.com"},
                format="json",
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["version"], 5)
        # baseurl was provided — should have used build_for_address (v1 path), not v2
        mock_build.assert_called_once()

    def tearDown(self):
        cache.clear()


@override_settings(
    CACHES={
        **settings.CACHES,
        "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"},
    }
)
class RemoteChannelCacheTestCase(APITestCase):
    databases = "__all__"

    @classmethod
    def setUpTestData(cls):
        DeviceSettings.objects.create(is_provisioned=True)
        cls.facility = Facility.objects.create(name="facility")
        cls.superuser = create_superuser(cls.facility)
        cls.content_manager = cls._create_user("content_manager")
        DevicePermissions.objects.create(
            user=cls.content_manager, can_manage_content=True
        )
        cls.learner = cls._create_user("learner")

    @classmethod
    def _create_user(cls, username):
        user = FacilityUser(username=username, facility=cls.facility)
        user.set_password(DUMMY_PASSWORD)
        user.save()
        return user

    def setUp(self):
        cache.clear()

    def _login(self, user):
        self.assertTrue(
            self.client.login(username=user.username, password=DUMMY_PASSWORD)
        )

    def _assert_cached_response_needs_permission(self, url):
        self._login(self.content_manager)
        self.assertEqual(self.client.get(url, format="json").status_code, 200)

        self.client.logout()
        self.assertEqual(self.client.get(url, format="json").status_code, 403)

        self._login(self.learner)
        self.assertEqual(self.client.get(url, format="json").status_code, 403)

    @mock_patch_decorator
    def test_cached_list_needs_permission(self):
        self._assert_cached_response_needs_permission(
            reverse("kolibri:core:remotechannel-list") + "?keyword=yy"
        )

    @mock_patch_decorator
    def test_cached_retrieve_needs_permission(self):
        self._assert_cached_response_needs_permission(
            reverse("kolibri:core:remotechannel-detail", kwargs={"pk": "abc"})
        )

    def test_list_cache_shared_between_content_managers(self):
        url = reverse("kolibri:core:remotechannel-list") + "?keyword=yy"
        studio_response = mock.Mock()
        studio_response.json.return_value = [{"id": 1, "name": "studio"}]
        with mock.patch.object(
            NetworkClient, "get", return_value=studio_response
        ) as mock_get:
            self._login(self.superuser)
            superuser_response = self.client.get(url, format="json")
            self.client.logout()

            self._login(self.content_manager)
            content_manager_response = self.client.get(url, format="json")

        self.assertEqual(superuser_response.status_code, 200)
        self.assertEqual(content_manager_response.status_code, 200)
        self.assertEqual(mock_get.call_count, 1)


class ProxyContentMetadataTestCase(ContentNodeAPIBase, LiveServerTestCase):
    databases = "__all__"
    maxDiff = None

    @property
    def baseurl(self):
        return self.live_server_url

    def setUp(self):
        super().setUp()
        NetworkLocation.objects.update_or_create(base_url=self.baseurl)

    def _get(self, *args, **kwargs):
        if "data" not in kwargs:
            kwargs["data"] = {}
        kwargs["data"]["baseurl"] = self.baseurl
        return self.client.get(*args, **kwargs)


@override_option("Deployment", "URL_PATH_PREFIX", "test/")
class PrefixedProxyContentMetadataTestCase(ProxyContentMetadataTestCase):
    @property
    def baseurl(self):
        return self.live_server_url + "/test/"


class ChannelThumbnailViewTestCase(APITestCase):
    def setUp(self):
        self.content_node = content.ContentNode.objects.create(
            pk="6a406ac66b224106aa2e93f73a94333d",
            channel_id="f8ec4a5d14cd4716890999da596032d2",
            content_id="ded4a083e75f4689b386fd2b706e792a",
        )
        self.thumbnail = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAYAAAAf8/9hAAABjElEQVR42mNk"
        self.channel_metadata = content.ChannelMetadata.objects.create(
            id="63acff41781543828861ade41dbdd7ff",
            name="no exercise channel metadata",
            thumbnail=self.thumbnail,
            root=self.content_node,
        )

    def test_channel_thumbnail_view(self):
        response = self.client.get(
            reverse("kolibri:core:channel-thumbnail", args=[self.channel_metadata.id])
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "image/png")
        self.assertEqual(
            response.content, urlsafe_b64decode(self.thumbnail.split(",")[1])
        )

    def test_channel_thumbnail_view_not_found(self):
        response = self.client.get(
            reverse("kolibri:core:channel-thumbnail", args=["deadpool"])
        )
        self.assertEqual(response.status_code, 404)

    def test_channel_thumbnail_view_no_thumbnail(self):
        self.channel_metadata.thumbnail = ""
        self.channel_metadata.save()
        response = self.client.get(
            reverse("kolibri:core:channel-thumbnail", args=[self.channel_metadata.id])
        )
        self.assertEqual(response.status_code, 404)

    def test_channel_thumbnail_view_malformed_header(self):
        self.channel_metadata.thumbnail = "not-a-data-uri,abcd"
        self.channel_metadata.save()
        response = self.client.get(
            reverse("kolibri:core:channel-thumbnail", args=[self.channel_metadata.id])
        )
        self.assertEqual(response.status_code, 404)

    def test_channel_thumbnail_view_corrupt_base64(self):
        self.channel_metadata.thumbnail = "data:image/png;base64,abc"
        self.channel_metadata.save()
        response = self.client.get(
            reverse("kolibri:core:channel-thumbnail", args=[self.channel_metadata.id])
        )
        self.assertEqual(response.status_code, 404)

    def test_channel_thumbnail_view_non_image_mimetype(self):
        self.channel_metadata.thumbnail = (
            "data:text/html;base64,PHNjcmlwdD5hbGVydCgxKTwvc2NyaXB0Pg=="
        )
        self.channel_metadata.save()
        response = self.client.get(
            reverse("kolibri:core:channel-thumbnail", args=[self.channel_metadata.id])
        )
        self.assertEqual(response.status_code, 404)
        self.assertNotIn(b"<script>", response.content)

    def test_channel_thumbnail_view_svg_mimetype_is_served(self):
        # image/svg+xml passes the image/* filter and is served. (CSP
        # script-src blocks any inline script if the SVG is opened directly
        # at this URL.)
        self.channel_metadata.thumbnail = (
            "data:image/svg+xml;base64,"
            "PHN2ZyB4bWxucz0naHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmcnPjwvc3ZnPg=="
        )
        self.channel_metadata.save()
        response = self.client.get(
            reverse("kolibri:core:channel-thumbnail", args=[self.channel_metadata.id])
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "image/svg+xml")


class ShareFileViewTestCase(APITestCase):
    databases = "__all__"

    @classmethod
    def setUpTestData(cls):
        cls.facility = Facility.objects.create(name="ShareFileFacility")
        cls.superuser = FacilityUser.objects.create_superuser(
            username="sharefilesuper",
            password=DUMMY_PASSWORD,
            facility=cls.facility,
        )
        provision_device()
        cls.builder = ChannelBuilder()
        cls.builder.insert_into_default_db()
        # Mark all nodes available so the serializer's queryset finds them
        content.ContentNode.objects.all().update(available=True)
        cls.root = content.ContentNode.objects.get(id=cls.builder.root_node["id"])
        cls.leaf = (
            cls.root.get_descendants()
            .exclude(kind="topic")
            .exclude(kind="exercise")
            .first()
        )

    def setUp(self):
        self.client.login(username="sharefilesuper", password=DUMMY_PASSWORD)

    def test_post_returns_static_error_code_on_hook_failure(self):
        """Response body must not contain raw exception text on hook failure."""
        with mock.patch(
            "kolibri.core.device.permissions.valid_app_key_on_request",
            return_value=True,
        ), mock.patch(
            "kolibri.core.content.viewsets.share_file.ShareFileHook.execute_file_share",
            side_effect=Exception("internal server path /secrets/file"),
        ):
            response = self.client.post(
                reverse("kolibri:core:sharefile"),
                {"content_node": str(self.leaf.id), "message": "test"},
                format="json",
            )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        error = response.data.get("error", {})
        self.assertEqual(error.get("id"), error_constants.SHARE_FILE_FAILED)
        # Raw exception text must not appear in the response
        self.assertNotIn("internal server path", str(response.data))

    def test_post_returns_201_on_success(self):
        with mock.patch(
            "kolibri.core.device.permissions.valid_app_key_on_request",
            return_value=True,
        ), mock.patch(
            "kolibri.core.content.viewsets.share_file.ShareFileHook.execute_file_share",
        ):
            response = self.client.post(
                reverse("kolibri:core:sharefile"),
                {"content_node": str(self.leaf.id), "message": "test"},
                format="json",
            )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
