import platform
import time
import uuid
from unittest import mock

from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from le_utils.constants import content_kinds
from morango.constants import transfer_stages
from morango.constants import transfer_statuses
from morango.models import InstanceIDModel
from morango.models import ScopeDefinition
from morango.models import SyncSession
from morango.models import TransferSession
from morango.sync.controller import MorangoProfileController
from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework.test import APITransactionTestCase

import kolibri
from kolibri.core.auth.constants.morango_sync import ScopeDefinitions
from kolibri.core.auth.models import Facility
from kolibri.core.auth.models import FacilityUser
from kolibri.core.auth.test.helpers import provision_device
from kolibri.core.auth.test.helpers import setup_device
from kolibri.core.content.models import ChannelMetadata
from kolibri.core.content.models import ContentNode
from kolibri.core.content.models import File
from kolibri.core.content.models import Language
from kolibri.core.content.models import LocalFile
from kolibri.core.content.test.helpers import CHANNEL_METADATA_FIELDS
from kolibri.core.content.utils.annotation import set_channel_metadata_fields
from kolibri.core.content.utils.paths import get_channel_lookup_url
from kolibri.core.content.viewsets.channel_metadata import PublicChannelMetadataViewSet
from kolibri.core.content.viewsets.contentnode.base import PublicContentNodeViewSet
from kolibri.core.content.viewsets.contentnode.tree import PublicContentNodeTreeViewSet
from kolibri.core.device.models import DeviceSettings
from kolibri.core.device.models import SyncQueue
from kolibri.core.device.models import SyncQueueStatus
from kolibri.core.device.utils import set_device_settings
from kolibri.core.discovery.utils.network.client import NetworkClient
from kolibri.core.public.constants.user_sync_options import HANDSHAKING_TIME
from kolibri.core.public.constants.user_sync_options import MAX_CONCURRENT_SYNCS
from kolibri.core.public.constants.user_sync_options import STALE_QUEUE_TIME
from kolibri.core.test.model_factory import ModelFactory
from kolibri.core.test.model_factory import sequence


class ContentNodeFactory(ModelFactory):
    model = ContentNode
    _title = sequence("contentnode%d")

    @classmethod
    def field_defaults(cls):
        return {
            "id": uuid.uuid4,
            "content_id": uuid.uuid4,
            "title": cls._title,
            "available": True,
            "lang_id": "en",
        }


class FileFactory(ModelFactory):
    model = File

    @classmethod
    def field_defaults(cls):
        return {"id": uuid.uuid4}


class LocalFileFactory(ModelFactory):
    model = LocalFile

    @classmethod
    def field_defaults(cls):
        return {"available": True, "file_size": 10}


def create_mini_channel(channel_id, channel_name="channel", root_lang="en"):
    root = ContentNodeFactory.create(
        kind=content_kinds.TOPIC, channel_id=channel_id, lang_id=root_lang
    )
    child1 = ContentNodeFactory.create(
        parent=root, kind=content_kinds.VIDEO, channel_id=channel_id
    )
    dupe_content_id = uuid.uuid4().hex
    child2 = ContentNodeFactory.create(
        parent=root,
        kind=content_kinds.VIDEO,
        channel_id=channel_id,
        content_id=dupe_content_id,
    )
    # create child3 node with duplicate content_id
    ContentNodeFactory.create(
        parent=child1,
        kind=content_kinds.VIDEO,
        channel_id=channel_id,
        content_id=dupe_content_id,
    )
    l1 = LocalFileFactory.create(id=uuid.uuid4().hex)
    l2 = LocalFileFactory.create(id=uuid.uuid4().hex)
    FileFactory.create(contentnode=child1, local_file=l1)
    FileFactory.create(contentnode=child2, local_file=l2)
    return ChannelMetadata.objects.create(
        id=channel_id, name=channel_name, min_schema_version=1, root=root
    )


@override_settings(
    CACHES={
        "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"},
        "process_cache": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"},
    }
)
class PublicMetadataCacheTestCase(APITestCase):
    @classmethod
    def setUpTestData(cls):
        setup_device()
        Language.objects.create(id="en", lang_code="en")
        cls.channel_id = uuid.uuid4().hex
        channel = create_mini_channel(
            channel_name="unlisted", channel_id=cls.channel_id
        )
        cls.root_id = channel.root_id.hex
        set_channel_metadata_fields(cls.channel_id, public=False)

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    def _set_unlisted_sharing(self, allowed):
        set_device_settings(allow_peer_unlisted_channel_import=allowed)

    def _assert_sharing_change_refreshes_cache(self, initially_allowed):
        self._set_unlisted_sharing(initially_allowed)
        tree_url = reverse(
            "kolibri:core:publiccontentnode_tree-detail", args=[self.root_id]
        )
        urls = (
            reverse("kolibri:core:publicchannel-list") + "?available=true",
            reverse("kolibri:core:publiccontentnode-list")
            + f"?channel_id={self.channel_id}",
            tree_url,
        )

        def assert_visibility(url, response, allowed):
            if url == tree_url and not allowed:
                self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
                return
            self.assertEqual(response.status_code, status.HTTP_200_OK)
            data = response.json()
            if url == tree_url:
                self.assertEqual(data["id"], self.root_id)
                self.assertTrue(data["children"]["results"])
            else:
                self.assertEqual(bool(data), allowed)

        responses = [self.client.get(url) for url in urls]
        for url, response in zip(urls, responses):
            assert_visibility(url, response, initially_allowed)

        self._set_unlisted_sharing(not initially_allowed)

        for url, previous in zip(urls, responses):
            with self.subTest(url=url):
                response = self.client.get(url)
                assert_visibility(url, response, not initially_allowed)
                self.assertNotEqual(response["ETag"], previous["ETag"])
                response = self.client.get(url, HTTP_IF_NONE_MATCH=previous["ETag"])
                assert_visibility(url, response, not initially_allowed)

    def test_enabling_sharing_refreshes_public_metadata_cache(self):
        self._assert_sharing_change_refreshes_cache(False)

    def test_disabling_sharing_refreshes_public_metadata_cache(self):
        self._assert_sharing_change_refreshes_cache(True)

    def test_sharing_change_during_request_does_not_poison_cache(self):
        endpoints = (
            (
                PublicChannelMetadataViewSet,
                reverse("kolibri:core:publicchannel-list") + "?available=true",
                status.HTTP_200_OK,
            ),
            (
                PublicContentNodeViewSet,
                reverse("kolibri:core:publiccontentnode-list")
                + f"?channel_id={self.channel_id}",
                status.HTTP_200_OK,
            ),
            (
                PublicContentNodeTreeViewSet,
                reverse(
                    "kolibri:core:publiccontentnode_tree-detail", args=[self.root_id]
                ),
                status.HTTP_404_NOT_FOUND,
            ),
        )
        for viewset, url, hidden_status in endpoints:
            with self.subTest(url=url):
                self._set_unlisted_sharing(False)
                get_queryset = viewset.get_queryset

                def enable_sharing(view, get_queryset=get_queryset):
                    self._set_unlisted_sharing(True)
                    return get_queryset(view)

                # Enable sharing after the request has calculated its cache key.
                with mock.patch.object(
                    viewset, "get_queryset", autospec=True, side_effect=enable_sharing
                ):
                    in_flight = self.client.get(url)

                self._set_unlisted_sharing(False)
                for response in (in_flight, self.client.get(url)):
                    self.assertEqual(response.status_code, hidden_status)
                    if hidden_status == status.HTTP_200_OK:
                        self.assertEqual(response.json(), [])

    def test_peer_channel_list_revalidates_old_etag_after_sharing_changes(self):
        peer = self.client_class()
        client = mock.Mock(device_info={})

        def get_from_peer(path, params=None, headers=None):
            return peer.get(
                path,
                data=params,
                HTTP_IF_NONE_MATCH=(headers or {}).get("If-None-Match", ""),
            )

        client.get.side_effect = get_from_peer
        url = reverse("kolibri:core:channel-list")
        params = {"baseurl": "http://peer"}
        with mock.patch.object(NetworkClient, "build_for_address", return_value=client):
            for initially_allowed in (False, True):
                with self.subTest(initially_allowed=initially_allowed):
                    self._set_unlisted_sharing(initially_allowed)
                    initial = self.client.get(url, params)
                    self.assertEqual(initial.status_code, status.HTTP_200_OK)
                    self.assertEqual(bool(initial.json()), initially_allowed)

                    # Even without a client ETag, the proxy should revalidate its cache.
                    unchanged = self.client.get(url, params)
                    self.assertEqual(
                        client.get.call_args[1]["headers"]["If-None-Match"],
                        initial["ETag"],
                    )
                    self.assertEqual(unchanged.status_code, status.HTTP_200_OK)
                    self.assertEqual(unchanged.json(), initial.json())
                    unchanged = self.client.get(
                        url, params, HTTP_IF_NONE_MATCH=initial["ETag"]
                    )
                    self.assertEqual(
                        unchanged.status_code, status.HTTP_304_NOT_MODIFIED
                    )

                    self._set_unlisted_sharing(not initially_allowed)
                    refreshed = self.client.get(url, params)
                    self.assertEqual(
                        client.get.call_args[1]["headers"]["If-None-Match"],
                        initial["ETag"],
                    )
                    self.assertEqual(refreshed.status_code, status.HTTP_200_OK)
                    self.assertNotEqual(refreshed["ETag"], initial["ETag"])
                    self.assertEqual(
                        [channel["id"] for channel in refreshed.json()],
                        [] if initially_allowed else [self.channel_id],
                    )
                    self.assertIn("no-cache", refreshed["Cache-Control"])

                    # A client with an older ETag still needs the new cached body.
                    response = self.client.get(
                        url, params, HTTP_IF_NONE_MATCH=initial["ETag"]
                    )
                    self.assertEqual(
                        client.get.call_args[1]["headers"]["If-None-Match"],
                        refreshed["ETag"],
                    )
                    self.assertEqual(response.status_code, status.HTTP_200_OK)
                    self.assertEqual(response.json(), refreshed.json())


class PublicAPITestCase(APITestCase):
    """
    IMPORTANT: These tests are to never be changed. They are enforcing a
    public API contract. If the tests fail, then the implementation needs
    to be changed, and not the tests themselves.
    """

    @classmethod
    def setUpTestData(cls):
        provision_device()
        Language.objects.create(id="en", lang_code="en")
        Language.objects.create(id="es", lang_code="es")
        cls.channel_id1 = uuid.uuid4().hex
        cls.channel_id2 = uuid.uuid4().hex
        create_mini_channel(channel_name="math", channel_id=cls.channel_id1)
        channel2 = create_mini_channel(
            channel_name="science", channel_id=cls.channel_id2, root_lang="es"
        )
        set_channel_metadata_fields(channel2.id, public=True)

    def test_info_endpoint_unversioned(self):
        response = self.client.get(reverse("kolibri:core:info-list"))
        instance_model = InstanceIDModel.get_or_create_current_instance()[0]
        settings = DeviceSettings.objects.get()
        self.assertEqual(response.data["application"], "kolibri")
        self.assertEqual(response.data["kolibri_version"], kolibri.__version__)
        self.assertEqual(response.data["instance_id"], instance_model.id)
        self.assertEqual(response.data["device_name"], settings.name)
        self.assertEqual(response.data["operating_system"], platform.system())
        self.assertIsNone(response.data.get("subset_of_users_device"))

    def test_info_endpoint_v1(self):
        response = self.client.get(reverse("kolibri:core:info-list"), data={"v": "1"})
        instance_model = InstanceIDModel.get_or_create_current_instance()[0]
        settings = DeviceSettings.objects.get()
        self.assertEqual(response.data["application"], "kolibri")
        self.assertEqual(response.data["kolibri_version"], kolibri.__version__)
        self.assertEqual(response.data["instance_id"], instance_model.id)
        self.assertEqual(response.data["device_name"], settings.name)
        self.assertEqual(response.data["operating_system"], platform.system())
        self.assertIsNone(response.data.get("subset_of_users_device"))

    def test_info_endpoint_v2(self):
        response = self.client.get(reverse("kolibri:core:info-list"), data={"v": "2"})
        instance_model = InstanceIDModel.get_or_create_current_instance()[0]
        settings = DeviceSettings.objects.get()
        self.assertEqual(response.data["application"], "kolibri")
        self.assertEqual(response.data["kolibri_version"], kolibri.__version__)
        self.assertEqual(response.data["instance_id"], instance_model.id)
        self.assertEqual(response.data["device_name"], settings.name)
        self.assertEqual(response.data["operating_system"], platform.system())
        self.assertEqual(
            response.data["subset_of_users_device"], settings.subset_of_users_device
        )

    def test_public_channel_list(self):
        response = self.client.get(get_channel_lookup_url())
        data = response.json()
        self.assertEqual(len(data), 2)

    def test_public_channel_list_filter_keyword(self):
        response = self.client.get(get_channel_lookup_url(keyword="zzz"))
        self.assertEqual(len(response.json()), 0)
        response = self.client.get(get_channel_lookup_url(keyword="math"))
        self.assertEqual(len(response.json()), 1)
        self.assertEqual(response.json()[0]["id"], self.channel_id1)

    def test_public_channel_list_filter_language(self):
        response = self.client.get(get_channel_lookup_url(language="zu"))
        self.assertEqual(len(response.json()), 0)
        # filter based on contentnode languages
        response = self.client.get(get_channel_lookup_url(language="en"))
        self.assertEqual(len(response.json()), 2)
        # filter based on root contentnode language
        response = self.client.get(get_channel_lookup_url(language="es"))
        self.assertEqual(len(response.json()), 1)
        self.assertEqual(response.json()[0]["id"], self.channel_id2)

    def test_public_channel_list_filter_keyword_language(self):
        response = self.client.get(get_channel_lookup_url(keyword="zzz", language="es"))
        self.assertEqual(len(response.json()), 0)
        response = self.client.get(
            get_channel_lookup_url(keyword="science", language="es")
        )
        self.assertEqual(len(response.json()), 1)
        self.assertEqual(response.json()[0]["id"], self.channel_id2)

    def test_public_channel_list_no_version(self):
        response = self.client.get(get_channel_lookup_url(version="100000"))
        self.assertEqual(response.status_code, 404)

    def test_public_channel_lookup(self):
        response = self.client.get(
            get_channel_lookup_url(identifier=self.channel_id2), format="json"
        )
        data = response.json()
        self.assertEqual(len(data), 1)
        data = data[0]
        expected = {
            "id": self.channel_id2,
            "name": "science",
            "language": "es",  # root node language
            "description": "",
            "total_resource_count": 3,  # should account for nodes with duplicate content_ids
            "version": 0,
            "published_size": 20,
            "last_published": None,
            "icon_encoding": "",
            "matching_tokens": [],
            "public": True,
        }
        for key, value in expected.items():
            self.assertEqual(data[key], value)
        # we don't care what order these elements are in
        self.assertSetEqual({"en", "es"}, set(data["included_languages"]))

    def test_public_channel_lookup_no_version(self):
        response = self.client.get(
            get_channel_lookup_url(identifier=uuid.uuid4().hex, version="100000")
        )
        self.assertEqual(response.status_code, 404)

    def test_public_channel_lookup_no_channel(self):
        response = self.client.get(get_channel_lookup_url(identifier=uuid.uuid4().hex))
        self.assertEqual(response.status_code, 404)

    def _public_channel_v2_list(self):
        return self.client.get(reverse("kolibri:core:publicchannel-list")).json()

    def _public_channel_v2_item(self, channel_id):
        return next(
            channel
            for channel in self._public_channel_v2_list()
            if channel["id"] == channel_id
        )

    def test_public_channel_v2_response_fields(self):
        self.assertEqual(
            set(self._public_channel_v2_item(self.channel_id2).keys()),
            CHANNEL_METADATA_FIELDS,
        )

    def test_public_channel_v2_thumbnail_is_the_raw_column(self):
        thumbnail = "data:image/png;base64,abcd"
        ChannelMetadata.objects.filter(id=self.channel_id2).update(thumbnail=thumbnail)

        self.assertEqual(
            self._public_channel_v2_item(self.channel_id2)["thumbnail"], thumbnail
        )

    def test_public_channel_v2_included_languages_are_flat_ids(self):
        channel = ChannelMetadata.objects.get(id=self.channel_id2)
        channel.included_languages.clear()

        self.assertEqual(
            self._public_channel_v2_item(self.channel_id2)["included_languages"], []
        )

        channel.included_languages.add(
            Language.objects.create(id="sw", lang_code="sw"),
            Language.objects.create(id="ar", lang_code="ar"),
        )

        self.assertEqual(
            set(self._public_channel_v2_item(self.channel_id2)["included_languages"]),
            {"sw", "ar"},
        )

    def test_public_channel_v2_excludes_unlisted_channels(self):
        set_device_settings(allow_peer_unlisted_channel_import=False)
        self.assertEqual(
            [channel["id"] for channel in self._public_channel_v2_list()],
            [self.channel_id2],
        )

        set_device_settings(allow_peer_unlisted_channel_import=True)
        self.assertEqual(
            {channel["id"] for channel in self._public_channel_v2_list()},
            {self.channel_id1, self.channel_id2},
        )

    def test_public_channel_v2_list_is_ordered_by_order_column(self):
        set_device_settings(allow_peer_unlisted_channel_import=True)
        # "math" sorts before "science" by name, so a fallback to name ordering
        # does not satisfy the assertion by coincidence.
        ChannelMetadata.objects.filter(id=self.channel_id1).update(order=2)
        ChannelMetadata.objects.filter(id=self.channel_id2).update(order=1)

        self.assertEqual(
            [channel["id"] for channel in self._public_channel_v2_list()],
            [self.channel_id2, self.channel_id1],
        )

    def test_public_channel_v2_has_exercise_matches_contains_exercise(self):
        # Both channels must list, or an ignored filter still returns only channel2.
        set_device_settings(allow_peer_unlisted_channel_import=True)
        ContentNodeFactory.create(
            parent=ChannelMetadata.objects.get(id=self.channel_id2).root,
            kind=content_kinds.EXERCISE,
            channel_id=self.channel_id2,
        )
        url = reverse("kolibri:core:publicchannel-list")
        contains = [
            c["id"] for c in self.client.get(url, {"contains_exercise": "true"}).json()
        ]
        has = [c["id"] for c in self.client.get(url, {"has_exercise": "true"}).json()]
        self.assertEqual(contains, [self.channel_id2])
        self.assertEqual(has, contains)

    def test_public_channel_v2_has_no_filter_options(self):
        response = self.client.get(
            reverse("kolibri:core:publicchannel-list") + "filter_options/",
            {"id": self.channel_id2},
        )
        self.assertEqual(response.status_code, 404)

    def test_public_checksum_lookup_no_checksums(self):
        response = self.client.post(
            reverse("kolibri:core:get_public_file_checksums", kwargs={"version": "v1"}),
            data=[],
            format="json",
        )
        self.assertEqual(int(response.content), 0)

    def test_public_checksum_lookup_not_available(self):
        LocalFile.objects.all().update(available=True)
        test = LocalFile.objects.all().first()
        test.available = False
        test.save()
        response = self.client.post(
            reverse("kolibri:core:get_public_file_checksums", kwargs={"version": "v1"}),
            data=[test.id],
            format="json",
        )
        self.assertEqual(int(response.content), 0)

    def test_public_checksum_lookup_two_available(self):
        LocalFile.objects.all().update(available=True)
        ids = LocalFile.objects.all()[:2].values_list("id", flat=True)
        response = self.client.post(
            reverse("kolibri:core:get_public_file_checksums", kwargs={"version": "v1"}),
            data=ids,
            format="json",
        )
        self.assertEqual(int(response.content), 3)

    def test_public_checksum_lookup_one_available(self):
        LocalFile.objects.all().update(available=True)
        ids = LocalFile.objects.all().order_by("id")[:2].values_list("id", flat=True)
        test = LocalFile.objects.all().order_by("id")[0]
        test.available = False
        test.save()
        response = self.client.post(
            reverse("kolibri:core:get_public_file_checksums", kwargs={"version": "v1"}),
            data=ids,
            format="json",
        )
        self.assertEqual(int(response.content), 2)

    def test_public_filter_unlisted(self):
        set_device_settings(allow_peer_unlisted_channel_import=False)
        unlisted_channel_id = uuid.uuid4().hex
        create_mini_channel(channel_name="math 2", channel_id=unlisted_channel_id)
        set_channel_metadata_fields(unlisted_channel_id, public=False)

        response = self.client.get(get_channel_lookup_url())
        data = response.json()
        self.assertEqual(len(data), 2)


def get_single_user_sync_filter(user):
    """
    Helper function to programmatically generate single user sync filter partitions.
    This uses the Morango ScopeDefinition to create proper partitions for single user syncing.

    :param user: FacilityUser instance
    :return: List of partition strings for single user syncing
    """
    scope_params = {
        "dataset_id": user.dataset_id,
        "user_id": user.id,
    }
    scope_def = ScopeDefinition.objects.get(id=ScopeDefinitions.SINGLE_USER)
    scope = scope_def.get_scope(scope_params)
    # Return the read_filter, as the tests below are for serialization of a
    # deletion of a single user synced user on a full facility device to be synced
    # to a single user device.
    return scope.read_filter


class SyncQueueViewSetTestCase(APITestCase):
    """
    IMPORTANT: These tests are to never be changed. They are enforcing a
    public API contract. If the tests fail, then the implementation needs
    to be changed, and not the tests themselves.
    """

    databases = "__all__"

    def setUp(self):
        setup_device()
        self.facility = Facility.get_default_facility()
        self.learner = FacilityUser.objects.create(
            username="test",
            password="***",
            facility=self.facility,
        )
        self.instance_id = uuid.uuid4().hex

    @mock.patch(
        "kolibri.core.public.api.get_device_setting",
        return_value=True,
    )
    def test_soud(self, mock_device_setting):
        response = self.client.post(
            reverse("kolibri:core:syncqueue"),
            {"user": uuid.uuid4().hex, "instance": uuid.uuid4().hex},
            format="json",
        )
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_allow_sync(self):
        response = self.client.post(
            reverse("kolibri:core:syncqueue"),
            {
                "user": self.learner.id,
                "instance": self.instance_id,
            },
            format="json",
        )
        assert response.status_code == status.HTTP_200_OK
        assert response.data["status"] == SyncQueueStatus.Ready

    def test_create_user_required(self):
        response = self.client.post(
            reverse("kolibri:core:syncqueue"),
            data={"instance": self.instance_id},
            format="json",
        )
        self.assertEqual(response.status_code, 400)

    def test_create_instance_id_required(self):
        response = self.client.post(
            reverse("kolibri:core:syncqueue"),
            data={"user": self.learner.id},
            format="json",
        )
        self.assertEqual(response.status_code, 400)

    def test_create_user_not_exist(self):
        response = self.client.post(
            reverse("kolibri:core:syncqueue"),
            data={
                "user": uuid.uuid4().hex,
                "instance": self.instance_id,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 404)

    def test_create_empty_queue_should_sync(self):
        response = self.client.post(
            reverse("kolibri:core:syncqueue"),
            data={
                "user": self.learner.id,
                "instance": self.instance_id,
            },
            format="json",
        )
        data = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(data["status"], SyncQueueStatus.Ready)

    def test_create_stale_queue_should_sync(self):
        for i in range(10):
            learner = FacilityUser.objects.create(
                username=f"test{i}",
                password="***",
                facility=self.facility,
            )
            SyncQueue.objects.create(
                user_id=learner.id,
                instance_id=uuid.uuid4().hex,
                status=SyncQueueStatus.Queued,
                keep_alive=10,
                updated=time.time() - STALE_QUEUE_TIME * 2,
            )
        response = self.client.post(
            reverse("kolibri:core:syncqueue"),
            data={
                "user": self.learner.id,
                "instance": self.instance_id,
            },
            format="json",
        )
        data = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(data["status"], SyncQueueStatus.Ready)

    def test_create_skip_the_queue_should_sync(self):
        for i in range(10):
            learner = FacilityUser.objects.create(
                username=f"test{i}",
                password="***",
                facility=self.facility,
            )
            SyncQueue.objects.create(
                user_id=learner.id,
                instance_id=uuid.uuid4().hex,
                status=SyncQueueStatus.Queued,
                keep_alive=10,
                last_sync=time.time() + 10,
            )
        response = self.client.post(
            reverse("kolibri:core:syncqueue"),
            data={
                "user": self.learner.id,
                "instance": self.instance_id,
            },
            format="json",
        )
        data = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(data["status"], SyncQueueStatus.Ready)

    def test_create_full_queue_should_queue(self):
        for i in range(MAX_CONCURRENT_SYNCS):
            learner = FacilityUser.objects.create(
                username=f"test{i}",
                password="***",
                facility=self.facility,
            )
            SyncQueue.objects.create(
                user_id=learner.id,
                instance_id=uuid.uuid4().hex,
                status=SyncQueueStatus.Syncing,
                keep_alive=10,
            )
        response = self.client.post(
            reverse("kolibri:core:syncqueue"),
            data={
                "user": self.learner.id,
                "instance": self.instance_id,
            },
            format="json",
        )
        data = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(data["status"], SyncQueueStatus.Queued)
        queue_id = data["id"]
        self.assertTrue(
            SyncQueue.objects.filter(id=queue_id, user_id=self.learner.id).exists()
        )

    def test_create_active_transfer_should_queue(self):
        for i in range(2):
            learner = FacilityUser.objects.create(
                username=f"test{i}",
                password="***",
                facility=self.facility,
            )
            SyncQueue.objects.create(
                user_id=learner.id,
                instance_id=uuid.uuid4().hex,
                status=SyncQueueStatus.Queued,
                keep_alive=10,
                last_sync=0,
            )
        syncdata = {
            "id": uuid.uuid4().hex,
            "start_timestamp": timezone.now(),
            "last_activity_timestamp": timezone.now(),
            "active": False,
            "is_server": True,
            "extra_fields": {},
            "client_instance_id": self.instance_id,
        }
        syncsession1 = SyncSession.objects.create(**syncdata)
        TransferSession.objects.create(
            id=uuid.uuid4().hex,
            filter="no-filter",
            push=True,
            active=False,
            sync_session=syncsession1,
            last_activity_timestamp=timezone.now(),
            transfer_stage=transfer_stages.CLEANUP,
            transfer_stage_status=transfer_statuses.COMPLETED,
        )
        response = self.client.post(
            reverse("kolibri:core:syncqueue"),
            data={
                "user": self.learner.id,
                "instance": self.instance_id,
            },
            format="json",
        )
        data = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(data["status"], SyncQueueStatus.Queued)
        queue_id = data["id"]
        self.assertTrue(
            SyncQueue.objects.filter(
                id=queue_id, user_id=self.learner.id, instance_id=self.instance_id
            ).exists()
        )

    def test_update_stale_queue_item_should_queue(self):
        SyncQueue.objects.create(
            user_id=self.learner.id,
            instance_id=self.instance_id,
            status=SyncQueueStatus.Queued,
            updated=time.time() - STALE_QUEUE_TIME * 2,
            keep_alive=10,
            last_sync=100,
        )
        for i in range(MAX_CONCURRENT_SYNCS):
            learner = FacilityUser.objects.create(
                username=f"test{i}",
                password="***",
                facility=self.facility,
            )
            SyncQueue.objects.create(
                user_id=learner.id,
                instance_id=uuid.uuid4().hex,
                status=SyncQueueStatus.Queued,
                keep_alive=10,
                last_sync=0,
            )
        response = self.client.post(
            reverse("kolibri:core:syncqueue"),
            data={"user": self.learner.id, "instance": self.instance_id},
            format="json",
        )
        data = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(data["status"], SyncQueueStatus.Queued)
        queue_id = data["id"]
        self.assertTrue(
            SyncQueue.objects.filter(
                id=queue_id, user_id=self.learner.id, instance_id=self.instance_id
            ).exists()
        )

    def test_update_full_queue_should_scale_keep_alive(self):
        for i in range(3):
            learner = FacilityUser.objects.create(
                username=f"test{i}",
                password="***",
                facility=self.facility,
            )
            SyncQueue.objects.create(
                user_id=learner.id,
                instance_id=uuid.uuid4().hex,
                status=SyncQueueStatus.Queued,
                keep_alive=10,
                last_sync=0,
            )
        SyncQueue.objects.create(
            user_id=self.learner.id,
            instance_id=self.instance_id,
            keep_alive=10,
            last_sync=100,
        )
        response = self.client.post(
            reverse("kolibri:core:syncqueue"),
            data={"user": self.learner.id, "instance": self.instance_id},
            format="json",
        )
        data = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(data["keep_alive"], 3 * HANDSHAKING_TIME)


class SyncQueueViewSetDeletedUsersTestCase(APITransactionTestCase):
    """
    IMPORTANT: These tests are to never be changed. They are enforcing a
    public API contract. If the tests fail, then the implementation needs
    to be changed, and not the tests themselves.
    """

    databases = "__all__"

    def setUp(self):
        setup_device()
        self.facility = Facility.get_default_facility()
        self.learner = FacilityUser.objects.create(
            username="test",
            password="***",
            facility=self.facility,
        )
        self.instance_id = uuid.uuid4().hex

    def test_create_soft_deleted_user_should_sync(self):
        soft_deleted_user = FacilityUser.objects.create(
            username="soft_deleted",
            password="***",
            facility=self.facility,
        )
        user_filter = get_single_user_sync_filter(soft_deleted_user)
        controller = MorangoProfileController(FacilityUser.morango_profile)
        controller.serialize_into_store(user_filter)
        # Soft delete the user by setting date_deleted
        soft_deleted_user.date_deleted = timezone.now()
        soft_deleted_user.save()

        response = self.client.post(
            reverse("kolibri:core:syncqueue"),
            data={
                "user": soft_deleted_user.id,
                "instance": self.instance_id,
            },
            format="json",
        )
        data = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(data["status"], SyncQueueStatus.Ready)

    def test_create_deleted_user_should_sync(self):
        deleted_user = FacilityUser.objects.create(
            username="deleted",
            password="***",
            facility=self.facility,
        )
        user_id = deleted_user.id
        user_filter = get_single_user_sync_filter(deleted_user)
        controller = MorangoProfileController(FacilityUser.morango_profile)
        controller.serialize_into_store(user_filter)
        # Delete the user
        deleted_user.delete()

        response = self.client.post(
            reverse("kolibri:core:syncqueue"),
            data={
                "user": user_id,
                "instance": self.instance_id,
            },
            format="json",
        )
        data = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(data["status"], SyncQueueStatus.Ready)

    def test_create_morango_hard_deleted_user_should_sync(self):
        morango_deleted_user = FacilityUser.objects.create(
            username="morango_deleted",
            password="***",
            facility=self.facility,
        )
        user_id = morango_deleted_user.id
        user_filter = get_single_user_sync_filter(morango_deleted_user)
        controller = MorangoProfileController(FacilityUser.morango_profile)
        controller.serialize_into_store(user_filter)

        # Hard delete the user using Morango's hard_delete flag
        morango_deleted_user.delete(hard_delete=True)

        response = self.client.post(
            reverse("kolibri:core:syncqueue"),
            data={
                "user": user_id,
                "instance": self.instance_id,
            },
            format="json",
        )
        data = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(data["status"], SyncQueueStatus.Ready)

    def test_create_store_deleted_user_should_sync(self):
        controller = MorangoProfileController(FacilityUser.morango_profile)
        store_deleted_user = FacilityUser.objects.create(
            username="store_deleted",
            password="***",
            facility=self.facility,
        )
        user_id = store_deleted_user.id
        user_filter = get_single_user_sync_filter(store_deleted_user)
        controller.serialize_into_store(user_filter)

        # Delete the user first, then serialize into store
        store_deleted_user.delete()

        # Serialize deleted models into Store
        controller.serialize_into_store(user_filter)

        response = self.client.post(
            reverse("kolibri:core:syncqueue"),
            data={
                "user": user_id,
                "instance": self.instance_id,
            },
            format="json",
        )
        data = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(data["status"], SyncQueueStatus.Ready)

    def test_create_store_hard_deleted_user_should_sync(self):
        controller = MorangoProfileController(FacilityUser.morango_profile)
        store_hard_deleted_user = FacilityUser.objects.create(
            username="store_hard_deleted",
            password="***",
            facility=self.facility,
        )
        user_id = store_hard_deleted_user.id
        user_filter = get_single_user_sync_filter(store_hard_deleted_user)
        controller.serialize_into_store(user_filter)

        # Hard delete the user first, then serialize into store
        store_hard_deleted_user.delete(hard_delete=True)

        # Serialize deleted models into Store
        controller.serialize_into_store(user_filter)

        response = self.client.post(
            reverse("kolibri:core:syncqueue"),
            data={
                "user": user_id,
                "instance": self.instance_id,
            },
            format="json",
        )
        data = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(data["status"], SyncQueueStatus.Ready)
