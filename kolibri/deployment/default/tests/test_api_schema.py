import pytest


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
