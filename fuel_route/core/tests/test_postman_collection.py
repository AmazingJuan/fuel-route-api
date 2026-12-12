"""The Postman collection must send requests to the exact URLs the API serves.

Postman rebuilds a request's URL from its ``path`` list, not from ``raw``. A path without a
trailing empty segment drops the slash, Django answers 301, and Postman follows the redirect
as a GET without a body (400).
"""

import json
from pathlib import Path

import pytest

COLLECTION = Path(__file__).resolve().parents[3] / "docs" / "postman_collection.json"


def _requests() -> list[dict[str, object]]:
    items = json.loads(COLLECTION.read_text(encoding="utf-8"))["item"]
    return [item for item in items if "request" in item]


@pytest.mark.parametrize("item", _requests(), ids=lambda item: str(item["name"]))
def test_path_segments_match_raw_url(item: dict[str, object]) -> None:
    url = item["request"]["url"]  # type: ignore[index]
    raw_path = url["raw"].removeprefix("{{baseUrl}}/").split("?", 1)[0]
    assert "/".join(url["path"]) == raw_path
