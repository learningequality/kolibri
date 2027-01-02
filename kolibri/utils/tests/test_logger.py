import io
import logging

from kolibri.utils import logger as queue_logging


def test_queue_logging_can_restart_in_same_process(monkeypatch):
    output = io.StringIO()
    test_logger = logging.getLogger(__name__)
    monkeypatch.setattr(test_logger, "handlers", [logging.StreamHandler(output)])
    monkeypatch.setattr(test_logger, "propagate", False)
    monkeypatch.setattr(test_logger, "level", logging.INFO)
    monkeypatch.setattr(queue_logging, "_queue_logging_initialized_for_process", False)

    loggers = [logging.root, *logging.root.manager.loggerDict.values()]
    original_handlers = {
        logger: logger.handlers[:]
        for logger in loggers
        if isinstance(logger, logging.Logger) and logger.handlers
    }
    # Restore logging state on failure.
    for logger, handlers in original_handlers.items():
        monkeypatch.setattr(logger, "handlers", handlers[:])

    listener = queue_logging.setup_queue_logging()
    stop = listener.stop
    cleanup_message = "Log during queue logging cleanup"

    def stop_and_log():
        stop()
        test_logger.info(cleanup_message)

    monkeypatch.setattr(listener, "stop", stop_and_log)
    queue_logging.cleanup_queue_logging(listener)

    listener = queue_logging.setup_queue_logging()
    message = "Log after queue logging restart"
    try:
        test_logger.info(message)
    finally:
        queue_logging.cleanup_queue_logging(listener)

    assert output.getvalue().splitlines() == [cleanup_message, message]
    assert {
        logger: logger.handlers for logger in original_handlers
    } == original_handlers
