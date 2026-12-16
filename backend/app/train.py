"""Fit a categorical phrase translation model on the dev partition only."""
from collections import Counter, defaultdict
from pathlib import Path
import json

MODEL = Path(__file__).with_name("phrases.json")

def fit(labels, annotations):
    allowed={r["id"] for r in labels if r["split"]=="dev"}
    counts={k:defaultdict(Counter) for k in ("customer","product","deadline")}
    for row in annotations:
        if row["id"] not in allowed:
            continue
        x=row["extraction"]
        for key, obj, target in [("customer",x,"customer_roman"),("deadline",x,"deadline_english"),
                                  *(("product",i,"product_roman") for i in x["items"])]:
            phrase=obj.get(key+"_text")
            if phrase and obj.get(target):
                counts[key][phrase.lower()][obj[target].lower()]+=1
    # Abstain on conflicting phrases rather than force one catalogue match.
    return {key:{phrase:v.most_common(1)[0][0] for phrase,v in table.items() if len(v)==1}
            for key,table in counts.items()}

if __name__=="__main__":
    def rows(name):
        return map(json.loads,(MODEL.parents[2]/"eval"/name).read_text(encoding="utf8").splitlines())
    MODEL.write_text(json.dumps(fit(rows("labels.jsonl"),rows("ideal_extractions.jsonl")),
                                ensure_ascii=False,indent=2,sort_keys=True),encoding="utf8")
