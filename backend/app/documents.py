from functools import lru_cache
import re
import pymupdf as pdf
from fastapi import HTTPException

@lru_cache(maxsize=1)
def reader():
    from rapidocr_onnxruntime import RapidOCR
    return RapidOCR()

def read_document(data, filename):
    if len(data) > 8_000_000:
        raise HTTPException(413, "Document limit is 8 MB")
    ext = filename.lower().split(".")[-1]
    if ext not in ("txt","csv","pdf","png","jpg","jpeg"):
        raise HTTPException(400,"Choose PDF, PNG, JPEG, CSV or plain text")
    try:
        if ext in ("txt","csv"):
            text = data.decode("utf-8-sig")
        else:
            with pdf.open(stream=data, filetype=ext) as doc:
                if len(doc)>8 or doc.needs_pass:
                    raise ValueError()
                pages = []
                for page in doc:
                    content = page.get_text(sort=True).strip()
                    if not content:
                        scale = min(2, 1800/max(page.rect.width,page.rect.height))
                        rows,_ = reader()(page.get_pixmap(matrix=pdf.Matrix(scale,scale)).tobytes("png"))
                        content = " ".join(row[1] for row in rows or [])
                    pages.append(content)
                text = "\n".join(pages)
        if not text.strip() or len(text)>30000:
            raise ValueError()
        return text.strip()
    except Exception:
        raise HTTPException(422,"Cannot read document. Use up to 8 unlocked pages or 30,000 characters.")

def discrepancies(text, items):
    """Require explicit quantity evidence, never assume a price or pack weight is a count."""
    out = []
    for item in items:
        product = item.product
        names = sorted([product.name, product.sku, *product.aliases],key=len,reverse=True)
        pattern = r"(?<!\w)(?:"+"|".join(map(re.escape,names))+r")(?!\w)"
        found = list(re.finditer(pattern,text,re.I))
        counts = set()
        for m in found:
            after = text[m.end():].split("\n")[0]
            before = text[:m.start()].split("\n")[-1]
            match = re.match(r"[\s,:;|-]*(?:qty|quantity|x)\s*[:=]?\s*(\d+)(?![\w.])",after,re.I) or re.search(r"(\d+)\s+(?:(?:bags?|packets?|units?|pcs)\s+(?:of\s+)?)?$",before,re.I)
            if match:
                counts.add(int(match[1]))
        if counts != {item.quantity}:
            why = "missing" if not found else "quantity unclear" if not counts else "document shows "+str(sorted(counts))
            out.append(f"{product.name} — {why}, draft shows {item.quantity}")
    return out
