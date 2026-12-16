import json
from argparse import Namespace
from datetime import date
from types import SimpleNamespace

import pytest

from app import evalkit, run_eval
from app.draft import plan_draft
from app.evalkit import Label
from app.extract import ExtractionFailed
from app.schemas import Extraction

AS_OF = date(2026, 12, 1)


def label(**kw):
    base = dict(id="t_001", language="en", reference_transcript="x", intent="create_order",
                customer="ABC Traders", items=[{"sku": "SUGAR-1", "quantity": 10}], ask_items=[],
                deadline_phrase="Friday", as_of="2026-12-01")
    base.update(kw)
    return Label.model_validate(base)


def extraction(items=None, customer="ABC Traders", deadline="Friday", intent="create_order"):
    return Extraction.model_validate({
        "intent": intent, "customer_text": customer, "customer_roman": customer,
        "items": items if items is not None else [
            {"product_text": "sugar", "product_roman": "sugar", "quantity": 10, "quantity_text": "10",
             "unit": "packets", "size_text": None}],
        "deadline_text": deadline, "deadline_english": deadline})


def score(db, lb, ex):
    return evalkit.score_clip(lb, plan_draft(db, ex, AS_OF), attempts=1, transcript="t")


# ------------------------------------------------------------------- labels

def test_load_labels_and_errors(tmp_path):
    good = label().model_dump_json()
    f = tmp_path / "l.jsonl"
    f.write_text(good + "\n", "utf-8")
    assert evalkit.load_labels(f)[0].id == "t_001"
    f.write_text(good + "\n" + good + "\n", "utf-8")
    with pytest.raises(ValueError, match="duplicate id"):
        evalkit.load_labels(f)
    f.write_text(json.dumps({**json.loads(good), "typo_field": 1}) + "\n", "utf-8")
    with pytest.raises(ValueError, match="line 1"):
        evalkit.load_labels(f)


def test_check_labels_catches_mistakes():
    bad = [label(id="a", items=[{"sku": "NOPE", "quantity": 1}]), label(id="b", customer="Nobody"),
           label(id="c", customer=None), label(id="d", items=[], ask_items=[])]
    problems = evalkit.check_labels(bad, {"SUGAR-1"}, {"ABC Traders"})
    assert len(problems) == 4


def test_find_audio(tmp_path):
    (tmp_path / "t_001.ogg").write_bytes(b"x")
    (tmp_path / "other.m4a").write_bytes(b"x")
    assert evalkit.find_audio(label(), tmp_path).name == "t_001.ogg"
    assert evalkit.find_audio(label(file="other.m4a"), tmp_path).name == "other.m4a"
    assert evalkit.find_audio(label(id="missing"), tmp_path) is None


# ------------------------------------------------------------- text scoring

def test_normalize_text():
    assert evalkit.normalize_text("बीस, दस!") == "20 10"
    assert evalkit.normalize_text("Twenty bags.") == "20 bags"
    assert evalkit.normalize_text("२५") == "25"
    assert evalkit.normalize_text("नमस्ते।") == evalkit.normalize_text("नमस्ते")
    assert evalkit.normalize_text(None) == ""


def test_error_rates():
    assert evalkit.corpus_error_rates([("a b c d", "a b c d")]) == (0.0, 0.0)
    wer, cer = evalkit.corpus_error_rates([("one two three four", "one two three five"), ("x", "x")])
    assert wer == pytest.approx(1 / 5) and cer is not None
    assert evalkit.corpus_error_rates([("", "anything")]) == (None, None)


def test_script_of():
    assert evalkit.script_of("नमस्ते भाई") == "dev" and evalkit.script_of("namaste bhai") == "lat"


# ----------------------------------------------------------- scoring a clip

def test_perfect_clip(db):
    r = score(db, label(), extraction())
    assert (r.tp, r.wrong, r.missed) == (1, 0, 0)
    assert r.safe and r.fully_automatic and r.customer == "correct" and r.deadline == "correct"


def test_silent_wrong_item_is_unsafe(db):
    wrong = extraction([{"product_text": "salt", "product_roman": "salt", "quantity": 10, "quantity_text": "10",
                         "unit": "packets", "size_text": None}])
    r = score(db, label(), wrong)
    assert r.wrong == 1 and r.missed == 1 and not r.safe and not r.fully_automatic


def test_wrong_quantity_is_a_wrong_item(db):
    r = score(db, label(), extraction([{"product_text": "sugar", "product_roman": "sugar", "quantity": 12,
                                        "quantity_text": "12", "unit": "packets", "size_text": None}]))
    assert r.wrong == 1 and not r.safe


def test_asking_when_unclear_is_safe_but_not_automatic(db):
    lb = label(items=[{"sku": "SUGAR-1", "quantity": 10}], ask_items=[{"reason": "ambiguous_product", "hint": "oil"}])
    ex = extraction([
        {"product_text": "sugar", "product_roman": "sugar", "quantity": 10, "quantity_text": "10", "unit": "packets", "size_text": None},
        {"product_text": "oil", "product_roman": "oil", "quantity": 2, "quantity_text": "2", "unit": "bottles", "size_text": None}])
    r = score(db, lb, ex)
    assert r.blocked and r.safe and not r.fully_automatic and r.tp == 1 and r.wrong == 0


def test_silently_losing_an_unclear_item_is_unsafe(db):
    lb = label(ask_items=[{"reason": "quantity_missing", "hint": "oil"}])
    r = score(db, lb, extraction())        # the AI dropped "some oil" altogether: nobody is told
    assert r.silent_omission and not r.safe


def test_unneeded_ask_is_counted_but_not_unsafe(db):
    lb = label(customer="Patel Wholesale")
    r = score(db, lb, extraction(customer="Patel Hol Sel"))     # garbled name: system asks
    assert r.customer == "asked" and r.blocked and r.safe and not r.fully_automatic


def test_wrong_customer_and_wrong_deadline_are_unsafe(db):
    assert score(db, label(customer="Gupta Kirana"), extraction(customer="ABC Traders")).customer == "wrong"
    r = score(db, label(), extraction(deadline="Monday"))
    assert r.deadline == "wrong" and not r.safe
    r = score(db, label(deadline_phrase=None), extraction(deadline=None))
    assert r.deadline == "asked" or r.deadline == "correct"


def test_failed_extraction_goes_to_manual_review(db):
    r = evalkit.score_clip(label(), None, extraction_failed=True, failure="bad json", attempts=2)
    assert r.safe and not r.fully_automatic and r.missed == 1 and r.blocked


def test_wrong_intent(db):
    lb = label(intent="check_stock", customer=None, items=[{"sku": "SUGAR-1", "quantity": None}], deadline_phrase=None)
    assert not score(db, lb, extraction()).intent_ok


# ---------------------------------------------------------- summary & report

def test_metrics_and_report(db):
    good = score(db, label(id="a"), extraction())
    bad = score(db, label(id="b"), extraction([{"product_text": "salt", "product_roman": "salt", "quantity": 10,
                                                "quantity_text": "10", "unit": "packets", "size_text": None}]))
    bad.language = "hi"
    m = evalkit.metrics([good, bad])
    assert m["clips"] == 2 and m["safe_completion"] == 0.5 and m["fully_automatic"] == 0.5
    assert m["item_precision"] == 0.5 and m["item_recall_auto"] == 0.5
    assert m["clips_with_silent_wrong_item"] == 1
    summary = evalkit.summarize([good, bad])
    assert {"all", "language=en", "language=hi", "split=test"} <= set(summary)
    md = evalkit.render_markdown(summary, "demo", {"ai": "x"})
    assert "Safe completion" in md and "Silent errors" in md and "language=hi" in md
    fails = evalkit.render_failures([good, bad])
    assert "## b" in fails and "## a" not in fails


def test_wer_skips_mismatched_scripts():
    r = evalkit.ClipResult(id="a", language="hinglish", split="dev", speaker="me", condition="quiet",
                           transcript="नमस्ते भाई", reference="namaste bhai")
    m = evalkit.metrics([r])
    assert m["wer"] is None and m["wer_skipped_script_mismatch"] == 1


# ------------------------------------------------------------------ pipeline

def fake_extract(text):
    return extraction(), 1


def test_evaluate_with_fake_speech(db, tmp_path):
    (tmp_path / "t_001.m4a").write_bytes(b"audio")
    labels = [label(), label(id="t_002")]          # second has no audio file
    res = evalkit.evaluate(labels, tmp_path, db, lambda p: {"text": "heard", "audio_seconds": 4, "processing_seconds": 2},
                           fake_extract, log=lambda *_: None)
    assert [r.id for r in res] == ["t_001"] and res[0].safe and res[0].transcript == "heard"
    assert evalkit.metrics(res)["asr_real_time_factor"] == 0.5


def test_evaluate_with_reference_transcripts_needs_no_audio(db, tmp_path):
    res = evalkit.evaluate([label(reference_transcript="ten packets sugar")], tmp_path, db, None, fake_extract,
                           use_reference=True, log=lambda *_: None)
    assert res[0].transcript == "ten packets sugar" and res[0].safe


def test_invalid_extraction_is_scored_and_api_errors_stop_the_run(db, tmp_path):
    def invalid(_):
        raise ExtractionFailed("bad", kind="invalid", attempts=2)

    res = evalkit.evaluate([label()], tmp_path, db, None, invalid, use_reference=True, log=lambda *_: None)
    assert res[0].extraction_failed and res[0].safe

    def down(_):
        raise ExtractionFailed("503", kind="api", attempts=1)

    with pytest.raises(ExtractionFailed):
        evalkit.evaluate([label()], tmp_path, db, None, down, use_reference=True, log=lambda *_: None)


def test_extraction_cache(tmp_path, monkeypatch):
    from app import extract

    calls = []

    def fake(text):
        calls.append(text)
        return extract.ExtractionResult(extraction(), attempts=1, model="m")

    monkeypatch.setattr(extract, "extract", fake)
    run = evalkit.cached_extract(tmp_path)
    run("same text"), run("same text"), run("other text")
    assert calls == ["same text", "other text"]


def test_extraction_cache_does_not_keep_api_errors(tmp_path, monkeypatch):
    from app import extract

    state = {"n": 0}

    def flaky(text):
        state["n"] += 1
        if state["n"] == 1:
            raise extract.ExtractionFailed("503", kind="api", attempts=1)
        return extract.ExtractionResult(extraction(), attempts=1, model="m")

    monkeypatch.setattr(extract, "extract", flaky)
    run = evalkit.cached_extract(tmp_path)
    with pytest.raises(extract.ExtractionFailed):
        run("t")
    assert run("t")[1] == 1            # second try really calls again


def test_speech_cache(tmp_path, monkeypatch):
    from app import asr

    audio = tmp_path / "a.m4a"
    audio.write_bytes(b"123")
    calls = []

    def fake(path, language=None, model_size=None):
        calls.append(path)
        return SimpleNamespace(to_dict=lambda: {"text": "hi", "segments": [1], "audio_seconds": 1.0, "processing_seconds": 1.0})

    monkeypatch.setattr(asr, "transcribe", fake)
    run = evalkit.cached_asr(tmp_path / "cache", "small", None)
    a, b = run(audio), run(audio)
    assert a == b and len(calls) == 1 and "segments" not in a


# ----------------------------------------------------------------------- CLI

def test_check_and_set_meta_and_compare(tmp_path, capsys):
    labels = tmp_path / "labels.jsonl"
    labels.write_text(label().model_dump_json() + "\n" + label(id="t_002").model_dump_json() + "\n", "utf-8")
    assert run_eval.cmd_check(Namespace(labels=str(labels))) == 0
    assert "2 labels, 0 with audio" in capsys.readouterr().out

    assert run_eval.cmd_set_meta(Namespace(labels=str(labels), ids="t_002", prefix=None,
                                           updates=["speaker=priya", "condition=noisy"])) == 0
    rows = {lb.id: lb for lb in evalkit.load_labels(labels)}
    assert rows["t_002"].speaker == "priya" and rows["t_001"].speaker == "me"
    with pytest.raises(SystemExit):
        run_eval.cmd_set_meta(Namespace(labels=str(labels), ids="t_001", prefix=None, updates=["nonsense=1"]))

    for tag in ("a", "b"):
        d = tmp_path / "results" / tag
        d.mkdir(parents=True)
        (d / "summary.json").write_text(json.dumps({
            "config": {"speech": "whisper small", "ai": "x"},
            "summary": {"all": evalkit.metrics([evalkit.ClipResult(id="1", language="en", split="dev", speaker="m",
                                                                    condition="quiet", safe=True)])}}), "utf-8")
    assert run_eval.cmd_compare(Namespace(tags=["a", "b"], results_dir=str(tmp_path / "results"))) == 0
    assert "| a |" in capsys.readouterr().out
