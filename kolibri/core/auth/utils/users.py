from django.db import transaction
from rest_framework import serializers
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.exceptions import NotFound

from kolibri.core import error_constants
from kolibri.core.auth.backends import FACILITY_CREDENTIAL_KEY
from kolibri.core.auth.constants.collection_kinds import ADHOCLEARNERSGROUP
from kolibri.core.auth.constants.demographics import NOT_SPECIFIED
from kolibri.core.auth.models import AdHocGroup
from kolibri.core.auth.models import FacilityUser
from kolibri.core.auth.models import Membership
from kolibri.core.auth.utils.bulk_create import _prepare_for_bulk_create
from kolibri.core.auth.utils.delete import forget_deletions
from kolibri.core.discovery.utils.network.client import NetworkClient
from kolibri.core.discovery.utils.network.errors import NetworkLocationConnectionFailure
from kolibri.core.discovery.utils.network.errors import NetworkLocationResponseFailure
from kolibri.core.discovery.utils.network.errors import ResourceGoneError
from kolibri.core.serializers import sanitize_remote_list
from kolibri.core.utils.urls import reverse_path


def _derived_adhoc_group(item):
    return AdHocGroup(
        name="Ad hoc",
        parent_id=item.collection_id,
        dataset_id=item.dataset_id,
        _morango_source_id=item.id,
    )


def _set_memberships(adhoc_group, learners):
    learners_by_id = {learner.id: learner for learner in learners}
    memberships = Membership.objects.filter(collection=adhoc_group)
    current_ids = set(memberships.values_list("user_id", flat=True))
    memberships.exclude(user_id__in=learners_by_id).delete()
    new_memberships = [
        Membership(user=learner, collection=adhoc_group)
        for learner_id, learner in learners_by_id.items()
        if learner_id not in current_ids
    ]
    for membership in new_memberships:
        _prepare_for_bulk_create(membership)
    Membership.objects.bulk_create(new_memberships)
    forget_deletions([membership.id for membership in new_memberships])


def _create_adhoc_group_for_learners(item, learners):
    adhoc_group = _derived_adhoc_group(item)
    adhoc_group.save()
    forget_deletions([adhoc_group.id])
    _set_memberships(adhoc_group, learners)
    return adhoc_group


def set_adhoc_learners(item, learners, assignment_model, parent_field, assigned_by):
    """
    :param parent_field: the assignment model's foreign key to the item, e.g. ``"exam"``
    :param assigned_by: when ``None``, an item that needs a new ad hoc assignment is
        left as it is
    """
    with transaction.atomic():
        groups = list(
            AdHocGroup.objects.filter(
                id__in=assignment_model.objects.filter(**{parent_field: item}).values(
                    "collection_id"
                )
            )
        )
        kept = groups
        if len(groups) > 1:
            derived_id = _derived_adhoc_group(item).calculate_uuid()
            kept = [group for group in groups if group.id == derived_id]
        if not learners:
            kept = []
        elif not kept and assigned_by is None:
            return
        for group in groups:
            if group not in kept:
                group.delete()
        if not learners:
            return
        if not kept:
            adhoc_group = _create_adhoc_group_for_learners(item, learners)
            assignment = assignment_model.objects.create(
                **{parent_field: item},
                collection=adhoc_group,
                assigned_by=assigned_by,
            )
            forget_deletions([assignment.id])
            return
        _set_memberships(kept[0], learners)


def merge_adhoc_groups(item, assignment_model, parent_field):
    assignments = assignment_model.objects.filter(
        **{parent_field: item}, collection__kind=ADHOCLEARNERSGROUP
    )
    authored = (
        assignments.exclude(assigned_by=None).select_related("assigned_by").first()
    )
    learners = FacilityUser.all_objects.filter(
        memberships__collection_id__in=assignments.values("collection_id")
    )
    set_adhoc_learners(
        item,
        list(learners),
        assignment_model,
        parent_field,
        authored.assigned_by if authored else None,
    )


class _RemoteFacilityUserSerializer(serializers.Serializer):
    id = serializers.UUIDField(format="hex")
    username = serializers.CharField()
    full_name = serializers.CharField(allow_blank=True)
    facility = serializers.UUIDField(format="hex")
    is_superuser = serializers.BooleanField()
    id_number = serializers.CharField(allow_blank=True)
    gender = serializers.CharField(allow_blank=True)
    birth_year = serializers.CharField(allow_blank=True)
    roles = serializers.ListField(child=serializers.CharField())


def get_remote_users_info(baseurl, facility_id, username, password, client=None):
    """
    Using basic auth returns info from
    the requested username.
    If the requested username has admin rights it will return also
    the list of users of the facility

    :param baseurl: First part of the url of the server that's going to be requested
    :param facility_id: Id of the facility to authenticate and get the list of users
    :param username: Username of the user that's going to authenticate
    :param password: Password of the user that's going to authenticate
    :return: Dict with two keys: 'user' containing info of the user that authenticated and
             'users' containing the list of users of the facility if the user had rights.
    """
    if not client:
        client = NetworkClient.build_for_address(baseurl)
    user_info_url = reverse_path("kolibri:core:publicuser-list")
    params = {"facility_id": facility_id}
    try:
        response = client.get(
            user_info_url,
            params=params,
            auth=(
                f"username={username}&{FACILITY_CREDENTIAL_KEY}={facility_id}",
                password,
            ),
        )
    except NetworkLocationConnectionFailure as e:
        raise ResourceGoneError() from e
    except NetworkLocationResponseFailure as err:
        if password == NOT_SPECIFIED or not password:
            facility_info_url = reverse_path(
                "kolibri:core:publicfacility-detail",
                args=[
                    facility_id,
                ],
            )
            try:
                response = client.get(facility_info_url)
            except NetworkLocationResponseFailure as e:
                response = e.response
            if response.json()["learner_can_login_with_no_password"]:
                raise AuthenticationFailed(
                    detail="The username can not be found",
                    code=error_constants.INVALID_USERNAME,
                ) from err
            raise AuthenticationFailed(
                detail="Password is required", code=error_constants.MISSING_PASSWORD
            ) from err
        raise AuthenticationFailed(
            detail="Authentication failed",
            code=error_constants.AUTHENTICATION_FAILED,
        ) from err
    auth_info = sanitize_remote_list(_RemoteFacilityUserSerializer, response.json())
    # The peer authenticated the request with username__iexact, so its entry for
    # the typed username need not equal it exactly.
    user_info = next(
        (u for u in auth_info if u["username"].lower() == username.lower()), None
    )
    if user_info is None:
        raise AuthenticationFailed(
            detail="The username can not be found",
            code=error_constants.INVALID_USERNAME,
        )
    return {"user": user_info, "users": auth_info}


def get_remote_user_info(client, facility_id, adminUsername, adminPassword, user_id):
    """
    Using basic auth returns info from
    the requested user_id.
    The adminUsername must have admin rights to get the user info.

    :param client: NetworkClient instance to make the request
    :param facility_id: Id of the facility to authenticate and get the user info
    :param adminUsername: Username of the admin user that's going to authenticate
    :param adminPassword: Password of the admin user that's going to authenticate
    :param user_id: Id of the user whose info is being requested
    :return: Dict with the info of the requested user_id
    """
    user_info_url = reverse_path("kolibri:core:publicuser-detail", args=[user_id])
    params = {"facility_id": facility_id}
    try:
        response = client.get(
            user_info_url,
            params=params,
            auth=(
                f"username={adminUsername}&{FACILITY_CREDENTIAL_KEY}={facility_id}",
                adminPassword,
            ),
        )
        if response.status_code == 200:
            return response.json()
        if response.status_code == 404:
            raise NotFound()
        if response.status_code in (401, 403):
            raise AuthenticationFailed(
                detail="Authentication failed",
                code=error_constants.AUTHENTICATION_FAILED,
            )
        raise ResourceGoneError()
    except NetworkLocationConnectionFailure as e:
        raise ResourceGoneError() from e
    except NetworkLocationResponseFailure as e:
        if e.response is not None and e.response.status_code in (401, 403):
            raise AuthenticationFailed(
                detail="Authentication failed",
                code=error_constants.AUTHENTICATION_FAILED,
            ) from e
        raise ResourceGoneError() from e
