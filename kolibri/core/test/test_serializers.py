from django.test import TestCase

from kolibri.core.serializers import KolibriModelSerializer
from kolibri.core.test.test_app.models import Author

METADATA = [{"a": 1, "b": None}, {"c": [True, "d"]}]


class AuthorSerializer(KolibriModelSerializer):
    class Meta:
        model = Author
        fields = ("name", "metadata")


class JSONFieldMappingTestCase(TestCase):
    def test_json_field_serialized_as_json(self):
        author = Author.objects.create(name="Alice", metadata=METADATA)
        author.refresh_from_db()

        self.assertEqual(AuthorSerializer(author).data["metadata"], METADATA)

    def test_json_field_accepts_json(self):
        serializer = AuthorSerializer(data={"name": "Alice", "metadata": METADATA})
        serializer.is_valid(raise_exception=True)
        author = serializer.save()
        author.refresh_from_db()

        self.assertEqual(author.metadata, METADATA)
