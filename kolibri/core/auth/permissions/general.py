"""
The permissions classes in this module are broadly useful. Other apps can import the classes from this module
in their own "permissions.py" module, extend or remix them, and then apply them to their own models.
"""

from django.db.models import Q

from ..constants import role_kinds
from .base import BasePermissions
from .base import lookup_field_with_fks
from .base import q_none


class DenyAll(BasePermissions):
    """
    Permissions class that doesn't allow anybody to do anything.
    """

    def user_can_create_object(self, user, obj):
        return False

    def user_can_read_object(self, user, obj):
        return False

    def user_can_update_object(self, user, obj):
        return False

    def user_can_delete_object(self, user, obj):
        return False

    def readable_by_user_filter(self, user):
        return q_none


class AllowAll(BasePermissions):
    """
    Permissions class that allows anybody to do anything.
    """

    def user_can_create_object(self, user, obj):
        return True

    def user_can_read_object(self, user, obj):
        return True

    def user_can_update_object(self, user, obj):
        return True

    def user_can_delete_object(self, user, obj):
        return True

    def readable_by_user_filter(self, user):
        return ~q_none

    def updatable_by_user_filter(self, user):
        return ~q_none

    def deletable_by_user_filter(self, user):
        return ~q_none


class IsSelf(BasePermissions):
    """
    Permissions class that only allows access to the object if the object *is* the user.
    If `read_only` is set to True, then write permissions are denied, even to the user.
    """

    def __init__(self, read_only=False):
        self.read_only = read_only

    def user_can_create_object(self, user, obj):
        # a user cannot create itself
        return False

    def user_can_read_object(self, user, obj):
        return user == obj

    def user_can_update_object(self, user, obj):
        return (not self.read_only) and (user == obj)

    def user_can_delete_object(self, user, obj):
        return (not self.read_only) and (user == obj)

    def readable_by_user_filter(self, user):
        if user.id is None:
            return q_none
        return Q(id=user.id)

    def _writable_by_user_filter(self, user):
        if self.read_only:
            return q_none
        return self.readable_by_user_filter(user)

    def updatable_by_user_filter(self, user):
        return self._writable_by_user_filter(user)

    def deletable_by_user_filter(self, user):
        return self._writable_by_user_filter(user)


class IsOwn(BasePermissions):
    """
    Permissions class that only allows access to the object if the object belongs to the requesting user
    (in other words, if the object has a specific field, `field_name`, that foreign keys onto the user).
    If `read_only` is set to True, then write permissions are denied, even for the user that owns it.
    """

    def __init__(self, field_name="user_id", read_only=False):
        self.read_only = read_only
        self.field_name = field_name

    def _user_can_write_object(self, user, obj):
        return (not self.read_only) and (
            user.id == lookup_field_with_fks(self.field_name, obj)
        )

    def user_can_create_object(self, user, obj):
        return self._user_can_write_object(user, obj)

    def user_can_read_object(self, user, obj):
        return user.id == lookup_field_with_fks(self.field_name, obj)

    def user_can_update_object(self, user, obj):
        return self._user_can_write_object(user, obj)

    def user_can_delete_object(self, user, obj):
        return self._user_can_write_object(user, obj)

    def readable_by_user_filter(self, user):
        if user.is_anonymous:
            return q_none
        return Q(**{self.field_name: user.id})

    def _writable_by_user_filter(self, user):
        if self.read_only:
            return q_none
        return self.readable_by_user_filter(user)

    def updatable_by_user_filter(self, user):
        return self._writable_by_user_filter(user)

    def deletable_by_user_filter(self, user):
        return self._writable_by_user_filter(user)


def _user_is_admin_for_own_facility(user, obj=None):
    # Cycle: auth.models imports this module.
    from ..models import Facility  # noqa: PLC0415

    if not hasattr(user, "dataset_id"):
        return False

    # if we've been given an object, make sure it too is from the same dataset (facility)
    if obj and (not hasattr(obj, "dataset_id") or user.dataset_id != obj.dataset_id):
        return False
    try:
        facility = Facility.objects.get(dataset_id=user.dataset_id)
        return user.has_role_for_collection(role_kinds.ADMIN, facility)
    except Facility.DoesNotExist:
        # Handle the edge case where a facility has been deleted
        return False


class IsAdminForOwnFacility(BasePermissions):
    """
    Permissions class that only allows access to object if user is an admin for the facility the object is associated with.
    """

    def __init__(self, field_name=".", read_only=False):
        self.read_only = read_only

    def user_can_create_object(self, user, obj):
        return (not self.read_only) and _user_is_admin_for_own_facility(user, obj)

    def user_can_read_object(self, user, obj):
        return _user_is_admin_for_own_facility(user, obj)

    def user_can_update_object(self, user, obj):
        return (not self.read_only) and _user_is_admin_for_own_facility(user, obj)

    def user_can_delete_object(self, user, obj):
        return (not self.read_only) and _user_is_admin_for_own_facility(user, obj)

    def readable_by_user_filter(self, user):
        if _user_is_admin_for_own_facility(user):
            return Q(dataset=user.dataset)
        return q_none

    def _writable_by_user_filter(self, user):
        if self.read_only:
            return q_none
        return self.readable_by_user_filter(user)

    def updatable_by_user_filter(self, user):
        return self._writable_by_user_filter(user)

    def deletable_by_user_filter(self, user):
        return self._writable_by_user_filter(user)


class IsFacilityAdmin(DenyAll):
    def has_permission(self, request, view):
        return _user_is_admin_for_own_facility(request.user)

    def has_object_permission(self, request, view, obj):
        return self.has_permission(request, view)
