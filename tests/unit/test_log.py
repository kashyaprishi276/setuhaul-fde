import io
import json

import pytest

from setuhaul.log import bind, configure, current_context, get_logger

pytestmark = pytest.mark.unit


def _capture() -> io.StringIO:
    buf = io.StringIO()
    configure(level="DEBUG", stream=buf)
    return buf


def _lines(buf: io.StringIO) -> list[dict]:
    return [json.loads(line) for line in buf.getvalue().splitlines()]


def test_bound_fields_appear_in_json_output():
    buf = _capture()
    log = get_logger("setuhaul.test")
    with bind(thread_id="THR003", shipment_id="SHP1013", request_id="req-1"):
        log.info("hello")
    (rec,) = _lines(buf)
    assert rec["msg"] == "hello"
    assert rec["level"] == "INFO"
    assert rec["logger"] == "setuhaul.test"
    assert rec["thread_id"] == "THR003"
    assert rec["shipment_id"] == "SHP1013"
    assert rec["request_id"] == "req-1"
    assert "ts" in rec


def test_nested_bind_merges_and_context_clears_after_exit():
    buf = _capture()
    log = get_logger("setuhaul.test")
    with bind(thread_id="THR001"):
        with bind(shipment_id="SHP1005"):
            assert current_context() == {"thread_id": "THR001", "shipment_id": "SHP1005"}
        assert current_context() == {"thread_id": "THR001"}
    assert current_context() == {}
    log.info("after")
    (rec,) = _lines(buf)
    assert "thread_id" not in rec


def test_configure_is_idempotent():
    configure(stream=io.StringIO())
    buf = _capture()
    get_logger("setuhaul.test").info("once")
    assert len(_lines(buf)) == 1
