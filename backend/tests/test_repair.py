import json

import pytest
from trusted_agent_stack.repair import _extract_json_object


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ('{"tool":"x","arguments":{}}', {"tool": "x", "arguments": {}}),
        (
            '```json\n{"tool":"request_human_approval","arguments":{"x":1}}\n```',
            {"tool": "request_human_approval", "arguments": {"x": 1}},
        ),
        (
            'Answer: {"tool":"x","arguments":{}}',
            {"tool": "x", "arguments": {}},
        ),
    ],
)
def test_extract_json_object(raw: str, expected: dict) -> None:
    assert _extract_json_object(raw) == expected


def test_extract_json_object_rejects_missing_json() -> None:
    with pytest.raises(ValueError, match="No JSON object"):
        _extract_json_object("not json")


def test_extract_json_object_rejects_non_object() -> None:
    with pytest.raises(ValueError, match="Expected a JSON object"):
        _extract_json_object(json.dumps(["not", "an", "object"]))
