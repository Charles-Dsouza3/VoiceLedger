"""See what the draft would look like. Nothing is saved.

  python -m app.draft_cli --file ../eval/dev_extractions.json           (no AI call needed)
  python -m app.draft_cli "Hello this is ABC Traders, 20 bags basmati rice by Friday"   (calls the AI)
  add --today 2026-12-01 to fix the date used for "Friday", "tomorrow"...
Needs the database running (it reads the product catalogue).
"""
import argparse
import json
from datetime import date

from .db import SessionLocal
from .draft import plan_draft
from .schemas import Extraction
from .tools import format_rupees


def show(plan) -> None:
    d = plan.to_dict()
    print(f"intent: {d['intent']}   customer: {d['customer']['name'] if d['customer'] else '-'}"
          f"   deadline: {d['deadline'] or '-'} {d['deadline_part_of_day'] or ''}")
    for line in d["items"]:
        print(f"  {line['quantity']:>4} x {line['name']:<32} @ {format_rupees(line['unit_price_paise'])}"
              f"  = {format_rupees(line['line_total_paise'])}")
    for line in d["items_without_quantity"]:
        print(f"     ? x {line['name']}  (no quantity)")
    print(f"  total (with GST): {d['totals']['total_display']}   blocked: {d['blocked']}")
    for f in d["flags"]:
        print(f"  [{f['level'].upper():6}] {f['code']}: {f['message']}")
        for c in f.get("candidates", []) or []:
            print(f"           - {c['name']} ({c['score']})")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("text", nargs="?")
    ap.add_argument("--file")
    ap.add_argument("--today")
    args = ap.parse_args()
    today = date.fromisoformat(args.today) if args.today else None

    cases = []
    if args.file:
        for row in json.load(open(args.file, encoding="utf-8")):
            cases.append((row.get("transcript", ""), Extraction.model_validate(row["extraction"])))
    elif args.text:
        from . import extract
        cases.append((args.text, extract.extract(args.text).extraction))
    else:
        ap.error("give some text or --file")

    with SessionLocal() as db:
        for transcript, extraction in cases:
            print(f"\n>>> {transcript}")
            show(plan_draft(db, extraction, today=today))


if __name__ == "__main__":
    main()
