"""
AI-assisted utility demo for Checklist #3 (AI coding + bug found and fixed).

Bug found in initial AI draft:
  parse_model_payload() assumed `json.loads()` always returned a `dict` and
  crashed with `AttributeError` / `JSONDecodeError` on markdown-fenced or
  double-encoded JSON strings.

Fix applied:
  Strip ``` fences, unwrap nested JSON strings up to a safe depth, and
  validate the final value is a `dict` before reading keys.
"""

import json
from typing import Any


def buggy_ai_draft_parse(raw_response: str) -> dict[str, Any]:
    # Initial AI draft: fails on ```json fences or double-encoded strings.
    return json.loads(raw_response)


def parse_model_payload(raw_response: str, max_depth: int = 3) -> dict[str, Any]:
    current: Any = raw_response
    for _ in range(max_depth):
        if isinstance(current, dict):
            return current
        if not isinstance(current, str):
            break
        cleaned = current.strip()
        if cleaned.startswith("```"):
            lines = cleaned.splitlines()[1:]
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            cleaned = "\n".join(lines).strip()
        if not cleaned:
            break
        current = json.loads(cleaned)
    raise ValueError("Expected a JSON object after parsing.")


if __name__ == "__main__":
    sample = '```json\n"{\\"status\\": \\"ok\\", \\"count\\": 3}"\n```'
    result = parse_model_payload(sample)
    assert result == {"status": "ok", "count": 3}
    print("Verified:", result)
