"""Multilingual phrase decoding with quantities grounded in the surrounding words."""
import json
import re
from .train import MODEL
from .units import _UNIT_CLASS
from .numbers import parse_number
from .schemas import Extraction, SpokenItem
from .models import Product, Customer

phrases=json.loads(MODEL.read_text(encoding="utf8"))
terms={
 "चीनी":"sugar","शक्कर":"sugar","आटा":"atta","चावल":"rice","बासमती चावल":"basmati rice",
 "बासमती":"basmati rice","नमक":"salt","तूर दाल":"toor dal","तूर डाल":"toor dal","तुअर दाल":"toor dal",
 "अरहर दाल":"toor dal","मूंग दाल":"moong dal","दाल":"dal","तेल":"oil","साबुन":"sabun",
 "साबून":"sabun","पारले जी":"parle g","पारलेजी बिस्कित":"parle g","पारले जी बिस्कुट":"parle g",
 "parle-g biscuit":"parle g","parle g biscuit":"parle g","glucose biscuits":"glucose biscuit",
 "बिस्कुट":"biscuit","घी":"ghee","चाय पत्ती":"tea powder","हल्दी":"haldi","जीरा":"jeera",
 "पेन":"pen","कॉपी":"notebook","मैगी":"maggi","काफी":"coffee","कॉफी":"coffee",
 "नूडल्स":"noodles","टूथपेस्ट":"toothpaste","शैम्पू":"shampoo","शैंपू":"shampoo",
 "लाल मिर्च":"lal mirch","डिटर्जेंट":"detergent","पानी जार":"water jar",
 "ए फोर पेपर":"a4 paper","चना दाल":"chana dal","बेसन":"besan","मैदा":"maida",
 **phrases["product"]}
buyers={"पटेल होल सेल":"patel wholesale","पटेल होलसेल":"patel wholesale",
        "शर्मा स्टोर":"sharma store","शर्मा जनरल स्टोर":"sharma general store",
        "गुप्ता किराना":"gupta kirana","एबीसी ट्रेडर्स":"abc traders","मेहता स्टेशनर्स":"mehta stationers",
        **phrases["customer"]}
dates={"कल":"tomorrow","kal":"tomorrow","आज":"today","aaj":"today","परसों":"day after tomorrow",
       "parso":"day after tomorrow","सोमवार":"Monday","मंगलवार":"Tuesday","बुधवार":"Wednesday",
       "गुरुवार":"Thursday","शुक्रवार":"Friday","शनिवार":"Saturday","रविवार":"Sunday",
       **phrases["deadline"]}
dates.update({s:s for s in "today|tomorrow|monday|tuesday|wednesday|thursday|friday|saturday|sunday|day after tomorrow|in three days".split("|")})
units=set(_UNIT_CLASS)|{"units","unit","पैकेट्स"}

def pattern(words):
    # Python word boundaries alone split Hindi vowel marks inside a word.
    boundary=r"[\w\u0900-\u0963]"
    return re.compile("(?<!"+boundary+")(?:"+"|".join(map(re.escape,sorted(words,key=len,reverse=True)))+")(?!"+boundary+")")

def quantity(prefix):
    tokens=re.findall(r"[\w\u0900-\u0963]+",prefix)
    if tokens and tokens[-1]=="of":
        tokens.pop()
    unit=tokens.pop() if tokens and tokens[-1] in units else None
    if not tokens:
        return None,None,unit
    words=tokens[-1]
    if len(tokens)>1 and tokens[-2] in ("twenty","thirty","forty","fifty","sixty","seventy","eighty","ninety") and (parse_number(words) or 100)<10:
        words=tokens[-2]+" "+words
    n=parse_number(words) if len(words)<16 else None
    return (n if n and n<=100000 else None),words,unit

def local_parse(db,text):
    text=text.lower()
    names={n.lower() for p in db.query(Product) for n in [p.name,p.sku,*p.aliases]}
    customers={n.lower():c.name for c in db.query(Customer) for n in [c.name,*c.aliases]}
    c=pattern(set(customers)|set(buyers)).search(text)
    d=pattern(dates).search(text)
    items=[]
    end=0
    matches=list(pattern(names|set(terms)).finditer(text))
    for j,m in enumerate(matches):
        q,words,unit=quantity(text[end:m.start()])
        end=m.end()
        if not q:
            suffix=re.match(r"\s*[,;:]?\s*(?:qty|quantity|x)\s*[:=]?\s*(\d{1,5})\b",text[end:],re.I)
            if suffix:
                words=suffix[1]
                q=int(words) or None
                end+=suffix.end()
            elif len(matches)==1:
                # A single-item quote may specify the count after the product.
                trailing=re.search(r"([\w\u0900-\u0963]+)\s+(bags?|boxes|packets?|बैग|बोरी|पैकेट|पेटी)(?!\w)",text[end:])
                if trailing:
                    q,words,unit=quantity(trailing[0])
        items.append(SpokenItem(product_text=m[0],product_roman=terms.get(m[0]),quantity=q,
                                quantity_text=words if q else None,unit=unit))
    intent="create_order" if items else "other"
    if re.search("stock|available|स्टॉक|उपलब्ध|माल है",text):
        intent="check_stock"
    if re.search(r"रेट|कीमत|भाव|\brate\b|price|quote|cost|daam|दाम",text):
        intent="get_quote"
    return Extraction(intent=intent,items=items,customer_text=c[0] if c else None,
                      customer_roman=customers.get(buyers.get(c[0],c[0]),buyers.get(c[0])) if c else None,
                      deadline_text=d[0] if d else None,deadline_english=dates[d[0]] if d else None)
