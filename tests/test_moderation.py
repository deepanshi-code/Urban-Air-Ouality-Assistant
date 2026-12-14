"""Tests for community report moderation: each rule's accept/reject cases, Hindi text, and the API."""

from __future__ import annotations

from typing import Any

import pytest
from starlette.testclient import TestClient

from backend.errors import ApiError
from backend.models import CommunityReport, ReportInput
from backend.services import moderation
from backend.services.storage.base import load_seed_reports
from backend.validation import validate_report

HINDI = "पार्क के पास सूखी पत्तियाँ जलाई जा रही हैं, धुआँ बहुत ज़्यादा है।"


def _report(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "city": "New Delhi",
        "neighborhood": "Block C",
        "report_type": "Leaf / Waste Burning",
        "severity": "High",
        "description": "Leaf pile burning behind the market since 7 pm, thick smoke on the lane.",
        "author": "Asha",
    }
    return {**base, **overrides}


def _rejected(**overrides: Any) -> str:
    with pytest.raises(ApiError) as exc:
        validate_report(_report(**overrides))
    assert exc.value.status == 422
    return exc.value.code


def _stored(report: ReportInput, report_id: int = 1) -> CommunityReport:
    return {**report, "id": report_id, "upvotes": 1, "created_at": "2026-12-10T09:00:00"}


# --- accepted content -------------------------------------------------------------------------


@pytest.mark.parametrize(
    "description",
    [
        "Leaf pile burning behind the market since 7 pm, thick smoke on the lane.",
        "PM2.5 felt much worse at 13:30 near the N95 kiosk on Ring Road.",
        "Smoke near park.Then it cleared by noon.",  # missing space after a full stop is not a domain
        "Traffic jam from 8:00 to 10:30, AQI 300+ on the flyover (Sector 14).",
        "WHO and CPCB limits exceeded near the NH-48 toll plaza.",
        HINDI,
        "AQI बहुत खराब है, बच्चों को बाहर न भेजें।",
        "धुआँ!!! सड़क पर बहुत धुआँ है",
    ],
)
def test_normal_reports_are_accepted(description: str) -> None:
    assert validate_report(_report(description=description))["description"] == description


def test_hindi_fields_are_accepted() -> None:
    report = validate_report(_report(neighborhood="लाजपत नगर", author="मीरा", description=HINDI))
    assert report["author"] == "मीरा"


def test_seed_reports_pass_moderation() -> None:
    for seed in load_seed_reports():
        validate_report(dict(seed))


# --- links ------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "Cheap purifiers at https://spam.example now",
        "visit http://bit.ly/abc for masks",
        "see www.cheap-masks.biz",
        "order from example.com today",
        "masks at cleanair.in now",
        "Ｗｗｗ．ｓｐａｍ．ｃｏｍ fullwidth",  # NFKC folds fullwidth characters
        "example​.com hidden zero-width space",
    ],
)
def test_links_are_rejected_in_description(text: str) -> None:
    assert _rejected(description=text) == moderation.CODE_LINK


@pytest.mark.parametrize("field", ["neighborhood", "author", "city"])
def test_links_are_rejected_in_other_public_fields(field: str) -> None:
    assert _rejected(**{field: "spam.com"}) == moderation.CODE_LINK


# --- contact details --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "Call me on +91 98765 43210 for details",
        "whatsapp 9876543210",
        "ring 98-76-54-32-10 anytime",
        "Mail asha.k+smog@example.org for photos",
        "contact मीरा@उदाहरण.भारत",
        "फ़ोन करें ९८७६५४३२१०",  # Devanagari digits
    ],
)
def test_contact_details_are_rejected(text: str) -> None:
    assert _rejected(description=text) == moderation.CODE_CONTACT


@pytest.mark.parametrize("field", ["neighborhood", "author"])
def test_contact_details_are_rejected_in_other_fields(field: str) -> None:
    assert _rejected(**{field: "9876543210"}) == moderation.CODE_CONTACT


def test_short_digit_runs_are_not_phone_numbers() -> None:
    validate_report(_report(description="Bus 12345678 idling near gate 4, smoke everywhere."))


@pytest.mark.parametrize(
    "text",
    [
        "Thick smoke since 2026-12-10 09:30 near the school gate.",
        "Burning reported 10/12/2026 at 18:45 by the canal.",
        "AQI readings 450 500 600 at the junction this morning.",
        "धुआँ 2026-12-10 को 21:15 से लगातार",
    ],
)
def test_dates_times_and_readings_are_not_phone_numbers(text: str) -> None:
    validate_report(_report(description=text))


# --- spam patterns ----------------------------------------------------------------------------


def test_repeated_characters() -> None:
    validate_report(_report(description="Sooooooo smoky today near the lake."))  # 7 o's is allowed
    assert _rejected(description="Soooooooo smoky today near the lake.") == moderation.CODE_REPEATED_CHARS
    assert _rejected(description="Smoke!!!!!!!! everywhere") == moderation.CODE_REPEATED_CHARS
    assert _rejected(author="zzzzzzzzzz") == moderation.CODE_REPEATED_CHARS
    assert _rejected(description="धुआँआआआआआआआआ बहुत है") == moderation.CODE_REPEATED_CHARS


def test_mostly_uppercase_descriptions_are_rejected() -> None:
    assert _rejected(description="HUGE FIRE NEAR THE MARKET RIGHT NOW") == moderation.CODE_SHOUTING
    validate_report(_report(description="HUGE FIRE NOW!!"))  # 20 chars or fewer is not checked
    validate_report(_report(description="Huge fire near the AQI station on NH-48"))


def test_descriptions_need_three_letters() -> None:
    assert _rejected(description="!!! ???") == moderation.CODE_TOO_FEW_LETTERS
    assert _rejected(description="a1 2") == moderation.CODE_TOO_FEW_LETTERS
    validate_report(_report(description="धुआँ"))  # Devanagari letters count


# --- duplicates -------------------------------------------------------------------------------


def test_duplicate_description_in_same_city_is_rejected() -> None:
    report = validate_report(_report())
    stored = [
        _stored(
            validate_report(_report(description="  LEAF pile burning behind the market since 7 pm,   thick smoke on the lane. "))
        )
    ]
    with pytest.raises(ApiError) as exc:
        moderation.ensure_not_duplicate(report, stored)
    assert exc.value.code == moderation.CODE_DUPLICATE


def test_same_description_in_other_city_or_different_text_is_allowed() -> None:
    report = validate_report(_report())
    moderation.ensure_not_duplicate(report, [_stored(validate_report(_report(city="Lahore")))])
    moderation.ensure_not_duplicate(report, [_stored(validate_report(_report(description="Different smoke report.")))])
    moderation.ensure_not_duplicate(report, [])


# --- API --------------------------------------------------------------------------------------


def test_api_rejects_link_with_422_code(client: TestClient) -> None:
    resp = client.post("/api/community/reports", json=_report(description="Buy masks at example.com"))
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == moderation.CODE_LINK
    assert "links" in resp.json()["error"]["message"]


def test_api_rejects_phone_with_422_code(client: TestClient) -> None:
    resp = client.post("/api/community/reports", json=_report(author="+91 98765 43210"))
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == moderation.CODE_CONTACT


def test_api_accepts_hindi_and_rejects_duplicate_flood(client: TestClient) -> None:
    body = _report(city="Lucknow", description=HINDI, neighborhood="हज़रतगंज", author="मीरा")
    first = client.post("/api/community/reports", json=body)
    assert first.status_code == 201
    assert first.json()["reports"][0]["description"] == HINDI

    again = client.post("/api/community/reports", json={**body, "description": f"  {HINDI} "})
    assert again.status_code == 422
    assert again.json()["error"]["code"] == moderation.CODE_DUPLICATE

    other_city = client.post("/api/community/reports", json={**body, "city": "Kanpur"})
    assert other_city.status_code == 201
