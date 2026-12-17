from types import SimpleNamespace
from uuid import uuid4
import time
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app import business
from app.db import Base
from app.models import Product
from app.seed import seed

def test_token(monkeypatch):
    private = Ed25519PrivateKey.generate()
    monkeypatch.setattr(business.keys,"get_signing_key_from_jwt",lambda token: SimpleNamespace(key=private.public_key()))
    now=int(time.time())
    claims=dict(iss=business.AUTH,sub=str(uuid4()),iat=now,exp=now+100)
    def sign(**overrides):
        return jwt.encode({**claims,**overrides},private,algorithm="EdDSA")
    assert business.identity(sign()) == claims["sub"]
    for token in [sign(iss="other"),sign(exp=now-1),sign(role="anon"),sign(sub="invalid"),"basic"]:
        with pytest.raises((ValueError,jwt.PyJWTError)):
            business.identity(token)

def test_schema_isolation():
    engine=create_engine("sqlite://")
    with engine.begin() as conn:
        for schema in ["a","b"]:
            conn.exec_driver_sql(f"ATTACH DATABASE ':memory:' AS {schema}")
            tenant=conn.execution_options(schema_translate_map={None:schema})
            Base.metadata.create_all(tenant,checkfirst=False)
            with Session(tenant) as db:
                seed(db)
                item=db.query(Product).filter_by(sku="SUGAR-1").one()
                assert item.stock==800
                item.stock=1
                db.commit()

def test_legacy_password_required(monkeypatch):
    monkeypatch.setenv("OWNER_SHA256","x"*64)
    with pytest.raises(business.HTTPException) as error:
        business.enroll(str(uuid4()),"Test","incorrect")
    assert error.value.status_code==403
