import os
from pathlib import Path
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from .main import app as api
from .db import get_db
from .business import identity,lookup,enroll,business_db,init_accounts

app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
init_accounts()
api.dependency_overrides[get_db]=business_db

@app.middleware("http")
async def protect(request:Request,call_next):
    path=request.url.path
    if path.startswith("/api"):
        try:
            subject=await run_in_threadpool(identity,request.headers.get("x-session",""))
        except Exception:
            return JSONResponse({"detail":"Sign in again to access this workspace."},401)
        request.state.subject=subject
        account=await run_in_threadpool(lookup,subject)
        request.state.namespace=account["namespace"] if account else None
        request.state.business=account["business"] if account else None
        if not account and path!="/api/account":
            return JSONResponse({"detail":"Complete your business profile first."},403)
        if request.method not in ("GET","HEAD") and request.headers.get("x-voiceledger")!="1":
            return JSONResponse({"detail":"Invalid request."},403)
        if int(request.headers.get("content-length","0"))>27_000_000:
            return JSONResponse({"detail":"File too large."},413)
    response=await call_next(request)
    response.headers["X-Frame-Options"]="DENY"
    response.headers["Referrer-Policy"]="no-referrer"
    response.headers["X-Content-Type-Options"]="nosniff"
    response.headers["Cache-Control"]="no-store" if path.startswith("/api") else "no-cache"
    return response

@app.get("/ready")
def ready():
    return {"status":"ok"}

@app.get("/api/account")
def account(request:Request):
    return {"business":request.state.business}

class Business(BaseModel):
    name:str=Field(min_length=1,max_length=90)
    claim:str=Field(default="",max_length=160)

@app.post("/api/account")
def setup(request:Request,body:Business):
    return enroll(request.state.subject,body.name,body.claim)

app.mount("/api",api)
app.mount("/",StaticFiles(directory=Path(os.getenv("STATIC_DIR","static")),html=True),name="web")
