"""Score BillClerk on every bill it has an answer for, so any change (a new model, a second
reader, a faster route) can be judged against the same numbers.

  * the 13 examples, in their run order, saved as they go (as check_invoices.py --all does)
  * the 38 test bills, each from an empty history, after saving the bill it depends on
    (T17b after T17a, T27 after T26a, ...); bills whose answer says what should happen once
    the buyer confirms are confirmed too, and that result is scored as well

For each bill it records the decision, the reasons (rule codes), which model read it and how
long reading took. For the 13 examples it also compares the reading with the true values.

  python scripts/score.py                 saved readings where there are any, Gemini for the rest
  python scripts/score.py --fresh         read every bill again (needed for meaningful timings)
  python scripts/score.py --mock --only examples      offline, no key

Results are written to scores/<time>.json after every bill, so a stopped run keeps its work.
It never touches your own history: it works in a database of its own, and the examples' saved
readings (which are part of the code) are put back as they were when it ends.
"""
import argparse
import json
import os
import statistics
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def load_env():
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")


CALLS = []   # every Gemini call of the current bill: model, seconds, and the error if it failed


def watch_gemini():
    """Time every Gemini call and keep the exact error of any that fail, so slow or failed
    reads can be explained (the app itself only shows a short 'busy, retrying' message)."""
    from google.genai import models
    original = models.Models.generate_content

    def timed(self, *args, **kwargs):
        t0 = time.perf_counter()
        try:
            resp = original(self, *args, **kwargs)
        except Exception as e:
            CALLS.append(dict(model=kwargs.get("model"), s=round(time.perf_counter() - t0, 1), ok=False,
                              error=f"{type(e).__name__}: {' '.join(str(e).split())[:200]}"))
            print(f"      ✘ {kwargs.get('model')} failed after {CALLS[-1]['s']}s: {CALLS[-1]['error']}", flush=True)
            raise
        usage = getattr(resp, "usage_metadata", None)
        CALLS.append(dict(model=kwargs.get("model"), s=round(time.perf_counter() - t0, 1), ok=True,
                          tokens_in=getattr(usage, "prompt_token_count", None),
                          tokens_out=getattr(usage, "candidates_token_count", None)))
        print(f"      ✔ {kwargs.get('model')} answered in {CALLS[-1]['s']}s", flush=True)
        return resp

    models.Models.generate_content = timed


def field_checks(fields, gt):
    """Which of the reading's key fields match the true values (None: not on the bill)."""
    from app.clean_values import clean_po, parse_date, to_amount

    def amount(x, y):
        return (to_amount(x) or 0) == (to_amount(y) or 0) or abs((to_amount(x) or 0) - (to_amount(y) or 0)) <= 1

    alnum = lambda s: "".join(ch for ch in str(s or "") if ch.isalnum()).upper()  # noqa: E731
    tax = gt["tax"]
    lines = sorted(round(li["taxable_value"]) for li in gt["line_items"])
    read = sorted(round(to_amount(li.get("taxable_value")) or 0) for li in fields.get("line_items") or [])
    return {
        "vendor_gstin": alnum(fields.get("vendor_gstin")) == alnum(gt["vendor_gstin"]),
        "buyer_gstin": alnum(fields.get("buyer_gstin")) == alnum(gt["buyer_gstin"]),
        "invoice_number": (fields.get("invoice_number") or "").strip() == gt["invoice_number"],
        "invoice_date": parse_date(fields.get("invoice_date")) == parse_date(gt["invoice_date_as_printed"]),
        "po_reference": clean_po(fields.get("po_reference")) == clean_po(gt["po_reference"]),
        "taxable_value": amount(fields.get("taxable_value"), gt["taxable_value"]),
        "gst": all(amount(fields.get(k.lower()), tax.get(k)) for k in ("CGST", "SGST", "IGST")),
        "total": amount(fields.get("total"), gt["total"]),
        "bank_account": alnum(fields.get("bank_account")) == alnum(gt["bank"]["bank_account"]),
        "line_items": read == lines,
    }


class Scorer:
    def __init__(self, out):
        from app import records
        self.records = records
        self.out = out
        self.rows = []
        self.started = time.time()
        _, self.policy, _, _ = records.load_master()

    def fresh(self):
        self.records.reset()

    def check(self, path, save=False, confirm=False):
        from app.checks import process
        attempts = []
        CALLS.clear()
        t0 = time.perf_counter()
        res = process(path, on_progress=lambda m: attempts.append(m) if m.startswith("reading with") else None)
        wall = time.perf_counter() - t0
        ext = next((st for st in res["stages"] if st["key"] == "extract"), {})
        out = dict(file=Path(path).name, decision=res["decision"], headline=res["headline"],
                   codes=sorted({f["code"] for f in res["flags"] if f["severity"] in ("HOLD", "REJECT")}),
                   notes=sorted({f["code"] for f in res["flags"] if f["severity"] == "INFO"}),
                   model=(ext.get("data") or {}).get("model"), read_s=round(ext.get("ms", 0) / 1000, 2),
                   cached="cached" in str((ext.get("data") or {}).get("model")), gemini_attempts=len(attempts),
                   wall_s=round(wall, 2), calls=list(CALLS), fields=(ext.get("data") or {}).get("fields"))
        con = self.records.connect()
        try:
            if confirm and res.get("confirmable"):
                res = self.records.confirm(con, res["run_id"], "Scorer", called=True)
                out["after_confirm"] = res["decision"]
            if save and res["decision"] != "REJECT":
                self.records.set_saved(con, res["run_id"], True, self.policy)
        finally:
            con.close()
        return out

    def record(self, row, total):
        self.rows.append(row)
        self.out.write_text(json.dumps(dict(started=datetime.fromtimestamp(self.started).isoformat(timespec="seconds"),
                                            env=dict(extractor=os.environ.get("EXTRACTOR", "gemini"),
                                                     model=os.environ.get("GEMINI_MODEL"), fresh=os.environ.get("NO_CACHE") == "1"),
                                            rows=self.rows), indent=1, ensure_ascii=False, default=str), encoding="utf-8")
        done = len(self.rows)
        eta = (time.time() - self.started) / done * (total - done)
        mark = "✔" if row["ok"] else "✘"
        print(f"[{done}/{total}] {mark} {row['id']:<5} expected {row['expected']:<8} got {row['got']:<8}"
              f" {row['read_s']:>6.1f}s {'(saved reading)' if row['cached'] else ''}  ~{eta / 60:.0f} min left", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", choices=["examples", "bills"])
    ap.add_argument("--fresh", action="store_true", help="ignore saved readings and read every bill again")
    ap.add_argument("--mock", action="store_true", help="replay the examples' correct answers (no Gemini)")
    a = ap.parse_args()
    load_env()
    if a.fresh:
        os.environ["NO_CACHE"] = "1"
    if a.mock:
        os.environ["EXTRACTOR"] = "mock"
    elif not os.environ.get("GEMINI_API_KEY"):
        sys.exit("No GEMINI_API_KEY found. Put it in .env, or use --mock --only examples.")

    if not a.mock:
        watch_gemini()
    from app import records
    tmp = Path(tempfile.mkdtemp(prefix="billclerk-score-"))
    records.DB = tmp / "score.db"            # never the user's own history
    out = ROOT / "scores" / f"{datetime.now():%Y%m%d-%H%M%S}.json"
    out.parent.mkdir(exist_ok=True)
    s = Scorer(out)
    saved = {p: p.read_bytes() for p in (ROOT / "data/saved_readings/examples").glob("*.json")}
    try:
        run(a, s, total_examples_and_bills(a))
    finally:
        for p in (ROOT / "data/saved_readings/examples").glob("*.json"):
            if p not in saved:
                p.unlink()
        for p, data in saved.items():
            p.write_bytes(data)


def total_examples_and_bills(a):
    examples = sorted(json.loads((ROOT / "data/correct_answers.json").read_text(encoding="utf-8")), key=lambda t: t["run_order"])
    bills = json.loads((ROOT / "test_bills/answers.json").read_text(encoding="utf-8"))
    return examples, bills


def run(a, s, data):
    examples, bills = data
    out = s.out

    by_id = {b["id"]: b for b in bills}
    total = (len(examples) if a.only != "bills" else 0) + (len(bills) if a.only != "examples" else 0)

    if a.only != "bills":
        s.fresh()
        for t in examples:
            r = s.check(ROOT / "invoices" / t["file"], save=True)
            want = t["expected_decision"].split()[0]
            r.update(id=t["id"], set="examples", expected=want, got=r["decision"], ok=r["decision"] == want,
                     field_ok=field_checks(r["fields"] or {}, t["ground_truth"]) if r["fields"] else None)
            s.record(r, total)

    if a.only != "examples":
        for b in bills:
            s.fresh()
            if b["needs_first"]:     # the bill this one is compared with: checked, confirmed if needed, saved
                s.check(ROOT / "test_bills" / by_id[b["needs_first"]]["file"], save=True, confirm=True)
            r = s.check(ROOT / "test_bills" / b["file"], confirm=bool(b.get("after_confirm")))
            ok = r["decision"] == b["expected"] and (not b.get("after_confirm") or r.get("after_confirm") == b["after_confirm"])
            r.update(id=b["id"], set="bills", expected=b["expected"], expected_after_confirm=b.get("after_confirm"),
                     got=r["decision"], ok=ok)
            s.record(r, total)

    rows = s.rows
    print(f"\nDecisions right: {sum(r['ok'] for r in rows)}/{len(rows)}")
    for name in ("examples", "bills"):
        part = [r for r in rows if r["set"] == name]
        if part:
            print(f"  {name}: {sum(r['ok'] for r in part)}/{len(part)}")
    for r in rows:
        if not r["ok"]:
            extra = f", after confirming {r.get('after_confirm')} (want {r['expected_after_confirm']})" if r.get("expected_after_confirm") else ""
            print(f"  ✘ {r['id']:<5} want {r['expected']}, got {r['got']}{extra}: {r['headline'][:110]}")
    fields = [r["field_ok"] for r in rows if r.get("field_ok")]
    if fields:
        print("\nReading the examples (fields right):")
        for k in fields[0]:
            print(f"  {k:<15} {sum(f[k] for f in fields)}/{len(fields)}")
    live = [r["read_s"] for r in rows if not r["cached"] and r["model"] and "mock" not in r["model"]]
    if live:
        live.sort()
        p90 = live[min(len(live) - 1, round(0.9 * (len(live) - 1)))]
        print(f"\nReading time, {len(live)} live reads: median {statistics.median(live):.1f}s, p90 {p90:.1f}s, worst {live[-1]:.1f}s")
        calls = [c for r in rows for c in r.get("calls", [])]
        failed = [c for c in calls if not c["ok"]]
        print(f"Gemini calls: {len(calls)}, failed: {len(failed)}"
              + (f" (time lost to failures: {sum(c['s'] for c in failed):.0f}s)" if failed else ""))
        for err in sorted({c["error"][:90] for c in failed}):
            print(f"  failure: {err}")
        print(f"Gemini attempts: {sum(r['gemini_attempts'] for r in rows)}; models: "
              + ", ".join(sorted({r['model'] for r in rows if r['model'] and not r['cached']})))
    print(f"\nEvery bill's decision and reasons: {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
