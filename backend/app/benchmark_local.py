"""Run the supplied multilingual development set without sending recordings to an API."""
from pathlib import Path
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from .db import Base
from .seed import seed
from .workspace import local_parse
from .asr import transcribe
from .evalkit import evaluate, load_labels, summarize, render_markdown, render_failures
from .config import settings

if __name__ == "__main__":
    root = Path(__file__).resolve().parents[2] / "eval"
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    labels = load_labels(root / "labels_existing5.jsonl")
    with Session(engine) as db:
        seed(db)
        results = evaluate(labels, root / "audio", db, lambda path: transcribe(str(path)).to_dict(),
                           lambda text: (local_parse(db, text), 1))
    if len(results) != len(labels):
        raise SystemExit("Missing recordings")
    report = render_markdown(summarize(results), "Local catalogue matcher", {"model":Path(settings.whisper_model_size).name, "language":"auto"})
    (root / "LOCAL_RESULTS.md").write_text(report,encoding="utf-8")
    (root / "cache").mkdir(exist_ok=True)
    (root / "cache" / "review.md").write_text(render_failures(results),encoding="utf-8")
