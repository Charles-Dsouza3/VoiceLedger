"""Single operator, loopback-only demo."""
import os
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "sqlite:///" + str(Path(__file__).resolve().parents[1] / "local.db"))
os.environ.setdefault("ALLOWED_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000")
from .db import Base, engine, SessionLocal
from .main import app
from .models import Product
from .seed import seed

if engine.dialect.name == "sqlite":
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        if not db.query(Product).first():
            seed(db)
