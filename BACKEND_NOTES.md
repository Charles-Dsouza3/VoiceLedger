# VoiceLedger

Multilingual voice-to-action business assistant (English / Hindi / Hinglish).
See SETUP below for Phase 1 (database + API skeleton).

## Quick start
1. `docker compose up -d`
2. `cd backend && python -m venv .venv && source .venv/bin/activate` (Windows: `.venv\Scripts\activate`)
3. `pip install -r requirements.txt`
4. `alembic upgrade head`
5. `python -m app.seed`
6. `uvicorn app.main:app --reload`
7. Open http://localhost:8000/docs

## Phase 2: speech to text
- `pip install -r requirements.txt` (adds faster-whisper)
- `sudo apt install -y ffmpeg`
- Test a file: `python -m app.transcribe_cli my_clip.m4a --compare`
- Or start the API and use POST /transcribe at http://localhost:8000/docs
- Audio files are deleted right after processing.

## Phase 3: extraction
- Get a free key at https://aistudio.google.com/apikey and put it in `.env` as `GEMINI_API_KEY=...`
- `python -m app.list_models` shows model names your key can use; set `GEMINI_MODEL` in `.env`
- Try it: `python -m app.extract_cli "Hello, this is ABC Traders. I need 20 bags of basmati rice by Friday."`
- API: `POST /audio-jobs/{id}/extract` (uses the saved transcript), `POST /extract-text` (typed text)

## Phase 4: draft orders (matching, units, dates, money)
- Everything here is plain code, no AI: product/customer matching, unit conversion (dozen, peti, bori, kg),
  deadline dates, stock check, GST totals in whole paise.
- Preview without saving: `python -m app.draft_cli --file ../eval/dev_extractions.json --today 2026-12-01`
- API: `POST /audio-jobs/{id}/draft` (needs a finished extraction), `GET /orders/{id}`
- Red flags block confirming (Phase 5); yellow flags need a look. Prices in the catalogue exclude GST.

## Phase 5: review, confirm, reject
- Run `alembic upgrade head` (adds invoices, deliveries, order_events, order_items.spoken_index).
- `GET /orders`, `PATCH /orders/{id}`, `POST /orders/{id}/confirm`, `POST /orders/{id}/reject`, `GET /orders/{id}/events`
- Only `confirm` turns a draft into a confirmed order. It deducts stock, creates a draft invoice, a delivery and a follow-up task in one transaction.
- Red warnings block confirming. Yellow warnings need `{"acknowledge_yellow": true}`.
- Words a person links to a product are remembered as aliases, but only after the order is confirmed.

## Phase 6: evaluation
- `python eval/make_scripts.py` writes 120 recording scripts with their answer keys (`eval/labels.jsonl`, `eval/RECORDING_SCRIPT.md`).
- Record each clip as `eval/audio/<id>.m4a`. Then, from `backend/`:
  - `python -m app.run_eval check --labels ../eval/labels.jsonl`
  - `python -m app.run_eval run --labels ../eval/labels.jsonl --tag small_gptoss --split test`
  - `python -m app.run_eval run --labels ../eval/labels.jsonl --tag oracle --reference-transcripts` (shows the ceiling when speech recognition is perfect)
  - `python -m app.run_eval compare small_gptoss oracle`
- Tune on the `dev` clips only. Report the `test` clips.
- Results are saved in `eval/results/<tag>/` (report.md, failures.md, clips.jsonl, summary.json).
