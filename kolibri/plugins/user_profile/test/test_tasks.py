import time
import uuid
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse
from morango.errors import MorangoError
from rest_framework.exceptions import ValidationError

from kolibri.core.auth.models import Facility
from kolibri.core.auth.models import FacilityUser
from kolibri.core.auth.test.helpers import create_superuser
from kolibri.core.auth.test.helpers import DUMMY_PASSWORD
from kolibri.core.auth.test.helpers import KolibriAPITestCase as APITestCase
from kolibri.core.auth.test.helpers import provision_device
from kolibri.core.tasks.exceptions import JobNotFound
from kolibri.core.tasks.job import Job
from kolibri.core.tasks.job import State
from kolibri.core.tasks.main import job_storage
from kolibri.core.utils.token_generator import TOKEN_EXPIRE_LIMIT

MERGEUSER = "kolibri.plugins.user_profile.tasks.mergeuser"
REMOTE_FACILITY_ID = uuid.uuid4().hex


def create_user(facility, username):
    user = FacilityUser.objects.create(username=username, facility=facility)
    user.set_password(DUMMY_PASSWORD)
    user.save()
    return user


class MergeUserTaskTestCase(APITestCase):
    databases = "__all__"

    @classmethod
    def setUpTestData(cls):
        cls.facility_y = Facility.objects.create(name="Y")
        cls.superuser = create_superuser(cls.facility_y, username="superuser")
        cls.learner_y = create_user(cls.facility_y, "learner_y")
        provision_device()
        cls.facility_x = Facility.objects.create(name="X")
        cls.facility_x.on_my_own_setup = True
        cls.admin_x = create_user(cls.facility_x, "admin_x")
        cls.facility_x.add_admin(cls.admin_x)
        cls.learner_x = create_user(cls.facility_x, "learner_x")
        cls.remote_facility = Facility.objects.create(name="Remote")

    def login(self, user):
        self.client.login(
            username=user.username, password=DUMMY_PASSWORD, facility=user.facility
        )

    def start_merge(self, remote_user_id=None, **data):
        payload = {
            "type": MERGEUSER,
            "baseurl": "http://peer.test:8080/",
            "facility": REMOTE_FACILITY_ID,
            "username": "remote",
            "password": "remote",
        }
        payload.update(data)
        remote_user = {
            "id": remote_user_id or uuid.uuid4().hex,
            "username": "remote",
            "full_name": "Remote",
            "roles": [],
        }
        with patch("kolibri.core.auth.tasks.NetworkClient") as network_client, patch(
            "kolibri.core.auth.tasks.get_remote_users_info",
            return_value={"user": remote_user},
        ), patch("kolibri.core.auth.tasks.validate_and_create_sync_credentials"):
            network_client.build_for_address.return_value.base_url = payload["baseurl"]
            response = self.client.post(
                reverse("kolibri:core:task-list"), payload, format="json"
            )
        return response, network_client

    def test_facility_admin_cannot_merge_user_in_own_facility(self):
        self.login(self.admin_x)
        response, network_client = self.start_merge(local_user_id=self.learner_x.id)
        self.assertEqual(response.status_code, 403)
        network_client.build_for_address.assert_not_called()

    def test_facility_admin_cannot_merge_user_in_other_facility(self):
        self.login(self.admin_x)
        response, network_client = self.start_merge(local_user_id=self.superuser.id)
        self.assertEqual(response.status_code, 403)
        network_client.build_for_address.assert_not_called()

    def test_facility_admin_cannot_list_other_users_merge_jobs(self):
        self.login(self.learner_x)
        response, _ = self.start_merge(local_user_id=self.learner_x.id)
        self.assertEqual(response.status_code, 200, response.data)
        self.client.logout()
        self.login(self.admin_x)
        response = self.client.get(reverse("kolibri:core:task-list"))
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(MERGEUSER, [job["type"] for job in response.data])

    def test_learner_can_merge_self(self):
        self.login(self.learner_x)
        remote_user_id = uuid.uuid4().hex
        response, _ = self.start_merge(
            remote_user_id=remote_user_id, local_user_id=self.learner_x.id
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["args"][1], self.learner_x.id)
        self.assertEqual(response.data["kwargs"]["user"], remote_user_id)
        self.assertTrue(response.data["extra_metadata"]["token"])

    def test_learner_cannot_merge_other_user(self):
        self.login(self.learner_x)
        response, _ = self.start_merge(local_user_id=self.learner_y.id)
        self.assertEqual(response.status_code, 403)

    def test_learner_outside_on_my_own_facility_cannot_merge_self(self):
        self.login(self.learner_y)
        response, network_client = self.start_merge(local_user_id=self.learner_y.id)
        self.assertEqual(response.status_code, 403)
        network_client.build_for_address.assert_not_called()

    def test_resumesync_command_rejected(self):
        self.login(self.learner_x)
        response, _ = self.start_merge(
            local_user_id=self.learner_x.id,
            command="resumesync",
            sync_session_id=uuid.uuid4().hex,
        )
        self.assertEqual(response.status_code, 400)

    def test_superuser_can_merge_other_user(self):
        self.login(self.superuser)
        response, _ = self.start_merge(local_user_id=self.learner_x.id)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["args"][1], self.learner_x.id)

    def test_new_superuser_from_other_facility_rejected(self):
        self.login(self.superuser)
        response, _ = self.start_merge(
            local_user_id=self.superuser.id,
            new_superuser_id=self.admin_x.id,
            set_as_super_user=True,
        )
        self.assertEqual(response.status_code, 400)

    def test_new_superuser_from_same_facility_accepted(self):
        self.login(self.superuser)
        response, _ = self.start_merge(
            local_user_id=self.superuser.id,
            new_superuser_id=self.learner_y.id,
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["kwargs"]["new_superuser_id"], self.learner_y.id)

    def test_remote_user_existing_on_device_rejected_without_token(self):
        self.login(self.learner_x)
        response, _ = self.start_merge(
            remote_user_id=self.superuser.id, local_user_id=self.learner_x.id
        )
        self.assertEqual(response.status_code, 400)
        self.assertNotIn("token", str(response.data))

    def test_remote_user_on_device_accepted_with_their_password(self):
        self.login(self.learner_x)
        response, _ = self.start_merge(
            remote_user_id=self.learner_y.id,
            local_user_id=self.learner_x.id,
            facility=self.facility_y.id,
            password=DUMMY_PASSWORD,
        )
        self.assertEqual(response.status_code, 200, response.data)

    def test_remote_user_on_device_in_other_facility_rejected(self):
        self.login(self.learner_x)
        response, _ = self.start_merge(
            remote_user_id=self.learner_y.id,
            local_user_id=self.learner_x.id,
            password=DUMMY_PASSWORD,
        )
        self.assertEqual(response.status_code, 400)

    def test_merging_user_can_restart_failed_job(self):
        self.login(self.learner_x)
        remote_user_id = uuid.uuid4().hex
        response, _ = self.start_merge(
            remote_user_id=remote_user_id, local_user_id=self.learner_x.id
        )
        self.assertEqual(response.status_code, 200, response.data)
        job_id = response.data["id"]
        job_storage.mark_job_as_failed(job_id, "sync failed", "")
        response = self.client.post(
            reverse("kolibri:core:task-restart", kwargs={"pk": job_id}), format="json"
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["kwargs"]["user"], remote_user_id)

    def _start_learner_merge(self):
        self.login(self.learner_x)
        remote_user_id = uuid.uuid4().hex
        response, _ = self.start_merge(
            remote_user_id=remote_user_id,
            local_user_id=self.learner_x.id,
            facility=self.remote_facility.id,
        )
        self.assertEqual(response.status_code, 200, response.data)
        return response.data, remote_user_id

    def _run_job(self, job_id, sync):
        with patch("kolibri.plugins.user_profile.tasks.call_command", side_effect=sync):
            job_storage.get_job(job_id).execute()
        return job_storage.get_job(job_id)

    def _import_on_sync(self, remote_user_id, facility):
        def sync(*args, **kwargs):
            FacilityUser.objects.get_or_create(
                id=remote_user_id, defaults={"username": "remote", "facility": facility}
            )

        return sync

    def _login_merged_user(self, pk, token):
        self.client.logout()
        return self.client.post(
            reverse("kolibri:kolibri.plugins.user_profile:loginmergeduser"),
            {"pk": pk, "token": token},
            format="json",
        )

    def assertLoggedInAs(self, user_id):
        self.assertEqual(self.client.session.get("_auth_user_id"), user_id)

    def test_creation_token_logs_in_after_merge_completes(self):
        job_data, remote_user_id = self._start_learner_merge()
        job = self._run_job(
            job_data["id"],
            self._import_on_sync(remote_user_id, self.remote_facility),
        )
        self.assertEqual(job.state, State.COMPLETED)
        response = self._login_merged_user(
            remote_user_id, job_data["extra_metadata"]["token"]
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertLoggedInAs(remote_user_id)

    def test_completed_task_token_logs_in(self):
        job_data, remote_user_id = self._start_learner_merge()
        job = self._run_job(
            job_data["id"],
            self._import_on_sync(remote_user_id, self.remote_facility),
        )
        response = self._login_merged_user(remote_user_id, job.extra_metadata["token"])
        self.assertEqual(response.status_code, 200, response.data)
        self.assertLoggedInAs(remote_user_id)

    def test_token_logs_in_once(self):
        job_data, remote_user_id = self._start_learner_merge()
        job = self._run_job(
            job_data["id"],
            self._import_on_sync(remote_user_id, self.remote_facility),
        )
        self._login_merged_user(remote_user_id, job.extra_metadata["token"])
        response = self._login_merged_user(remote_user_id, job.extra_metadata["token"])
        self.assertEqual(response.status_code, 401)
        self.assertLoggedInAs(None)
        with self.assertRaises(JobNotFound):
            job_storage.get_job(job_data["id"])

    def test_latest_run_token_logs_in_after_creation_token_expires(self):
        job_data, remote_user_id = self._start_learner_merge()
        with patch("kolibri.core.utils.token_generator.time") as mock_time:
            mock_time.time.return_value = time.time() + TOKEN_EXPIRE_LIMIT + 1
            job = self._run_job(
                job_data["id"],
                self._import_on_sync(remote_user_id, self.remote_facility),
            )
            expired = self._login_merged_user(
                remote_user_id, job_data["extra_metadata"]["token"]
            )
            response = self._login_merged_user(
                remote_user_id, job.extra_metadata["token"]
            )
        self.assertEqual(expired.status_code, 401)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertLoggedInAs(remote_user_id)

    def test_token_rejected_before_merge_runs(self):
        job_data, remote_user_id = self._start_learner_merge()
        FacilityUser.objects.create(
            id=remote_user_id, username="remote", facility=self.remote_facility
        )
        response = self._login_merged_user(
            remote_user_id, job_data["extra_metadata"]["token"]
        )
        self.assertEqual(response.status_code, 401)
        self.assertLoggedInAs(None)

    def test_token_rejected_for_user_arriving_on_device_later(self):
        job_data, remote_user_id = self._start_learner_merge()
        admin = FacilityUser.objects.create(
            id=remote_user_id, username="victim", facility=self.facility_y
        )
        self.facility_y.add_admin(admin)
        response = self._login_merged_user(
            remote_user_id, job_data["extra_metadata"]["token"]
        )
        self.assertEqual(response.status_code, 401)
        self.assertLoggedInAs(None)

    def test_token_rejected_after_restart_for_user_imported_into_other_facility(self):
        job_data, remote_user_id = self._start_learner_merge()
        import_into_other_facility = self._import_on_sync(
            remote_user_id, self.facility_y
        )

        def import_into_other_facility_then_fail(*args, **kwargs):
            import_into_other_facility()
            raise MorangoError()

        job = self._run_job(job_data["id"], import_into_other_facility_then_fail)
        self.assertEqual(job.state, State.FAILED)
        response = self.client.post(
            reverse("kolibri:core:task-restart", kwargs={"pk": job_data["id"]}),
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        job = self._run_job(job_data["id"], None)
        self.assertEqual(job.state, State.FAILED)
        for token in (job_data["extra_metadata"]["token"], job.extra_metadata["token"]):
            response = self._login_merged_user(remote_user_id, token)
            self.assertEqual(response.status_code, 401)
            self.assertLoggedInAs(None)

    def test_token_rejected_when_task_fails_after_merging(self):
        job_data, remote_user_id = self._start_learner_merge()
        import_remote_user = self._import_on_sync(remote_user_id, self.remote_facility)

        def import_then_fail_to_push(*args, **kwargs):
            if "no_push" not in kwargs:
                raise MorangoError()
            import_remote_user()

        job = self._run_job(job_data["id"], import_then_fail_to_push)
        self.assertEqual(job.state, State.FAILED)
        response = self._login_merged_user(remote_user_id, job.extra_metadata["token"])
        self.assertEqual(response.status_code, 401)
        self.assertLoggedInAs(None)

    def test_token_rejected_for_other_user(self):
        job_data, remote_user_id = self._start_learner_merge()
        job = self._run_job(
            job_data["id"],
            self._import_on_sync(remote_user_id, self.remote_facility),
        )
        response = self._login_merged_user(
            self.learner_y.id, job.extra_metadata["token"]
        )
        self.assertEqual(response.status_code, 401)
        self.assertLoggedInAs(None)

    def test_token_rejected_by_session_login(self):
        job_data, remote_user_id = self._start_learner_merge()
        job = self._run_job(
            job_data["id"],
            self._import_on_sync(remote_user_id, self.remote_facility),
        )
        self.client.logout()
        response = self.client.post(
            reverse("kolibri:core:session-list"),
            {
                "username": "remote",
                "facility": self.remote_facility.id,
                "user_id": remote_user_id,
                "auth_token": job.extra_metadata["token"],
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertLoggedInAs(None)


class MergeUserJobTestCase(TestCase):
    databases = "__all__"

    @classmethod
    def setUpTestData(cls):
        provision_device()
        cls.facility = Facility.objects.create(name="X")
        cls.learner = create_user(cls.facility, "learner")
        cls.remote_facility = Facility.objects.create(name="Remote")

    def _enqueue_merge(self, remote_user_id):
        return job_storage.enqueue_job(
            Job(
                MERGEUSER,
                args=("sync", self.learner.id),
                kwargs={"user": remote_user_id, "facility": self.remote_facility.id},
            )
        )

    def _run_job(self, job_id, sync):
        with patch(
            "kolibri.plugins.user_profile.tasks.call_command", side_effect=sync
        ) as mock_call_command:
            job_storage.get_job(job_id).execute()
        return job_storage.get_job(job_id), mock_call_command

    def _import_on_sync(self, remote_user_id, facility=None):
        def import_remote_user(*args, **kwargs):
            FacilityUser.objects.get_or_create(
                id=remote_user_id,
                defaults={
                    "username": "remote",
                    "facility": facility or self.remote_facility,
                },
            )

        return import_remote_user

    def _learner_exists(self):
        return FacilityUser.objects.filter(id=self.learner.id).exists()

    def assertFailedWith(self, job, exception):
        self.assertEqual(job.state, State.FAILED)
        self.assertEqual(job.exception, exception.__name__)

    def test_rejects_remote_user_already_on_device(self):
        existing = create_user(self.remote_facility, "existing")
        job, mock_call_command = self._run_job(self._enqueue_merge(existing.id), None)
        self.assertFailedWith(job, ValidationError)
        mock_call_command.assert_not_called()
        self.assertTrue(self._learner_exists())

    def test_merges_into_remote_user_imported_by_sync(self):
        remote_user_id = uuid.uuid4().hex
        job, _ = self._run_job(
            self._enqueue_merge(remote_user_id), self._import_on_sync(remote_user_id)
        )
        self.assertEqual(job.state, State.COMPLETED)
        self.assertFalse(self._learner_exists())

    def test_rejects_remote_user_imported_into_other_facility(self):
        remote_user_id = uuid.uuid4().hex
        job, _ = self._run_job(
            self._enqueue_merge(remote_user_id),
            self._import_on_sync(remote_user_id, facility=self.facility),
        )
        self.assertFailedWith(job, FacilityUser.DoesNotExist)
        self.assertTrue(self._learner_exists())

    def test_restart_rejects_remote_user_imported_into_other_facility(self):
        remote_user_id = uuid.uuid4().hex
        job_id = self._enqueue_merge(remote_user_id)
        self._run_job(
            job_id, self._import_on_sync(remote_user_id, facility=self.facility)
        )
        job_storage.restart_job(job_id)
        job, mock_call_command = self._run_job(job_id, None)
        self.assertFailedWith(job, ValidationError)
        mock_call_command.assert_not_called()

    def test_restart_merges_remote_user_imported_by_failed_run(self):
        remote_user_id = uuid.uuid4().hex
        import_remote_user = self._import_on_sync(remote_user_id)

        def import_then_fail(*args, **kwargs):
            import_remote_user()
            raise MorangoError()

        job_id = self._enqueue_merge(remote_user_id)
        job, _ = self._run_job(job_id, import_then_fail)
        self.assertFailedWith(job, MorangoError)
        job_storage.restart_job(job_id)
        job, _ = self._run_job(job_id, None)
        self.assertEqual(job.state, State.COMPLETED)
        self.assertFalse(self._learner_exists())

    def test_restart_rejects_remote_user_that_arrived_after_failed_run(self):
        remote_user_id = uuid.uuid4().hex
        job_id = self._enqueue_merge(remote_user_id)
        job, _ = self._run_job(job_id, MorangoError())
        self.assertFailedWith(job, MorangoError)
        FacilityUser.objects.create(
            id=remote_user_id, username="remote", facility=self.remote_facility
        )
        job_storage.restart_job(job_id)
        job, _ = self._run_job(job_id, None)
        self.assertFailedWith(job, ValidationError)
        self.assertTrue(self._learner_exists())
