"""
Behavioural storage tests run against EVERY backend (SQLite file and Firestore via an in-memory fake),
plus backend-specific checks, backend selection from settings, and the module-level facade.
"""

from __future__ import annotations

import itertools
import os
import re
import subprocess
import sys
import uuid
from collections.abc import Iterator
from datetime import date, timedelta
from pathlib import Path
from typing import cast

import pytest
from google.cloud import firestore as gcf
from starlette.testclient import TestClient

from backend import config, main
from backend.errors import ApiError
from backend.models import ReportInput, TrackerAction
from backend.services import storage
from backend.services.profiles import resolve_profile
from backend.services.storage import firestore as fs_backend
from backend.services.storage.base import MAX_SAFE_INTEGER, REPORT_LIST_LIMIT, StorageBackend, load_seed_reports
from backend.services.storage.firestore import FirestoreStorage, _epoch_micros, action_doc_id
from backend.services.storage.sqlite import SqliteStorage
from backend.validation import MAX_REPORT_ID, parse_report_id
from tests.fakes.firestore import FakeFirestoreClient, FakeQuery

REPORT_KEYS = {"id", "city", "neighborhood", "report_type", "severity", "description", "author", "upvotes", "created_at"}
CREATED_AT = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$")
SEED_COUNT = len(load_seed_reports())


def _cid() -> str:
    return str(uuid.uuid4())


def _action(action_id: str = "mask", co2: float = 1.0, pm: float = 10.0) -> TrackerAction:
    return {
        "action_id": action_id,
        "title": "Wear N95",
        "category": "Routine",
        "city": "Delhi",
        "pm25_saved_ugm3": pm,
        "co2_saved_kg": co2,
    }


def _report(city: str = "Testville", description: str = "Dusty site") -> ReportInput:
    return {
        "city": city,
        "neighborhood": "Block A",
        "report_type": "Construction Dust",
        "severity": "Medium",
        "description": description,
        "author": "Tester",
    }


def _monotonic_clock() -> Iterator[int]:
    """Strictly increasing microsecond clock starting at real time (later than the seeds' timestamps)."""
    return itertools.count(_epoch_micros())


def _fake_firestore() -> tuple[FirestoreStorage, FakeFirestoreClient]:
    fake = FakeFirestoreClient()
    clock = _monotonic_clock()
    return FirestoreStorage(cast(gcf.Client, fake), clock_us=lambda: next(clock)), fake


@pytest.fixture(params=["sqlite", "firestore"])
def store(request: pytest.FixtureRequest, tmp_path: Path) -> StorageBackend:
    """A fresh, initialised (seeded) store of each backend type."""
    backend: StorageBackend
    if request.param == "sqlite":
        backend = SqliteStorage(tmp_path / "store.db")
    else:
        backend, _ = _fake_firestore()
    backend.init_db()
    return backend


@pytest.fixture(params=["sqlite", "firestore"])
def empty_store(request: pytest.FixtureRequest, tmp_path: Path) -> StorageBackend:
    """A fresh store of each backend type on which init_db has NOT run yet."""
    if request.param == "sqlite":
        return SqliteStorage(tmp_path / "store.db")
    backend, _ = _fake_firestore()
    return backend


# ---- profiles ------------------------------------------------------------------------------------


def test_profiles_are_isolated_per_client(store: StorageBackend) -> None:
    a, b = _cid(), _cid()
    store.save_profile(a, {"household_name": "Alpha", "has_asthma": False})
    assert store.get_profile(a)["household_name"] == "Alpha"
    assert store.get_profile(b)["household_name"] != "Alpha"


def test_unknown_profile_returns_defaults(store: StorageBackend) -> None:
    profile = store.get_profile(_cid())
    assert profile == resolve_profile({})
    assert "updated_at" not in profile


def test_save_profile_merges_fields(store: StorageBackend) -> None:
    cid = _cid()
    store.save_profile(cid, {"household_name": "Alpha"})
    returned = store.save_profile(cid, {"has_asthma": True, "household_size": 4})
    stored = store.get_profile(cid)
    assert returned == stored
    assert stored["household_name"] == "Alpha"
    assert stored["has_asthma"] is True and stored["household_size"] == 4
    assert "updated_at" not in stored


# ---- tracker -------------------------------------------------------------------------------------


def test_tracker_toggle_on_and_off(store: StorageBackend) -> None:
    a, b = _cid(), _cid()
    state = store.log_completed_action(a, _action())
    assert state["today_completed_ids"] == ["mask"]
    assert state["total_actions_completed"] == 1
    assert state["total_co2_saved_kg"] == 1.0 and state["total_pm25_avoided_ugm3"] == 10.0
    assert store.get_tracker_state(b)["total_actions_completed"] == 0
    state = store.log_completed_action(a, _action())  # toggle off
    assert state["today_completed_ids"] == []
    assert state["total_actions_completed"] == 0
    assert state["recent_logs"] == []


def test_tracker_totals_sum_and_round(store: StorageBackend) -> None:
    cid = _cid()
    store.log_completed_action(cid, _action("a", co2=0.25, pm=1.04))
    state = store.log_completed_action(cid, _action("b", co2=0.33, pm=2.02))
    assert sorted(state["today_completed_ids"]) == ["a", "b"]
    assert state["total_actions_completed"] == 2
    assert state["total_co2_saved_kg"] == 0.6
    assert state["total_pm25_avoided_ugm3"] == 3.1


def test_same_action_on_different_days_is_separate(store: StorageBackend) -> None:
    cid = _cid()
    day = date(2026, 11, 27)
    store.log_completed_action(cid, _action(), today=day)
    state = store.log_completed_action(cid, _action(), today=day + timedelta(days=1))
    assert state["total_actions_completed"] == 2
    assert state["today_completed_ids"] == ["mask"]
    assert store.get_tracker_state(cid, today=day)["today_completed_ids"] == ["mask"]


def test_action_ids_with_path_characters(store: StorageBackend) -> None:
    cid = _cid()
    state = store.log_completed_action(cid, _action("ac/filter __x__"))
    assert state["today_completed_ids"] == ["ac/filter __x__"]
    assert store.log_completed_action(cid, _action("ac/filter __x__"))["today_completed_ids"] == []


def test_streak_counts_only_consecutive_days() -> None:
    today = date(2026, 11, 28)
    assert storage.compute_streak({"2026-11-28", "2026-11-27", "2026-11-26"}, today) == 3
    assert storage.compute_streak({"2026-11-27", "2026-11-26"}, today) == 2  # nothing yet today
    assert storage.compute_streak({"2026-11-28", "2026-11-25"}, today) == 1  # gap breaks streak
    assert storage.compute_streak(set(), today) == 0


def test_tracker_streak_across_days(store: StorageBackend) -> None:
    cid = _cid()
    start = date(2026, 11, 25)
    for offset in range(3):
        state = store.log_completed_action(cid, _action(f"a{offset}"), today=start + timedelta(days=offset))
    assert state["streak_days"] == 3
    assert len(state["recent_logs"]) == 3
    # Nothing logged on the 28th yet: the streak still counts through yesterday...
    assert store.get_tracker_state(cid, today=date(2026, 11, 28))["streak_days"] == 3
    # ...but a missed day breaks it.
    assert store.get_tracker_state(cid, today=date(2026, 11, 29))["streak_days"] == 0


def test_recent_logs_newest_first_and_capped(store: StorageBackend) -> None:
    cid = _cid()
    for i in range(14):
        store.log_completed_action(cid, _action(f"act{i}"))
    state = store.get_tracker_state(cid)
    assert state["total_actions_completed"] == 14
    recent = state["recent_logs"]
    assert [log["action_id"] for log in recent] == [f"act{i}" for i in range(13, 1, -1)]
    assert len({log["id"] for log in recent}) == 12
    assert set(recent[0]) == {
        "id",
        "action_id",
        "title",
        "category",
        "city",
        "pm25_saved_ugm3",
        "co2_saved_kg",
        "completed_date",
        "created_at",
    }
    assert recent[0]["completed_date"] == date.today().isoformat()


# ---- community reports ---------------------------------------------------------------------------


def test_init_seeds_reports_when_empty(empty_store: StorageBackend) -> None:
    empty_store.init_db()
    reports = empty_store.list_community_reports()
    assert len(reports) == SEED_COUNT
    assert {r["neighborhood"] for r in reports} == {s["neighborhood"] for s in load_seed_reports()}
    for r in reports:
        assert set(r) == REPORT_KEYS
        assert CREATED_AT.match(r["created_at"])
    empty_store.init_db()  # idempotent
    assert len(empty_store.list_community_reports()) == SEED_COUNT


def test_init_does_not_reseed_non_empty_store(store: StorageBackend) -> None:
    store.add_community_report(_report())
    store.init_db()
    assert len(store.list_community_reports()) == SEED_COUNT + 1


def test_firestore_init_does_not_seed_when_reports_exist() -> None:
    backend, _ = _fake_firestore()
    backend.add_community_report(_report())
    backend.init_db()
    assert [r["city"] for r in backend.list_community_reports()] == ["Testville"]


def test_sqlite_init_does_not_seed_non_empty_store(tmp_path: Path) -> None:
    store = SqliteStorage(tmp_path / "s.db")
    store.init_db()
    for r in store.list_community_reports():
        with store._connect() as conn:
            conn.execute("DELETE FROM community_reports WHERE id = ?", (r["id"],))
    store.add_community_report(_report())
    store.init_db()
    assert [r["city"] for r in store.list_community_reports()] == ["Testville"]


def test_add_report_returns_it_first_with_shape(store: StorageBackend) -> None:
    reports = store.add_community_report(_report())
    assert len(reports) == SEED_COUNT + 1
    first = reports[0]
    assert set(first) == REPORT_KEYS
    assert (first["city"], first["upvotes"], first["description"]) == ("Testville", 1, "Dusty site")
    assert CREATED_AT.match(first["created_at"])


def test_list_puts_requested_city_first_newest_first(store: StorageBackend) -> None:
    store.add_community_report(_report("Testville", "older"))
    store.add_community_report(_report("Testville", "newer"))
    store.add_community_report(_report("Elsewhere", "other"))
    ranked = store.list_community_reports("  testville ")
    assert [r["description"] for r in ranked[:2]] == ["newer", "older"]
    assert all(r["city"] != "Testville" for r in ranked[2:])
    unranked = store.list_community_reports()
    assert unranked[0]["description"] == "other"
    london = store.list_community_reports("London")
    assert london[0]["city"] == "London" and london[1]["city"] != "London"


def test_list_is_capped(store: StorageBackend) -> None:
    for i in range(REPORT_LIST_LIMIT + 2):
        store.add_community_report(_report(description=f"r{i}"))
    reports = store.list_community_reports()
    assert len(reports) == REPORT_LIST_LIMIT
    assert reports[0]["description"] == f"r{REPORT_LIST_LIMIT + 1}"


def test_report_ids_are_unique_safe_integers(store: StorageBackend) -> None:
    for i in range(5):
        store.add_community_report(_report(description=f"r{i}"))
    ids = [r["id"] for r in store.list_community_reports()]
    assert len(ids) == len(set(ids)) == SEED_COUNT + 5
    assert all(isinstance(i, int) and 1 <= i <= MAX_SAFE_INTEGER for i in ids)


def test_report_upvote_once_per_client(store: StorageBackend) -> None:
    report_id = store.add_community_report(_report())[0]["id"]
    voter = _cid()
    store.upvote_community_report(voter, report_id, "Testville")
    after = store.upvote_community_report(voter, report_id, "Testville")
    assert next(r for r in after if r["id"] == report_id)["upvotes"] == 2
    store.upvote_community_report(_cid(), report_id)
    final = store.list_community_reports("Testville")
    assert final[0]["id"] == report_id and final[0]["upvotes"] == 3


def test_upvote_counts_are_per_report(store: StorageBackend) -> None:
    first = store.add_community_report(_report(description="one"))[0]["id"]
    second = store.add_community_report(_report(description="two"))[0]["id"]
    voter = _cid()
    store.upvote_community_report(voter, first)
    store.upvote_community_report(voter, second)  # same client, different report: counts
    votes = {r["id"]: r["upvotes"] for r in store.list_community_reports()}
    assert votes[first] == 2 and votes[second] == 2


def test_upvote_unknown_report_is_noop(store: StorageBackend) -> None:
    before = store.list_community_reports()
    after = store.upvote_community_report(_cid(), 999_999)
    assert before == after


# ---- Firestore specifics -------------------------------------------------------------------------


def test_firestore_queries_need_no_composite_index() -> None:
    backend, fake = _fake_firestore()
    backend.init_db()
    cid = _cid()
    backend.log_completed_action(cid, _action())
    backend.add_community_report(_report())
    backend.upvote_community_report(cid, 1, "London")
    assert fake.queries, "expected the backend to issue queries"
    for query in fake.queries:
        assert len(query.filters) <= 1 and len(query.orders) <= 1
        assert not (query.filters and query.orders)
    assert {(q.collection.name, q.filters) for q in fake.queries if q.filters} == {("actions", (("client_id", "==", cid),))}


def test_fake_rejects_composite_index_queries() -> None:
    from google.api_core.exceptions import FailedPrecondition

    fake = FakeFirestoreClient()
    query = fake.collection("actions").where("client_id", "==", "x").order_by("seq")
    with pytest.raises(FailedPrecondition):
        query.stream()


def test_firestore_document_layout() -> None:
    backend, fake = _fake_firestore()
    backend.init_db()
    cid = _cid()
    backend.save_profile(cid, {"household_name": "Alpha"})
    backend.log_completed_action(cid, _action("ac/filter"), today=date(2026, 11, 28))
    report_id = backend.add_community_report(_report())[0]["id"]
    backend.upvote_community_report(cid, report_id)

    assert "updated_at" in fake.docs("profiles")[cid]
    assert list(fake.docs("actions")) == [f"{cid}__ac%2Ffilter__2026-11-28"] == [action_doc_id(cid, "ac/filter", "2026-11-28")]
    assert sorted(fake.docs("reports"), key=int)[:SEED_COUNT] == [str(i) for i in range(1, SEED_COUNT + 1)]
    stored = fake.docs("reports")[str(report_id)]
    assert stored["id"] == report_id and isinstance(stored["created_ts"], int)
    assert list(fake.docs("report_votes")) == [f"{report_id}__{cid}"]


def test_firestore_report_id_collision_guard() -> None:
    fake = FakeFirestoreClient()
    backend = FirestoreStorage(cast(gcf.Client, fake), clock_us=lambda: 1_765_000_000_000_000)
    backend.add_community_report(_report(description="a"))
    backend.add_community_report(_report(description="b"))
    assert sorted(int(k) for k in fake.docs("reports")) == [1_765_000_000_000_000, 1_765_000_000_000_001]


def test_firestore_report_id_gives_up_when_all_candidates_taken() -> None:
    fake = FakeFirestoreClient()
    start = 1_765_000_000_000_000
    for offset in range(fs_backend.ID_ATTEMPTS):
        fake.collection("reports").document(str(start + offset)).set({"id": start + offset, "created_ts": 0})
    backend = FirestoreStorage(cast(gcf.Client, fake), clock_us=lambda: start)
    with pytest.raises(RuntimeError, match="unique"):
        backend.add_community_report(_report())


def test_firestore_report_id_never_exceeds_safe_integer() -> None:
    fake = FakeFirestoreClient()
    backend = FirestoreStorage(cast(gcf.Client, fake), clock_us=lambda: MAX_SAFE_INTEGER + 1)
    with pytest.raises(RuntimeError):
        backend.add_community_report(_report())
    assert fake.docs("reports") == {}


def test_firestore_default_clock_ids_are_safe_and_unique() -> None:
    fake = FakeFirestoreClient()
    backend = FirestoreStorage(cast(gcf.Client, fake))
    for i in range(20):
        backend.add_community_report(_report(description=str(i)))
    ids = [int(k) for k in fake.docs("reports")]
    assert len(set(ids)) == 20
    assert all(10**15 < i <= MAX_SAFE_INTEGER for i in ids)


def test_firestore_concurrent_seeding_skips_existing_seed_docs(monkeypatch: pytest.MonkeyPatch) -> None:
    """Another instance seeded between our emptiness check and our writes: no duplicates, no error."""
    backend, fake = _fake_firestore()
    reports = fake.collection("reports")
    monkeypatch.setattr(reports, "limit", lambda _n: FakeQuery(fake.collection("empty")))
    reports.document("1").set({"id": 1, "city": "Raced", "upvotes": 5, "created_ts": 0})
    backend.init_db()
    assert sorted(reports.docs) == [str(i) for i in range(1, SEED_COUNT + 1)]
    assert reports.docs["1"]["city"] == "Raced"


def test_firestore_client_is_lazy_and_cached(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict[str, object]] = []

    class RecordingClient:
        def __init__(self, **kwargs: object) -> None:
            calls.append(kwargs)

    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "demo-project")
    monkeypatch.setenv("FIRESTORE_DATABASE", "aqi-db")
    monkeypatch.setattr(fs_backend.firestore, "Client", RecordingClient)
    config.get_settings.cache_clear()
    fs_backend.get_client.cache_clear()
    try:
        backend = FirestoreStorage()  # constructing never touches the network or credentials
        assert calls == []
        assert backend.db is backend.db is fs_backend.get_client()
        assert calls == [{"project": "demo-project", "database": "aqi-db"}]
    finally:
        fs_backend.get_client.cache_clear()
        config.get_settings.cache_clear()


def test_modules_import_without_credentials_or_firestore_sdk_for_sqlite(tmp_path: Path) -> None:
    env = {k: v for k, v in os.environ.items() if not k.startswith(("GOOGLE_", "FIRESTORE_", "STORAGE_BACKEND"))}
    env["GOOGLE_APPLICATION_CREDENTIALS"] = str(tmp_path / "missing.json")  # would fail if ADC were consulted
    code = (
        "import sys\n"
        "from backend.services import storage\n"
        "assert 'google.cloud.firestore' not in sys.modules, 'sqlite path must not load the Firestore SDK'\n"
        "from backend.services.storage import firestore as f\n"
        "f.FirestoreStorage()\n"
        "print('ok')\n"
    )
    root = Path(__file__).resolve().parents[1]
    argv = [sys.executable, "-c", code]  # fixed interpreter and literal code, no untrusted input
    result = subprocess.run(argv, cwd=root, env=env, capture_output=True, text=True, timeout=120, check=False)  # noqa: S603
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "ok"


# ---- settings, facade and API wiring -------------------------------------------------------------


@pytest.fixture
def fresh_settings(monkeypatch: pytest.MonkeyPatch) -> Iterator[pytest.MonkeyPatch]:
    """Re-resolve settings/backend from a patched environment, restoring both afterwards."""
    config.get_settings.cache_clear()
    storage.set_backend(None)
    yield monkeypatch
    monkeypatch.undo()
    config.get_settings.cache_clear()
    storage.set_backend(None)


def test_settings_default_to_sqlite(fresh_settings: pytest.MonkeyPatch) -> None:
    fresh_settings.delenv("STORAGE_BACKEND", raising=False)
    fresh_settings.delenv("FIRESTORE_DATABASE", raising=False)
    settings = config.get_settings()
    assert settings.storage_backend == "sqlite"
    assert settings.firestore_database == "(default)"
    assert isinstance(storage.get_backend(), SqliteStorage)


@pytest.mark.parametrize("raw", ["firestore", " FireStore "])
def test_settings_select_firestore(fresh_settings: pytest.MonkeyPatch, raw: str) -> None:
    fresh_settings.setenv("STORAGE_BACKEND", raw)
    fresh_settings.setenv("FIRESTORE_DATABASE", "aqi-db")
    settings = config.get_settings()
    assert settings.storage_backend == "firestore"
    assert settings.firestore_database == "aqi-db"
    backend = storage.get_backend()
    assert isinstance(backend, FirestoreStorage)
    assert storage.get_backend() is backend  # created once


def test_settings_reject_unknown_backend(fresh_settings: pytest.MonkeyPatch) -> None:
    fresh_settings.setenv("STORAGE_BACKEND", "postgres")
    with pytest.raises(ValueError, match="STORAGE_BACKEND"):
        config.get_settings()


def test_create_backend_by_name() -> None:
    assert isinstance(storage.create_backend("sqlite"), SqliteStorage)
    assert isinstance(storage.create_backend("firestore"), FirestoreStorage)
    with pytest.raises(ValueError, match="Unknown storage backend"):
        storage.create_backend("mongo")


def test_sqlite_backend_follows_db_path_setting(fresh_settings: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fresh_settings.setenv("DB_PATH", str(tmp_path / "nested" / "x.db"))
    backend = SqliteStorage()
    backend.init_db()
    assert backend.db_path == tmp_path / "nested" / "x.db" and backend.db_path.exists()


def test_facade_delegates_to_installed_backend(fresh_settings: pytest.MonkeyPatch) -> None:
    backend, fake = _fake_firestore()
    storage.set_backend(backend)
    storage.init_db()
    cid = _cid()
    assert storage.save_profile(cid, {"household_name": "Facade"})["household_name"] == "Facade"
    assert storage.get_profile(cid)["household_name"] == "Facade"
    assert storage.log_completed_action(cid, _action())["today_completed_ids"] == ["mask"]
    assert storage.get_tracker_state(cid)["total_actions_completed"] == 1
    report_id = storage.add_community_report(_report())[0]["id"]
    assert storage.upvote_community_report(cid, report_id, "Testville")[0]["upvotes"] == 2
    assert len(storage.list_community_reports()) == SEED_COUNT + 1
    assert cid in fake.docs("profiles")


def test_api_runs_on_firestore_backend(fresh_settings: pytest.MonkeyPatch) -> None:
    backend, fake = _fake_firestore()
    storage.set_backend(backend)
    headers = {"X-Client-Id": _cid()}
    with TestClient(main.app) as client:
        assert len(client.get("/api/community/reports").json()["reports"]) == SEED_COUNT
        created = client.post("/api/community/reports", json=_report(), headers=headers)
        assert created.status_code == 201
        report_id = created.json()["reports"][0]["id"]
        assert report_id > 2**31  # a Firestore-sized id must round-trip through validation
        voted = client.post("/api/community/reports", json={"action": "upvote", "report_id": report_id}, headers=headers)
        assert voted.status_code == 200
        assert next(r for r in voted.json()["reports"] if r["id"] == report_id)["upvotes"] == 2
        tracker = client.post("/api/tracker", json=_action(), headers=headers).json()
        assert tracker["today_completed_ids"] == ["mask"]
        saved = client.post("/api/profile", json={"household_name": "Cloud"}, headers=headers)
        assert saved.status_code == 200 and saved.json()["household_name"] == "Cloud"
        assert client.get("/api/profile", headers=headers).json()["household_name"] == "Cloud"
    assert fake.docs("report_votes") and fake.docs("profiles")


def test_parse_report_id_bounds() -> None:
    assert MAX_REPORT_ID == MAX_SAFE_INTEGER
    assert parse_report_id(1) == 1
    assert parse_report_id(MAX_REPORT_ID) == MAX_REPORT_ID
    assert parse_report_id("1765000000000000") == 1_765_000_000_000_000
    for bad in (0, -1, MAX_REPORT_ID + 2, "abc"):
        with pytest.raises(ApiError):
            parse_report_id(bad)
    with pytest.raises(ApiError, match="required"):
        parse_report_id(None)


def test_sqlite_rolls_back_failed_transaction(tmp_path: Path) -> None:
    store = SqliteStorage(tmp_path / "s.db")
    store.init_db()
    with pytest.raises(RuntimeError), store._connect() as conn:
        conn.execute("DELETE FROM community_reports")
        raise RuntimeError("boom")
    assert len(store.list_community_reports()) == SEED_COUNT
