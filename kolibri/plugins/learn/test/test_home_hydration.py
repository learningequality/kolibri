import datetime
import uuid

from django.urls import reverse
from django.utils.timezone import now
from le_utils.constants import content_kinds

from kolibri.core.auth.models import Facility
from kolibri.core.auth.models import FacilityUser
from kolibri.core.auth.test.helpers import clear_process_cache
from kolibri.core.auth.test.helpers import KolibriAPITestCase as APITestCase
from kolibri.core.auth.test.helpers import provision_device
from kolibri.core.content.models import ContentNode
from kolibri.core.content.models import Language
from kolibri.core.logger.models import ContentSummaryLog


class HomePageHydrationTestCase(APITestCase):
    databases = "__all__"

    def setUp(self):
        clear_process_cache()
        provision_device()
        facility = Facility.objects.create(name="My Facility")
        self.learner = FacilityUser.objects.create(
            username="learner", facility=facility
        )
        self.learner.set_password("password")
        self.learner.save()
        self.client.login(username="learner", password="password")
        self.spanish = [self._start_resource("es-MX", "es") for _ in range(13)]
        self.english = [self._start_resource("en", "en") for _ in range(2)]

    def _start_resource(self, language_id, lang_code):
        language, _ = Language.objects.get_or_create(
            id=language_id, defaults={"lang_code": lang_code}
        )
        node = ContentNode.objects.create(
            id=uuid.uuid4().hex,
            channel_id=uuid.uuid4().hex,
            content_id=uuid.uuid4().hex,
            title=language_id,
            kind=content_kinds.VIDEO,
            lang=language,
            available=True,
        )
        started = now() + datetime.timedelta(minutes=ContentNode.objects.count())
        ContentSummaryLog.objects.create(
            user=self.learner,
            channel_id=node.channel_id,
            content_id=node.content_id,
            kind=node.kind,
            progress=0.5,
            start_timestamp=started,
            end_timestamp=started,
        )
        return node

    def _hydrate(self, **params):
        response = self.client.get(
            reverse("kolibri:kolibri.plugins.learn:homehydrate"), data=params
        )
        self.assertEqual(response.status_code, 200)
        return response.data

    def test_base_languages_scopes_every_page_of_resumable_resources(self):
        data = self._hydrate(base_languages="es")
        first_page = data["resumable_resources"]
        latest_first = [node.id for node in reversed(self.spanish)]
        self.assertEqual(
            [node["id"] for node in first_page["results"]], latest_first[:12]
        )
        self.assertEqual(
            {
                progress["content_id"]
                for progress in data["resumable_resources_progress"]
            },
            {node["content_id"] for node in first_page["results"]},
        )
        response = self.client.get(
            reverse("kolibri:core:usercontentnode-list"), data=first_page["more"]
        )
        self.assertEqual(
            [node["id"] for node in response.data["results"]], latest_first[12:]
        )

    def test_resumable_resources_in_every_language_without_base_languages(self):
        results = self._hydrate()["resumable_resources"]["results"]
        self.assertEqual(
            [node["id"] for node in results],
            [node.id for node in reversed([*self.spanish, *self.english])][:12],
        )
