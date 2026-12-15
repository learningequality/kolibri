"""
Helper functions for use across the user/auth/permission-related tests.
"""

import json
import uuid

from django.core.cache import caches
from django.core.cache.backends.base import InvalidCacheBackendError
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from morango.constants import transfer_stages
from morango.models.certificates import Certificate
from morango.models.certificates import Key
from morango.models.certificates import ScopeDefinition
from morango.models.core import Store
from morango.models.core import SyncSession
from morango.models.core import TransferSession
from morango.sync.context import LocalSessionContext
from morango.sync.controller import MorangoProfileController
from rest_framework.test import APIClient
from rest_framework.test import APITestCase
from rest_framework.test import APITransactionTestCase

from kolibri.core.auth.constants import role_kinds
from kolibri.core.auth.constants.collection_kinds import ADHOCLEARNERSGROUP
from kolibri.core.auth.constants.morango_sync import PROFILE_FACILITY_DATA
from kolibri.core.auth.constants.morango_sync import ScopeDefinitions
from kolibri.core.auth.sync_operations import KolibriSyncOperations
from kolibri.core.device.models import clear_device_settings_memo
from kolibri.core.device.models import DevicePermissions
from kolibri.core.device.utils import provision_device as _provision_device

from ..models import AdHocGroup
from ..models import Classroom
from ..models import Facility
from ..models import FacilityDataset
from ..models import FacilityUser
from ..models import LearnerGroup
from ..models import Membership

DUMMY_PASSWORD = "password"


def clear_process_cache():
    clear_device_settings_memo()
    try:
        process_cache = caches["process_cache"]
        process_cache.clear()
    except InvalidCacheBackendError:
        pass


def provision_device(*args, **kwargs):
    clear_process_cache()
    return _provision_device(*args, **kwargs)


def create_superuser(facility, username="superuser"):
    superuser = FacilityUser.objects.create(username=username, facility=facility)
    superuser.set_password(DUMMY_PASSWORD)
    superuser.save()
    DevicePermissions.objects.create(user=superuser, is_superuser=True)
    return superuser


def create_collections_outside_classroom(facility):
    other_classroom = Classroom.objects.create(name="Other", parent=facility)
    return {
        "other classroom group": LearnerGroup.objects.create(
            name="group", parent=other_classroom
        ),
        "other classroom": other_classroom,
        "facility": facility,
    }


class KolibriAPIClient(APIClient):
    """
    Test API client that infers facility for username/password login when omitted.
    """

    def login(self, **credentials):
        if "facility" not in credentials:
            username = credentials.get("username")
            password = credentials.get("password")
            if username and password is not None:
                candidates = FacilityUser.objects.filter(username__iexact=username)
                for user in candidates:
                    if user.check_password(password):
                        credentials["facility"] = user.facility
                        break
        return super().login(**credentials)


class KolibriAPITestCase(APITestCase):
    client_class = KolibriAPIClient


class KolibriAPITransactionTestCase(APITransactionTestCase):
    client_class = KolibriAPIClient


def setup_device():
    # Test helper to return a facility and superuser
    facility = Facility.objects.create(name="Test")
    superuser = create_superuser(facility)
    provision_device()
    return facility, superuser


def enable_picture_password(facility):
    dataset = facility.dataset
    dataset.learner_can_login_with_no_password = True
    dataset.learner_can_edit_password = False
    dataset.picture_password_settings = {
        "icon_style": "standard",
        "show_icon_text": True,
    }
    dataset.save()


def disable_picture_password(facility, passwordless=False):
    dataset = facility.dataset
    dataset.learner_can_login_with_no_password = passwordless
    dataset.learner_can_edit_password = not passwordless
    dataset.picture_password_settings = None
    dataset.save()


def receive_single_user_sync(user, saved=(), deleted=()):
    """
    Runs the cleanup stage of a pull by the learner-only device of `user`, as if it had
    deserialized `saved` and `deleted`

    :param saved: syncable models already saved locally
    :param deleted: syncable models the pull deletes
    """
    root_cert = Certificate.objects.get(id=user.dataset_id)
    scope_definition = ScopeDefinition.retrieve_by_id(ScopeDefinitions.SINGLE_USER)
    user_cert = Certificate(
        parent=root_cert,
        profile=PROFILE_FACILITY_DATA,
        scope_definition=scope_definition,
        scope_version=scope_definition.version,
        scope_params=json.dumps({"dataset_id": user.dataset_id, "user_id": user.id}),
        private_key=Key(),
    )
    user_cert.id = user_cert.calculate_uuid()
    root_cert.sign_certificate(user_cert)
    user_cert.save()

    transfer_session = _create_pull_cleanup_session(user_cert, root_cert)

    for model, is_deleted in [(m, False) for m in saved] + [(m, True) for m in deleted]:
        store, _ = Store.objects.update_or_create(
            id=model.id,
            defaults={
                "profile": PROFILE_FACILITY_DATA,
                "serialized": "" if is_deleted else json.dumps(model.serialize()),
                "deleted": is_deleted,
                "last_saved_instance": uuid.uuid4().hex,
                "last_saved_counter": 1,
                "partition": model.calculate_partition(),
                "source_id": model.calculate_source_id(),
                "model_name": model.morango_model_name,
                "deserialization_error": None,
                "last_transfer_session_id": transfer_session.id,
            },
        )
        if is_deleted:
            store._deserialize_store_model({})

    KolibriSyncOperations().handle(
        LocalSessionContext(transfer_session=transfer_session)
    )


def receive_facility_sync(dataset_id):
    root_cert = Certificate.objects.get(id=dataset_id)
    KolibriSyncOperations().handle(
        LocalSessionContext(
            transfer_session=_create_pull_cleanup_session(root_cert, root_cert)
        )
    )


def _create_pull_cleanup_session(client_cert, server_cert):
    return TransferSession.objects.create(
        id=uuid.uuid4().hex,
        sync_session=SyncSession.objects.create(
            id=uuid.uuid4().hex,
            client_certificate=client_cert,
            server_certificate=server_cert,
            profile=PROFILE_FACILITY_DATA,
            connection_kind="network",
            last_activity_timestamp=timezone.now(),
        ),
        filter=str(client_cert.get_scope().read_filter),
        push=False,
        last_activity_timestamp=timezone.now(),
        transfer_stage=transfer_stages.CLEANUP,
    )


def create_dummy_facility_data(
    allow_sign_ups=False, classroom_count=2, learnergroup_count=2
):
    """
    Helper to bootstrap facility data for use in role/permission scenarios (collections, users, and roles).
    This can be called multiple times to create parallel facilities/datasets in the same database, to test
    cross-dataset permissions. Returns a dict containing objects and lists of objects that were created.

    :param int classroom_count: (optional), the number of classrooms to create in the facility (defaults to 2)
    :param int learnergroup_count: (optional), the number of learner groups to create in each classroom (defaults to 2)
    :returns: a dictionary of objects (users, collections, etc) for a dummy facility
    :rtype: dict
    """

    data = {}

    # create the dataset object with which this data will be associated
    dataset = data["dataset"] = FacilityDataset.objects.create(
        learner_can_sign_up=allow_sign_ups
    )

    # create the Collection hierarchy
    facility = data["facility"] = Facility.objects.create(dataset=dataset)
    data["classrooms"] = [
        Classroom.objects.create(parent=facility, name=f"classroom{i}")
        for i in range(classroom_count)
    ]
    data["learnergroups"] = []
    for classroom in data["classrooms"]:
        lgs = [
            LearnerGroup.objects.create(parent=classroom)
            for i in range(learnergroup_count)
        ]
        data["learnergroups"].append(lgs)

    # create the users
    data["superuser"] = create_superuser(facility)
    data["facility_admin"] = FacilityUser.objects.create(
        username="facadmin", password="***", facility=facility
    )
    data["facility_coach"] = FacilityUser.objects.create(
        username="faccoach", password="***", facility=facility
    )
    data["classroom_coaches"] = [
        FacilityUser.objects.create(
            username=f"classcoach{i}", password="***", facility=facility
        )
        for i, classroom in enumerate(data["classrooms"])
    ]
    data["learner_all_groups"] = FacilityUser.objects.create(
        username="learnerag", password="***", facility=facility
    )
    for classroom in data["classrooms"]:
        classroom.add_member(data["learner_all_groups"])

    data["learners_one_group"] = []
    for i, classroom_list in enumerate(data["learnergroups"]):
        data["learners_one_group"].append([])
        for j, group in enumerate(classroom_list):
            learner = FacilityUser.objects.create(
                username=f"learnerclass{i}group{j}",
                password="***",
                facility=facility,
            )
            data["learners_one_group"][i].append(learner)
            group.get_classroom().add_member(learner)
            group.add_learner(learner)
            group.add_learner(data["learner_all_groups"])

    data["unattached_users"] = [
        FacilityUser.objects.create(
            username=f"orphan{i}", password="*", facility=facility
        )
        for i in range(3)
    ]

    data["all_users"] = data["facility"].get_members()
    data["all_collections"] = (
        [data["facility"]]
        + data["classrooms"]
        + [group for groups in data["learnergroups"] for group in groups]
    )

    # create Roles linking users with Collections
    facility.add_admin(data["facility_admin"])
    facility.add_coach(data["facility_coach"])
    for classroom, coach in zip(data["classrooms"], data["classroom_coaches"]):
        classroom.add_coach(coach)
        facility.add_role(coach, role_kinds.ASSIGNABLE_COACH)

    return data


class AdHocGroupTestMixin:
    def assign_adhoc_group(self, *learners, source_id=None):
        group = AdHocGroup.objects.create(
            name="Ad hoc", parent=self.classroom, _morango_source_id=source_id
        )
        for learner in learners:
            group.add_member(learner)
        self.assignment_model.objects.create(
            **{self.parent_field: self.adhoc_item},
            collection=group,
            assigned_by=self.admin,
        )
        return group

    def derived_adhoc_group_id(self, item_id):
        return AdHocGroup(
            parent=self.classroom,
            dataset_id=self.classroom.dataset_id,
            _morango_source_id=item_id,
        ).calculate_uuid()

    def adhoc_assignments(self, item_id, using="default"):
        return self.assignment_model.objects.using(using).filter(
            **{f"{self.parent_field}_id": item_id},
            collection__kind=ADHOCLEARNERSGROUP,
        )

    def assertAdHocLearners(self, item_id, group_id, *learners, using="default"):
        self.assertEqual(
            list(
                self.adhoc_assignments(item_id, using).values_list(
                    "collection_id", flat=True
                )
            ),
            [group_id],
        )
        self.assertCountEqual(
            Membership.objects.using(using)
            .filter(collection_id=group_id)
            .values_list("user_id", flat=True),
            [learner.id for learner in learners],
        )


class AdHocLearnersAPITestMixin(AdHocGroupTestMixin):
    def create_classroom_learners(self, *usernames):
        learners = [
            FacilityUser.objects.create(username=name, facility=self.facility)
            for name in usernames
        ]
        for learner in learners:
            self.classroom.add_member(learner)
        return learners

    def patch_item(self, item_id, data):
        self.client.force_authenticate(user=self.admin)
        response = self.client.patch(
            reverse(self.detail_url_name, kwargs={"pk": item_id}), data, format="json"
        )
        self.assertEqual(response.status_code, 200, response.data)

    def test_retrieve_lists_learners_of_every_adhoc_group(self):
        learner_a, learner_b, learner_both = self.create_classroom_learners(
            "a", "b", "both"
        )
        self.assign_adhoc_group(learner_a, learner_both)
        self.assign_adhoc_group(learner_b, learner_both)
        self.client.force_authenticate(user=self.admin)
        response = self.client.get(
            reverse(self.detail_url_name, kwargs={"pk": self.adhoc_item.id})
        )
        self.assertEqual(response.status_code, 200)
        self.assertCountEqual(
            response.data["learner_ids"],
            [learner_a.id, learner_b.id, learner_both.id],
        )

    def test_create_assigns_learners_through_derived_id_group(self):
        (learner,) = self.create_classroom_learners("a")
        self.client.force_authenticate(user=self.admin)
        item_id = self.post_item_for_learners(learner)
        self.assertAdHocLearners(item_id, self.derived_adhoc_group_id(item_id), learner)

    def test_update_edits_lone_random_id_group_in_place(self):
        learner_a, learner_b = self.create_classroom_learners("a", "b")
        group = self.assign_adhoc_group(learner_a)
        self.patch_item(
            self.adhoc_item.id, {"learner_ids": [learner_a.id, learner_b.id]}
        )
        self.assertAdHocLearners(self.adhoc_item.id, group.id, learner_a, learner_b)

    def test_update_merges_random_id_groups_into_derived_id_group(self):
        learner_a, learner_b, learner_c = self.create_classroom_learners("a", "b", "c")
        groups = [
            self.assign_adhoc_group(learner_a),
            self.assign_adhoc_group(learner_b),
        ]
        self.patch_item(
            self.adhoc_item.id, {"learner_ids": [learner_a.id, learner_c.id]}
        )
        self.assertAdHocLearners(
            self.adhoc_item.id,
            self.derived_adhoc_group_id(self.adhoc_item.id),
            learner_a,
            learner_c,
        )
        self.assertFalse(
            AdHocGroup.objects.filter(id__in=[group.id for group in groups]).exists()
        )

    @override_settings(MORANGO_TEST_POSTGRESQL=True)
    def test_update_merging_leaves_kept_derived_id_rows_unchanged(self):
        learner_a, learner_b, learner_c = self.create_classroom_learners("a", "b", "c")
        item_id = self.adhoc_item.id
        self.patch_item(item_id, {"learner_ids": [learner_a.id, learner_b.id]})
        self.assign_adhoc_group(learner_c)
        MorangoProfileController(PROFILE_FACILITY_DATA).serialize_into_store()

        self.patch_item(item_id, {"learner_ids": [learner_a.id]})

        derived_id = self.derived_adhoc_group_id(item_id)
        self.assertAdHocLearners(item_id, derived_id, learner_a)
        for row in (
            AdHocGroup.objects.get(id=derived_id),
            Membership.objects.get(collection_id=derived_id, user=learner_a),
            self.adhoc_assignments(item_id).get(),
        ):
            self.assertFalse(row._morango_dirty_bit, row)

    @override_settings(MORANGO_TEST_POSTGRESQL=True)
    def test_emptied_then_refilled_learners_recreate_derived_id_group(self):
        (learner,) = self.create_classroom_learners("a")
        item_id = self.adhoc_item.id
        self.assign_adhoc_group(learner)
        self.patch_item(item_id, {"learner_ids": []})
        self.patch_item(item_id, {"learner_ids": [learner.id]})
        derived_id = self.derived_adhoc_group_id(item_id)
        self.assertAdHocLearners(item_id, derived_id, learner)
        row_ids = [
            derived_id,
            Membership.objects.get(collection_id=derived_id).id,
            self.adhoc_assignments(item_id).get().id,
        ]
        MorangoProfileController(PROFILE_FACILITY_DATA).serialize_into_store()

        self.patch_item(item_id, {"learner_ids": []})
        self.patch_item(item_id, {"learner_ids": [learner.id]})
        MorangoProfileController(PROFILE_FACILITY_DATA).serialize_into_store()

        self.assertAdHocLearners(item_id, derived_id, learner)
        for row_id in row_ids:
            self.assertFalse(Store.objects.get(id=row_id).deleted, row_id)

    @override_settings(MORANGO_TEST_POSTGRESQL=True)
    def test_readded_group_assignment_serializes_as_present(self):
        group = LearnerGroup.objects.create(name="Group", parent=self.classroom)
        item_id = self.adhoc_item.id
        self.patch_item(item_id, {"assignments": [group.id]})
        assignment_id = self.assignment_model.objects.get(collection=group).id
        MorangoProfileController(PROFILE_FACILITY_DATA).serialize_into_store()

        self.patch_item(item_id, {"assignments": []})
        self.patch_item(item_id, {"assignments": [group.id]})
        MorangoProfileController(PROFILE_FACILITY_DATA).serialize_into_store()

        self.assertFalse(Store.objects.get(id=assignment_id).deleted)


class AdHocGroupMergeSyncTestMixin(AdHocGroupTestMixin):
    databases = "__all__"

    @classmethod
    def setUpTestData(cls):
        provision_device()
        cls.facility = Facility.objects.create(name="Merge Facility")
        cls.classroom = Classroom.objects.create(name="Merge Room", parent=cls.facility)
        cls.admin = FacilityUser.objects.create(username="admin", facility=cls.facility)
        cls.learner_a = FacilityUser.objects.create(
            username="learner_a", facility=cls.facility
        )
        cls.learner_b = FacilityUser.objects.create(
            username="learner_b", facility=cls.facility
        )
        cls.classroom.add_member(cls.learner_a)
        cls.classroom.add_member(cls.learner_b)

    def setUp(self):
        self.adhoc_item = self.create_item(self.classroom, self.admin)

    def adhoc_group_ids(self):
        return list(
            self.adhoc_assignments(self.adhoc_item.id).values_list(
                "collection_id", flat=True
            )
        )

    def test_receive_merges_random_id_groups_into_derived_id_group(self):
        groups = [
            self.assign_adhoc_group(self.learner_a),
            self.assign_adhoc_group(self.learner_b),
        ]
        receive_facility_sync(self.facility.dataset_id)
        self.assertAdHocLearners(
            self.adhoc_item.id,
            self.derived_adhoc_group_id(self.adhoc_item.id),
            self.learner_a,
            self.learner_b,
        )
        self.assertFalse(
            AdHocGroup.objects.filter(id__in=[group.id for group in groups]).exists()
        )

    @override_settings(MORANGO_TEST_POSTGRESQL=True)
    def test_receive_leaves_lone_random_id_group_untouched(self):
        group = self.assign_adhoc_group(self.learner_a, self.learner_b)
        MorangoProfileController(PROFILE_FACILITY_DATA).serialize_into_store()
        receive_facility_sync(self.facility.dataset_id)
        self.assertAdHocLearners(
            self.adhoc_item.id, group.id, self.learner_a, self.learner_b
        )
        for row in (
            AdHocGroup.objects.get(id=group.id),
            *Membership.objects.filter(collection_id=group.id),
            self.assignment_model.objects.get(collection_id=group.id),
        ):
            self.assertFalse(row._morango_dirty_bit, row)

    def test_receive_merges_soft_deleted_member(self):
        self.assign_adhoc_group(self.learner_a)
        self.assign_adhoc_group(self.learner_b)
        FacilityUser.objects.filter(id=self.learner_b.id).update(
            date_deleted=timezone.now()
        )
        receive_facility_sync(self.facility.dataset_id)
        self.assertAdHocLearners(
            self.adhoc_item.id,
            self.derived_adhoc_group_id(self.adhoc_item.id),
            self.learner_a,
            self.learner_b,
        )

    def test_learner_only_receive_leaves_random_id_groups(self):
        groups = [
            self.assign_adhoc_group(self.learner_a),
            self.assign_adhoc_group(self.learner_b),
        ]
        receive_single_user_sync(self.learner_a)
        self.assertCountEqual(self.adhoc_group_ids(), [group.id for group in groups])

    def test_receive_leaves_random_id_groups_without_author(self):
        groups = [
            self.assign_adhoc_group(self.learner_a),
            self.assign_adhoc_group(self.learner_b),
        ]
        self.adhoc_assignments(self.adhoc_item.id).update(assigned_by=None)
        receive_facility_sync(self.facility.dataset_id)
        self.assertCountEqual(self.adhoc_group_ids(), [group.id for group in groups])

    def test_receive_merges_into_derived_id_group_without_author(self):
        self.assign_adhoc_group(self.learner_a, source_id=self.adhoc_item.id)
        self.assign_adhoc_group(self.learner_b)
        self.adhoc_assignments(self.adhoc_item.id).update(assigned_by=None)
        receive_facility_sync(self.facility.dataset_id)
        self.assertAdHocLearners(
            self.adhoc_item.id,
            self.derived_adhoc_group_id(self.adhoc_item.id),
            self.learner_a,
            self.learner_b,
        )
