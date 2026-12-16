"""Try extraction on text without the API or database.

  python -m app.extract_cli "Hello, this is ABC Traders. I need twenty bags of basmati rice..."
  python -m app.extract_cli --file ../eval/transcripts.txt      (one transcript per line)
"""
import argparse
import json

from . import extract


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("text", nargs="?")
    parser.add_argument("--file")
    args = parser.parse_args()

    if args.file:
        texts = [line.strip() for line in open(args.file, encoding="utf-8") if line.strip()]
    elif args.text:
        texts = [args.text]
    else:
        parser.error("give some text or --file")

    for text in texts:
        print(f"\n>>> {text}")
        try:
            r = extract.extract(text)
        except extract.ExtractionFailed as e:
            print(f"FAILED ({e.kind}): {e}")
            continue
        print(f"model={r.model} attempts={r.attempts}")
        print(json.dumps(r.extraction.model_dump(), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
