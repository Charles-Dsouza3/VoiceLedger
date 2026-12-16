"""Make the recording scripts AND their answer keys (labels) together, so they can never disagree.

Run from the project folder:   python eval/make_scripts.py
It writes (next to this file):
  labels.jsonl            the answer key, one line per clip (120 clips: 40 English, 40 Hindi, 40 Hinglish)
  RECORDING_SCRIPT.md     what to read out loud, clip by clip
  ideal_extractions.jsonl what a perfect AI would extract from each script (used by a test)
Same seed = same scripts. Change SEED only if you want a different set.
"""
import json
import random
from pathlib import Path

SEED = 7
LANGS = ("en", "hinglish", "hi")

# (sku, unit class, English name, Hinglish name, Hindi name)
PRODUCTS = [
    ("RICE-BAS-5", "bag", "basmati rice", "basmati chawal", "बासमती चावल"),
    ("ATTA-10", "bag", "atta", "atta", "आटा"),
    ("SUGAR-1", "pkt", "sugar", "cheeni", "चीनी"),
    ("DAL-TOOR-1", "pkt", "toor dal", "toor dal", "तूर दाल"),
    ("DAL-MOONG-1", "pkt", "moong dal", "moong dal", "मूंग दाल"),
    ("SALT-1", "pkt", "salt", "namak", "नमक"),
    ("TEA-500", "pkt", "tea powder", "chai patti", "चाय पत्ती"),
    ("BISC-GLU", "box", "glucose biscuits", "glucose biscuit", "ग्लूकोज़ बिस्कुट"),
    ("NOODLE-12", "pack", "instant noodles", "noodles", "नूडल्स"),
    ("SOAP-DET-1", "pkt", "detergent powder", "detergent", "डिटर्जेंट"),
    ("TOOTH-100", "pcs", "toothpaste", "toothpaste", "टूथपेस्ट"),
    ("NOTE-BOOK", "pcs", "notebooks", "notebook", "नोटबुक"),
    ("PAPER-A4", "ream", "A4 paper", "A4 paper", "A4 पेपर"),
    ("BULB-9W", "pcs", "LED bulbs", "LED bulb", "LED बल्ब"),
    ("WATER-20L", "jar", "water", "paani", "पानी"),
    ("OIL-MUS-1", "btl", "mustard oil", "sarson ka tel", "सरसों का तेल"),
    ("GHEE-1", "btl", "ghee", "ghee", "घी"),
    ("DISH-500", "btl", "dishwash liquid", "dishwash", "डिशवॉश"),
]
UNITS = {  # spoken unit words: (English, Hinglish, Hindi)
    "bag": ("bags", "bori", "बोरी"), "pkt": ("packets", "packet", "पैकेट"), "box": ("boxes", "peti", "पेटी"),
    "btl": ("bottles", "bottle", "बोतल"), "pcs": ("pieces", "piece", "नग"), "ream": ("reams", "rim", "रिम"),
    "jar": ("jars", "jar", "जार"), "pack": ("packs", "pack", "पैक"),
}
NUMS = {  # number: (English word, Hinglish word, Hindi word)
    1: ("one", "ek", "एक"), 2: ("two", "do", "दो"), 3: ("three", "teen", "तीन"), 4: ("four", "chaar", "चार"),
    5: ("five", "paanch", "पांच"), 6: ("six", "chhe", "छह"), 8: ("eight", "aath", "आठ"),
    10: ("ten", "das", "दस"), 12: ("twelve", "barah", "बारह"), 15: ("fifteen", "pandrah", "पंद्रह"),
    20: ("twenty", "bees", "बीस"), 25: ("twenty five", "pachchis", "पच्चीस"), 30: ("thirty", "tees", "तीस"),
    40: ("forty", "chalis", "चालीस"), 50: ("fifty", "pachas", "पचास"),
}
ORDER_QTYS = [2, 3, 4, 5, 6, 8, 10, 12, 15, 20, 25, 30, 40, 50]
CUSTOMERS = [  # exact catalogue name, English, Hinglish, Hindi
    ("ABC Traders", "ABC Traders", "ABC Traders", "ए बी सी ट्रेडर्स"),
    ("Sharma General Store", "Sharma General Store", "Sharma general store", "शर्मा जनरल स्टोर"),
    ("Patel Wholesale", "Patel Wholesale", "Patel wholesale", "पटेल होलसेल"),
    ("Gupta Kirana", "Gupta Kirana", "Gupta kirana", "गुप्ता किराना"),
    ("Mehta Stationers", "Mehta Stationers", "Mehta stationers", "मेहता स्टेशनर्स"),
]
DEADLINES = [  # truth phrase, English, Hinglish, Hindi
    ("Friday", "by Friday", "Shukrawar tak", "शुक्रवार तक"),
    ("tomorrow", "by tomorrow", "kal tak", "कल तक"),
    ("tomorrow evening", "by tomorrow evening", "kal shaam tak", "कल शाम तक"),
    ("day after tomorrow", "by the day after tomorrow", "parso tak", "परसों तक"),
    ("Monday", "by Monday", "somwar tak", "सोमवार तक"),
    ("in 3 days", "in three days", "teen din ke andar", "तीन दिन के अंदर"),
]
GENERIC = {  # a lone generic word that fits several products -> must be flagged
    "en": [("oil", "oil", "btl"), ("rice", "rice", "bag"), ("dal", "dal", "pkt")],
    "hinglish": [("tel", "tel", "btl"), ("chawal", "chawal", "bag"), ("dal", "dal", "pkt"), ("sabun", "sabun", "pcs")],
    "hi": [("तेल", "tel", "btl"), ("चावल", "chawal", "bag"), ("दाल", "dal", "pkt"), ("साबुन", "sabun", "pcs")],
}
UNKNOWN = {  # not in the catalogue -> must be flagged
    "en": [("paneer", "paneer"), ("cheese", "cheese"), ("chocolate biscuit", "chocolate biscuit")],
    "hinglish": [("paneer", "paneer"), ("cheese", "cheese"), ("chocolate biscuit", "chocolate biscuit")],
    "hi": [("पनीर", "paneer"), ("चीज़", "cheese"), ("चॉकलेट बिस्कुट", "chocolate biscuit")],
}
OPENINGS = {
    "en": ["Hello, this is {cust}. I need {items}. Please deliver {dl}.",
           "Hi, {cust} here. Send me {items}. I need it {dl}.",
           "{cust} speaking. Please send {items}, {dl}."],
    "hinglish": ["Bhai, {cust} se bol raha hoon. {items} bhej do. {dl} chahiye.",
                 "Namaste, {cust} se baat kar raha hoon. {items} chahiye, {dl}.",
                 "{cust} se bol rahe hain, {items} bhijwa dijiye, {dl}."],
    "hi": ["नमस्ते, मैं {cust} से बोल रहा हूँ। मुझे {items} चाहिए। {dl} भिजवा दीजिए।",
           "भैया, {cust} से बात कर रहा हूँ। {items} भेज दो, {dl}।",
           "{cust} की तरफ से बोल रहा हूँ, {items} चाहिए, {dl}।"],
}
QUOTE = {"en": "Hello, what will be the price for {qty} {unit} of {p}?",
         "hinglish": "Bhai, {p} ke {qty} {unit} ka rate kya padega?",
         "hi": "भैया, {p} के {qty} {unit} का रेट क्या पड़ेगा?"}
STOCK = {"en": "Do you have {p} in stock?", "hinglish": "{p} ka stock hai kya?", "hi": "{p} का स्टॉक है क्या?"}
SOME = {"en": "some", "hinglish": "kuch", "hi": "कुछ"}
DOZEN = {"en": "dozen", "hinglish": "dozen", "hi": "दर्जन"}
KILO = {"en": "kg", "hinglish": "kilo", "hi": "किलो"}
AND = {"en": " and ", "hinglish": " aur ", "hi": " और "}
CASES = (["order"] * 22 + ["missing_qty"] * 4 + ["ambiguous"] * 4 + ["unknown"] * 3 + ["dozen"] * 2
         + ["kg"] * 2 + ["quote"] * 2 + ["stock"])
IDX = {"en": 0, "hinglish": 1, "hi": 2}


def build_rows(seed: int = SEED) -> list[dict]:
    rng = random.Random(seed)
    rows = []
    for lang in LANGS:
        k = IDX[lang]
        cases = CASES[:]
        rng.shuffle(cases)
        for n, case in enumerate(cases, 1):
            rows.append(_make(rng, lang, k, n, case))
    return rows


def _num(rng, lang, k, n):
    if lang == "en" and rng.random() < 0.5:
        return str(n)
    return NUMS[n][k]


def _unit(cls, k):
    return UNITS[cls][k]


def _join(lang, parts):
    return parts[0] if len(parts) == 1 else (", ".join(parts[:-1]) + AND[lang] + parts[-1])


def _item_phrase(lang, qty_text, unit, pname):
    return f"{qty_text} {unit} of {pname}" if lang == "en" else f"{qty_text} {unit} {pname}"


def _make(rng, lang, k, n, case) -> dict:
    cust = rng.choice(CUSTOMERS)
    dl = rng.choice(DEADLINES)
    items, asks, spoken, ideal_items = [], [], [], []

    def clear_item(prod, qty=None, dozen=False, kg=False):
        sku, cls, en, hg, hi = prod
        pname = (en, hg, hi)[k]
        roman = en if lang == "en" else hg
        if dozen:
            d = rng.choice([1, 2, 3])
            qt = _num(rng, lang, k, d)
            spoken.append(f"{qt} {DOZEN[lang]} {pname}")
            items.append({"sku": sku, "quantity": d * 12})
            ideal_items.append((pname, roman, d, qt, DOZEN[lang]))
        elif kg:
            if sku == "SUGAR-1":
                kgq = rng.choice([5, 10, 15, 20, 25, 30, 40, 50])
                qty_packs = kgq
            else:
                kgq = rng.choice([10, 15, 20, 25, 30])
                qty_packs = kgq // 5
            qt = _num(rng, lang, k, kgq)
            spoken.append(f"{qt} {KILO[lang]} {pname}" if lang != "en" else f"{qt} {KILO[lang]} of {pname}")
            items.append({"sku": sku, "quantity": qty_packs})
            ideal_items.append((pname, roman, kgq, qt, KILO[lang]))
        else:
            q = qty if qty is not None else rng.choice(ORDER_QTYS)
            qt = _num(rng, lang, k, q)
            u = _unit(cls, k)
            spoken.append(_item_phrase(lang, qt, u, pname))
            items.append({"sku": sku, "quantity": q})
            ideal_items.append((pname, roman, q, qt, u))

    def pick(count, exclude=()):
        pool = [p for p in PRODUCTS if p[0] not in exclude]
        return rng.sample(pool, count)

    intent = "create_order"
    if case == "order":
        for p in pick(rng.choice([1, 2, 2, 3])):
            clear_item(p)
    elif case == "missing_qty":
        ps = pick(rng.choice([2, 3]))
        for p in ps[:-1]:
            clear_item(p)
        sku, cls, en, hg, hi = ps[-1]
        pname = (en, hg, hi)[k]
        spoken.append(f"{SOME[lang]} {pname}")
        asks.append({"reason": "quantity_missing", "hint": en})
        ideal_items.append((pname, en if lang == "en" else hg, None, None, None))
    elif case == "ambiguous":
        word, roman, cls = rng.choice(GENERIC[lang])
        q = rng.choice(ORDER_QTYS)
        qt = _num(rng, lang, k, q)
        spoken.append(_item_phrase(lang, qt, _unit(cls, k), word))
        asks.append({"reason": "ambiguous_product", "hint": roman})
        ideal_items.append((word, roman, q, qt, _unit(cls, k)))
        for p in pick(rng.choice([1, 2])):
            clear_item(p)
    elif case == "unknown":
        word, roman = rng.choice(UNKNOWN[lang])
        q = rng.choice(ORDER_QTYS)
        qt = _num(rng, lang, k, q)
        spoken.append(_item_phrase(lang, qt, _unit("pcs", k), word))
        asks.append({"reason": "unknown_product", "hint": roman})
        ideal_items.append((word, roman, q, qt, _unit("pcs", k)))
        for p in pick(rng.choice([1, 2])):
            clear_item(p)
    elif case == "dozen":
        clear_item(rng.choice([p for p in PRODUCTS if p[0] in ("NOTE-BOOK", "TOOTH-100")]), dozen=True)
        if rng.random() < 0.5:
            clear_item(pick(1, exclude=("NOTE-BOOK", "TOOTH-100"))[0])
    elif case == "kg":
        clear_item(rng.choice([p for p in PRODUCTS if p[0] in ("SUGAR-1", "RICE-BAS-5")]), kg=True)
        if rng.random() < 0.5:
            clear_item(pick(1, exclude=("SUGAR-1", "RICE-BAS-5"))[0])
    elif case in ("quote", "stock"):
        intent = "get_quote" if case == "quote" else "check_stock"
        p = rng.choice(PRODUCTS)
        sku, cls, en, hg, hi = p
        pname = (en, hg, hi)[k]
        roman = en if lang == "en" else hg
        if case == "quote":
            q = rng.choice(ORDER_QTYS)
            qt = _num(rng, lang, k, q)
            u = _unit(cls, k)
            script = QUOTE[lang].format(qty=qt, unit=u, p=pname)
            items.append({"sku": sku, "quantity": q})
            ideal_items.append((pname, roman, q, qt, u))
        else:
            script = STOCK[lang].format(p=pname)
            items.append({"sku": sku, "quantity": None})
            ideal_items.append((pname, roman, None, None, None))

    customer = deadline = None
    if intent == "create_order":
        customer = cust[0]
        deadline = dl[0]
        script = rng.choice(OPENINGS[lang]).format(
            cust=cust[1 + k], items=_join(lang, spoken), dl=dl[1 + k])

    cid = f"{lang}_{n:03d}"
    label = {
        "id": cid, "language": lang, "reference_transcript": script, "intent": intent,
        "customer": customer, "items": items, "ask_items": asks, "deadline_phrase": deadline,
        "speaker": "me", "condition": "quiet" if n <= 24 else ("noisy" if n <= 32 else "far"),
        "as_of": "2026-12-01", "split": "dev" if n % 4 == 1 else "test",
    }
    ideal = {
        "intent": intent,
        "customer_text": cust[1 + k] if customer else None,
        "customer_roman": cust[2 if lang != "en" else 1] if customer else None,
        "items": [{"product_text": pt, "product_roman": pr, "quantity": q, "quantity_text": qtxt,
                   "unit": u, "size_text": None} for pt, pr, q, qtxt, u in ideal_items],
        "deadline_text": dl[1 + k] if deadline else None,
        "deadline_english": deadline,
    }
    return {"label": label, "ideal": ideal}


def write_files(folder: Path) -> list[dict]:
    rows = build_rows()
    (folder / "labels.jsonl").write_text(
        "\n".join(json.dumps(r["label"], ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
    (folder / "ideal_extractions.jsonl").write_text(
        "\n".join(json.dumps({"id": r["label"]["id"], "extraction": r["ideal"]}, ensure_ascii=False)
                  for r in rows) + "\n", encoding="utf-8")
    lines = [
        "# Recording script", "",
        "Read each line out loud and save it as `eval/audio/<id>.m4a` (for example `en_001.m4a`).", "",
        "How to record:", "- Use your phone's voice recorder. 10 to 20 seconds per clip.",
        "- Speak like a real caller, not like a robot. Small pauses and fillers (\"haan\", \"achha\") are fine.",
        "- For about a third of the clips, do NOT read the sentence word for word: look at it, then say it in your own words.",
        "- Clips numbered 25 to 32 in each language: record with background noise (fan, TV, street).",
        "- Clips numbered 33 to 40: hold the phone at arm's length.",
        "- Ask 2 or 3 friends or family to record some clips (with their permission), then run `set-meta`.",
        "- If you say a line wrongly, record it again. The answer key assumes the exact words below.", "",
    ]
    for lang, title in (("en", "English"), ("hi", "Hindi"), ("hinglish", "Hinglish")):
        lines += [f"## {title}", ""]
        for r in rows:
            lb = r["label"]
            if lb["language"] == lang:
                lines.append(f"- **{lb['id']}** ({lb['condition']}, {lb['split']}): {lb['reference_transcript']}")
        lines.append("")
    (folder / "RECORDING_SCRIPT.md").write_text("\n".join(lines), encoding="utf-8")
    return rows


if __name__ == "__main__":
    folder = Path(__file__).resolve().parent
    rows = write_files(folder)
    print(f"Wrote {len(rows)} scripts to {folder}")
