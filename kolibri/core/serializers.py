import logging
from collections import OrderedDict
from collections.abc import Mapping

import pytz
from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.fields import empty
from rest_framework.fields import SkipField
from rest_framework.serializers import as_serializer_error
from rest_framework.serializers import CharField
from rest_framework.serializers import DateTimeField
from rest_framework.serializers import get_error_detail
from rest_framework.serializers import JSONField
from rest_framework.serializers import ListField
from rest_framework.serializers import ModelSerializer
from rest_framework.serializers import UUIDField as UUIDFieldBase
from rest_framework.settings import api_settings

from .fields import DateTimeTzField as DjangoDateTimeTzField
from .fields import JSONField as DjangoJSONField

logger = logging.getLogger(__name__)


# Vendored from DRF, where this is module-level until 3.14 and a Serializer
# method from 3.15 on. Our dependency range allows both, so carry it here.
def set_value(dictionary, keys, value):
    """
    dictionary[key] = value, but for a list of nested keys.

    set_value({'a': 1}, [], {'b': 2}) -> {'a': 1, 'b': 2}
    set_value({'a': 1}, ['x', 'y'], 2) -> {'a': 1, 'x': {'y': 2}}
    """
    if not keys:
        dictionary.update(value)
        return

    for key in keys[:-1]:
        if key not in dictionary:
            dictionary[key] = {}
        dictionary = dictionary[key]

    dictionary[keys[-1]] = value


class DateTimeTzField(DateTimeField):
    def to_internal_value(self, data):
        # DRF catches OverflowError only for aware values, and pytz's
        # fixed-offset zones localize without computing UTC.
        try:
            data = super().to_internal_value(data)
            tz = timezone.get_current_timezone()
            if not data.tzinfo:
                data = timezone.make_aware(data, pytz.utc)
            return data.astimezone(pytz.utc).astimezone(tz)
        except OverflowError:
            self.fail("overflow")


def split_text(value):
    return value.split(",") if value else []


class SplitTextField(CharField):
    def __init__(self, **kwargs):
        # ValuesViewset substitutes default for a NULL column rather than
        # calling to_representation.
        kwargs.setdefault("default", [])
        super().__init__(**kwargs)

    def to_representation(self, value):
        return split_text(value)


class UniqueListField(ListField):
    """
    A ListField that drops repeated values, keeping the order first sent.
    """

    def to_internal_value(self, data):
        return list(dict.fromkeys(super().to_internal_value(data)))


serializer_field_mapping = {
    DjangoDateTimeTzField: DateTimeTzField,
    DjangoJSONField: JSONField,
}

serializer_field_mapping.update(ModelSerializer.serializer_field_mapping)


class KolibriModelSerializer(ModelSerializer):
    serializer_field_mapping = serializer_field_mapping

    def run_validation(self, data=empty):
        """
        We override the default `run_validation`, because the validation
        performed by validators and the `.validate()` method should
        be coerced into an error dictionary with a 'non_fields_error' key.
        """
        (is_empty_value, data) = self.validate_empty_values(data)
        if is_empty_value:
            return data
        try:
            # If we are creating the object (POST) we run the ModelSerializer validation.
            # This reduced validation is executed only when updating (PATCH):
            if self.partial:
                value = self.update_to_internal_value(data)
            else:
                value = self.to_internal_value(data)
        except (ValidationError, DjangoValidationError) as exc:
            raise ValidationError(detail=as_serializer_error(exc)) from exc

        return value

    def update_to_internal_value(self, data):
        """
        Dict of native values <- Dict of primitive datatypes.
        """
        if not isinstance(data, Mapping):
            message = self.error_messages["invalid"].format(
                datatype=type(data).__name__
            )
            raise ValidationError(
                {api_settings.NON_FIELD_ERRORS_KEY: [message]}, code="invalid"
            )

        ret = OrderedDict()
        errors = OrderedDict()
        fields = [
            self.fields[field_name]
            for field_name in data
            if field_name in self.fields
            if not self.fields[field_name].read_only
        ]

        for field in fields:
            # fields that are computed methods don't need validation:
            if field.read_only:
                continue
            validate_method = getattr(self, "validate_" + field.field_name, None)
            try:
                validated_value = field.run_validation(data[field.field_name])
                if validate_method is not None:
                    validated_value = validate_method(validated_value)
            except ValidationError as exc:
                errors[field.field_name] = exc.detail
            except DjangoValidationError as exc:
                errors[field.field_name] = get_error_detail(exc)
            except (KeyError, SkipField):
                pass

            else:
                set_value(ret, field.source_attrs, validated_value)

        if errors:
            raise ValidationError(errors)

        return ret


class HexOnlyUUIDField(UUIDFieldBase):
    def __init__(self, **kwargs):
        kwargs["format"] = "hex"
        super().__init__(**kwargs)

    def to_internal_value(self, data):
        return super().to_internal_value(data).hex

    def to_representation(self, value):
        if isinstance(value, str):
            # morango stores UUIDs as 32-char hex strings; pass through directly
            return value
        return value.hex


def sanitize_remote_list(serializer_class, data):
    """
    A peer may run any Kolibri version, so an item this version cannot parse is
    dropped rather than discarding the items that did validate.

    :param serializer_class: a Serializer subclass, uninstantiated and not many=True
    :param data: the decoded JSON body from a peer
    :return: the data of each item that validated, in order; [] if data is not a list
    """
    if not isinstance(data, list):
        logger.warning(
            "Discarding non-list remote payload for %s", serializer_class.__name__
        )
        return []
    # One serializer for the whole list, as many=True does: instantiating one per
    # item deep-copies the declared fields every time, and a peer's user list can
    # run to thousands of entries.
    serializer = serializer_class()
    sanitized = []
    first_error = None
    for item in data:
        try:
            value = serializer.run_validation(item)
        except ValidationError as e:
            # A version mismatch fails every entry the same way, so one is enough.
            if first_error is None:
                first_error = e.detail
            continue
        sanitized.append(serializer.to_representation(value))
    if first_error is not None:
        logger.warning(
            "Discarding %s of %s remote %s entries, first: %s",
            len(data) - len(sanitized),
            len(data),
            serializer_class.__name__,
            first_error,
        )
    return sanitized
