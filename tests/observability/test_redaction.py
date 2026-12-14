import json

import pytest

from tuberia_agent.keys import REDACTED, redact

KEYS = [
    "sk-or-v1-0123456789abcdef0123456789abcdef",
    "sk-lf-01234567-89ab-cdef-0123-456789abcdef",
    "pk-lf-01234567-89ab-cdef-0123-456789abcdef",
    "tbr_live_0123456789abcdefghijABCDEFGHIJ01234567",
    "tbr_test_0123456789abcdefghijABCDEFGHIJ01234567",
    "tbr_test_0123456789-abcdefghij_ABCDEFGHIJ01234567",
]


@pytest.mark.parametrize("key", KEYS)
def test_removes_every_kind_of_key_we_hold(key: str) -> None:
    assert redact(f"before {key} after") == f"before {REDACTED} after"


@pytest.mark.parametrize("key", KEYS)
def test_finds_a_key_at_the_start_of_a_line_inside_json(key: str) -> None:
    assert key not in redact(json.dumps({"text": f"first line\n{key}\nlast line"}))


@pytest.mark.parametrize("scheme", ["Bearer", "Basic"])
def test_removes_authorization_values_of_any_shape(scheme: str) -> None:
    assert "QWxhZGRpbjpvcGVuIHNlc2FtZQ" not in redact(f"Authorization: {scheme} QWxhZGRpbjpvcGVuIHNlc2FtZQ==")


@pytest.mark.parametrize(
    "text", ["a task-oriented talk on risk-lowering", "Basic research", "Bearer of bad news"]
)
def test_leaves_ordinary_words_alone(text: str) -> None:
    assert redact(text) == text
