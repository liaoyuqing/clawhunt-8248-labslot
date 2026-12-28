from fastapi.testclient import TestClient

from app.db import connection
from tests.conftest import login


def test_health_and_public_instruments(client: TestClient):
    assert client.get("/api/health").json() == {"status": "ok", "database": "ok"}
    items = client.get("/api/instruments").json()
    assert [item["code"] for item in items] == ["MIC-01", "SPEC-01", "CENT-01", "CENT-02", "BAL-01"]
    assert client.get("/api/instruments/999999").status_code == 404


def test_login_me_logout(client: TestClient):
    assert client.get("/api/me").status_code == 401
    assert client.post("/api/auth/login", json={"username": "lin.xue", "password": "wrong"}).status_code == 401
    user = login(client, "lin.xue")
    assert user["username"] == "lin.xue"
    me = client.get("/api/me")
    assert me.status_code == 200 and me.json()["id"] == user["id"]
    assert client.post("/api/auth/logout").status_code == 204
    assert client.get("/api/me").status_code == 401


def test_instrument_filters(client: TestClient):
    by_category = client.get("/api/instruments", params={"category": "显微成像"}).json()
    assert [item["code"] for item in by_category] == ["MIC-01"]
    cheap = client.get("/api/instruments", params={"min_price_cents": 1000, "max_price_cents": 2500}).json()
    assert {item["code"] for item in cheap} == {"SPEC-01", "CENT-02"}
    detail = client.get("/api/instruments", params={"category": "称量计量"}).json()
    assert detail[0]["code"] == "BAL-01" and detail[0]["hourly_price_cents"] == 600


def test_personal_booking_whole_hour_and_balance(client: TestClient):
    user = login(client, "lin.xue")
    before = client.get("/api/me").json()["personal_balance_cents"]
    booked = client.post(
        "/api/bookings",
        json={"instrument_id": 1, "start_at": "2031-01-05T08:00:00Z", "end_at": "2031-01-05T09:00:00Z"},
    )
    assert booked.status_code == 201, booked.text
    booking = booked.json()
    assert booking["status"] == "active" and booking["price_cents"] == 4000
    assert booking["user_id"] == user["id"]
    after = client.get("/api/me").json()["personal_balance_cents"]
    assert before - after == 4000
    listed = client.get("/api/bookings").json()
    assert booking["id"] in [item["id"] for item in listed]
    got = client.get(f"/api/bookings/{booking['id']}")
    assert got.status_code == 200 and got.json()["price_cents"] == 4000


def test_booking_two_hours_flat_hourly(client: TestClient):
    login(client, "lin.xue")
    booked = client.post(
        "/api/bookings",
        json={"instrument_id": 5, "start_at": "2031-01-05T10:00:00Z", "end_at": "2031-01-05T12:00:00Z"},
    )
    assert booked.status_code == 201, booked.text
    assert booked.json()["price_cents"] == 1200


def test_overlap_conflict_and_adjacent_booking(client: TestClient):
    login(client, "lin.xue")
    first = client.post(
        "/api/bookings",
        json={"instrument_id": 2, "start_at": "2031-01-07T08:00:00Z", "end_at": "2031-01-07T09:00:00Z"},
    )
    assert first.status_code == 201, first.text
    before = client.get("/api/me").json()["personal_balance_cents"]
    overlap = client.post(
        "/api/bookings",
        json={"instrument_id": 2, "start_at": "2031-01-07T08:30:00Z", "end_at": "2031-01-07T09:30:00Z"},
    )
    assert overlap.status_code == 409
    assert overlap.json()["detail"]["code"] == "resource_conflict"
    assert client.get("/api/me").json()["personal_balance_cents"] == before
    adjacent = client.post(
        "/api/bookings",
        json={"instrument_id": 2, "start_at": "2031-01-07T09:00:00Z", "end_at": "2031-01-07T10:00:00Z"},
    )
    assert adjacent.status_code == 201, adjacent.text


def test_cancel_refunds_once_and_frees_slot(client: TestClient):
    login(client, "wang.fang")
    booked = client.post(
        "/api/bookings",
        json={"instrument_id": 1, "start_at": "2031-01-08T08:00:00Z", "end_at": "2031-01-08T09:00:00Z"},
    )
    assert booked.status_code == 201, booked.text
    booking = booked.json()
    before = client.get("/api/me").json()["personal_balance_cents"]
    cancelled = client.post(f"/api/bookings/{booking['id']}/cancel")
    assert cancelled.status_code == 200, cancelled.text
    body = cancelled.json()
    assert body["status"] == "cancelled" and body["refunded_cents"] == 4000
    after = client.get("/api/me").json()["personal_balance_cents"]
    assert after - before == 4000
    again = client.post(f"/api/bookings/{booking['id']}/cancel")
    assert again.status_code == 409 and again.json()["detail"]["code"] == "not_active"
    assert client.get("/api/me").json()["personal_balance_cents"] == after
    rebooked = client.post(
        "/api/bookings",
        json={"instrument_id": 1, "start_at": "2031-01-08T08:00:00Z", "end_at": "2031-01-08T09:00:00Z"},
    )
    assert rebooked.status_code == 201, rebooked.text


def test_other_users_booking_is_hidden(client: TestClient):
    login(client, "lin.xue")
    booked = client.post(
        "/api/bookings",
        json={"instrument_id": 5, "start_at": "2031-01-09T08:00:00Z", "end_at": "2031-01-09T09:00:00Z"},
    )
    assert booked.status_code == 201, booked.text
    booking_id = booked.json()["id"]
    client.post("/api/auth/logout")
    login(client, "wang.fang")
    assert client.get(f"/api/bookings/{booking_id}").status_code == 404
    assert client.post(f"/api/bookings/{booking_id}/cancel").status_code == 404


def test_maintenance_permissions_conflicts_and_availability(client: TestClient):
    login(client, "lin.xue")
    forbidden = client.post(
        "/api/admin/maintenance",
        json={"instrument_id": 2, "start_at": "2031-01-10T08:00:00Z", "end_at": "2031-01-10T09:00:00Z"},
    )
    assert forbidden.status_code == 403
    client.post("/api/auth/logout")
    login(client, "admin")
    created = client.post(
        "/api/admin/maintenance",
        json={"instrument_id": 2, "start_at": "2031-01-10T08:00:00Z", "end_at": "2031-01-10T09:00:00Z", "reason": "校准"},
    )
    assert created.status_code == 201, created.text
    overlapping = client.post(
        "/api/admin/maintenance",
        json={"instrument_id": 2, "start_at": "2031-01-10T08:30:00Z", "end_at": "2031-01-10T09:30:00Z"},
    )
    assert overlapping.status_code == 409
    client.post("/api/auth/logout")
    login(client, "lin.xue")
    blocked = client.post(
        "/api/bookings",
        json={"instrument_id": 2, "start_at": "2031-01-10T08:15:00Z", "end_at": "2031-01-10T09:15:00Z"},
    )
    assert blocked.status_code == 409
    free_window = client.get(
        "/api/instruments",
        params={"category": "光谱分析", "available_from": "2031-01-10T08:00:00Z", "available_to": "2031-01-10T09:00:00Z"},
    ).json()
    assert free_window == []
    adjacent = client.post(
        "/api/bookings",
        json={"instrument_id": 2, "start_at": "2031-01-10T09:00:00Z", "end_at": "2031-01-10T10:00:00Z"},
    )
    assert adjacent.status_code == 201, adjacent.text
    available = client.get(
        "/api/instruments",
        params={"category": "光谱分析", "available_from": "2031-01-10T09:00:00Z", "available_to": "2031-01-10T10:00:00Z"},
    ).json()
    assert available == []


def test_insufficient_funds_leaves_no_booking(client: TestClient):
    user = login(client, "lin.xue")
    with connection() as conn:
        conn.execute("UPDATE users SET personal_balance_cents = 100 WHERE id = %s", (user["id"],))
    try:
        refused = client.post(
            "/api/bookings",
            json={"instrument_id": 1, "start_at": "2031-01-11T08:00:00Z", "end_at": "2031-01-11T09:00:00Z"},
        )
        assert refused.status_code == 402
        assert refused.json()["detail"]["code"] == "insufficient_funds"
        mine = client.get("/api/bookings").json()
        assert all(item["start_at"] != "2031-01-11T08:00:00Z" for item in mine)
    finally:
        with connection() as conn:
            conn.execute("UPDATE users SET personal_balance_cents = 2000000 WHERE id = %s", (user["id"],))


def test_invalid_requests(client: TestClient):
    login(client, "lin.xue")
    reversed_interval = client.post(
        "/api/bookings",
        json={"instrument_id": 1, "start_at": "2031-01-12T09:00:00Z", "end_at": "2031-01-12T08:00:00Z"},
    )
    assert reversed_interval.status_code == 422
    unknown = client.post(
        "/api/bookings",
        json={"instrument_id": 999999, "start_at": "2031-01-12T08:00:00Z", "end_at": "2031-01-12T09:00:00Z"},
    )
    assert unknown.status_code == 404
    no_login = TestClient(client.app)
    assert no_login.post(
        "/api/bookings",
        json={"instrument_id": 1, "start_at": "2031-01-12T08:00:00Z", "end_at": "2031-01-12T09:00:00Z"},
    ).status_code == 401
