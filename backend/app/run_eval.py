"""Run the evaluation. Examples (from the backend folder):

  python -m app.run_eval check   --labels ../eval/labels.jsonl
  python -m app.run_eval run     --labels ../eval/labels_existing5.jsonl --tag existing5
  python -m app.run_eval run     --labels ../eval/labels.jsonl --tag small_gptoss --split test
  python -m app.run_eval run     --labels ../eval/labels.jsonl --tag oracle --reference-transcripts
  python -m app.run_eval set-meta --labels ../eval/labels.jsonl --prefix hi_ speaker=priya condition=noisy
  python -m app.run_eval compare small_gptoss oracle

The evaluation uses its own throw-away database (fresh catalogue), never your real one.
"""
import argparse
import json
from pathlib import Path

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from . import evalkit
from .db import Base
from .models import Customer, Product
from .seed import seed


def fresh_db() -> Session:
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    session = Session(engine)
    seed(session)
    return session


def select_labels(labels, args):
    chosen = labels
    if getattr(args, "split", "all") != "all":
        chosen = [lb for lb in chosen if lb.split == args.split]
    if getattr(args, "language", None):
        chosen = [lb for lb in chosen if lb.language == args.language]
    if getattr(args, "limit", None):
        chosen = chosen[: args.limit]
    return chosen


def cmd_check(args) -> int:
    path = Path(args.labels)
    labels = evalkit.load_labels(path)
    db = fresh_db()
    skus = set(db.scalars(select(Product.sku)))
    customers = set(db.scalars(select(Customer.name)))
    problems = evalkit.check_labels(labels, skus, customers)
    audio_dir = path.parent / "audio"
    recorded = [lb for lb in labels if evalkit.find_audio(lb, audio_dir)]
    print(f"{len(labels)} labels, {len(recorded)} with audio in {audio_dir}")
    for lang in ("en", "hi", "hinglish"):
        group = [lb for lb in labels if lb.language == lang]
        done = [lb for lb in group if lb in recorded]
        print(f"  {lang:9} {len(done):3}/{len(group):3} recorded   "
              f"(dev {sum(1 for lb in done if lb.split == 'dev')}, test {sum(1 for lb in done if lb.split == 'test')})")
    for p in problems:
        print("PROBLEM:", p)
    print("labels OK" if not problems else f"{len(problems)} problem(s) found")
    return 1 if problems else 0


def cmd_run(args) -> int:
    path = Path(args.labels)
    base = path.parent
    labels = select_labels(evalkit.load_labels(path), args)
    db = fresh_db()
    asr_fn = None
    if not args.reference_transcripts:
        asr_fn = evalkit.cached_asr(base / "cache", args.asr_model, None if args.asr_language == "auto" else args.asr_language)
    extract_fn = evalkit.cached_extract(base / "cache")
    results = evalkit.evaluate(labels, base / "audio", db, asr_fn, extract_fn, args.reference_transcripts)
    if not results:
        print("Nothing was evaluated. Record some clips first (see eval/RECORDING_SCRIPT.md).")
        return 1
    from . import extract

    config = {"labels": path.name, "split": args.split, "language": args.language or "all",
              "speech": "reference text (oracle)" if args.reference_transcripts else f"whisper {args.asr_model or 'default'}",
              "ai": f"{extract.settings.llm_provider}:{extract._model_names()[0]}"}
    summary = evalkit.summarize(results)
    out = base / "results" / args.tag
    out.mkdir(parents=True, exist_ok=True)
    (out / "summary.json").write_text(json.dumps({"config": config, "summary": summary}, indent=1, ensure_ascii=False), "utf-8")
    (out / "clips.jsonl").write_text("\n".join(json.dumps(r.to_dict(), ensure_ascii=False) for r in results), "utf-8")
    report = evalkit.render_markdown(summary, args.tag, config)
    (out / "report.md").write_text(report, "utf-8")
    (out / "failures.md").write_text(evalkit.render_failures(results), "utf-8")
    print("\n" + report)
    print(f"Saved to {out}/ (report.md, failures.md, clips.jsonl, summary.json)")
    return 0


def cmd_set_meta(args) -> int:
    path = Path(args.labels)
    evalkit.load_labels(path)  # refuse to touch a broken file
    updates = dict(kv.split("=", 1) for kv in args.updates)
    allowed = {"speaker", "condition", "split", "as_of"}
    if not updates or set(updates) - allowed:
        raise SystemExit(f"Give one or more of: {', '.join(sorted(allowed))} (like speaker=priya)")
    ids = set(args.ids.split(",")) if args.ids else set()
    rows, changed = [], 0
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if row["id"] in ids or (args.prefix and row["id"].startswith(args.prefix)):
            row.update(updates)
            changed += 1
        evalkit.Label.model_validate(row)
        rows.append(json.dumps(row, ensure_ascii=False))
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    print(f"Updated {changed} label(s).")
    return 0 if changed else 1


def cmd_compare(args) -> int:
    base = Path(args.results_dir)
    rows = []
    for tag in args.tags:
        data = json.loads((base / tag / "summary.json").read_text("utf-8"))
        rows.append((tag, data["config"], data["summary"]["all"]))
    keys = [("clips", "clips"), ("safe_completion", "safe completion"), ("fully_automatic", "fully automatic"),
            ("item_precision", "item precision"), ("item_recall_auto", "auto recall"),
            ("unneeded_asks", "unneeded asks"), ("extraction_valid_first_try", "valid 1st try"), ("wer", "WER")]
    print("| tag | speech | ai | " + " | ".join(k[1] for k in keys) + " |")
    print("|" + "---|" * (len(keys) + 3))
    for tag, cfg, m in rows:
        cells = [str(m[k]) if k == "clips" else evalkit._pct(m[k]) for k, _ in keys]
        print(f"| {tag} | {cfg['speech']} | {cfg['ai']} | " + " | ".join(cells) + " |")
    return 0


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("check")
    c.add_argument("--labels", default="../eval/labels.jsonl")
    c.set_defaults(fn=cmd_check)

    r = sub.add_parser("run")
    r.add_argument("--labels", default="../eval/labels.jsonl")
    r.add_argument("--tag", required=True)
    r.add_argument("--split", default="all", choices=["all", "dev", "test"])
    r.add_argument("--language", choices=["en", "hi", "hinglish"])
    r.add_argument("--asr-model", default=None, help="tiny / base / small / medium")
    r.add_argument("--asr-language", default="auto", choices=["auto", "en", "hi"])
    r.add_argument("--reference-transcripts", action="store_true",
                   help="skip speech recognition and use the written reference (shows the AI+rules ceiling)")
    r.add_argument("--limit", type=int)
    r.set_defaults(fn=cmd_run)

    m = sub.add_parser("set-meta")
    m.add_argument("--labels", default="../eval/labels.jsonl")
    m.add_argument("--ids")
    m.add_argument("--prefix")
    m.add_argument("updates", nargs="+")
    m.set_defaults(fn=cmd_set_meta)

    k = sub.add_parser("compare")
    k.add_argument("tags", nargs="+")
    k.add_argument("--results-dir", default="../eval/results")
    k.set_defaults(fn=cmd_compare)

    args = ap.parse_args()
    raise SystemExit(args.fn(args))


if __name__ == "__main__":
    main()
