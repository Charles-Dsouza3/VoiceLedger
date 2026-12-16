"""Evaluate reference text only. Never use the test rows to fit the phrase model."""
from pathlib import Path
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from .db import Base
from .seed import seed
from .evalkit import evaluate, load_labels, summarize
from .recognition import local_parse

if __name__ == "__main__":
    root = Path(__file__).resolve().parents[2] / "eval"
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    labels = [r for r in load_labels(root / "labels.jsonl") if r.split == "test"]
    with Session(engine) as db:
        seed(db)
        results = evaluate(labels, root / "audio", db, None, lambda text: (local_parse(db, text), 1),
                           use_reference=True, log=lambda _: None)
    for name, stats in summarize(results).items():
        if name == "all" or name.startswith("language="):
            print(name, stats["clips"], {k: stats[k] for k in (
                "safe_completion", "fully_automatic", "intent_accuracy", "item_precision",
                "item_recall_auto", "clips_with_silent_wrong_item", "silent_omissions")})
