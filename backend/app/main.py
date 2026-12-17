import os
from fastapi import Header
import tempfile

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from . import asr
from . import extract as extractor
from . import orders as order_service
from .config import settings
from .db import get_db
from .draft import DraftPlan, order_view, plan_draft, save_draft
from .models import AudioJob, Customer, Order, OrderEvent, Product
from .schemas import Extraction

app = FastAPI(title="VoiceLedger API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.origins_list,
    allow_methods=["*"],
    allow_headers=["*"],
)


def product_dict(p: Product) -> dict:
    return {
        "sku": p.sku,
        "name": p.name,
        "aliases": p.aliases,
        "unit": p.unit,
        "price_rupees": p.price_paise / 100,  # for display only; never calculate with this
        "price_paise": p.price_paise,
        "gst_percent": p.gst_percent,
        "stock": p.stock,
    }


@app.get("/health")
def health(db: Session = Depends(get_db)):
    """Returns ok only if the database is reachable."""
    db.execute(text("SELECT 1"))
    return {
        "status": "ok",
        "products": db.scalar(select(func.count()).select_from(Product)),
        "customers": db.scalar(select(func.count()).select_from(Customer)),
        "orders": db.scalar(select(func.count()).select_from(Order)),
    }


@app.get("/products")
def list_products(db: Session = Depends(get_db)):
    rows = db.scalars(select(Product).order_by(Product.name)).all()
    return [product_dict(p) for p in rows]


@app.get("/products/{sku}")
def get_product(sku: str, db: Session = Depends(get_db)):
    p = db.scalar(select(Product).where(Product.sku == sku))
    if p is None:
        raise HTTPException(status_code=404, detail="Product not found")
    return product_dict(p)


# ---------------------------------------------------------------- Phase 2: audio

@app.post("/transcribe")
def transcribe_audio(
    x_cloud: str | None = Header(None),
    x_groq_key: str | None = Header(None, max_length=256),
    file: UploadFile = File(...),
    language: str | None = Form(None),  # "auto" (default), "en" or "hi"
    db: Session = Depends(get_db),
):
    """Upload a recording, get the transcript back. The audio file is deleted right after."""
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in asr.ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type '{ext}'. Allowed: {', '.join(sorted(asr.ALLOWED_EXTENSIONS))}",
        )

    max_bytes = settings.max_upload_mb * 1024 * 1024
    fd, tmp_path = tempfile.mkstemp(suffix=ext)
    job = AudioJob(filename=file.filename or "upload", status="processing")
    db.add(job)
    db.commit()
    try:
        size = 0
        with os.fdopen(fd, "wb") as out:
            while chunk := file.file.read(1024 * 1024):
                size += len(chunk)
                if size > max_bytes:
                    job.status, job.error = "failed", "file too large"
                    db.commit()
                    raise HTTPException(status_code=413, detail=f"File larger than {settings.max_upload_mb} MB")
                out.write(chunk)
        if size == 0:
            job.status, job.error = "failed", "empty file"
            db.commit()
            raise HTTPException(status_code=400, detail="Empty file")

        names = list(db.scalars(select(Product.name).order_by(Product.name))) if settings.use_asr_hint else None
        try:
            if x_cloud=="1" and not x_groq_key: x_groq_key=os.getenv("GROQ_API_KEY")
            if x_groq_key:
                from .cloud import cloud_speech
                result = cloud_speech(tmp_path, language, x_groq_key)
            else:
                result = asr.transcribe(tmp_path, hint_terms=names, language=language)
        except asr.ASRError as e:
            job.status, job.error = "failed", str(e)
            db.commit()
            raise HTTPException(status_code=422, detail=str(e))

        job.transcript = result.text
        job.status = "transcribed" if result.text else "no_speech"
        db.commit()
        return {"job_id": job.id, "status": job.status, "transcript": result.text,
                **{k: v for k, v in result.to_dict().items() if k not in ("text", "segments")}}
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)  # never keep customers' voice recordings


@app.get("/audio-jobs/{job_id}")
def get_audio_job(job_id: int, db: Session = Depends(get_db)):
    job = db.get(AudioJob, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return {"job_id": job.id, "filename": job.filename, "status": job.status,
            "transcript": job.transcript, "error": job.error, "created_at": job.created_at}


# ------------------------------------------------------------- Phase 3: extraction

class TranscriptIn(BaseModel):
    transcript: str = Field(min_length=1, max_length=5000)


def _extraction_http_error(e: extractor.ExtractionFailed) -> HTTPException:
    code = {"config": 503, "api": 502, "invalid": 422}.get(e.kind, 500)
    return HTTPException(status_code=code, detail=str(e))


@app.post("/extract-text")
def extract_text(body: TranscriptIn):
    """Developer tool: try extraction on typed text. Writes nothing to the database."""
    try:
        result = extractor.extract(body.transcript)
    except extractor.ExtractionFailed as e:
        raise _extraction_http_error(e)
    return result.to_dict()


@app.post("/audio-jobs/{job_id}/extract")
def extract_job(job_id: int, db: Session = Depends(get_db)):
    """Run extraction on a job's saved transcript and store the raw result for audit."""
    job = db.get(AudioJob, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    if not job.transcript:
        raise HTTPException(status_code=400, detail="This job has no transcript to extract from")
    try:
        result = extractor.extract(job.transcript)
    except extractor.ExtractionFailed as e:
        job.status, job.error = "needs_manual_review", str(e)
        db.commit()
        raise _extraction_http_error(e)
    job.raw_extraction = result.to_dict()
    job.status, job.error = "extracted", None
    db.commit()
    return {"job_id": job.id, "status": job.status, **result.to_dict()}


# ------------------------------------------------------------- Phase 4: draft orders

@app.post("/audio-jobs/{job_id}/draft")
def draft_from_job(job_id: int, db: Session = Depends(get_db)):
    """Turn a job's extraction into a draft order (create_order) or a quote/stock answer.

    Nothing is confirmed here. A person approves in Phase 5.
    """
    job = db.get(AudioJob, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    if not job.raw_extraction:
        raise HTTPException(status_code=400, detail="Run /audio-jobs/{id}/extract first")
    existing = db.scalar(select(Order).where(Order.audio_job_id == job_id))
    if existing is not None:
        raise HTTPException(status_code=409, detail=f"A draft already exists: order {existing.id}")

    extraction = Extraction.model_validate(job.raw_extraction["extraction"])
    plan: DraftPlan = plan_draft(db, extraction)
    if extraction.intent != "create_order":
        job.status = "needs_manual_review" if extraction.intent == "other" else "answered"
        db.commit()
        return {"order_id": None, "job_status": job.status, "plan": plan.to_dict()}

    order = save_draft(db, plan, audio_job_id=job_id)
    job.status = "drafted"
    db.commit()
    return {"job_status": job.status, **order_view(db, order)}


@app.get("/orders/{order_id}")
def get_order(order_id: int, db: Session = Depends(get_db)):
    order = db.get(Order, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    return order_view(db, order)


# ------------------------------------------------------ Phase 5: review, confirm, reject

def _order_http_error(e: order_service.OrderError) -> HTTPException:
    return HTTPException(status_code=e.status, detail={"message": e.message, "flags": e.flags})


@app.get("/orders")
def list_orders(status: str | None = None, limit: int = 50, db: Session = Depends(get_db)):
    query = select(Order).order_by(Order.id.desc()).limit(min(max(limit, 1), 200))
    if status:
        query = query.where(Order.status == status)
    out = []
    for o in db.scalars(query).all():
        v = order_view(db, o)
        out.append({"order_id": o.id, "status": o.status, "customer": v["customer"],
                    "deadline": v["deadline"], "total_paise": v["totals"]["total_paise"],
                    "total_display": v["totals"]["total_display"], "blocked": v["blocked"],
                    "created_at": o.created_at})
    return out


@app.patch("/orders/{order_id}")
def patch_order(order_id: int, body: order_service.OrderPatch, db: Session = Depends(get_db)):
    """Fix a draft: pick a customer, add/fix/remove items, set the delivery date."""
    try:
        order = order_service.patch_order(db, order_id, body)
    except order_service.OrderError as e:
        db.rollback()
        raise _order_http_error(e)
    return order_view(db, order)


@app.post("/orders/{order_id}/confirm")
def confirm_order(order_id: int, body: order_service.ConfirmIn = order_service.ConfirmIn(),
                  db: Session = Depends(get_db)):
    """The only way a draft becomes a confirmed order. A person must call this."""
    try:
        extra = order_service.confirm_order(db, order_id, body.acknowledge_yellow)
    except order_service.OrderError as e:
        db.rollback()
        raise _order_http_error(e)
    return {**order_view(db, db.get(Order, order_id)), "aliases_learned": extra["aliases_learned"]}


@app.post("/orders/{order_id}/reject")
def reject_order(order_id: int, body: order_service.RejectIn = order_service.RejectIn(),
                 db: Session = Depends(get_db)):
    try:
        order = order_service.reject_order(db, order_id, body.reason)
    except order_service.OrderError as e:
        db.rollback()
        raise _order_http_error(e)
    return order_view(db, order)


@app.get("/orders/{order_id}/events")
def order_events(order_id: int, db: Session = Depends(get_db)):
    if db.get(Order, order_id) is None:
        raise HTTPException(status_code=404, detail="Order not found")
    rows = db.scalars(select(OrderEvent).where(OrderEvent.order_id == order_id).order_by(OrderEvent.id)).all()
    return [{"event": r.event_type, "detail": r.detail, "at": r.created_at} for r in rows]

from .workspace import router
app.include_router(router)

