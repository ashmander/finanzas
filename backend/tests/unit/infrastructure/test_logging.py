"""Spec 003 FR-004 / research.md R4: unexpected errors keep their traceback frames and where
they happened, but never their message (which may carry values)."""

from __future__ import annotations

import sys

import pytest

from finanzas.domain.errors import AccountArchivedError
from finanzas.infrastructure.logging import error_where, safe_exc_info


def _raise_value_error() -> None:
    raise ValueError("monto 987654.32")


def _captured(exc: BaseException) -> dict[str, object]:
    try:
        raise exc
    except BaseException:
        return {"event": "unhandled_exception", "exc_info": sys.exc_info()}


def test_non_domain_exception_loses_its_message_but_keeps_frames() -> None:
    try:
        _raise_value_error()
    except ValueError:
        event = safe_exc_info(None, "error", {"event": "x", "exc_info": sys.exc_info()})
    rendered = str(event["exception"])
    assert "987654.32" not in rendered
    assert "ValueError" in rendered
    assert "_raise_value_error" in rendered
    assert "exc_info" not in event


def test_domain_exception_keeps_its_fixed_message() -> None:
    event = safe_exc_info(None, "error", _captured(AccountArchivedError(field="to_account_id")))
    assert "AccountArchivedError" in str(event["exception"])
    assert "Account is archived" in str(event["exception"])


def test_event_without_exception_is_untouched() -> None:
    assert safe_exc_info(None, "info", {"event": "request"}) == {"event": "request"}


def test_error_where_is_the_last_frame_of_the_app() -> None:
    try:
        _raise_value_error()
    except ValueError as exc:
        where = error_where(exc, package="tests")
    assert where is not None
    assert where.startswith("tests.unit.infrastructure.test_logging:_raise_value_error:")
    assert where.rsplit(":", 1)[1].isdigit()


def test_error_where_without_app_frames_is_none() -> None:
    assert error_where(ValueError("x"), package="finanzas") is None


def test_every_line_carries_a_cloud_logging_severity(caplog: pytest.LogCaptureFixture) -> None:
    """spec 004 research R16: Cloud Logging reads `severity` from the JSON payload."""
    import json
    import logging

    from finanzas.infrastructure.logging import configure_logging, get_logger

    configure_logging("DEBUG")  # basicConfig(force=True) drops caplog's handler: re-add it
    logging.getLogger().addHandler(caplog.handler)
    caplog.set_level(logging.DEBUG)
    logger = get_logger("severity-test")

    logger.info("event_info")
    logger.warning("event_warning")
    logger.error("event_error")

    lines = [json.loads(r.getMessage()) for r in caplog.records if r.name == "severity-test"]
    assert [line["severity"] for line in lines] == ["INFO", "WARNING", "ERROR"]
