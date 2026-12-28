"""Playwright browser checks for TASK section 4 (gated by LABSLOT_UI=1).

The tests only rely on the data-testid values and texts promised by TASK.md.
All business setup is done through the public HTTP API, then verified in the
browser.  Screenshots go to LABSLOT_EVIDENCE_DIR (default docs/evidence/ac3/ui)
and every file name carries its viewport size.
"""
from __future__ import annotations

import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest

from _util import iso, parse_dt, text_has_amount, text_has_units

pytestmark = [
    pytest.mark.ui,
    pytest.mark.skipif(
        os.environ.get("LABSLOT_UI") != "1",
        reason="browser checks run only when LABSLOT_UI=1",
    ),
]

if os.environ.get("LABSLOT_UI") == "1":
    from playwright.sync_api import expect, sync_playwright

REPO_ROOT = Path(__file__).resolve().parents[2]
UI_DIR = Path(
    os.environ.get("LABSLOT_EVIDENCE_DIR")
    or (REPO_ROOT / "docs" / "evidence" / "ac3" / "ui")
)


def _save(page, name: str, width: int, height: int) -> None:
    UI_DIR.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(UI_DIR / f"{name}-{width}x{height}.png"), full_page=True)


def _login_ui(page, base_url: str, username: str, password: str = "labslot-demo") -> None:
    page.goto(f"{base_url}/login", wait_until="domcontentloaded")
    page.locator('[data-testid="login-username"]').fill(username)
    page.locator('[data-testid="login-password"]').fill(password)
    page.locator('[data-testid="login-submit"]').click()
    page.wait_for_url(lambda url: "/instruments" in url, timeout=15000)


def _fill_utc_datetime(locator, dt) -> None:
    """Fill a UTC text input (ISO Z) or, defensively, a datetime-local input."""
    input_type = (locator.get_attribute("type") or "text").lower()
    if input_type == "datetime-local":
        # Context timezone is UTC, so a local datetime value denotes the same instant.
        locator.fill(dt.strftime("%Y-%m-%dT%H:%M"))
    else:
        locator.fill(iso(dt))


def _wait_amount(page, locator, cents: int, timeout: float = 8.0) -> str:
    deadline = time.time() + timeout
    last = ""
    while time.time() < deadline:
        try:
            last = locator.inner_text(timeout=500)
        except Exception:
            last = ""
        if last and text_has_amount(last, cents):
            return last
        page.wait_for_timeout(120)
    raise AssertionError(f"amount {cents} (cents or yuan) not displayed; last text was {last!r}")


def _wait_until(fn, timeout: float = 8.0):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        try:
            last = fn()
        except Exception:
            last = None
        if last:
            return last
        time.sleep(0.2)
    return last


def _wait_ui_booking(actor, instrument_id: int, start, end, timeout: float = 12.0):
    start, end = parse_dt(start), parse_dt(end)
    deadline = time.time() + timeout
    while time.time() < deadline:
        for booking in actor.bookings():
            if (
                booking.get("instrument_id") == instrument_id
                and parse_dt(booking["start_at"]) == start
                and parse_dt(booking["end_at"]) == end
                and booking.get("status") == "active"
            ):
                return booking
        time.sleep(0.25)
    return None


def _assert_no_horizontal_scroll(page) -> None:
    widths = page.evaluate(
        "() => ({scroll: document.documentElement.scrollWidth, client: document.documentElement.clientWidth})"
    )
    assert widths["scroll"] <= widths["client"], (
        f"horizontal overflow at {page.url}: scrollWidth={widths['scroll']} > clientWidth={widths['client']}"
    )


def _tab_sequence(page, max_presses: int = 90) -> list[dict]:
    page.evaluate(
        "() => { if (document.activeElement && document.activeElement.blur) document.activeElement.blur(); }"
    )
    seq: list[dict] = []
    seen: set = set()
    for _ in range(max_presses):
        page.keyboard.press("Tab")
        info = page.evaluate(
            """() => {
                const el = document.activeElement;
                if (!el || el === document.body || el === document.documentElement) return null;
                const s = getComputedStyle(el);
                return {
                    testid: el.getAttribute('data-testid'),
                    tag: el.tagName,
                    text: ((el.innerText || el.getAttribute('aria-label') || el.getAttribute('title') || '') + '').trim().slice(0, 60),
                    outlineStyle: s.outlineStyle,
                    outlineWidth: s.outlineWidth,
                    boxShadow: s.boxShadow,
                    card: !!el.closest('[data-testid="instrument-card"]')
                };
            }"""
        )
        if info is None:
            break
        info["focus_ok"] = (
            (info["outlineStyle"] not in ("none", "") and info["outlineWidth"] not in ("0px", ""))
            or info["boxShadow"] not in ("none", "")
        )
        key = (info["tag"], info["testid"], info["text"])
        if key in seen:
            break
        seen.add(key)
        seq.append(info)
    return seq


def _browser_candidates() -> list[dict]:
    candidates: list[dict] = []
    explicit = os.environ.get("LABSLOT_CHROMIUM_EXECUTABLE", "").strip()
    if explicit:
        candidates.append({"executable_path": explicit})
    for path in (
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ):
        if Path(path).exists():
            candidates.append({"executable_path": path})
    candidates.extend([{}, {"channel": "chromium"}, {"channel": "msedge"}, {"channel": "chrome"}])
    return candidates


@pytest.fixture(scope="session")
def browser():
    errors: list[str] = []
    launched = None
    with sync_playwright() as playwright:
        for kwargs in _browser_candidates():
            try:
                launched = playwright.chromium.launch(
                    headless=True,
                    args=["--no-sandbox", "--disable-dev-shm-usage"],
                    **kwargs,
                )
                break
            except Exception as exc:  # try the next local browser
                errors.append(f"{kwargs}: {exc}")
        if launched is None:
            pytest.fail(
                "Unable to launch Chromium/Chrome/Edge. Set LABSLOT_CHROMIUM_EXECUTABLE. Attempts: "
                + " | ".join(errors)
            )
        yield launched
        launched.close()


def test_ui_login_category_filter_and_package_booking_bill(
    base_url, admin, lin_xue, day, browser
):
    cent1 = admin.instrument_id("CENT-01")
    rotor = lin_xue.rotor_ids(cent1)[0]
    half, _ = lin_xue.current_price(cent1)
    start, end = day.at(23, 20), day.at(0, 10, day_offset=1)
    expected = 3 * half  # cross-midnight 23:20 -> 00:10 = 2 units + 1 unit
    booking_id = None
    context = browser.new_context(viewport={"width": 1280, "height": 800}, locale="zh-CN", timezone_id="UTC")
    page = context.new_page()
    try:
        page.goto(f"{base_url}/login", wait_until="domcontentloaded")
        expect(page.locator('[data-testid="login-username"]')).to_be_visible()
        expect(page.locator('[data-testid="login-password"]')).to_be_visible()
        assert page.get_by_label("用户名").count() >= 1, "username input needs an associated label"
        assert page.get_by_label("密码").count() >= 1, "password input needs an associated label"
        page.locator('[data-testid="login-username"]').fill("lin.xue")
        page.locator('[data-testid="login-password"]').fill("labslot-demo")
        page.locator('[data-testid="login-submit"]').click()
        page.wait_for_url(lambda url: "/instruments" in url, timeout=15000)
        expect(page.locator("body")).to_contain_text("仪器")

        # Category filter: 样品制备 -> only CENT-01 / CENT-02 cards.
        select = page.locator('[data-testid="filter-category"]')
        expect(select).to_be_visible()
        # TASK specifies a category filter control but not whether it is a
        # native select or a text input; accept either implementation.
        is_select = select.evaluate("el => el.tagName") == "SELECT"
        if is_select:
            options = select.locator("option").all_text_contents()
            index = next((i for i, text in enumerate(options) if "样品制备" in text), None)
            assert index is not None, f"category option 样品制备 missing: {options!r}"
            select.select_option(index=index)
        else:
            select.fill("样品制备")
        page.locator('[data-testid="filter-submit"]').click()
        cards = page.locator('[data-testid="instrument-card"]')
        expect(cards.first).to_be_visible(timeout=8000)
        deadline = time.time() + 8
        codes: list[str] = []
        while time.time() < deadline:
            codes = [c.get_attribute("data-instrument-code") or "" for c in cards.all()]
            if codes and set(codes) <= {"CENT-01", "CENT-02"}:
                break
            page.wait_for_timeout(150)
        assert codes and set(codes) <= {"CENT-01", "CENT-02"}, f"category filter left cards {codes}"
        for card in cards.all():
            price = card.locator('[data-testid="instrument-price"]')
            expect(price).to_be_visible()
            assert re.search(r"\d", price.inner_text()), "instrument card must show a numeric price"

        # Reset to all categories, open CENT-01 through its 预约 link.
        if is_select:
            select.select_option(index=0)
        else:
            select.fill("")
        page.locator('[data-testid="filter-submit"]').click()
        target = page.locator(
            '[data-testid="instrument-card"][data-instrument-code="CENT-01"]'
        )
        expect(target).to_be_visible(timeout=8000)
        reserve_link = target.locator("a,button").filter(has_text="预约")
        if reserve_link.count() > 0:
            reserve_link.first.click()
        else:
            target.click()
        page.wait_for_url(lambda url: "/instruments/" in url, timeout=10000)

        expect(page.locator('[data-testid="required-rotors"]')).to_be_visible()
        assert "ROT-8A" in page.locator('[data-testid="required-rotors"]').inner_text()
        body_text = page.locator("body").inner_text()
        assert ("版本" in body_text) or ("价格历史" in body_text), "price version history is not shown"

        page.locator('[data-testid="booking-start"]').fill(iso(start))
        page.locator('[data-testid="booking-end"]').fill(iso(end))
        account = page.locator('[data-testid="booking-account"]')
        expect(account).to_be_visible()
        account_options = account.locator("option").all_text_contents()
        assert any("个人账户" in t for t in account_options), account_options
        assert any("课题组账户" in t for t in account_options), account_options
        account.select_option("personal")

        checkbox = page.locator('[data-testid="rotor-checkbox-ROT-8A"]')
        expect(checkbox).to_be_visible()
        assert page.get_by_label("ROT-8A", exact=False).count() >= 1, "rotor checkbox needs a label"
        checkbox.check()
        _wait_amount(page, page.locator('[data-testid="quote-total"]'), expected)

        page.locator('[data-testid="booking-submit"]').click()
        created = _wait_ui_booking(lin_xue, cent1, start, end)
        assert created is not None, "booking submitted in the UI was not created"
        booking_id = created["id"]
        lin_xue.tracker.track_booking(lin_xue, booking_id)
        if "/bookings" not in page.url:
            page.goto(f"{base_url}/bookings", wait_until="domcontentloaded")
        row = page.locator(
            f'[data-testid="booking-row"][data-booking-id="{booking_id}"]'
        )
        expect(row).to_be_visible(timeout=8000)
        _wait_amount(page, row.locator('[data-testid="booking-total"]'), expected)
        segments = row.locator('[data-testid="bill-segment"]')
        expect(segments).to_have_count(2, timeout=5000)
        seg_texts = segments.all_inner_texts()
        assert text_has_amount(seg_texts[0], 2 * half) and text_has_units(seg_texts[0], 2), seg_texts
        assert text_has_amount(seg_texts[1], half) and text_has_units(seg_texts[1], 1), seg_texts
        cancel_button = row.locator(f'[data-testid="cancel-booking-{booking_id}"]')
        expect(cancel_button).to_be_visible()
        _save(page, "bookings-bill", 1280, 800)

        cancel_button.click()
        expect(row).to_contain_text("已取消", timeout=8000)
        row_text = row.inner_text()
        assert ("退款" in row_text or "退回" in row_text), f"refund amount text missing after cancel: {row_text!r}"
        assert text_has_amount(row_text, expected), f"refund amount missing: {row_text!r}"
        expect(row.locator(f'[data-testid="cancel-booking-{booking_id}"]')).to_have_count(0)
        assert lin_xue.booking(booking_id)["status"] == "cancelled"
        booking_id = None
    finally:
        if booking_id is not None:
            try:
                lin_xue.cancel_booking(booking_id)
            except Exception:
                pass
        context.close()


def test_ui_team_leader_authorization_topup_and_member_readonly(
    base_url, prof_lin, chen, day, browser
):
    auth_id = None
    leader_ctx = browser.new_context(viewport={"width": 1280, "height": 800}, locale="zh-CN", timezone_id="UTC")
    member_ctx = browser.new_context(viewport={"width": 1280, "height": 800}, locale="zh-CN", timezone_id="UTC")
    try:
        page = leader_ctx.new_page()
        _login_ui(page, base_url, "prof.lin")
        page.get_by_role("link", name="课题组").click()
        page.wait_for_url(lambda url: "/team" in url, timeout=10000)
        expect(page.locator("body")).to_contain_text("课题组")
        balance = page.locator('[data-testid="team-balance"]')
        expect(balance).to_be_visible()
        balance_before = prof_lin.team_balance()
        _wait_amount(page, balance, balance_before)

        # Leader authorises chen.yu for a unique window.
        member_select = page.locator('[data-testid="authorization-member"]')
        expect(member_select).to_be_visible()
        member_options = member_select.locator("option").all_text_contents()
        option_index = next((i for i, t in enumerate(member_options) if "chen.yu" in t), None)
        assert option_index is not None, f"member option chen.yu missing: {member_options!r}"
        member_select.select_option(index=option_index)
        auth_from, auth_until = day.at(10, 0), day.at(12, 0)
        _fill_utc_datetime(page.locator('[data-testid="authorization-from"]'), auth_from)
        _fill_utc_datetime(page.locator('[data-testid="authorization-until"]'), auth_until)
        page.locator('[data-testid="authorization-submit"]').click()

        def _new_auth():
            for item in prof_lin.authorizations():
                if (
                    item.get("user_id") == chen.id
                    and parse_dt(item["authorized_from"]) == auth_from
                    and parse_dt(item["authorized_until"]) == auth_until
                ):
                    return item
            return None

        auth = _wait_until(_new_auth, timeout=8)
        assert auth is not None, "authorisation submitted in the UI was not created"
        auth_id = auth["id"]
        prof_lin.tracker.track_authorization(prof_lin, auth_id)
        row = page.locator(
            f'[data-testid="authorization-row"]:has([data-testid="revoke-authorization-{auth_id}"])'
        )
        expect(row).to_be_visible(timeout=8000)
        assert row.get_attribute("data-member-username") == "chen.yu"
        assert str(day.day.year) in row.inner_text(), "row should show the authorisation start/end"
        revoke = page.locator(f'[data-testid="revoke-authorization-{auth_id}"]')
        expect(revoke).to_be_visible()

        # Leader top-up increases the team balance.
        before_topup = prof_lin.team_balance()
        page.locator('[data-testid="topup-amount"]').fill("100")
        page.locator('[data-testid="topup-submit"]').click()
        after_topup = _wait_until(
            lambda: (
                prof_lin.team_balance()
                if prof_lin.team_balance() > before_topup
                else None
            ),
            timeout=8,
        )
        assert after_topup is not None and after_topup > before_topup, "top-up did not increase balance"
        _wait_amount(page, balance, after_topup)
        _save(page, "team-leader", 1280, 800)

        # Revoke the authorisation from the row.
        revoke.click()
        removed = _wait_until(
            lambda: auth_id not in {a["id"] for a in prof_lin.authorizations()},
            timeout=8,
        )
        assert removed, "revoke-authorized did not remove the authorisation"
        expect(row).to_have_count(0, timeout=8000)

        # Member view: read-only.
        member_page = member_ctx.new_page()
        _login_ui(member_page, base_url, "chen.yu")
        member_page.goto(f"{base_url}/team", wait_until="domcontentloaded")
        expect(member_page.locator("body")).to_contain_text("课题组")
        member_balance = member_page.locator('[data-testid="team-balance"]')
        expect(member_balance).to_be_visible()
        _wait_amount(member_page, member_balance, chen.team_balance())
        for selector in (
            '[data-testid="authorization-member"]',
            '[data-testid="authorization-submit"]',
            '[data-testid="topup-amount"]',
            '[data-testid="topup-submit"]',
        ):
            locator = member_page.locator(selector)
            assert locator.count() == 0 or not locator.first.is_visible(), (
                f"ordinary member must not see {selector}"
            )
        member_rows = member_page.locator('[data-testid="authorization-row"]')
        for i in range(member_rows.count()):
            assert member_rows.nth(i).get_attribute("data-member-username") == "chen.yu"
        _save(member_page, "team-member", 1280, 800)
    finally:
        if auth_id is not None:
            try:
                prof_lin.revoke_authorization(auth_id)
            except Exception:
                pass
        leader_ctx.close()
        member_ctx.close()


def test_ui_waitlist_countdown_accept_cancel_and_error_message(
    base_url, admin, chen, lin_xue, day, browser
):
    spec = admin.instrument_id("SPEC-01")
    cent1 = admin.instrument_id("CENT-01")
    accepted_id = None
    context = browser.new_context(viewport={"width": 390, "height": 844}, locale="zh-CN", timezone_id="UTC")
    page = context.new_page()
    try:
        _login_ui(page, base_url, "lin.xue")

        def make_offer(start, end):
            booking = chen.book(spec, start, end)
            assert booking.status_code == 201, booking.text
            entry = lin_xue.add_waitlist(spec, start, end)
            assert entry.status_code == 201, entry.text
            cancelled = chen.cancel_booking(booking.json()["id"])
            assert cancelled.status_code in (200, 201), cancelled.text
            current = lin_xue.waitlist_entry(entry.json()["id"])
            assert current is not None and current["status"] == "offered", current
            return current

        offer_accept = make_offer(day.at(10, 0), day.at(11, 0))
        offer_cancel = make_offer(day.at(11, 0), day.at(12, 0))
        remaining = (
            parse_dt(offer_cancel["offer_expires_at"]) - datetime.now(timezone.utc)
        ).total_seconds()
        if remaining < 10:
            pytest.skip(
                "offer TTL leaves less than 10s for the UI countdown/accept flow; "
                "set LABSLOT_OFFER_TTL_SECONDS=20 (recommended)"
            )

        page.get_by_role("link", name="候补").click()
        page.wait_for_url(lambda url: "/waitlist" in url, timeout=10000)
        expect(page.locator("body")).to_contain_text("我的候补")

        row_accept = page.locator(
            f'[data-testid="waitlist-row"][data-entry-id="{offer_accept["id"]}"]'
        )
        expect(row_accept).to_be_visible(timeout=8000)
        expect(row_accept.locator('[data-testid="waitlist-offer"]')).to_be_visible()
        countdown = row_accept.locator('[data-testid="offer-countdown"]')
        expect(countdown).to_be_visible()
        first = countdown.inner_text().strip()
        assert re.fullmatch(r"\d{2}:\d{2}", first), f"countdown must be mm:ss, got {first!r}"
        page.wait_for_timeout(1300)
        second = countdown.inner_text().strip()
        assert re.fullmatch(r"\d{2}:\d{2}", second), f"countdown must be mm:ss, got {second!r}"

        def to_seconds(text: str) -> int:
            minutes, seconds = text.split(":")
            return int(minutes) * 60 + int(seconds)

        assert to_seconds(second) < to_seconds(first), (
            f"countdown must decrease every second: {first!r} -> {second!r}"
        )
        _save(page, "waitlist-offer", 390, 844)

        row_accept.locator(f'[data-testid="accept-offer-{offer_accept["id"]}"]').click()
        expect(row_accept).to_contain_text("已接受", timeout=10000)
        accepted_id = _wait_until(
            lambda: (
                (lambda e: e["accepted_booking_id"] if e and e["status"] == "accepted" else None)(
                    lin_xue.waitlist_entry(offer_accept["id"])
                )
            ),
            timeout=8,
        )
        assert accepted_id, "accepting an offer did not produce a booking id"
        lin_xue.tracker.track_booking(lin_xue, accepted_id)
        accepted_booking = lin_xue.booking(accepted_id)

        page.get_by_role("link", name="我的预约", exact=True).click()
        page.wait_for_url(lambda url: "/bookings" in url, timeout=10000)
        booking_row = page.locator(
            f'[data-testid="booking-row"][data-booking-id="{accepted_id}"]'
        )
        expect(booking_row).to_be_visible(timeout=8000)
        _wait_amount(
            page,
            booking_row.locator('[data-testid="booking-total"]'),
            accepted_booking["total_cents"],
        )
        _save(page, "bookings-accepted", 390, 844)

        # Cancel a different offered waitlist entry from the waitlist page.
        page.get_by_role("link", name="候补").click()
        page.wait_for_url(lambda url: "/waitlist" in url, timeout=10000)
        row_cancel = page.locator(
            f'[data-testid="waitlist-row"][data-entry-id="{offer_cancel["id"]}"]'
        )
        expect(row_cancel).to_be_visible(timeout=8000)
        cancel_button = row_cancel.locator(
            f'[data-testid="cancel-waitlist-{offer_cancel["id"]}"]'
        )
        expect(cancel_button).to_be_visible()
        cancel_button.click()
        expect(row_cancel).to_contain_text("已取消", timeout=8000)
        assert lin_xue.waitlist_entry(offer_cancel["id"])["status"] == "cancelled"
        _save(page, "waitlist-cancelled", 390, 844)

        # API error surfaced through role=alert with data-testid=error-message.
        error_start, error_end = day.at(13, 0), day.at(14, 0)
        api_error = lin_xue.book(cent1, error_start, error_end, account="personal")
        assert api_error.status_code == 422, api_error.text
        server_message = api_error.json()["detail"]["message"].strip()
        page.goto(f"{base_url}/instruments/{cent1}", wait_until="domcontentloaded")
        page.locator('[data-testid="booking-start"]').fill(iso(error_start))
        page.locator('[data-testid="booking-end"]').fill(iso(error_end))
        page.locator('[data-testid="booking-account"]').select_option("personal")
        # The API error we expect is rotor_set_mismatch; the UI pre-checks the
        # required rotor by default, so clear it to exercise the same 422 path.
        rotor_box = page.locator('[data-testid="rotor-checkbox-ROT-8A"]')
        if rotor_box.count() > 0 and rotor_box.first.is_checked():
            rotor_box.first.uncheck()
        page.locator('[data-testid="booking-submit"]').click()
        alert = page.locator('[role="alert"][data-testid="error-message"]')
        expect(alert).to_be_visible(timeout=8000)
        assert server_message in alert.inner_text(), (
            f"alert must contain the server message {server_message!r}, got {alert.inner_text()!r}"
        )
        _save(page, "error-alert", 390, 844)
    finally:
        if accepted_id is not None:
            try:
                lin_xue.cancel_booking(accepted_id)
            except Exception:
                pass
        context.close()


def test_ui_waitlist_offer_expires_and_hides_valid_offer(
    base_url, admin, chen, lin_xue, day, browser
):
    spec = admin.instrument_id("SPEC-01")
    context = browser.new_context(viewport={"width": 1280, "height": 800}, locale="zh-CN", timezone_id="UTC")
    page = context.new_page()
    try:
        _login_ui(page, base_url, "lin.xue")
        start, end = day.at(10, 0), day.at(11, 0)
        booking = chen.book(spec, start, end)
        assert booking.status_code == 201, booking.text
        entry_resp = lin_xue.add_waitlist(spec, start, end)
        assert entry_resp.status_code == 201, entry_resp.text
        assert chen.cancel_booking(booking.json()["id"]).status_code in (200, 201)
        entry = lin_xue.waitlist_entry(entry_resp.json()["id"])
        assert entry is not None and entry["status"] == "offered", entry
        remaining = (
            parse_dt(entry["offer_expires_at"]) - datetime.now(timezone.utc)
        ).total_seconds()
        if remaining > 180:
            pytest.skip(
                "offer TTL is too long for the UI expiry check; start the service with "
                "LABSLOT_OFFER_TTL_SECONDS=20 (recommended)"
            )
        page.get_by_role("link", name="候补").click()
        page.wait_for_url(lambda url: "/waitlist" in url, timeout=10000)
        row = page.locator(
            f'[data-testid="waitlist-row"][data-entry-id="{entry["id"]}"]'
        )
        expect(row).to_be_visible(timeout=8000)
        expect(row.locator('[data-testid="waitlist-offer"]')).to_be_visible()
        countdown = row.locator('[data-testid="offer-countdown"]')
        expect(countdown).to_be_visible()
        assert re.fullmatch(r"\d{2}:\d{2}", countdown.inner_text().strip())

        page.wait_for_timeout(max(remaining, 0) * 1000 + 2500)
        page.reload(wait_until="domcontentloaded")
        expect(row).to_be_visible(timeout=8000)
        expect(row).to_contain_text("已过期", timeout=10000)
        offer = row.locator('[data-testid="waitlist-offer"]')
        assert offer.count() == 0 or not offer.first.is_visible(), (
            "an expired entry must not show a valid offer"
        )
        accept = row.locator(f'[data-testid="accept-offer-{entry["id"]}"]')
        assert accept.count() == 0 or not accept.first.is_visible(), (
            "an expired entry must not show an accept button"
        )
        current = lin_xue.waitlist_entry(entry["id"])
        assert current["status"] == "expired" and current["accepted_booking_id"] is None
        _save(page, "waitlist-expired", 1280, 800)
    finally:
        context.close()


def test_ui_responsive_no_horizontal_scroll_and_tab_reachability(
    base_url, admin, lin_xue, day, browser
):
    spec = admin.instrument_id("SPEC-01")
    booking = lin_xue.book(spec, day.at(10, 0), day.at(10, 30))
    assert booking.status_code == 201, booking.text
    booking_id = booking.json()["id"]
    wait = lin_xue.add_waitlist(spec, day.at(11, 0), day.at(11, 30))
    assert wait.status_code == 201, wait.text
    entry_id = wait.json()["id"]

    for width, height in ((1280, 800), (390, 844)):
        # --- anonymous /login -------------------------------------------------
        anon_ctx = browser.new_context(viewport={"width": width, "height": height}, locale="zh-CN", timezone_id="UTC")
        try:
            page = anon_ctx.new_page()
            page.goto(f"{base_url}/login", wait_until="domcontentloaded")
            expect(page.locator('[data-testid="login-submit"]')).to_be_visible()
            _assert_no_horizontal_scroll(page)
            _save(page, "login", width, height)
            seq = _tab_sequence(page, 20)
            testids = {item["testid"] for item in seq if item.get("testid")}
            assert {"login-username", "login-password", "login-submit"} <= testids, seq
            for item in seq:
                if item.get("testid") in {"login-username", "login-password", "login-submit"}:
                    assert item["focus_ok"], f"focus is not visibly styled: {item}"
        finally:
            anon_ctx.close()

        # --- authenticated pages ---------------------------------------------
        ctx = browser.new_context(viewport={"width": width, "height": height}, locale="zh-CN", timezone_id="UTC")
        try:
            page = ctx.new_page()
            response = ctx.request.post(
                f"{base_url}/api/auth/login",
                data={"username": "lin.xue", "password": "labslot-demo"},
            )
            assert response.ok, f"API login through the browser context failed: {response.status}"
            page.goto(f"{base_url}/instruments", wait_until="domcontentloaded")
            if "/login" in page.url:
                # Defensive fallback if the context did not share the API cookie.
                _login_ui(page, base_url, "lin.xue")
                page.goto(f"{base_url}/instruments", wait_until="domcontentloaded")
            expect(page.locator('[data-testid="instrument-card"]').first).to_be_visible(timeout=10000)
            _assert_no_horizontal_scroll(page)
            _save(page, "instruments", width, height)

            if width == 1280:
                seq = _tab_sequence(page, 90)
                testids = {item["testid"] for item in seq if item.get("testid")}
                assert {
                    "filter-category",
                    "filter-min-price",
                    "filter-max-price",
                    "filter-submit",
                } <= testids, f"filter controls not reachable by Tab: {[x['testid'] for x in seq]}"
                reserve_links = [
                    item for item in seq if item.get("card") and "预约" in (item.get("text") or "")
                ]
                assert reserve_links, f"no instrument 预约 link reachable by Tab: {seq}"
                for item in seq:
                    assert item["focus_ok"], f"Tab focus is not visibly styled: {item}"

            page.goto(f"{base_url}/bookings", wait_until="domcontentloaded")
            row = page.locator(
                f'[data-testid="booking-row"][data-booking-id="{booking_id}"]'
            )
            expect(row).to_be_visible(timeout=10000)
            _assert_no_horizontal_scroll(page)
            _save(page, "bookings", width, height)

            page.goto(f"{base_url}/waitlist", wait_until="domcontentloaded")
            wait_row = page.locator(
                f'[data-testid="waitlist-row"][data-entry-id="{entry_id}"]'
            )
            expect(wait_row).to_be_visible(timeout=10000)
            _assert_no_horizontal_scroll(page)
            _save(page, "waitlist", width, height)
        finally:
            ctx.close()
