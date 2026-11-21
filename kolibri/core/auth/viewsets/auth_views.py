import logging
from typing import ClassVar

from django.core.exceptions import ObjectDoesNotExist
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.http import HttpResponseBadRequest
from rest_framework import serializers
from rest_framework import status
from rest_framework import views
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.exceptions import ValidationError as RestValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from kolibri.core import error_constants
from kolibri.core.auth.backends import BasicUserAuthScope
from kolibri.core.auth.backends import PicturePasswordAuthScope
from kolibri.core.auth.constants import user_kinds
from kolibri.core.auth.constants.demographics import NOT_SPECIFIED
from kolibri.core.auth.permissions import KolibriAuthPermissions
from kolibri.core.auth.permissions.general import DenyAll
from kolibri.core.auth.utils.delete import delete_imported_user
from kolibri.core.auth.utils.users import get_remote_users_info
from kolibri.core.device.hooks import GetOSUserHook
from kolibri.core.device.permissions import NotProvisionedHasPermission
from kolibri.core.device.utils import APP_AUTH_TOKEN_COOKIE_NAME
from kolibri.core.device.utils import valid_app_key_on_request
from kolibri.core.discovery.utils.network.client import NetworkClient
from kolibri.core.discovery.utils.network.errors import NetworkLocationNotFound
from kolibri.core.discovery.utils.network.errors import NetworkLocationResponseFailure
from kolibri.core.serializers import HexOnlyUUIDField
from kolibri.core.serializers import sanitize_remote_list
from kolibri.core.utils.urls import reverse_path

from ..models import Facility
from ..models import FacilityDataset
from ..models import FacilityUser
from .facility_dataset import ExtraFieldsSerializer

logger = logging.getLogger(__name__)


class IsPINValidPermissions(DenyAll):
    def has_permission(self, request, view):
        return request.user.is_superuser or request.user.can_manage_content

    def has_object_permission(self, request, view, obj):
        return self.has_permission(request, view)


class IsPINValidView(views.APIView):
    permission_classes = (IsPINValidPermissions,)

    def post(self, request, pk):
        serializer = ExtraFieldsSerializer(data=request.data)
        if not serializer.is_valid() or serializer.data.get("pin_code") is None:
            return HttpResponseBadRequest("Invalid pin input")
        input_pin_code = serializer.data["pin_code"]

        try:
            dataset = FacilityDataset.objects.get(pk=pk)
            saved_pin_code = (dataset.extra_fields or {}).get("pin_code")
        except FacilityDataset.DoesNotExist as e:
            raise Http404("Facility not found") from e

        return Response({"is_pin_valid": saved_pin_code == input_pin_code})


class SanitizeInputsSerializer(serializers.Serializer):
    username = serializers.CharField()
    facility = HexOnlyUUIDField()


class UsernameAvailableView(views.APIView):
    def post(self, request):
        serializer = SanitizeInputsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        username = serializer.validated_data["username"]
        facility_id = serializer.validated_data["facility"]

        if not Facility.objects.filter(id=facility_id).exists():
            return Response(
                "Facility not found",
                status=status.HTTP_404_NOT_FOUND,
            )

        try:
            FacilityUser.objects.get(username__iexact=username, facility=facility_id)
            return Response(
                [
                    {
                        "id": error_constants.USERNAME_ALREADY_EXISTS,
                        "metadata": {
                            "field": "username",
                            "message": "Username already exists.",
                        },
                    }
                ],
                status=status.HTTP_400_BAD_REQUEST,
            )
        except ObjectDoesNotExist:
            return Response(True, status=status.HTTP_200_OK)


class UserIdParamSerializer(serializers.Serializer):
    user_id = HexOnlyUUIDField()


class DeleteImportedUserView(views.APIView):
    permission_classes: ClassVar[list] = [KolibriAuthPermissions]

    def delete(self, request, user_id):
        serializer = UserIdParamSerializer(data={"user_id": user_id})
        serializer.is_valid(raise_exception=True)

        validated_user_id = serializer.validated_data["user_id"]
        try:
            user = FacilityUser.objects.get(id=validated_user_id)
            self.check_object_permissions(request, user)

            delete_imported_user(user)

            return Response({"user_id": user.id})
        except FacilityUser.DoesNotExist as e:
            raise Http404("User does not exist") from e


def _can_sign_in_without_password(user):
    scopes = [BasicUserAuthScope(user.facility_id, user.username)]
    if user.picture_password is not None:
        scopes.append(PicturePasswordAuthScope(user.facility_id, user.picture_password))
    return any(
        scope.matches_without_password(scope.get_queryset().get(pk=user.pk))
        for scope in scopes
    )


def _get_request_os_username(request):
    if not valid_app_key_on_request(request):
        return None
    try:
        os_username, _ = GetOSUserHook.retrieve_os_user(
            request.COOKIES.get(APP_AUTH_TOKEN_COOKIE_NAME)
        )
    except NotImplementedError:
        return None
    return os_username


def get_request_os_user(request):
    os_username = _get_request_os_username(request)
    if not os_username:
        return None
    return (
        FacilityUser.objects.select_related("os_user", "dataset", "devicepermissions")
        .filter(os_user__os_username=os_username)
        .first()
    )


def can_set_unspecified_password(request, user):
    if user.password != NOT_SPECIFIED:
        return False
    if not hasattr(user, "os_user"):
        return not _can_sign_in_without_password(user)
    return (
        _get_request_os_username(request) == user.os_user.os_username
        and not user.can_sign_in_as_os_user
    )


class SetNonSpecifiedPasswordView(views.APIView):
    def post(self, request):
        username = request.data.get("username", "")
        password = request.data.get("password", "")
        facility_id = request.data.get("facility", None)

        if not username or not password or not facility_id:
            return Response(
                "Must specify username, password, and facility",
                status=status.HTTP_400_BAD_REQUEST,
            )

        error_message = "Suitable user does not exist"

        try:
            user = FacilityUser.objects.select_related("dataset").get(
                username=username, facility=facility_id
            )
        except (ValueError, ObjectDoesNotExist) as e:
            raise Http404(error_message) from e

        if not can_set_unspecified_password(request, user):
            raise Http404(error_message)

        user.set_password(password)
        user.save()

        return Response()


class _RemoteFacilityUserSearchSerializer(serializers.Serializer):
    id = serializers.UUIDField(format="hex", allow_null=True)
    username = serializers.CharField()


class RemoteFacilityUserViewset(views.APIView):
    permission_classes: ClassVar[list] = [IsAuthenticated | NotProvisionedHasPermission]

    def get(self, request):
        baseurl = request.query_params.get("baseurl", "")
        username = request.query_params.get("username", None)
        facility = request.query_params.get("facility", None)
        if username is None or facility is None:
            raise RestValidationError(detail="Both username and facility are required")
        try:
            client = NetworkClient.build_for_address(baseurl)
        except NetworkLocationNotFound as e:
            raise RestValidationError(detail=f"Unknown peer: {baseurl}") from e
        url = reverse_path("kolibri:core:publicsearchuser-list")
        try:
            response = client.get(
                url, params={"facility": facility, "search": username}
            )
            return Response(
                sanitize_remote_list(
                    _RemoteFacilityUserSearchSerializer, response.json()
                )
            )
        except NetworkLocationResponseFailure:
            return Response([])
        except Exception as e:
            raise RestValidationError(detail="Remote user lookup failed") from e


class RemoteFacilityUserAuthenticatedViewset(views.APIView):
    permission_classes: ClassVar[list] = [IsAuthenticated | NotProvisionedHasPermission]

    def post(self, request):
        baseurl = request.data.get("baseurl", "")
        username = request.data.get("username", None)
        facility_id = request.data.get("facility_id", None)
        password = request.data.get("password", None)
        if username is None or facility_id is None:
            raise RestValidationError(detail="Both username and facility are required")

        try:
            facility_info = get_remote_users_info(
                baseurl, facility_id, username, password
            )
        except AuthenticationFailed as e:
            raise PermissionDenied() from e
        except NetworkLocationNotFound as e:
            raise RestValidationError(detail=f"Unknown peer: {baseurl}") from e

        user_info = facility_info["user"]
        roles = user_info["roles"]
        admin_roles = (user_kinds.ADMIN, user_kinds.SUPERUSER)
        if not any(role in roles for role in admin_roles):
            return Response([user_info])
        return Response(facility_info["users"])
