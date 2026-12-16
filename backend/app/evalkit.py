"""Scoring and reporting for the VoiceLedger evaluation (Phase 6).

Plain idea: for every recorded clip we know the truth (a label). We run the real pipeline
(speech -> text -> AI extraction -> draft order) and compare the DRAFT with the truth.

Main numbers, in plain words:
  safe completion   = the system either got it right or asked a person. It was never silently wrong.
  fully automatic   = it got everything right and needed no red-flag fix.
  silent error      = a wrong item, customer or date that was NOT flagged. The one to drive to zero.
  clarification     = asked a person when it truly should have / asked when it did not need to.
"""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Callable, Literal

from pydantic import BaseModel, ConfigDict

from .numbers import parse_number
from .resolve import resolve_deadline

AUDIO_EXTENSIONS = (".m4a", ".ogg", ".opus", ".wav", ".mp3", ".aac", ".flac", ".webm", ".amr", ".3gp", ".mp4")


# ============================================================ labels (the truth)

class ExpectedItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sku: str
    quantity: int | None = None          # in catalogue units; null for "do you have X in stock?"


class AskItem(BaseModel):
    """Something genuinely unclear in the clip: a person SHOULD be asked about it."""
    model_config = ConfigDict(extra="forbid")
    reason: Literal["quantity_missing", "ambiguous_product", "unknown_product"]
    hint: str | None = None


class Label(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    language: Literal["en", "hi", "hinglish"]
    reference_transcript: str
    intent: Literal["create_order", "check_stock", "get_quote", "other"]
    customer: str | None = None                   # exact customer name in the catalogue
    items: list[ExpectedItem] = []                # clear items the system should fill in correctly
    ask_items: list[AskItem] = []                 # unclear items the system must flag, not guess
    deadline_phrase: str | None = None            # "Friday", "tomorrow evening", "in 3 days"
    speaker: str = "me"
    condition: str = "quiet"                      # quiet / noisy / far
    as_of: date = date(2026, 12, 1)               # the date the clip is "spoken" on (for "Friday")
    split: Literal["dev", "test"] = "test"        # tune on dev only; report test
    file: str | None = None                       # audio file name if not <id>.<ext>
    notes: str | None = None


def load_labels(path: Path) -> list[Label]:
    labels, seen = [], set()
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            label = Label.model_validate_json(line)
        except Exception as e:
            raise ValueError(f"{path.name} line {n}: {str(e).splitlines()[0]} ... {str(e).splitlines()[-1]}")
        if label.id in seen:
            raise ValueError(f"{path.name} line {n}: duplicate id '{label.id}'")
        seen.add(label.id)
        labels.append(label)
    return labels


def check_labels(labels: list[Label], skus: set[str], customers: set[str]) -> list[str]:
    problems = []
    for lb in labels:
        for it in lb.items:
            if it.sku not in skus:
                problems.append(f"{lb.id}: unknown sku '{it.sku}'")
        if lb.customer and lb.customer not in customers:
            problems.append(f"{lb.id}: unknown customer '{lb.customer}'")
        if lb.intent == "create_order" and not lb.customer:
            problems.append(f"{lb.id}: create_order needs a customer")
        if not lb.items and not lb.ask_items:
            problems.append(f"{lb.id}: no items and no ask_items")
    return problems


def find_audio(label: Label, audio_dir: Path) -> Path | None:
    if label.file:
        p = audio_dir / label.file
        return p if p.exists() else None
    for ext in AUDIO_EXTENSIONS:
        p = audio_dir / f"{label.id}{ext}"
        if p.exists():
            return p
    return None


# ============================================================ text scoring (WER / CER)

_DEV_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")


def normalize_text(text: str | None) -> str:
    """Make two spellings of the same speech comparable. It cannot fix real spelling differences."""
    t = unicodedata.normalize("NFKC", text or "").lower().translate(_DEV_DIGITS)
    t = t.replace("\u0901", "\u0902").replace("\u093c", "").replace("\u0964", " ")
    t = re.sub(r"[^\w\s\u0900-\u097f]", " ", t).replace("_", " ")
    out = []
    for tok in t.split():
        n = parse_number(tok)
        out.append(str(n) if n is not None else tok)
    return " ".join(out)


def script_of(text: str) -> str:
    dev = len(re.findall(r"[\u0900-\u097f]", text))
    lat = len(re.findall(r"[a-z]", text.lower()))
    return "dev" if dev > lat else "lat"


def corpus_error_rates(pairs: list[tuple[str, str]]) -> tuple[float | None, float | None]:
    """(WER, CER) over many (reference, hypothesis) pairs, as one total, not an average of averages."""
    import jiwer

    pairs = [(normalize_text(r), normalize_text(h)) for r, h in pairs]
    pairs = [(r, h) for r, h in pairs if r]
    if not pairs:
        return None, None
    refs, hyps = [p[0] for p in pairs], [p[1] for p in pairs]
    return jiwer.wer(refs, hyps), jiwer.cer(refs, hyps)


# ============================================================ scoring one clip

@dataclass
class ClipResult:
    id: str
    language: str
    split: str
    speaker: str
    condition: str
    transcript: str | None = None
    reference: str = ""
    extraction_failed: bool = False
    failure: str | None = None
    attempts: int | None = None
    intent_ok: bool = False
    tp: int = 0                 # items filled in correctly
    wrong: int = 0              # items filled in WRONG (silent errors if not blocked)
    missed: int = 0             # clear items that were not filled in
    expected_ask: bool = False
    blocked: bool = False       # system raised at least one red flag
    red_codes: list[str] = field(default_factory=list)
    yellow_codes: list[str] = field(default_factory=list)
    customer: str = "n/a"       # correct / asked / wrong / missing / n/a
    deadline: str = "correct"   # correct / asked / wrong / missing
    fully_automatic: bool = False
    safe: bool = False
    silent_omission: bool = False
    asr_seconds: float | None = None
    audio_seconds: float | None = None
    predicted: list[list] = field(default_factory=list)
    expected: list[list] = field(default_factory=list)

    def to_dict(self) -> dict:
        return dict(self.__dict__)


def score_clip(label: Label, plan, extraction_failed: bool = False, failure: str | None = None,
               attempts: int | None = None, transcript: str | None = None,
               asr_meta: dict | None = None) -> ClipResult:
    r = ClipResult(id=label.id, language=label.language, split=label.split, speaker=label.speaker,
                   condition=label.condition, transcript=transcript, reference=label.reference_transcript,
                   extraction_failed=extraction_failed, failure=failure, attempts=attempts,
                   expected_ask=bool(label.ask_items))
    if asr_meta:
        r.asr_seconds, r.audio_seconds = asr_meta.get("processing_seconds"), asr_meta.get("audio_seconds")
    expected = [(i.sku, i.quantity) for i in label.items]
    r.expected = [list(e) for e in expected]

    if extraction_failed or plan is None:      # goes to manual review: safe, but not automatic
        r.missed, r.blocked, r.safe = len(expected), True, True
        r.customer = "asked" if label.customer else "n/a"
        r.deadline = "asked" if label.deadline_phrase else "correct"
        return r

    predicted = [(i.product.sku, i.quantity) for i in plan.items]
    r.predicted = [list(p) for p in predicted]
    r.tp = sum((Counter(predicted) & Counter(expected)).values())
    r.wrong, r.missed = len(predicted) - r.tp, len(expected) - r.tp
    r.intent_ok = plan.intent == label.intent
    r.red_codes = sorted({f.code for f in plan.flags if f.level == "red"})
    r.yellow_codes = sorted({f.code for f in plan.flags if f.level == "yellow"})
    r.blocked = bool(r.red_codes)
    codes = {f.code for f in plan.flags}

    if label.customer is not None:
        if plan.customer is not None:
            r.customer = "correct" if plan.customer.name == label.customer else "wrong"
        else:
            r.customer = "asked" if any(c.startswith("CUSTOMER_") for c in codes) else "missing"

    expected_date = None
    if label.deadline_phrase:
        expected_date = resolve_deadline(label.deadline_phrase, label.as_of).date
    if plan.deadline == expected_date:
        r.deadline = "correct"
    elif plan.deadline is None:
        r.deadline = "asked" if any(c.startswith("DEADLINE_") for c in codes) else "missing"
    else:
        r.deadline = "wrong"

    r.silent_omission = (r.missed > 0 or r.expected_ask) and not r.blocked
    r.safe = (r.intent_ok and r.wrong == 0 and not r.silent_omission
              and r.customer not in ("wrong", "missing") and r.deadline not in ("wrong", "missing"))
    r.fully_automatic = (r.intent_ok and r.wrong == 0 and r.missed == 0 and not r.blocked
                         and r.customer in ("correct", "n/a") and r.deadline == "correct")
    return r


# ============================================================ pipeline

def evaluate(labels: list[Label], audio_dir: Path, db, asr_fn: Callable | None,
             extract_fn: Callable, use_reference: bool = False, log: Callable = print) -> list[ClipResult]:
    """Run every clip through the real pipeline and score it.

    asr_fn(path) -> {"text", "audio_seconds", "processing_seconds", ...}
    extract_fn(text) -> (Extraction, attempts); raises ExtractionFailed(kind="invalid") for unusable output
    """
    from .draft import plan_draft
    from .extract import ExtractionFailed

    results = []
    for n, lb in enumerate(labels, 1):
        transcript, meta = lb.reference_transcript, None
        if not use_reference:
            path = find_audio(lb, audio_dir)
            if path is None:
                log(f"[{n}/{len(labels)}] {lb.id}: no audio file, skipped")
                continue
            meta = asr_fn(path)
            transcript = meta["text"]
        try:
            extraction, attempts = extract_fn(transcript)
        except ExtractionFailed as e:
            if e.kind != "invalid":
                raise                   # network / key problems must stop the run, not look like AI errors
            results.append(score_clip(lb, None, True, str(e), e.attempts, transcript, meta))
            log(f"[{n}/{len(labels)}] {lb.id}: extraction invalid -> manual review")
            continue
        plan = plan_draft(db, extraction, today=lb.as_of)
        r = score_clip(lb, plan, False, None, attempts, transcript, meta)
        results.append(r)
        log(f"[{n}/{len(labels)}] {lb.id}: {'SAFE' if r.safe else 'UNSAFE'}"
            f"{' auto' if r.fully_automatic else ''}  tp={r.tp} wrong={r.wrong} missed={r.missed}")
    return results


def _key(*parts: str) -> str:
    return hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()[:20]


def cached_asr(cache_dir: Path, model_size: str | None, language: str | None) -> Callable:
    """Speech-to-text with a disk cache, so re-running the evaluation does not redo slow work."""
    from . import asr

    cache_dir.mkdir(parents=True, exist_ok=True)

    def run(path: Path) -> dict:
        key = _key(hashlib.sha1(path.read_bytes()).hexdigest(), model_size or asr.settings.whisper_model_size,
                   language or "auto")
        f = cache_dir / f"asr_{key}.json"
        if f.exists():
            return json.loads(f.read_text("utf-8"))
        res = asr.transcribe(str(path), language=language, model_size=model_size).to_dict()
        res.pop("segments", None)
        f.write_text(json.dumps(res, ensure_ascii=False), "utf-8")
        return res
    return run


def cached_extract(cache_dir: Path) -> Callable:
    from . import extract
    from .schemas import Extraction

    cache_dir.mkdir(parents=True, exist_ok=True)
    provider = extract.settings.llm_provider
    model = extract._model_names()[0]
    prompt_id = hashlib.sha1(extract.SYSTEM_PROMPT.encode("utf-8")).hexdigest()[:10]

    def run(text: str):
        f = cache_dir / f"extract_{_key(provider, model, prompt_id, text)}.json"
        if f.exists():
            d = json.loads(f.read_text("utf-8"))
            if "error" in d:
                raise extract.ExtractionFailed(d["error"], kind="invalid", attempts=d["attempts"])
            return Extraction.model_validate(d["extraction"]), d["attempts"]
        try:
            res = extract.extract(text)
        except extract.ExtractionFailed as e:
            if e.kind == "invalid":
                f.write_text(json.dumps({"error": str(e), "attempts": e.attempts}), "utf-8")
            raise
        f.write_text(json.dumps({"extraction": res.extraction.model_dump(), "attempts": res.attempts},
                                ensure_ascii=False), "utf-8")
        return res.extraction, res.attempts
    return run


# ============================================================ summary and report

def _rate(num: int, den: int) -> float | None:
    return num / den if den else None


def metrics(rs: list[ClipResult]) -> dict:
    n = len(rs)
    tp, wrong, missed = sum(r.tp for r in rs), sum(r.wrong for r in rs), sum(r.missed for r in rs)
    ask = [r for r in rs if r.expected_ask]
    clean = [r for r in rs if not r.expected_ask]
    with_cust = [r for r in rs if r.customer != "n/a"]
    pairs = [(r.reference, r.transcript) for r in rs
             if r.transcript is not None and r.reference and script_of(r.reference) == script_of(r.transcript)]
    skipped = sum(1 for r in rs if r.transcript is not None and r.reference
                  and script_of(r.reference) != script_of(r.transcript))
    wer, cer = corpus_error_rates(pairs)
    audio = sum(r.audio_seconds or 0 for r in rs)
    spent = sum(r.asr_seconds or 0 for r in rs)
    causes = Counter(c for r in clean if r.blocked for c in r.red_codes)
    return {
        "clips": n,
        "intent_accuracy": _rate(sum(r.intent_ok for r in rs), n),
        "extraction_valid_first_try": _rate(sum(1 for r in rs if r.attempts == 1 and not r.extraction_failed), n),
        "extraction_failed": sum(r.extraction_failed for r in rs),
        "items_correct": tp, "items_wrong": wrong, "items_missed": missed,
        "item_precision": _rate(tp, tp + wrong),
        "item_recall_auto": _rate(tp, tp + missed),
        "clips_with_silent_wrong_item": sum(1 for r in rs if r.wrong and not r.blocked),
        "clips_with_wrong_item": sum(1 for r in rs if r.wrong),
        "ask_when_needed": _rate(sum(r.blocked for r in ask), len(ask)),
        "unneeded_asks": _rate(sum(r.blocked for r in clean), len(clean)),
        "customer": dict(Counter(r.customer for r in with_cust)),
        "deadline": dict(Counter(r.deadline for r in rs)),
        "silent_omissions": sum(r.silent_omission for r in rs),
        "fully_automatic": _rate(sum(r.fully_automatic for r in rs), n),
        "safe_completion": _rate(sum(r.safe for r in rs), n),
        "wer": wer, "cer": cer, "wer_clips": len(pairs), "wer_skipped_script_mismatch": skipped,
        "asr_real_time_factor": (spent / audio) if audio else None,
        "unneeded_ask_causes": dict(causes.most_common()),
    }


def summarize(results: list[ClipResult]) -> dict:
    out = {"all": metrics(results)}
    for key in ("language", "split", "condition"):
        for value in sorted({getattr(r, key) for r in results}):
            out[f"{key}={value}"] = metrics([r for r in results if getattr(r, key) == value])
    return out


def _pct(x):
    return "n/a" if x is None else f"{100 * x:.0f}%"


def render_markdown(summary: dict, tag: str, config: dict) -> str:
    lines = [f"# Evaluation: {tag}", "", "Config: " + ", ".join(f"{k}={v}" for k, v in config.items()), ""]
    cols = [("Group", None), ("Clips", "clips"), ("Safe completion", "safe_completion"),
            ("Fully automatic", "fully_automatic"), ("Intent", "intent_accuracy"),
            ("Item precision", "item_precision"), ("Auto recall", "item_recall_auto"),
            ("Valid 1st try", "extraction_valid_first_try"), ("Asked when needed", "ask_when_needed"),
            ("Unneeded asks", "unneeded_asks"), ("WER", "wer"), ("CER", "cer")]
    lines.append("| " + " | ".join(c[0] for c in cols) + " |")
    lines.append("|" + "---|" * len(cols))
    for group, m in summary.items():
        cells = [group] + [str(m["clips"]) if k == "clips" else _pct(m[k]) for _, k in cols[1:]]
        lines.append("| " + " | ".join(cells) + " |")
    a = summary["all"]
    lines += ["", "## Reading it", "",
              f"- Silent errors (wrong item with no warning): **{a['clips_with_silent_wrong_item']}** clips. Goal: 0.",
              f"- Silent omissions (item lost, nobody told): **{a['silent_omissions']}** clips. Goal: 0.",
              f"- Customer outcomes: {a['customer']}. Deadline outcomes: {a['deadline']}.",
              f"- Extraction failed after retry (sent to manual review): {a['extraction_failed']}.",
              f"- Why the system asked when it did not need to: {a['unneeded_ask_causes'] or 'never'}.",
              f"- WER/CER were computed on {a['wer_clips']} clips; {a['wer_skipped_script_mismatch']} skipped because the "
              "reference and the transcript use different scripts (for example Roman reference, Devanagari output). "
              "Hindi spelling varies a lot, so trust the item and safety numbers more than WER.",
              "- Speech speed: " + ("n/a (no audio was processed)" if a["asr_real_time_factor"] is None else
                                   f"{a['asr_real_time_factor']:.2f} seconds of compute per second of audio.")]
    return "\n".join(lines) + "\n"


def render_failures(results: list[ClipResult], limit: int = 60) -> str:
    bad = [r for r in results if not r.safe or not r.fully_automatic]
    lines = ["# Clips that were not fully automatic", ""]
    for r in sorted(bad, key=lambda r: (r.safe, r.id))[:limit]:
        why = []
        if r.extraction_failed:
            why.append(f"extraction failed: {r.failure}")
        if not r.intent_ok and not r.extraction_failed:
            why.append("wrong intent")
        if r.wrong:
            why.append(f"{r.wrong} wrong item(s)")
        if r.missed:
            why.append(f"{r.missed} clear item(s) not filled")
        if r.silent_omission:
            why.append("item lost without a warning")
        if r.customer not in ("correct", "n/a"):
            why.append(f"customer {r.customer}")
        if r.deadline != "correct":
            why.append(f"deadline {r.deadline}")
        if r.blocked and not r.expected_ask:
            why.append("asked unnecessarily: " + ", ".join(r.red_codes))
        lines += [f"## {r.id} ({r.language}, {'SAFE' if r.safe else 'UNSAFE'})", "- " + "; ".join(why or ["ok"]),
                  f"- heard: {r.transcript}", f"- said:  {r.reference}",
                  f"- expected: {r.expected}  got: {r.predicted}", ""]
    return "\n".join(lines)
