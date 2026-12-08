import pytest

from kolibri.core.auth.viewsets.classroom import (
    ClassroomSerializer as AuthClassroomSerializer,
)
from kolibri.core.lessons.viewsets.lesson import (
    ClassroomSerializer as LessonClassroomSerializer,
)


def test_classroom_serializers_have_distinct_ref_names():
    auth_ref_name = getattr(AuthClassroomSerializer.Meta, "ref_name", None)
    lesson_ref_name = getattr(LessonClassroomSerializer.Meta, "ref_name", None)

    assert auth_ref_name
    assert lesson_ref_name
    assert auth_ref_name != lesson_ref_name


@pytest.mark.django_db
def test_openapi_schema_generation_includes_both_classroom_serializers():
    openapi = pytest.importorskip("drf_yasg.openapi")
    generators = pytest.importorskip("drf_yasg.generators")

    schema = generators.OpenAPISchemaGenerator(
        openapi.Info(title="Kolibri API", default_version="v0")
    ).get_schema(public=True)

    assert schema is not None
    assert "Classroom" in schema.definitions
    assert "LessonClassroom" in schema.definitions
    assert "coaches" in schema.definitions["Classroom"]["properties"]
    assert set(schema.definitions["LessonClassroom"]["properties"].keys()) == {
        "id",
        "name",
        "parent",
    }
