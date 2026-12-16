"""Test speech to text on your own recordings, without the API.

Examples (run from the backend folder):
  python -m app.transcribe_cli clip.m4a
  python -m app.transcribe_cli clip.ogg --language en
  python -m app.transcribe_cli clip.ogg --compare        # auto vs en vs hi
  python -m app.transcribe_cli *.m4a --model base --hint
"""
import argparse

from . import asr


def load_product_names() -> list[str]:
    try:
        from sqlalchemy import select

        from .db import SessionLocal
        from .models import Product

        with SessionLocal() as db:
            return list(db.scalars(select(Product.name).order_by(Product.name)))
    except Exception as e:  # database not running is fine for this tool
        print(f"(no product hints: {type(e).__name__})")
        return []


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("files", nargs="+")
    parser.add_argument("--language", default="auto", choices=["auto", "en", "hi"])
    parser.add_argument("--model", default=None, help="tiny / base / small / medium")
    parser.add_argument("--hint", action="store_true", help="send product names to Whisper (off by default)")
    parser.add_argument("--compare", action="store_true", help="run auto, en and hi on each file")
    args = parser.parse_args()

    names = load_product_names() if args.hint else []
    languages = ["auto", "en", "hi"] if args.compare else [args.language]

    for path in args.files:
        print(f"\n=== {path}")
        for lang in languages:
            try:
                r = asr.transcribe(path, hint_terms=names, language=lang, model_size=args.model)
            except asr.ASRError as e:
                print(f"[{lang}] ERROR: {e}")
                continue
            print(
                f"[{lang}] detected={r.language} ({r.language_probability:.2f}) "
                f"audio={r.audio_seconds}s took={r.processing_seconds}s model={r.model}"
            )
            print(f"    {r.text or '(no speech found)'}")


if __name__ == "__main__":
    main()
