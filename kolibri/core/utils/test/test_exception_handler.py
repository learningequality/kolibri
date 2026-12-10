from django.core.exceptions import ValidationError
from django.test import SimpleTestCase
from rest_framework import status

from kolibri.core.auth.errors import InvalidRoleKind
from kolibri.core.utils.exception_handler import custom_exception_handler


class DjangoValidationErrorHandlerTestCase(SimpleTestCase):
    def handle(self, exc):
        return custom_exception_handler(exc, {})

    def test_message_returns_400_as_non_field_error(self):
        response = self.handle(ValidationError("Something is wrong"))

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            response.data,
            [
                {
                    "id": "INVALID",
                    "metadata": {
                        "field": "non_field_errors",
                        "message": "Something is wrong",
                    },
                }
            ],
        )

    def test_field_dict_returns_400_naming_the_field(self):
        response = self.handle(
            ValidationError({"name": ["This field cannot be null."]})
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            response.data,
            [
                {
                    "id": "INVALID",
                    "metadata": {
                        "field": "name",
                        "message": "This field cannot be null.",
                    },
                }
            ],
        )

    def test_list_of_messages_returns_one_error_each(self):
        response = self.handle(ValidationError(["First problem", "Second problem"]))

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            [error["metadata"]["message"] for error in response.data],
            ["First problem", "Second problem"],
        )

    def test_error_code_becomes_the_error_id(self):
        response = self.handle(ValidationError("Too long", code="max_length"))

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data[0]["id"], "MAX_LENGTH")

    def test_message_params_are_interpolated(self):
        response = self.handle(
            ValidationError("Value %(value)s is too big", params={"value": 3})
        )

        self.assertEqual(response.data[0]["metadata"]["message"], "Value 3 is too big")

    def test_kolibri_validation_error_subclass_returns_400(self):
        response = self.handle(
            InvalidRoleKind("Cannot assign roles to Learner Groups or AdHoc Groups")
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            response.data[0]["metadata"]["message"],
            "Cannot assign roles to Learner Groups or AdHoc Groups",
        )

    def test_other_exceptions_are_left_unhandled(self):
        self.assertIsNone(self.handle(ValueError("not a validation error")))
