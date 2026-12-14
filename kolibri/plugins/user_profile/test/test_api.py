from django.urls import reverse

from kolibri.core.auth.models import Facility
from kolibri.core.auth.models import FacilityUser
from kolibri.core.auth.test.helpers import DUMMY_PASSWORD
from kolibri.core.auth.test.helpers import KolibriAPITestCase as APITestCase
from kolibri.core.auth.test.helpers import setup_device
from kolibri.core.device.models import DeviceAppKey
from kolibri.core.device.utils import APP_KEY_COOKIE_NAME
from kolibri.core.device.utils import set_device_settings
from kolibri.core.tasks.job import Job
from kolibri.core.tasks.main import job_storage
from kolibri.plugins.user_profile.tasks import MERGED_USER_ID
from kolibri.plugins.user_profile.tasks import MergedUserTokenGenerator


class OnMyOwnSetupViewsetTestCase(APITestCase):
    databases = "__all__"

    @classmethod
    def setUpTestData(cls):
        cls.facility, _ = setup_device()
        cls.user = FacilityUser.objects.create(
            username="testuser", facility=cls.facility
        )
        cls.user.set_password(DUMMY_PASSWORD)
        cls.user.save()
        cls.omo_facility = Facility.objects.create(name="On My Own")
        cls.omo_facility.on_my_own_setup = True
        cls.omo_facility.save()
        cls.omo_user = FacilityUser.objects.create(
            username="omouser", facility=cls.omo_facility
        )
        cls.omo_user.set_password(DUMMY_PASSWORD)
        cls.omo_user.save()

    def setUp(self):
        self.url = reverse("kolibri:kolibri.plugins.user_profile:onmyownsetup")

    def test_anonymous_user_denied(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 403)

    def test_authenticated_user_returns_on_my_own_setup_false_by_default(self):
        self.client.login(
            username=self.user.username, password=DUMMY_PASSWORD, facility=self.facility
        )
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.data["on_my_own_setup"])

    def test_authenticated_user_returns_on_my_own_setup_true_when_set(self):
        self.client.login(
            username=self.omo_user.username,
            password=DUMMY_PASSWORD,
            facility=self.omo_facility,
        )
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["on_my_own_setup"])


class LoginMergedUserViewsetTestCase(APITestCase):
    databases = "__all__"

    @classmethod
    def setUpTestData(cls):
        cls.facility, _ = setup_device()
        cls.user = FacilityUser.objects.create(
            username="mergeduser", facility=cls.facility
        )

    def setUp(self):
        self.url = reverse("kolibri:kolibri.plugins.user_profile:loginmergeduser")
        job_id = job_storage.enqueue_job(
            Job(
                "kolibri.plugins.user_profile.tasks.mergeuser",
                extra_metadata={MERGED_USER_ID: self.user.id},
            )
        )
        job_storage.complete_job(job_id)
        self.token = MergedUserTokenGenerator().make_token(job_id, self.user.id)

    def test_login_with_valid_token_succeeds(self):
        response = self.client.post(
            self.url,
            {"pk": str(self.user.pk), "token": self.token},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["success"])

    def test_login_with_invalid_token_returns_401(self):
        response = self.client.post(
            self.url,
            {"pk": str(self.user.pk), "token": "invalid-token"},
            format="json",
        )
        self.assertEqual(response.status_code, 401)

    def test_login_refused_without_app_key_when_other_browsers_disallowed(self):
        set_device_settings(allow_other_browsers_to_connect=False)
        response = self.client.post(
            self.url,
            {"pk": str(self.user.pk), "token": self.token},
            format="json",
        )
        self.assertEqual(response.status_code, 401)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_login_with_app_key_succeeds_when_other_browsers_disallowed(self):
        set_device_settings(allow_other_browsers_to_connect=False)
        self.client.cookies[APP_KEY_COOKIE_NAME] = DeviceAppKey.get_app_key()
        response = self.client.post(
            self.url,
            {"pk": str(self.user.pk), "token": self.token},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["success"])


class MergeUserTaskEnqueueTestCase(APITestCase):
    databases = "__all__"

    @classmethod
    def setUpTestData(cls):
        cls.facility, _ = setup_device()
        cls.user = FacilityUser.objects.create(
            username="learner", facility=cls.facility
        )
        cls.user.set_password(DUMMY_PASSWORD)
        cls.user.save()

    def _enqueue(self):
        return self.client.post(
            reverse("kolibri:core:task-list"),
            {"type": "kolibri.plugins.user_profile.tasks.mergeuser"},
            format="json",
        )

    def test_anonymous_enqueue_is_refused(self):
        self.assertEqual(self._enqueue().status_code, 403)

    def test_learner_enqueue_is_validated(self):
        self.client.login(
            username=self.user.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )
        self.assertEqual(self._enqueue().status_code, 400)
