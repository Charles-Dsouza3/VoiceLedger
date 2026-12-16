"""Single-owner web deployment. Never expose app.main directly to the Internet."""
import base64
import hashlib
import os
import secrets
from pathlib import Path
from fastapi import FastAPI, Request
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from .db import SessionLocal
from .main import app as api
from .models import Product
from .seed import seed

digest=os.environ["OWNER_SHA256"]
if len(digest)!=64:
    raise RuntimeError("Set OWNER_SHA256")
app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None)

@app.middleware("http")
async def protect(request:Request,call_next):
    if request.url.path!="/ready":
        auth=request.headers.get("authorization","")
        try:
            scheme,token=auth.split(" ",1)
            user,password=base64.b64decode(token,validate=True).split(b":",1)
            valid=(scheme.lower()=="basic" and user==b"owner" and
                   secrets.compare_digest(hashlib.sha256(password).hexdigest(),digest))
        except ValueError:
            valid=False
        if not valid:
            return Response(status_code=401,headers={"WWW-Authenticate":'Basic realm="VoiceLedger"'})
        if request.method not in ("GET","HEAD"):
            origin=request.headers.get("origin")
            if origin and origin!="https://"+request.headers.get("host",""):
                return Response(status_code=403)
            if request.headers.get("x-voiceledger")!="1":
                return Response(status_code=403)
        if int(request.headers.get("content-length","0"))>27_000_000:
            return Response(status_code=413)
    response=await call_next(request)
    response.headers["X-Frame-Options"]="DENY"
    response.headers["Referrer-Policy"]="no-referrer"
    response.headers["X-Content-Type-Options"]="nosniff"
    if request.url.path.startswith("/api"):
        response.headers["Cache-Control"]="no-store"
    return response

@app.get("/ready")
def ready():
    return {"status":"ok"}

with SessionLocal() as db:
    if os.getenv("DEMO_CATALOGUE")=="1" and db.query(Product).first() is None:
        seed(db)
app.mount("/api",api)
app.mount("/",StaticFiles(directory=Path(os.getenv("STATIC_DIR","static")),html=True),name="web")
