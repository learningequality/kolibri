import logging
import os
import shutil
import sys
import tempfile
import threading
from io import StringIO
from queue import Queue
from time import sleep
from time import time
from unittest.mock import patch

import pytest
from django.conf import settings
from django.test import override_settings
from django.test import TestCase

from kolibri.utils import cli
from kolibri.utils.logger import get_logging_config
from kolibri.utils.logger import KolibriTimedRotatingFileHandler
from kolibri.utils.logger import LoggerAwareQueueHandler
from kolibri.utils.logger import LoggerAwareQueueListener


def make_record(message):
    return logging.LogRecord("test", logging.INFO, __file__, 0, message, None, None)


class KolibriTimedRotatingFileHandlerTestCase(TestCase):
    # Mock this function to avoid calling the logger in a way that prevents the archive
    @patch("kolibri.utils.main._upgrades_before_django_setup")
    def test_do_rollover(self, upgrades_mock):
        log_root = os.path.join(os.environ["KOLIBRI_HOME"], "logs")
        archive_dir = os.path.join(log_root, "archive")

        # The test suite disables file logging for speed (see settings/test.py);
        # reinstate the real file-based config to exercise log rotation.
        with override_settings(LOGGING=get_logging_config(log_root)):
            orig_value = settings.LOGGING["handlers"]["file"]["when"]

            # Temporarily set the rotation time of the log file to be every second
            settings.LOGGING["handlers"]["file"]["when"] = "s"
            # make sure that kolibri will be running for more than one second
            try:
                cli.main(["manage", "--skip-update", "help"])
            except SystemExit:
                pass
            sleep(1)
            try:
                cli.main(["manage", "--skip-update", "help"])
            except SystemExit:
                pass
            # change back to the original rotation time
            settings.LOGGING["handlers"]["file"]["when"] = orig_value

            self.assertNotEqual(os.listdir(archive_dir), [])

    def test_getFilesToDelete(self):
        temp_dir = tempfile.mkdtemp()
        file_handle, log_file = tempfile.mkstemp(suffix=".txt", dir=temp_dir)
        os.close(file_handle)
        handler = KolibriTimedRotatingFileHandler(log_file, backupCount=3, when="s")
        sleep(1)
        handler.doRollover()
        sleep(1)
        handler.doRollover()
        sleep(1)
        handler.doRollover()
        sleep(1)
        handler.doRollover()
        self.assertEqual(len(handler.getFilesToDelete()), 1)
        try:
            os.remove(log_file)
        except OSError:
            pass
        shutil.rmtree(temp_dir, ignore_errors=True)

    def _handler_due_for_rollover(self, when="M"):
        temp_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, temp_dir, ignore_errors=True)
        log_file = os.path.join(temp_dir, "kolibri.txt")
        handler = KolibriTimedRotatingFileHandler(log_file, when=when)
        self.addCleanup(handler.close)
        handler.rolloverAt = time() - 1
        return handler, log_file

    def test_failed_rollover_is_not_retried_on_the_next_record(self):
        # Windows refuses to rename a log file another process holds open. If
        # rolloverAt stays in the past, every subsequent record retries.
        handler, _ = self._handler_due_for_rollover()
        locked = PermissionError(32, "The process cannot access the file")

        with patch.object(handler, "rotate", side_effect=locked) as rotate:
            handler.emit(make_record("first"))
            handler.emit(make_record("second"))

        self.assertEqual(rotate.call_count, 1)
        self.assertGreater(handler.rolloverAt, time())

    def test_logging_continues_after_a_failed_rollover(self):
        handler, log_file = self._handler_due_for_rollover()
        locked = PermissionError(32, "The process cannot access the file")

        with patch.object(handler, "rotate", side_effect=locked):
            handler.emit(make_record("written anyway"))
        handler.flush()

        with open(log_file, encoding="utf-8") as f:
            self.assertIn("written anyway", f.read())

    def test_rollover_merges_into_an_archive_file_for_the_same_date(self):
        real_rename = os.rename

        def windows_rename(source, destination):
            if os.path.exists(destination):
                raise FileExistsError(183, "Cannot create a file when it exists")
            real_rename(source, destination)

        handler, log_file = self._handler_due_for_rollover(when="midnight")
        log_dir = os.path.dirname(log_file)
        archive_dir = os.path.join(log_dir, "archive")
        os.makedirs(archive_dir)
        with open(
            os.path.join(archive_dir, "kolibri-2026-10-21.txt"), "w", encoding="utf-8"
        ) as f:
            f.write("archived first\n")
        with open(
            os.path.join(log_dir, "kolibri.txt.2026-10-21"), "w", encoding="utf-8"
        ) as f:
            f.write("rotated again\n")

        with patch("os.rename", side_effect=windows_rename):
            handler.emit(make_record("after rollover"))
        handler.flush()

        self.assertEqual(sorted(os.listdir(log_dir)), ["archive", "kolibri.txt"])
        with open(
            os.path.join(archive_dir, "kolibri-2026-10-21.txt"), encoding="utf-8"
        ) as f:
            self.assertEqual(f.read(), "archived first\nrotated again\n")
        with open(log_file, encoding="utf-8") as f:
            self.assertIn("after rollover", f.read())

    def test_a_rotated_file_another_process_holds_open_is_archived_once(self):
        handler, log_file = self._handler_due_for_rollover(when="midnight")
        log_dir = os.path.dirname(log_file)
        archive_dir = os.path.join(log_dir, "archive")
        os.makedirs(archive_dir)
        with open(
            os.path.join(archive_dir, "kolibri-2026-10-21.txt"), "w", encoding="utf-8"
        ) as f:
            f.write("archived first\n")
        held_open = os.path.join(log_dir, "kolibri.txt.2026-10-21")
        with open(held_open, "w", encoding="utf-8") as f:
            f.write("rotated again\n")
        with open(
            os.path.join(log_dir, "kolibri.txt.2026-10-22"), "w", encoding="utf-8"
        ) as f:
            f.write("next day\n")

        def refuse_held_open(real):
            def os_call(source, *args):
                if os.path.abspath(source) == held_open:
                    raise PermissionError(32, "The process cannot access the file")
                return real(source, *args)

            return os_call

        with patch("os.remove", refuse_held_open(os.remove)), patch(
            "os.rename", refuse_held_open(os.rename)
        ), patch("os.replace", refuse_held_open(os.replace)):
            handler.emit(make_record("while held open"))
        with open(
            os.path.join(archive_dir, "kolibri-2026-10-22.txt"), encoding="utf-8"
        ) as f:
            self.assertEqual(f.read(), "next day\n")
        handler.rolloverAt = time() - 1
        handler.emit(make_record("after release"))

        with open(
            os.path.join(archive_dir, "kolibri-2026-10-21.txt"), encoding="utf-8"
        ) as f:
            self.assertEqual(f.read(), "archived first\nrotated again\n")

    @pytest.mark.skipif(
        sys.platform == "win32", reason="Windows refuses to rename an open log file"
    )
    def test_file_rotated_by_another_process_is_not_rotated_again(self):
        handler, log_file = self._handler_due_for_rollover()
        with open(log_file, "w", encoding="utf-8") as f:
            f.write("before rollover\n")
        other_process = KolibriTimedRotatingFileHandler(log_file, when="M")
        self.addCleanup(other_process.close)
        other_process.rolloverAt = handler.rolloverAt

        other_process.emit(make_record("other process"))
        other_process.flush()
        handler.emit(make_record("this process"))
        handler.flush()

        archive_dir = os.path.join(os.path.dirname(log_file), "archive")
        (archived,) = os.listdir(archive_dir)
        with open(os.path.join(archive_dir, archived), encoding="utf-8") as f:
            self.assertEqual(f.read(), "before rollover\n")
        with open(log_file, encoding="utf-8") as f:
            self.assertEqual(f.read(), "other process\nthis process\n")

    @pytest.mark.skipif(
        sys.platform == "win32", reason="Windows refuses to delete an open log file"
    )
    def test_a_deleted_log_file_is_recreated_without_a_rollover(self):
        handler, log_file = self._handler_due_for_rollover()
        os.remove(log_file)

        handler.emit(make_record("after deletion"))
        handler.flush()

        with open(log_file, encoding="utf-8") as f:
            self.assertEqual(f.read(), "after deletion\n")
        self.assertFalse(
            os.path.exists(os.path.join(os.path.dirname(log_file), "archive"))
        )


def test_full_queue_does_not_report_drops_to_stderr():
    # The default report for a dropped record goes to stderr, which the
    # desktop app pipes straight back into logging.
    handler = LoggerAwareQueueHandler(Queue(maxsize=1), "test")
    stderr = StringIO()

    with patch("sys.stderr", stderr):
        for i in range(5):
            handler.handle(make_record(f"message {i}"))

    assert stderr.getvalue() == ""


def test_dropped_records_are_reported_once_the_queue_has_room():
    queue = Queue(maxsize=2)
    handler = LoggerAwareQueueHandler(queue, "test")

    handler.handle(make_record("first"))
    handler.handle(make_record("second"))
    for i in range(3):
        handler.handle(make_record(f"dropped {i}"))

    queue.get()
    queue.get()
    handler.handle(make_record("room again"))

    assert queue.get().getMessage() == "room again"
    report = queue.get()
    assert (
        report.getMessage()
        == "Dropped 3 log records because the logging queue was full"
    )
    assert report._logger_name == "test"
    assert report.levelno == logging.WARNING


def test_dropped_records_are_reported_only_once():
    queue = Queue(maxsize=2)
    handler = LoggerAwareQueueHandler(queue, "test")

    handler.handle(make_record("first"))
    handler.handle(make_record("second"))
    handler.handle(make_record("dropped"))

    queue.get()
    queue.get()
    handler.handle(make_record("room again"))
    queue.get()
    queue.get()
    handler.handle(make_record("later"))

    assert queue.get().getMessage() == "later"
    assert queue.empty()


def test_listener_stops_while_the_queue_is_full():
    # QueueListener.stop enqueues its sentinel with put_nowait, which raises on
    # a bounded queue. Shutdown during a log storm finds it in exactly that state.
    release = threading.Event()
    handling = threading.Event()

    class BlockingHandler(logging.Handler):
        def handle(self, record):
            handling.set()
            release.wait(10)

    listener = LoggerAwareQueueListener(Queue(maxsize=1), {"": [BlockingHandler()]})
    listener.start()
    try:
        listener.queue.put(make_record("occupies the handler"))
        handling.wait(10)
        listener.queue.put(make_record("fills the queue"))

        threading.Timer(0.25, release.set).start()
        listener.stop()
    finally:
        release.set()

    assert listener._thread is None
