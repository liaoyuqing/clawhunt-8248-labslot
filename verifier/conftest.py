"""LabSlot black-box verifier fixtures.

Design rules:
- Every Actor owns its own httpx.Client; cookies never leak between actors.
- Resources created by a test are tracked and cleaned up through the public API.
- Nothing here imports application code from starter/ or any solution.
- Times come from randomly chosen far-future days so tests never depend on order.
"""
from __future__ import annotations

import os
import random
import threading
from datetime import date, datetime, time as dtime, timedelta, timezone

import httpx
import pytest

from _util import extract_rotor_ids, iso, parse_dt, show

UTC = timezone.utc
BASE_URL = os.environ.get("LABSLOT_BASE_URL", "http://host.docker.internal:8000").rstrip("/")
DEMO_PASSWORD = "labslot-demo"
HTTP_TIMEOUT = float(os.environ.get("LABSLOT_HTTP_TIMEOUT", "20"))
DEFAULT_OFFER_TTL_SECONDS = 900

SEED_INSTRUMENT_CODES = ["MIC-01", "SPEC-01", "CENT-01", "CENT-02", "BAL-01"]

# BAL-01 is the only instrument this verifier ever reprices.  Every price used
# for it keeps the *hourly* price outside [1500, 5000], which makes the fixed
# price-band assertions in the legacy filter test independent of test order.
SAFE_BAL_HALF_PRICES = (50, 111, 222, 333, 444, 555, 666, 2501, 3999, 12345)
FIXED_BAND_MIN_CENTS = 1500
FIXED_BAND_MAX_CENTS = 5000

_UNSET = object()


class Tracker:
    """Per-test bookkeeping of resources created through the public API."""

    def __init__(self) -> None:
        self.waitlist: list[tuple["Actor", int]] = []
        self.bookings: list[tuple["Actor", int]] = []
        self.authorizations: list[tuple["Actor", int]] = []
        self._clones: list["Actor"] = []

    def track_booking(self, actor: "Actor", booking_id: int) -> None:
        self.bookings.append((actor, booking_id))

    def track_waitlist(self, actor: "Actor", entry_id: int) -> None:
        self.waitlist.append((actor, entry_id))

    def track_authorization(self, actor: "Actor", auth_id: int) -> None:
        self.authorizations.append((actor, auth_id))

    def register_clone(self, actor: "Actor") -> None:
        self._clones.append(actor)

    def cleanup(self) -> None:
        # Waitlist entries first: deleting an offered entry releases its hold.
        for actor, entry_id in reversed(self.waitlist):
            try:
                actor.client.delete(f"/api/waitlist/{entry_id}")
            except Exception:
                pass
        for actor, booking_id in reversed(self.bookings):
            try:
                actor.client.post(f"/api/bookings/{booking_id}/cancel")
            except Exception:
                pass
        for actor, auth_id in reversed(self.authorizations):
            try:
                actor.client.delete(f"/api/team/authorizations/{auth_id}")
            except Exception:
                pass

    def close_clones(self) -> None:
        for actor in self._clones:
            try:
                actor.client.close()
            except Exception:
                pass
        self._clones.clear()


class Actor:
    """One logged-in (or anonymous) HTTP session against the service under test."""

    def __init__(self, tracker: Tracker, base_url: str, username: str | None = None,
                 password: str = DEMO_PASSWORD) -> None:
        self.tracker = tracker
        self.base_url = base_url
        self.username = username
        self.timeout = HTTP_TIMEOUT
        self.client = httpx.Client(
            base_url=base_url,
            timeout=self.timeout,
            headers={"Accept": "application/json"},
            follow_redirects=False,
        )
        self.user: dict | None = None
        self.login_resp: httpx.Response | None = None
        if username is not None:
            self.login(username, password)

    # ---- session ---------------------------------------------------------
    def login(self, username: str, password: str = DEMO_PASSWORD) -> httpx.Response:
        resp = self.client.post("/api/auth/login", json={"username": username, "password": password})
        assert resp.status_code == 200, f"login failed for {username}: {show(resp)}"
        body = resp.json()
        assert isinstance(body, dict) and isinstance(body.get("user"), dict), show(resp)
        self.user = body["user"]
        self.username = username
        self.login_resp = resp
        return resp

    def clone(self) -> "Actor":
        """A second HTTP session carrying the same session cookie (for concurrency)."""
        assert self.client.cookies.get("labslot_session"), "no labslot_session cookie to clone"
        twin = Actor.__new__(Actor)
        twin.tracker = self.tracker
        twin.base_url = self.base_url
        twin.username = self.username
        twin.timeout = self.timeout
        twin.user = self.user
        twin.login_resp = None
        twin.client = httpx.Client(
            base_url=self.base_url,
            timeout=self.timeout,
            headers={"Accept": "application/json"},
            follow_redirects=False,
            cookies=dict(self.client.cookies),
        )
        self.tracker.register_clone(twin)
        return twin

    def close(self) -> None:
        try:
            self.client.close()
        except Exception:
            pass

    # ---- raw HTTP --------------------------------------------------------
    def get(self, path: str, **kwargs) -> httpx.Response:
        return self.client.get(path, **kwargs)

    def post(self, path: str, **kwargs) -> httpx.Response:
        return self.client.post(path, **kwargs)

    def delete(self, path: str, **kwargs) -> httpx.Response:
        return self.client.delete(path, **kwargs)

    # ---- account helpers -------------------------------------------------
    @property
    def id(self) -> int:
        assert self.user is not None and isinstance(self.user.get("id"), int), "login first"
        return self.user["id"]

    def me(self) -> dict:
        resp = self.get("/api/me")
        assert resp.status_code == 200, show(resp)
        return resp.json()

    def personal_balance(self) -> int:
        body = self.me()
        value = body.get("personal_balance_cents")
        assert isinstance(value, int) and not isinstance(value, bool), (
            f"personal_balance_cents missing from /api/me: {body!r}"
        )
        return value

    def team_account(self) -> dict:
        resp = self.get("/api/team/account")
        assert resp.status_code == 200, show(resp)
        return resp.json()

    def team_balance(self) -> int:
        body = self.team_account()
        value = body.get("balance_cents")
        assert isinstance(value, int) and not isinstance(value, bool), f"bad team account: {body!r}"
        return value

    def team_id(self) -> int:
        body = self.team_account()
        value = body.get("team_id")
        assert isinstance(value, int) and not isinstance(value, bool), f"bad team account: {body!r}"
        return value

    # ---- instruments -----------------------------------------------------
    def instruments(self) -> list[dict]:
        resp = self.get("/api/instruments")
        assert resp.status_code == 200, show(resp)
        data = resp.json()
        assert isinstance(data, list), show(resp)
        return data

    def instrument(self, code: str) -> dict:
        for item in self.instruments():
            if item.get("code") == code:
                return item
        raise AssertionError(f"instrument {code} not present in GET /api/instruments")

    def instrument_id(self, code: str) -> int:
        value = self.instrument(code).get("id")
        assert isinstance(value, int), f"instrument {code} has no integer id"
        return value

    def instrument_detail(self, instrument_id: int) -> dict:
        resp = self.get(f"/api/instruments/{instrument_id}")
        assert resp.status_code == 200, show(resp)
        return resp.json()

    def rotor_ids(self, instrument_id: int) -> list[int]:
        """Discover required rotor ids via the public instrument payload."""
        detail = self.instrument_detail(instrument_id)
        ids = extract_rotor_ids(detail)
        if not ids:
            for item in self.instruments():
                if item.get("id") == instrument_id:
                    ids = extract_rotor_ids(item)
                    break
        return ids

    def prices(self, instrument_id: int) -> list[dict]:
        resp = self.get(f"/api/instruments/{instrument_id}/prices")
        assert resp.status_code == 200, show(resp)
        data = resp.json()
        assert isinstance(data, list), show(resp)
        return data

    def current_price(self, instrument_id: int) -> tuple[int, dict]:
        """Latest version by version_no (the only future-effective versions are API created, i.e. immediate)."""
        versions = self.prices(instrument_id)
        assert versions, f"no price versions for instrument {instrument_id}"
        ordered = sorted(versions, key=lambda v: v["version_no"])
        latest = ordered[-1]
        value = latest.get("half_hour_price_cents")
        assert isinstance(value, int) and value > 0, f"bad price version: {latest!r}"
        return value, latest

    def quote(self, instrument_id: int, start: datetime, end: datetime) -> httpx.Response:
        return self.get(
            f"/api/instruments/{instrument_id}/quote",
            params={"start_at": iso(start), "end_at": iso(end)},
        )

    # ---- bookings --------------------------------------------------------
    def book(self, instrument_id: int, start: datetime, end: datetime, *,
             account=_UNSET, rotor_ids=_UNSET, extra: dict | None = None) -> httpx.Response:
        payload: dict = {
            "instrument_id": instrument_id,
            "start_at": iso(start),
            "end_at": iso(end),
        }
        if account is not _UNSET:
            payload["billing_account"] = account
        if rotor_ids is not _UNSET:
            payload["rotor_ids"] = rotor_ids
        if extra:
            payload.update(extra)
        resp = self.post("/api/bookings", json=payload)
        if resp.status_code == 201:
            body = resp.json()
            if isinstance(body, dict) and isinstance(body.get("id"), int):
                self.tracker.track_booking(self, body["id"])
        return resp

    def cancel_booking(self, booking_id: int) -> httpx.Response:
        return self.post(f"/api/bookings/{booking_id}/cancel")

    # ---- waitlist --------------------------------------------------------
    def add_waitlist(self, instrument_id: int, start: datetime, end: datetime, *,
                     account=_UNSET, rotor_ids=_UNSET, extra: dict | None = None) -> httpx.Response:
        payload: dict = {
            "instrument_id": instrument_id,
            "start_at": iso(start),
            "end_at": iso(end),
        }
        if account is not _UNSET:
            payload["billing_account"] = account
        if rotor_ids is not _UNSET:
            payload["rotor_ids"] = rotor_ids
        if extra:
            payload.update(extra)
        resp = self.post("/api/waitlist", json=payload)
        if resp.status_code == 201:
            body = resp.json()
            if isinstance(body, dict) and isinstance(body.get("id"), int):
                self.tracker.track_waitlist(self, body["id"])
        return resp

    def waitlist_entries(self) -> list[dict]:
        resp = self.get("/api/waitlist")
        assert resp.status_code == 200, show(resp)
        data = resp.json()
        assert isinstance(data, list), show(resp)
        return data

    def waitlist_entry(self, entry_id: int) -> dict | None:
        for entry in self.waitlist_entries():
            if entry.get("id") == entry_id:
                return entry
        return None

    def delete_waitlist(self, entry_id: int) -> httpx.Response:
        return self.delete(f"/api/waitlist/{entry_id}")

    def accept_waitlist(self, entry_id: int) -> httpx.Response:
        resp = self.post(f"/api/waitlist/{entry_id}/accept")
        if resp.status_code == 201:
            body = resp.json()
            if isinstance(body, dict) and isinstance(body.get("id"), int):
                self.tracker.track_booking(self, body["id"])
        return resp

    # ---- team ------------------------------------------------------------
    def authorize(self, member_id: int, authorized_from: datetime, authorized_until: datetime) -> httpx.Response:
        resp = self.post(
            "/api/team/authorizations",
            json={
                "member_id": member_id,
                "authorized_from": iso(authorized_from),
                "authorized_until": iso(authorized_until),
            },
        )
        if resp.status_code == 201:
            body = resp.json()
            if isinstance(body, dict) and isinstance(body.get("id"), int):
                self.tracker.track_authorization(self, body["id"])
        return resp

    def authorizations(self) -> list[dict]:
        resp = self.get("/api/team/authorizations")
        assert resp.status_code == 200, show(resp)
        data = resp.json()
        assert isinstance(data, list), show(resp)
        return data

    def revoke_authorization(self, auth_id: int) -> httpx.Response:
        return self.delete(f"/api/team/authorizations/{auth_id}")

    def topup(self, amount_cents: int) -> httpx.Response:
        return self.post("/api/team/account/topup", json={"amount_cents": amount_cents})

    # ---- bookings read ---------------------------------------------------
    def bookings(self) -> list[dict]:
        resp = self.get("/api/bookings")
        assert resp.status_code == 200, show(resp)
        data = resp.json()
        assert isinstance(data, list), show(resp)
        return data

    def booking(self, booking_id: int) -> dict:
        resp = self.get(f"/api/bookings/{booking_id}")
        assert resp.status_code == 200, show(resp)
        return resp.json()


class Slot:
    """A unique far-future UTC day used only by one test."""

    def __init__(self, day: date) -> None:
        self.day = day

    def at(self, hour: int, minute: int = 0, second: int = 0, day_offset: int = 0) -> datetime:
        return datetime.combine(
            self.day + timedelta(days=day_offset),
            dtime(hour, minute, second, tzinfo=UTC),
        )

    def window(self, start_hour: int, start_minute: int, end_hour: int, end_minute: int,
               end_day_offset: int = 0) -> tuple[datetime, datetime]:
        return (
            self.at(start_hour, start_minute),
            self.at(end_hour, end_minute, day_offset=end_day_offset),
        )


def _random_day(year_from: int, year_to: int) -> date:
    first = date(year_from, 1, 1).toordinal()
    last = date(year_to, 1, 1).toordinal()
    return date.fromordinal(random.SystemRandom().randrange(first, last))


def offer_ttl_seconds() -> int:
    raw = os.environ.get("LABSLOT_OFFER_TTL_SECONDS", "").strip()
    if raw:
        try:
            value = int(raw)
            if value > 0:
                return value
        except ValueError:
            pass
    return DEFAULT_OFFER_TTL_SECONDS


def offer_remaining_seconds(entry: dict) -> float:
    """Remaining lifetime of an offered entry according to the server timestamps."""
    expires = parse_dt(entry["offer_expires_at"])
    return (expires - datetime.now(UTC)).total_seconds()


# ---------------------------------------------------------------------------
# fixtures
# ---------------------------------------------------------------------------
@pytest.fixture(scope="session")
def base_url() -> str:
    return BASE_URL


@pytest.fixture(scope="session")
def service(base_url: str) -> str:
    try:
        resp = httpx.get(base_url + "/api/health", timeout=15)
    except Exception as exc:
        pytest.fail(f"LabSlot service is not reachable at {base_url}: {exc}")
    assert resp.status_code == 200, f"health check failed: {show(resp)}"
    body = resp.json()
    assert body.get("status") == "ok" and body.get("database") == "ok", f"unhealthy: {body!r}"
    return base_url


@pytest.fixture
def tracker() -> Tracker:
    return Tracker()


@pytest.fixture
def api_factory(tracker: Tracker, base_url: str, service: str):
    actors: list[Actor] = []

    def make(username: str | None = None, password: str = DEMO_PASSWORD) -> Actor:
        actor = Actor(tracker, base_url, username, password)
        actors.append(actor)
        return actor

    try:
        yield make
    finally:
        tracker.cleanup()
        tracker.close_clones()
        for actor in actors:
            actor.close()


@pytest.fixture
def anon(api_factory) -> Actor:
    return api_factory(None)


@pytest.fixture
def admin(api_factory) -> Actor:
    return api_factory("admin")


@pytest.fixture
def prof_lin(api_factory) -> Actor:
    return api_factory("prof.lin")


@pytest.fixture
def chen(api_factory) -> Actor:
    return api_factory("chen.yu")


@pytest.fixture
def wang(api_factory) -> Actor:
    return api_factory("wang.fang")


@pytest.fixture
def prof_zhao(api_factory) -> Actor:
    return api_factory("prof.zhao")


@pytest.fixture
def li_na(api_factory) -> Actor:
    return api_factory("li.na")


@pytest.fixture
def prof_qian(api_factory) -> Actor:
    return api_factory("prof.qian")


@pytest.fixture
def sun_li(api_factory) -> Actor:
    return api_factory("sun.li")


@pytest.fixture
def lin_xue(api_factory) -> Actor:
    return api_factory("lin.xue")


@pytest.fixture
def day() -> Slot:
    # 2031-01-01 .. ~8328, random per test; different tests/processes collide with
    # negligible probability and no test ever depends on another test's data.
    return Slot(_random_day(2031, 8329))


@pytest.fixture
def long_day() -> Slot:
    # Reserved band for multi-week bookings, disjoint from the normal band.
    return Slot(_random_day(8600, 8801))


def pytest_configure(config) -> None:
    config.addinivalue_line("markers", "slow: needs to wait for a real offer expiry")
    config.addinivalue_line("markers", "ui: Playwright browser checks (LABSLOT_UI=1)")
