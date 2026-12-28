from unittest.mock import Mock

from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.test import APITestCase

from ..models import Facility
from ..models import FacilityUser
from ..models import KolibriAnonymousUser
from ..permissions import _ensure_raw_dict
from ..permissions import KolibriAuthPermissions
from ..permissions.base import BasePermissions
from ..permissions.general import AllowAll
from ..permissions.general import DenyAll
from .helpers import create_superuser
from .helpers import provision_device


class BasePermissionsThrowExceptionsTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.facility = Facility.objects.create()
        cls.object = object()  # shouldn't matter what the object is, for these tests
        cls.facility_user = FacilityUser.objects.create(
            username="qqq", facility=cls.facility
        )
        cls.superuser = create_superuser(cls.facility)
        cls.anon_user = KolibriAnonymousUser()
        cls.permissions = BasePermissions()

    def test_user_cannot_create(self):
        with self.assertRaises(NotImplementedError):
            self.assertFalse(
                self.permissions.user_can_create_object(self.facility_user, self.object)
            )
        with self.assertRaises(NotImplementedError):
            self.assertFalse(
                self.permissions.user_can_create_object(self.superuser, self.object)
            )
        with self.assertRaises(NotImplementedError):
            self.assertFalse(
                self.permissions.user_can_create_object(self.anon_user, self.object)
            )

    def test_user_cannot_read(self):
        with self.assertRaises(NotImplementedError):
            self.assertFalse(
                self.permissions.user_can_read_object(self.facility_user, self.object)
            )
        with self.assertRaises(NotImplementedError):
            self.assertFalse(
                self.permissions.user_can_read_object(self.superuser, self.object)
            )
        with self.assertRaises(NotImplementedError):
            self.assertFalse(
                self.permissions.user_can_read_object(self.anon_user, self.object)
            )

    def test_user_cannot_update(self):
        with self.assertRaises(NotImplementedError):
            self.assertFalse(
                self.permissions.user_can_update_object(self.facility_user, self.object)
            )
        with self.assertRaises(NotImplementedError):
            self.assertFalse(
                self.permissions.user_can_update_object(self.superuser, self.object)
            )
        with self.assertRaises(NotImplementedError):
            self.assertFalse(
                self.permissions.user_can_update_object(self.anon_user, self.object)
            )

    def test_user_cannot_delete(self):
        with self.assertRaises(NotImplementedError):
            self.assertFalse(
                self.permissions.user_can_delete_object(self.facility_user, self.object)
            )
        with self.assertRaises(NotImplementedError):
            self.assertFalse(
                self.permissions.user_can_delete_object(self.superuser, self.object)
            )
        with self.assertRaises(NotImplementedError):
            self.assertFalse(
                self.permissions.user_can_delete_object(self.anon_user, self.object)
            )


class TestBooleanOperationsOnPermissionClassesTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.facility = Facility.objects.create()
        cls.obj = object()
        cls.user = FacilityUser.objects.create(
            username="dummyuser", facility=cls.facility
        )
        cls.queryset = FacilityUser.objects.all()

    def assertAllowAll(self, perms):
        self.assertTrue(perms.user_can_create_object(self.user, self.obj))
        self.assertTrue(perms.user_can_read_object(self.user, self.obj))
        self.assertTrue(perms.user_can_update_object(self.user, self.obj))
        self.assertTrue(perms.user_can_delete_object(self.user, self.obj))

    def assertDenyAll(self, perms):
        self.assertFalse(perms.user_can_create_object(self.user, self.obj))
        self.assertFalse(perms.user_can_read_object(self.user, self.obj))
        self.assertFalse(perms.user_can_update_object(self.user, self.obj))
        self.assertFalse(perms.user_can_delete_object(self.user, self.obj))

    def test_allow_or_allow(self):
        self.assertAllowAll(AllowAll() | AllowAll())

    def test_allow_or_deny(self):
        self.assertAllowAll(AllowAll() | DenyAll())

    def test_deny_or_allow(self):
        self.assertAllowAll(DenyAll() | AllowAll())

    def test_deny_or_deny(self):
        self.assertDenyAll(DenyAll() | DenyAll())

    def test_allow_and_allow(self):
        self.assertAllowAll(AllowAll() & AllowAll())

    def test_allow_and_deny(self):
        self.assertDenyAll(AllowAll() & DenyAll())

    def test_deny_and_allow(self):
        self.assertDenyAll(DenyAll() & AllowAll())

    def test_deny_and_deny(self):
        self.assertDenyAll(DenyAll() & DenyAll())

    def test_or_is_shortcircuited_for_efficiency(self):
        self.assertAllowAll(AllowAll() | BasePermissions())

    def test_and_is_shortcircuited_for_efficiency(self):
        self.assertDenyAll(DenyAll() & BasePermissions())

    def test_or_is_not_shortcircuited_inappropriately(self):
        with self.assertRaises(NotImplementedError):
            self.assertAllowAll(BasePermissions() | AllowAll())

    def test_and_is_not_shortcircuited_inappropriately(self):
        with self.assertRaises(NotImplementedError):
            self.assertDenyAll(BasePermissions() & DenyAll())


class KolibriAuthPermissionsTestCase(TestCase):
    def test_bad_request_method(self):
        request = Mock(method="BADWOLF")
        view = Mock()
        obj = Mock()
        perm_obj = KolibriAuthPermissions()
        self.assertFalse(perm_obj.has_object_permission(request, view, obj))

    def test_non_object_post_bodies_raise_validation_error(self):
        perm_obj = KolibriAuthPermissions()
        view = Mock()
        for body in (5, "ab", [5], [[1, 2]]):
            with self.subTest(body=body):
                request = Mock(method="POST", data=body)
                with self.assertRaises(ValidationError):
                    perm_obj.has_permission(request, view)


class EnsureRawDictTestCase(TestCase):
    def test_dict_is_returned(self):
        data = {"username": "test"}
        self.assertEqual(_ensure_raw_dict(data), data)

    def test_object_with_dict_method_is_unwrapped(self):
        class FakeQueryDict:
            def dict(self):
                return {"a": 1}

        self.assertEqual(_ensure_raw_dict(FakeQueryDict()), {"a": 1})

    def test_non_object_bodies_raise_validation_error(self):
        for body in (5, "ab", [1, 2], None):
            with self.subTest(body=body):
                with self.assertRaises(ValidationError):
                    _ensure_raw_dict(body)


class MalformedPostBodyTestCase(APITestCase):
    @classmethod
    def setUpTestData(cls):
        provision_device()
        cls.facility = Facility.objects.create()
        cls.superuser = create_superuser(cls.facility)

    def test_anonymous_non_object_post_returns_400(self):
        url = reverse("kolibri:core:facilityuser-list")
        for body in (5, "ab", [5], [[1, 2]]):
            with self.subTest(body=body):
                response = self.client.post(url, body, format="json")
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_logged_in_non_object_post_returns_400(self):
        self.client.force_authenticate(self.superuser)
        url = reverse("kolibri:core:facilityuser-list")
        for body in (5, "ab", [5], [[1, 2]]):
            with self.subTest(body=body):
                response = self.client.post(url, body, format="json")
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
