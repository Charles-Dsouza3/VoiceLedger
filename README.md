# VoiceLedger

Single-business development build for reviewing spoken orders. Only run on a trusted local machine. The demo has no user login or tenant separation.

## Try it

Open http://127.0.0.1:3000 and use **Type request**, or choose **Upload audio** and pick eval/audio/en_01.m4a from your original archive. Use the round microphone in a browser that supports MediaRecorder and grant microphone access when prompted.

> ABC Traders needs 20 bags of basmati rice and 10 packets of sugar by Friday.

Attach a PDF, PNG, JPEG, CSV or UTF-8 text file before analysis. Try a text file containing the two lines below.

    Basmati Rice 5kg qty 20
    Sugar qty 9

Review the transcript and extracted document. **Analyse request** should create a draft and warn about sugar. The sample catalogue gives ₹12,860 before GST and ₹13,503 including GST. Verify the buyer, delivery, units, quantity and totals. Save one quantity at a time with the check mark. Add any unresolved line with the product selector before dismissing its warning. Only dismiss a warning once you have verified the original. Reject incorrect drafts. Confirmation deducts inventory, creates a draft invoice, schedules delivery or leaves the date pending, and creates a follow-up. Use Print in the confirmed order to save a PDF. The invoice is for review only.

Try “sugar stock” and “price of 10 packets of sugar” for read-only queries. Catalogue searches names, aliases and SKUs. Orders displays the latest 200 records. The demo starts with 40 products and five sample customers. Edit backend/app/seed_data.py before initialising a new demo database. Running the seed command again resets existing stock and aliases. There is no in-app catalogue maintenance yet.

## Start or rebuild

On Windows use Python 3.11, Node 24 with npm and FFmpeg on PATH. Keep the checkout path short. From this directory in PowerShell run the following when the servers are stopped.

    .\Start-VoiceLedger.ps1

The helper reuses the prepared environment in this workspace. A fresh checkout installs into .venv and downloads the multilingual small model on first transcription. If the helper cannot run, use the following commands directly in two terminals from the repository root.

    python -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
    Set-Location backend
    ..\.venv\Scripts\python.exe -m uvicorn app.local:app --host 127.0.0.1 --port 8000

    Set-Location frontend
    npm.cmd ci
    npm.cmd run build
    npm.cmd start

Use npm.cmd run dev while editing. Stop each foreground server with Ctrl+C. To stop the background preview started by Codex, identify the listeners with Get-NetTCPConnection -State Listen -LocalPort 3000,8000 and verify their command lines in Task Manager before ending only the VoiceLedger processes. Local API docs are at http://127.0.0.1:8000/docs. Local state persists in backend/local.db. Back up the file while stopped. Raw uploaded audio is temporary. Transcripts, document text and business records can persist. Browser read-back uses the device speech service and may use a network voice.

## Extraction and limits

Local mode runs faster-whisper, FFmpeg, a limited English/Hindi/Hinglish catalogue parser, Pydantic, LangGraph and deterministic SQLAlchemy services. It can miss unfamiliar names, quantities, negation, sizes, mixed units, additional items and relative dates. The graph routes structured intent to lookup or draft creation. It does not expose confirmation to the model. The optional cloud checkbox sends the request text, or document text when used alone, to the configured model. Copy .env.example to .env only if one does not exist. Configure GEMINI_API_KEY and an available GEMINI_MODEL or the OpenAI-compatible settings in the example. Restart the API. Check provider access first with python -m app.list_models for Gemini. Never put keys in frontend variables. Cloud mode was not tested with customer data.

Document reading uses PyMuPDF and RapidOCR. Limits are 8 MB, eight pages, 30,000 extracted characters and 5,000 request characters. Speech uploads default to 25 MB. Scans, Hindi OCR and complex tables need manual checking. The comparison checks draft products against names, SKUs, aliases and explicit quantity patterns. It does not reconcile document-only lines, prices, totals or customers. The order catalogue controls prices. There is no Qdrant search, separate Transformers NLP service, Piper server or librosa pipeline in this build.

## Tests and evaluation

Activate the environment or use the Python executable from the commands above. Run these in backend.

    python -m pytest -q
    python -m app.benchmark_local

The benchmark uses a temporary seeded database. Restore the five original m4a files to eval/audio for local testing. They are excluded from the source ZIP and Git. See eval/LOCAL_RESULTS.md for the development baseline. Safe completion includes asking for help. Fully automatic measures draft extraction only. Every real order still requires approval. The five existing annotations have not been independently verified. WER skips script mismatches. For a credible evaluation, record the additional prompts in eval/RECORDING_SCRIPT.md with consenting speakers, manually check each transcript and SKU against the actual audio, separate speakers across train and test, and freeze the held-out set before tuning. See BACKEND_NOTES.md for the original backend and evaluation CLI notes.

## GitHub and deployment

Push only this project folder. Review git status and staged files before committing. Never upload the original archive, private .env, audio, database, model cache or work directory. Start with a private repository.

    git init
    git add .
    git status --short
    git diff --cached --stat
    git commit -m "Build VoiceLedger review workspace and multilingual order pipeline"
    git branch -M main

Add your empty GitHub remote and push main. Share its URL for the deployment stage.

For an isolated PostgreSQL rehearsal with Docker Compose, stop local servers first. From the project directory run the following. The second command is only for a fresh demo database.

    docker compose -f docker-compose.yml -f compose.app.yml up --build -d
    docker compose -f docker-compose.yml -f compose.app.yml exec api python -m app.seed

Docker and PostgreSQL have not been exercised on this machine. The compose credentials are for local use only. Before public access add authentication and business-level permissions, restrict uploads and request rates, isolate document processing, enforce retention and deletion, replace demo credentials, configure HTTPS, run migration and concurrent stock tests on PostgreSQL, verify backups and restore, and test the selected provider with authorised inputs.

First hosting candidate for a pilot is a Linux VM with persistent model storage, Docker, HTTPS reverse proxy and managed PostgreSQL. Benchmark CPU, memory, cold starts, upload limits and cost before choosing a host. Compare against a managed container service and the requested Vercel, Render and Neon fallback. Set NEXT_PUBLIC_API_URL at frontend build time, ALLOWED_ORIGINS to the real UI origin and DATABASE_URL to the server-side PostgreSQL connection. Run alembic upgrade head before traffic. Never seed production with sample orders or stock. No cloud resources have been provisioned.
