# VoiceLedger

Hosted business accounts use Neon Auth and isolated PostgreSQL schemas. The local preview uses a shared SQLite demo and must stay on loopback.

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

Local mode runs faster-whisper, FFmpeg, a limited English/Hindi/Hinglish catalogue parser, Pydantic, LangGraph and deterministic SQLAlchemy services. It can miss unfamiliar names, quantities, negation, sizes, mixed units, additional items and relative dates. The graph routes structured intent to lookup or draft creation. It does not expose confirmation to the model. Expand Speech & AI settings and enable cloud AI. With a Groq key in the password field, recordings go to Whisper Large v3 and request text goes to Llama 3.3 70B through the app server. The key remains in page memory until reload. Use a restricted key and only send recordings you have permission to share. Without a session key, audio runs on the app server and cloud extraction requires a configured backend provider. Copy .env.example to .env only if one does not exist. Configure GEMINI_API_KEY and an available GEMINI_MODEL or the OpenAI-compatible settings in the example. Restart the API. Check provider access first with python -m app.list_models for Gemini. Never put keys in frontend variables. Cloud mode was not tested with customer data.

Document reading uses PyMuPDF and RapidOCR. Limits are 8 MB, eight pages, 30,000 extracted characters and 5,000 request characters. Speech uploads default to 25 MB. Scans, Hindi OCR and complex tables need manual checking. The comparison checks draft products against names, SKUs, aliases and explicit quantity patterns. It does not reconcile document-only lines, prices, totals or customers. The order catalogue controls prices. There is no Qdrant search, separate Transformers NLP service, Piper server or librosa pipeline in this build.

## Tests and evaluation

Activate the environment or use the Python executable from the commands above. Run these in backend.

    python -m pytest -q
    python -m app.benchmark_local

The benchmark uses a temporary seeded database. Restore the five original m4a files to eval/audio for local testing. They are excluded from the source ZIP and Git. See eval/LOCAL_RESULTS.md for the development baseline. Safe completion includes asking for help. Fully automatic measures draft extraction only. Every real order still requires approval. The five existing annotations have not been independently verified. WER skips script mismatches. For a credible evaluation, record the additional prompts in eval/RECORDING_SCRIPT.md with consenting speakers, manually check each transcript and SKU against the actual audio, separate speakers across train and test, and freeze the held-out set before tuning. See BACKEND_NOTES.md for the original backend and evaluation CLI notes.


## Training and limitations

See [the text evaluation](eval/EXTRACTION.md) and [local speech evaluation](eval/LOCAL_RESULTS.md). Run python -m app.train from backend to refit the development-only phrase mapping. A second and third speech decode can help resolve unreadable Hindi quantities in short clips on the local small model. Keep the original request available during review. Check all prices, units, quantities, dates and names before approval.

## Hosted sign-in and recovery

Open https://voiceledger-studio.onrender.com and choose Sign in or Create account. Sign in with Google or register with an email address, business name and password. Enter the email code to finish verification. Forgot password requests a reset code. Resetting the password ends existing provider sessions. A previously issued short-lived signed token can remain valid until expiry.

After first sign-in, choose a business name. Only the original owner should select Link the original owner workspace and supply the original password during setup. Complete this before opening a new workspace. The connection is one-time. Keep the login file private. Other registrations get new workspaces with sample products and customers and no imported orders.

Each identity owns one workspace. Multiple staff per business and invitations are not implemented. The public landing page and sign-in use Burgundy, Midnight or Lagoon. The theme preference is stored on the device. The sign-in transition adapts the Kinetic Fitness liquid wave.

The root Dockerfile exports Next.js and runs app.hosted. The public site calls the Neon Auth endpoint in frontend/app/auth.ts. The server verifies signed tokens against the same branch in backend/app/business.py. Maintain the trusted origin in Neon, use HTTPS and keep DATABASE_URL, OWNER_SHA256 and the optional GROQ_API_KEY in the host environment. Configure dedicated Google OAuth credentials and email delivery before a broad rollout. The hosted CPU fallback uses Whisper tiny. The recorded benchmark used small.

The SQL role requires permission to create schemas. Alembic upgrades the original public schema. Migrate existing business schemas separately when making future schema changes. Retain the namespace map in public.vl_accounts in backups. Test restores, rate limits and retention before wider use.
