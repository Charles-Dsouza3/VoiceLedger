import importlib.util
import json
from pathlib import Path

import pytest
from sqlalchemy import select

from app import evalkit
from app.draft import plan_draft
from app.models import Customer, Product
from app.schemas import Extraction

EVAL = Path(__file__).resolve().parents[2] / "eval"
spec = importlib.util.spec_from_file_location("make_scripts", EVAL / "make_scripts.py")
make_scripts = importlib.util.module_from_spec(spec)
spec.loader.exec_module(make_scripts)


@pytest.fixture(scope="module")
def rows():
    return make_scripts.build_rows()


def test_shape_and_balance(rows):
    labels = [evalkit.Label.model_validate(r["label"]) for r in rows]
    assert len(labels) == 120 and len({lb.id for lb in labels}) == 120
    for lang in ("en", "hi", "hinglish"):
        group = [lb for lb in labels if lb.language == lang]
        assert len(group) == 40
        assert sum(1 for lb in group if lb.ask_items) == 11          # 4 missing + 4 ambiguous + 3 unknown
        assert sum(1 for lb in group if lb.split == "dev") == 10
        assert {lb.intent for lb in group} == {"create_order", "get_quote", "check_stock"}


def test_generation_is_deterministic_and_shipped_files_are_in_sync(rows):
    assert make_scripts.build_rows() == rows
    shipped = [json.loads(x) for x in (EVAL / "labels.jsonl").read_text("utf-8").splitlines()]
    assert shipped == [r["label"] for r in rows]


def test_labels_match_the_catalogue_and_stock(db, rows):
    labels = [evalkit.Label.model_validate(r["label"]) for r in rows]
    skus = set(db.scalars(select(Product.sku)))
    assert evalkit.check_labels(labels, skus, set(db.scalars(select(Customer.name)))) == []
    stock = {p.sku: p.stock for p in db.scalars(select(Product))}
    assert all(it.quantity is None or it.quantity <= stock[it.sku] for lb in labels for it in lb.items)


def test_a_perfect_ai_gets_every_script_right(db, rows):
    """If extraction were perfect, the rules and catalogue must handle all 120 scripts safely.
    So any later failure in the real evaluation is speech or AI, not a gap in the aliases."""
    problems = []
    for r in rows:
        lb = evalkit.Label.model_validate(r["label"])
        plan = plan_draft(db, Extraction.model_validate(r["ideal"]), today=lb.as_of)
        res = evalkit.score_clip(lb, plan, attempts=1, transcript=lb.reference_transcript)
        if not res.safe or res.wrong:
            problems.append((lb.id, "unsafe", res.red_codes))
        if lb.ask_items and not res.blocked:
            problems.append((lb.id, "should have asked", res.predicted))
        if not lb.ask_items and not res.fully_automatic:
            problems.append((lb.id, "not automatic", res.red_codes, res.predicted, res.expected))
    assert problems == []


def test_existing_five_labels_are_valid(db):
    labels = evalkit.load_labels(EVAL / "labels_existing5.jsonl")
    assert len(labels) == 5
    assert evalkit.check_labels(labels, set(db.scalars(select(Product.sku))),
                                set(db.scalars(select(Customer.name)))) == []
