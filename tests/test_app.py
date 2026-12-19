"""Tests for BillClerk's rules, records and web app. They run offline: the reader replays the
saved correct answers (EXTRACTOR=mock), and every database lives in a temporary folder.

    pip install -r requirements-dev.txt
    pytest
"""
import datetime as dt
import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import checks, read_invoice, records, server
from app.checks import process

EXAMPLES = sorted(json.loads((records.DATA / "correct_answers.json").read_text(encoding="utf-8")),
                  key=lambda t: t["run_order"])


@pytest.fixture(autouse=True)
def offline(tmp_path, monkeypatch):
    monkeypatch.setenv("EXTRACTOR", "mock")
    monkeypatch.setattr(records, "DB", tmp_path / "billclerk.db")
    monkeypatch.setattr(records, "SPACES", tmp_path / "spaces")
    monkeypatch.setattr(server, "UPLOADS", tmp_path / "uploads")


def example(name):
    return records.ROOT / "invoices" / name


def pretend_today(monkeypatch, day):
    class Day(dt.date):
        @classmethod
        def today(cls):
            return day
    monkeypatch.setattr(checks, "date", Day)


@pytest.mark.parametrize("day", [None, dt.date(2027, 10, 15), dt.date(2031, 1, 1)])
def test_examples_get_their_expected_decision_whatever_the_date(day, monkeypatch):
    if day:
        pretend_today(monkeypatch, day)
    got = {t["file"]: process(example(t["file"]), save=True)["decision"] for t in EXAMPLES}
    assert got == {t["file"]: t["expected_decision"].split()[0] for t in EXAMPLES}


def test_any_other_file_is_dated_against_today(tmp_path, monkeypatch):
    copy = tmp_path / "01_apex_happy_intrastate.pdf"     # same reading, but not the example file
    copy.write_bytes(example(copy.name).read_bytes() + b"\n%edited\n")
    pretend_today(monkeypatch, dt.date(2027, 10, 15))
    res = process(copy)
    assert res["decision"] == "HOLD"
    assert "STALE_INVOICE" in [f["code"] for f in res["flags"]]


def test_saved_held_invoices_count_against_their_order(monkeypatch):
    _, policy, _, _ = records.load_master()
    # held for a manager's sign-off, then saved: the order must show it as billed
    held = process(example("10_konkan_over_approval_limit.pdf"), save=True)
    con = records.connect()
    try:
        billed = sum(b["value"] for b in records.billed_on_po(con, held["invoice"]["po"]).values())
    finally:
        con.close()
    assert held["decision"] == "HOLD"
    assert billed == pytest.approx(held["invoice"]["taxable"])

    # a hand-written bill quoting an order, saved first and confirmed by the buyer afterwards
    real = read_invoice._mock
    monkeypatch.setattr(read_invoice, "_mock", lambda p: ({**real(p)[0], "written_by_hand": True}, "mock"))
    first = process(example("03_sahyadri_split_part1.pdf"))
    monkeypatch.setattr(read_invoice, "_mock", real)
    assert first["confirmable"]
    con = records.connect()
    try:
        records.set_saved(con, first["run_id"], True, policy)
        records.confirm(con, first["run_id"], "Tester")
    finally:
        con.close()
    second = process(example("04_sahyadri_split_part2_overbill.pdf"))
    assert second["decision"] == "HOLD"
    assert "OVER_PO" in [f["code"] for f in second["flags"]]


def check(client, name):
    """Check a file through the live stream, the way the page does, and return the result."""
    event = None
    with client.stream("GET", f"/api/run/{name}") as r:
        for line in r.iter_lines():
            if line.startswith("event: "):
                event = line[len("event: "):]
            elif line.startswith("data: ") and event in ("result", "failed"):
                assert event == "result", line
                return json.loads(line[len("data: "):])
    raise AssertionError("the check ended without a result")


def test_one_visitor_clearing_history_leaves_the_others_alone(monkeypatch):
    monkeypatch.setattr(server, "SEPARATE_VISITORS", True)
    with TestClient(server.app) as a, TestClient(server.app) as b:
        a.get("/")
        b.get("/")
        assert a.cookies[server.COOKIE] != b.cookies[server.COOKIE]

        first = check(a, "01_apex_happy_intrastate.pdf")
        assert a.post(f"/api/runs/{first['run_id']}/save").status_code == 200
        assert b.post("/api/reset").status_code == 200            # B starts the guided tour
        assert check(a, "05_apex_duplicate_rescan.pdf")["decision"] == "REJECT"   # A's records survive
        assert check(b, "05_apex_duplicate_rescan.pdf")["decision"] == "APPROVE"  # B's are their own
        assert [r["file"] for r in b.get("/api/runs").json()] == ["05_apex_duplicate_rescan.pdf"]

        up = a.post("/api/upload", files={"file": ("bill.pdf", example(first["file"]).read_bytes(), "application/pdf")})
        assert up.status_code == 200
        assert a.get(f"/api/file/{up.json()['file']}").status_code == 200
        assert b.get(f"/api/file/{up.json()['file']}").status_code == 404     # uploads are private too

    with TestClient(server.app, cookies={server.COOKIE: "../../elsewhere"}) as c:
        r = c.get("/api/runs")
        assert r.status_code == 200
        assert len(r.cookies[server.COOKIE]) == 32             # a made-up id is replaced, never used as a path


def test_upload_limit_cant_be_dodged_with_a_made_up_address(monkeypatch):
    monkeypatch.setattr(server, "_recent", {})
    monkeypatch.setattr(server, "_everyone", [])

    def request(forwarded):
        return SimpleNamespace(headers={"x-forwarded-for": forwarded}, client=SimpleNamespace(host="127.0.0.1"))
    # the visitor makes up the first address each time; the proxy's own entry (last) stays the same
    allowed = [server._rate_limited(request(f"10.0.0.{i}, 203.0.113.7")) is None for i in range(25)]
    assert sum(allowed) == server.UPLOADS_PER_HOUR

    # and the whole site has a ceiling, whatever the addresses look like
    monkeypatch.setattr(server, "UPLOADS_PER_HOUR_ALL", server.UPLOADS_PER_HOUR + 10)
    allowed = [server._rate_limited(request(f"198.51.100.{i}")) is None for i in range(50)]
    assert sum(allowed) == 10
