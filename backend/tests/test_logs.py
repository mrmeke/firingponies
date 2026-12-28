import json
import logging

from firingponies.logs import JsonFormatter


def record(message, exc=None, **extra):
    r = logging.LogRecord("fp", logging.ERROR, __file__, 1, message, None, exc)
    vars(r).update(extra)
    return JsonFormatter().format(r)


def test_a_line_is_one_json_object_with_searchable_fields():
    line = record("job finished", job="settle", seconds=0.2)
    out = json.loads(line)
    assert "\n" not in line and out["job"] == "settle" and out["seconds"] == 0.2 and out["level"] == "error"


def test_an_error_is_kept_and_a_key_in_an_address_is_not():
    try:
        raise ValueError("GET https://apis.data.go.kr/x?serviceKey=SECRET123&meet=1 failed")
    except ValueError as exc:
        line = record("fetch failed", (type(exc), exc, exc.__traceback__), url="https://a.b/?serviceKey=SECRET123")
    assert "ValueError" in json.loads(line)["error"] and "SECRET123" not in line
