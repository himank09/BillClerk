"""Try Gemini models on the same few example bills and compare how available, fast and accurate
each one is, to choose the default reader and the order to fall back in.

  python scripts/compare_models.py gemini-3.7-flash gemini-3.5-flash-lite ...
  python scripts/compare_models.py --rounds 2 --bills 01,11,12 <models>

Each call is made once, with no retries, exactly as the app would make it (same prompt and
schema), so a busy or slow model shows up as such. Results go to scores/models-<time>.json.
"""
import argparse
import json
import os
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("models", nargs="+")
    ap.add_argument("--bills", default="01,11,12", help="example ids to read (digital PDF, phone photo, hand-altered scan)")
    ap.add_argument("--rounds", type=int, default=1)
    ap.add_argument("--timeout", type=int, default=90, help="seconds before a call counts as failed")
    a = ap.parse_args()

    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    from google import genai
    from google.genai import types
    from app.read_invoice import PROMPT, Invoice, _file_part, _today_note, has_text_layer, tidy
    from score import field_checks

    truth = {t["id"]: t for t in json.loads((ROOT / "data/correct_answers.json").read_text(encoding="utf-8"))}
    bills = [truth[i] for i in a.bills.split(",")]
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"],
                          http_options=types.HttpOptions(timeout=a.timeout * 1000,
                                                         retry_options=types.HttpRetryOptions(attempts=1)))
    config = types.GenerateContentConfig(response_mime_type="application/json", response_schema=Invoice, temperature=0)
    out = ROOT / "scores" / f"models-{datetime.now():%Y%m%d-%H%M%S}.json"
    out.parent.mkdir(exist_ok=True)
    rows = []
    for rnd in range(a.rounds):
        for model in a.models:
            for t in bills:
                path = ROOT / "invoices" / t["file"]
                textual, text, _ = has_text_layer(path)
                contents = [PROMPT + _today_note(), ("Invoice text (extracted from the PDF's text layer):\n\n" + text)
                            if textual else _file_part(path)]
                t0 = time.perf_counter()
                row = dict(model=model, bill=t["id"], round=rnd + 1)
                try:
                    resp = client.models.generate_content(model=model, contents=contents, config=config)
                    inv = resp.parsed if resp.parsed is not None else Invoice.model_validate_json(resp.text)
                    fields = tidy(inv.model_dump())
                    checks = field_checks(fields, t["ground_truth"])
                    usage = resp.usage_metadata
                    row.update(ok=True, s=round(time.perf_counter() - t0, 1), fields_right=sum(checks.values()),
                               fields_total=len(checks), wrong=[k for k, v in checks.items() if not v],
                               tokens_in=getattr(usage, "prompt_token_count", None),
                               tokens_out=getattr(usage, "candidates_token_count", None))
                    print(f"  ✔ {model:<26} {t['id']} {row['s']:>5.1f}s  fields {row['fields_right']}/{row['fields_total']}"
                          + (f"  wrong: {', '.join(row['wrong'])}" if row["wrong"] else ""), flush=True)
                except Exception as e:
                    row.update(ok=False, s=round(time.perf_counter() - t0, 1), error=f"{type(e).__name__}: {' '.join(str(e).split())[:160]}")
                    print(f"  ✘ {model:<26} {t['id']} {row['s']:>5.1f}s  {row['error'][:110]}", flush=True)
                rows.append(row)
                out.write_text(json.dumps(rows, indent=1), encoding="utf-8")

    print(f"\n{'model':<26} {'answered':>8} {'median s':>9} {'worst s':>8} {'fields right':>13}")
    for model in a.models:
        mine = [r for r in rows if r["model"] == model]
        ok = [r for r in mine if r["ok"]]
        times = [r["s"] for r in ok]
        print(f"{model:<26} {len(ok):>4}/{len(mine):<3} {statistics.median(times) if times else float('nan'):>9.1f}"
              f" {max(times) if times else float('nan'):>8.1f} {sum(r['fields_right'] for r in ok):>7}/{sum(r['fields_total'] for r in ok):<5}")
    print(f"\nDetails: {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
