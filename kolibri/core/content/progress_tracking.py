from le_utils.constants import content_kinds
from le_utils.constants import exercises
from rest_framework import serializers
from rest_framework.exceptions import ValidationError

from kolibri.core.serializers import HexOnlyUUIDField


class MasteryModelSerializer(serializers.Serializer):
    type = serializers.ChoiceField(
        choices=[
            choice
            for choice in exercises.MASTERY_MODELS
            if choice[0] != exercises.PRE_POST_TEST
        ]
    )
    m = serializers.IntegerField(required=False)
    n = serializers.IntegerField(required=False)


class ResourceSessionSerializer(serializers.Serializer):
    stored_fields = ("node_id",)

    node_id = HexOnlyUUIDField()
    content_id = HexOnlyUUIDField()
    channel_id = HexOnlyUUIDField()
    kind = serializers.ChoiceField(choices=content_kinds.choices)
    mastery_model = MasteryModelSerializer(required=False)
    # A flag to indicate whether to start the session over again
    repeat = serializers.BooleanField(default=False)

    def validate(self, data):
        is_exercise = data["kind"] == content_kinds.EXERCISE
        has_mastery_model = "mastery_model" in data
        if is_exercise and not has_mastery_model:
            raise ValidationError(
                {"mastery_model": "mastery model must be specified for exercise kinds"}
            )
        if not is_exercise and has_mastery_model:
            raise ValidationError(
                {
                    "mastery_model": "mastery model must not be specified for non-exercise kinds"
                }
            )
        return data
