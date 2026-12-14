"""
Deterministic moderation for community smog reports.

Reports are public, anonymous and unauthenticated, so beyond rate limiting we reject content that
is overwhelmingly spam or that would publish personal data:

- links (``http(s)://``, ``www.`` or bare domains such as ``example.com``),
- e-mail addresses and phone numbers (10+ digits, optionally separated by spaces, dashes or ``+``;
  dates and clock times are ignored),
- runs of one character repeated 8+ times, mostly-uppercase "shouting" descriptions and
  descriptions with fewer than 3 letters,
- a description identical (ignoring case and whitespace) to a stored report for the same city.

Rules are script-agnostic: letters are counted with ``str.isalpha`` (so Hindi/Devanagari text
passes) and there are no profanity word lists. Text is NFKC-normalised and stripped of invisible
format characters *for detection only*; the stored text is unchanged.

Every rejection raises ``ApiError(422)`` with a stable ``code`` and a human-readable message.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable

from backend.errors import ApiError
from backend.models import CommunityReport, ReportInput

__all__ = [
    "CODE_CONTACT",
    "CODE_DUPLICATE",
    "CODE_LINK",
    "CODE_REPEATED_CHARS",
    "CODE_SHOUTING",
    "CODE_TOO_FEW_LETTERS",
    "ensure_not_duplicate",
    "moderate_report",
]

CODE_LINK = "report_contains_link"
CODE_CONTACT = "report_contains_contact"
CODE_REPEATED_CHARS = "report_repeated_characters"
CODE_SHOUTING = "report_too_much_uppercase"
CODE_TOO_FEW_LETTERS = "report_too_few_letters"
CODE_DUPLICATE = "report_duplicate"

MAX_REPEATED_RUN = 7
"""Longest allowed run of one non-space character (8 or more is rejected)."""
UPPERCASE_MIN_LENGTH = 20
"""Descriptions longer than this are checked for shouting."""
MAX_UPPERCASE_RATIO = 0.7
MIN_DESCRIPTION_LETTERS = 3

_URL_RE = re.compile(r"https?://|\bwww\.", re.IGNORECASE)
# Bare domains are matched against common and spam-heavy TLDs only, so ordinary text with a missing
# space after a full stop ("smoke.Then") or decimals ("PM2.5") is not mistaken for a link.
_BARE_DOMAIN_RE = re.compile(
    r"\b[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\."
    r"(?:com|net|org|info|biz|io|co|in|me|ly|xyz|app|dev|site|online|top|link|club|shop|store|live|"
    r"ru|cn|uk|us|tk|ml|ga|cf|gq|gov|edu|ai|gg|to|cc|tv)\b",
    re.IGNORECASE,
)
# Any non-space run around "@" with a dotted domain, so non-Latin (e.g. Devanagari) addresses match too.
_EMAIL_RE = re.compile(r"[^\s@]+@[^\s@.]+(?:\.[^\s@.]+)+")
# 10+ digits (an Indian mobile number), each optionally preceded by one space/dash; optional "+".
_PHONE_RE = re.compile(r"\+?\d(?:[ \-]?\d){9,}")
# Dates and clock times are common in smog reports; they are removed before the phone check so
# "since 2026-12-10 09:30" is not mistaken for a phone number.
_DAY = r"(?:0?[1-9]|[12]\d|3[01])"
_MONTH = r"(?:0?[1-9]|1[0-2])"
_DATE_TIME_RE = re.compile(
    rf"\b\d{{4}}-{_MONTH}-{_DAY}\b"  # 2026-12-10
    rf"|\b{_DAY}[/.-]{_MONTH}[/.-](?:\d{{4}}|\d{{2}})\b"  # 10/12/2026
    r"|\b(?:[01]?\d|2[0-3]):[0-5]\d\b"  # 21:15
)
_REPEATED_RE = re.compile(r"(\S)\1{" + str(MAX_REPEATED_RUN) + r",}")


def _detection_text(text: str) -> str:
    """NFKC-normalise and drop invisible format characters (e.g. zero-width spaces) for matching."""
    normalised = unicodedata.normalize("NFKC", text)
    return "".join(ch for ch in normalised if unicodedata.category(ch) != "Cf")


def _reject(code: str, message: str) -> ApiError:
    return ApiError(422, code, message)


def _check_personal_data(field: str, text: str) -> None:
    """Reject links, e-mail addresses and phone numbers in a public text field."""
    if _EMAIL_RE.search(text):
        raise _reject(CODE_CONTACT, f"'{field}' must not contain e-mail addresses or phone numbers.")
    if _URL_RE.search(text) or _BARE_DOMAIN_RE.search(text):
        raise _reject(CODE_LINK, f"'{field}' must not contain links or web addresses.")
    if _PHONE_RE.search(_DATE_TIME_RE.sub(" ", text)):
        raise _reject(CODE_CONTACT, f"'{field}' must not contain e-mail addresses or phone numbers.")


def _check_repeats(field: str, text: str) -> None:
    """Reject a single character repeated 8 or more times in a row."""
    if _REPEATED_RE.search(text):
        raise _reject(CODE_REPEATED_CHARS, f"'{field}' must not repeat the same character 8 or more times.")


def _check_description_quality(text: str) -> None:
    """Reject descriptions with too few letters or that are mostly uppercase."""
    letters = [ch for ch in text if ch.isalpha()]
    # Combining vowel signs (Unicode category M*) count too, so short Devanagari words are not penalised.
    letter_like = len(letters) + sum(1 for ch in text if unicodedata.category(ch).startswith("M"))
    if letter_like < MIN_DESCRIPTION_LETTERS:
        raise _reject(CODE_TOO_FEW_LETTERS, "'description' must contain at least 3 letters.")
    if len(text) > UPPERCASE_MIN_LENGTH:
        upper = sum(1 for ch in letters if ch.isupper())
        if upper / len(letters) > MAX_UPPERCASE_RATIO:
            raise _reject(CODE_SHOUTING, "'description' is mostly uppercase; please write it in normal case.")


def moderate_report(report: ReportInput) -> None:
    """
    Apply the content rules to an already length-validated report.

    Raises ApiError(422) with one of the ``CODE_*`` codes on the first rule that fails.
    """
    public_fields = {
        "description": report["description"],
        "neighborhood": report["neighborhood"],
        "author": report["author"],
        "city": report["city"],
    }
    for field, value in public_fields.items():
        text = _detection_text(value)
        _check_personal_data(field, text)
        _check_repeats(field, text)
    _check_description_quality(_detection_text(report["description"]))


def _normalise_for_duplicates(text: str) -> str:
    return " ".join(_detection_text(text).casefold().split())


def ensure_not_duplicate(report: ReportInput, existing: Iterable[CommunityReport]) -> None:
    """Reject a description identical (ignoring case/whitespace) to a stored report in the same city."""
    city = report["city"].strip().casefold()
    description = _normalise_for_duplicates(report["description"])
    for stored in existing:
        if stored["city"].strip().casefold() == city and _normalise_for_duplicates(stored["description"]) == description:
            raise _reject(CODE_DUPLICATE, "An identical report for this city was already posted.")
