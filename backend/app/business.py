"""Bind a verified Neon identity to its own PostgreSQL schema."""
import hashlib
import os
import secrets
from uuid import UUID
import jwt
from fastapi import HTTPException, Request
from sqlalchemy import text
from sqlalchemy.orm import Session
from .db import Base, engine
from .seed import seed

AUTH="https://ep-morning-sunset-bijm7jwf.neonauth.c-5.ap-southeast-1.aws.neon.tech/neondb/auth"
keys=jwt.PyJWKClient(AUTH+"/.well-known/jwks.json",timeout=8)

def identity(token):
    if not token or len(token)>8192:
        raise ValueError()
    key=keys.get_signing_key_from_jwt(token)
    payload=jwt.decode(token,key.key,algorithms=["EdDSA"],options={
        "require":["sub","exp","iat","iss"],"verify_aud":False})
    if payload["iss"].rstrip("/") not in (AUTH, AUTH.split("/neondb")[0]):
        raise ValueError()
    if payload.get("is_anonymous") or payload.get("role") in ("anon","anonymous"):
        raise ValueError()
    return str(UUID(payload["sub"]))

def init_accounts():
    with engine.begin() as conn:
        conn.execute(text("""CREATE TABLE IF NOT EXISTS public.vl_accounts (
          subject uuid primary key, business varchar(90) not null,
          namespace varchar(48) not null unique)"""))

def lookup(subject):
    with engine.connect() as conn:
        return conn.execute(text("SELECT business,namespace FROM public.vl_accounts WHERE subject=:id"),
                            {"id":subject}).mappings().first()

def enroll(subject,name,claim):
    if not name.strip():
        raise HTTPException(422,"Enter your business name.")
    schema="vl_"+UUID(subject).hex
    if claim:
        if not secrets.compare_digest(hashlib.sha256(claim.encode()).hexdigest(),os.getenv("OWNER_SHA256","")):
            raise HTTPException(403,"Incorrect previous owner password.")
        schema="public"
    with engine.begin() as conn:
        result=conn.execute(text("""INSERT INTO public.vl_accounts(subject,business,namespace)
          VALUES(:id,:name,:schema) ON CONFLICT DO NOTHING RETURNING namespace"""),
          {"id":subject,"name":name.strip(),"schema":schema})
        if result.scalar_one_or_none() is None:
            raise HTTPException(409,"Account already linked. Refresh and sign in again.")
        if schema!="public":
            conn.execute(text(f'CREATE SCHEMA "{schema}"'))
            tenant=conn.execution_options(schema_translate_map={None:schema})
            Base.metadata.create_all(tenant,checkfirst=False)
            with Session(tenant) as db:
                seed(db)
    return {"business":name.strip()}

def business_db(request:Request):
    namespace=request.state.namespace
    if not namespace:
        raise HTTPException(403,"Finish business setup first.")
    with Session(engine.execution_options(schema_translate_map={None:namespace}),
                 autoflush=False,expire_on_commit=False) as session:
        yield session
