from django.test import TestCase

from kolibri.core.device.models import DevicePermissions
from kolibri.utils.time_utils import local_now

from ..models import AdHocGroup
from ..models import Collection
from ..models import FacilityDataset
from ..models import FacilityUser
from ..models import KolibriAnonymousUser
from ..models import Membership
from ..models import Role
from ..permissions.base import BasePermissions
from ..permissions.general import AllowAll
from ..permissions.general import DenyAll
from ..viewsets.membership import _prepare_for_bulk_create
from .helpers import assert_filter_matches_object_check
from .helpers import create_dummy_facility_data


class WriteFilterMatchesObjectPermissionsTestCase(TestCase):
    databases = "__all__"

    @classmethod
    def setUpTestData(cls):
        cls.data1 = create_dummy_facility_data()
        cls.data2 = create_dummy_facility_data()
        for data in (cls.data1, cls.data2):
            deleted_user = FacilityUser.objects.create(
                username="deleted", password="*", facility=data["facility"]
            )
            data["classrooms"][0].add_member(deleted_user)
            deleted_user.date_deleted = local_now()
            deleted_user.save()
        adhoc_group = AdHocGroup.objects.create(parent=cls.data1["classrooms"][0])
        adhoc_group.add_member(cls.data1["learners_one_group"][0][0])
        group_member_outside_classroom = Membership(
            user=cls.data1["unattached_users"][1],
            collection=cls.data1["learnergroups"][0][0],
        )
        _prepare_for_bulk_create(group_member_outside_classroom)
        Membership.objects.bulk_create([group_member_outside_classroom])
        cls.users = {
            "anonymous": KolibriAnonymousUser(),
            "superuser": cls.data1["superuser"],
            "facility admin": cls.data1["facility_admin"],
            "other facility admin": cls.data2["facility_admin"],
            "facility coach": cls.data1["facility_coach"],
            "classroom coach": cls.data1["classroom_coaches"][0],
            "learner in all groups": cls.data1["learner_all_groups"],
            "learner in one group": cls.data1["learners_one_group"][0][1],
            "unattached user": cls.data1["unattached_users"][0],
        }
        cls.querysets = [
            FacilityUser.objects.all(),
            FacilityUser.soft_deleted_objects.all(),
            Role.objects.all(),
            Membership.objects.all(),
            Collection.objects.all(),
            FacilityDataset.objects.all(),
            DevicePermissions.objects.all(),
        ]

    def test_deletable_filter_matches_can_delete(self):
        for queryset in self.querysets:
            assert_filter_matches_object_check(
                self, self.users, queryset, "filter_deletable", "can_delete"
            )

    def test_updatable_filter_matches_can_update(self):
        for queryset in self.querysets:
            assert_filter_matches_object_check(
                self, self.users, queryset, "filter_updatable", "can_update"
            )


class WriteFilterCompositionTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.data = create_dummy_facility_data()
        cls.user = cls.data["facility_admin"]
        cls.all_users = FacilityUser.objects.all()

    def _filtered(self, permissions, filter_method):
        return self.all_users.filter(getattr(permissions, filter_method)(self.user))

    def test_base_permissions_deny_writes(self):
        for filter_method in ("updatable_by_user_filter", "deletable_by_user_filter"):
            with self.subTest(filter_method=filter_method):
                self.assertFalse(
                    self._filtered(BasePermissions(), filter_method).exists()
                )

    def test_any_permits_what_one_child_permits(self):
        for filter_method in ("updatable_by_user_filter", "deletable_by_user_filter"):
            with self.subTest(filter_method=filter_method):
                self.assertEqual(
                    self._filtered(DenyAll() | AllowAll(), filter_method).count(),
                    self.all_users.count(),
                )

    def test_all_denies_what_one_child_denies(self):
        for filter_method in ("updatable_by_user_filter", "deletable_by_user_filter"):
            with self.subTest(filter_method=filter_method):
                self.assertFalse(
                    self._filtered(DenyAll() & AllowAll(), filter_method).exists()
                )
                self.assertEqual(
                    self._filtered(AllowAll() & AllowAll(), filter_method).count(),
                    self.all_users.count(),
                )
