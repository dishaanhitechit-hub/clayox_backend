import json
import logging
from datetime import timedelta

from app.core.event_engine.worker import retry_delay
from app.utils.logging import JsonFormatter
from app.utils.masking import mask


def test_mask_hides_nested_secrets_and_keeps_the_original():
    source = {"name": "A", "password_hash": "x", "banks": [{"account_number": "1", "city": "B"}],
              "pan": "P", "token": None}
    assert mask(source, frozenset({"pan"})) == {
        "name": "A", "password_hash": "***",
        "banks": [{"account_number": "***", "city": "B"}], "pan": "***", "token": None,
    }
    assert source["password_hash"] == "x"


def test_mask_leaves_ordinary_words():
    assert mask({"footpath": 1, "otp": 2, "bank_ifsc": 3}) == {
        "footpath": 1, "otp": "***", "bank_ifsc": "***"}


def test_log_line_is_json_with_extra_fields():
    record = logging.makeLogRecord({"msg": "hello %s", "args": ("you",), "status": 200})
    line = json.loads(JsonFormatter().format(record))
    assert line["message"] == "hello you"
    assert line["status"] == 200


def test_retry_delay_grows_and_stops_at_one_hour():
    assert retry_delay(1) == timedelta(seconds=10)
    assert retry_delay(3) == timedelta(seconds=40)
    assert retry_delay(30) == timedelta(hours=1)
