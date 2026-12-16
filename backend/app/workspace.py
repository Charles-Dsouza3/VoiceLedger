import re
from typing import TypedDict
from fastapi import APIRouter, Depends, HTTPException, UploadFile
from sqlalchemy.orm import Session
from pydantic import BaseModel, Field
from langgraph.graph import StateGraph, START, END
from .db import get_db
from .models import Customer, Product, Task, AudioJob
from .schemas import Extraction, SpokenItem
from .numbers import parse_number
from .draft import plan_draft, save_draft, order_view
from .extract import extract, ExtractionFailed
from .documents import read_document, discrepancies
from .flags import Flag

router = APIRouter()

@router.get("/customers")
def customers(db:Session=Depends(get_db)):
    return [dict(id=c.id,name=c.name) for c in db.query(Customer).order_by(Customer.name)]

@router.get("/tasks")
def tasks(db:Session=Depends(get_db)):
    return db.query(Task).order_by(Task.id.desc()).all()

@router.post("/tasks/{task_id}/complete")
def complete(task_id:int,db:Session=Depends(get_db)):
    task=db.get(Task,task_id)
    if not task:
        raise HTTPException(404,"Unknown task")
    task.status="done"
    db.commit()
    return task

@router.post("/documents")
def document(file:UploadFile):
    return {"text":read_document(file.file.read(8000001),file.filename or "")}

class Request(BaseModel):
    transcript:str=Field(min_length=1,max_length=5000)
    document:str=Field(default="",max_length=30000)
    cloud:bool=False
    job_id:int|None=None

def local_parse(db,text):
    names={n.lower() for p in db.query(Product) for n in [p.name,p.sku,*p.aliases]}
    hindi={"चीनी":"sugar","चावल":"rice","आटा":"atta","नमक":"salt","बासमती चावल":"basmati rice","तूर दाल":"toor dal"}
    hindi.update({"बासमती":"basmati rice","शक्कर":"sugar","तेल":"oil","साबुन":"sabun",
                  "बिस्कुट":"biscuits","अरहर दाल":"toor dal","मूंग दाल":"moong dal",
                  "तुअर दाल":"toor dal","तुर दाल":"toor dal","दाल":"dal",
                  "glucose biscuits":"glucose biscuit","parle-g biscuit":"parle g"})
    names.update(hindi)
    units="dozen|boxes|box|bori|peti|bags?|packets?|पैकेट|पैकेट्स|बोरी|बैग|पेटी|दर्जन|kg|किलो"
    pattern=r"(?<!\w)(?:"+"|".join(map(re.escape,sorted(names,key=len,reverse=True)))+r")(?!\w)"
    lines=[]
    end=0
    for m in re.finditer(pattern,text.lower()):
        prefix=text[end:m.start()]
        end=m.end()
        tokens=re.findall(r"[^\s,;:.]+",prefix)
        while tokens and re.fullmatch(units+"|of|units?|pcs",tokens[-1],re.I):
            tokens.pop()
        q=None
        for n in (2,1):
            words=" ".join(tokens[-n:])
            q=parse_number(words)
            if q and q<=100000:
                break
            q=None
        unit=re.search(r"("+units+r")\s*(?:of\s*)?$",prefix,re.I)
        if not q:
            suffix=re.match(r"\s*[,;:]?\s*(?:qty|quantity|x)\s*[:=]?\s*(\d{1,5})\b",text[end:],re.I)
            if suffix:
                words=suffix[1]
                q=int(words) or None
                end+=suffix.end()
        lines.append(SpokenItem(product_text=m[0],product_roman=hindi.get(m[0]),quantity=q,quantity_text=words if q else None,unit=unit[1] if unit else None))
    customer=next((c.name for c in db.query(Customer) if any(re.search(r"(?<!\w)"+re.escape(n)+r"(?!\w)",text,re.I) for n in [c.name,*c.aliases])),None)
    days={"कल":"tomorrow","kal":"tomorrow","आज":"today","aaj":"today","सोमवार":"Monday","मंगलवार":"Tuesday","बुधवार":"Wednesday","गुरुवार":"Thursday","शुक्रवार":"Friday","शनिवार":"Saturday","रविवार":"Sunday"}
    day=re.search(r"today|tomorrow|(?:mon|tues|wednes|thurs|fri|satur|sun)day|"+"|".join(days),text,re.I)
    intent="check_stock" if re.search("stock|available|स्टॉक",text,re.I) else "get_quote" if re.search("quote|price|cost|भाव|कीमत",text,re.I) else "create_order" if lines else "other"
    if re.search(r"रेट|कीमत|भाव|\brate\b|price|quote",text,re.I):
        intent="get_quote"
    return Extraction(intent=intent,items=lines,customer_text=customer,deadline_text=day[0] if day else None,deadline_english=days.get(day[0].lower(),day[0]) if day else None)

class State(TypedDict,total=False):
    db:Session
    body:Request
    extraction:Extraction
    result:dict

def interpret(s):
    b=s["body"]
    try:
        return {"extraction":extract(b.transcript).extraction if b.cloud else local_parse(s["db"],b.transcript)}
    except ExtractionFailed as e:
        raise HTTPException(502,"Model unavailable or response invalid. Check provider configuration or use local mode.") from e

def process(s):
    db,b,x=s["db"],s["body"],s["extraction"]
    plan=plan_draft(db,x)
    if x.intent!="create_order":
        return {"result":dict(intent=x.intent,products=[dict(name=i.product.name,stock=i.product.stock,unit=i.product.unit,price=i.product.price_paise) for i in plan.items],totals=plan.totals.to_dict(),flags=[f.to_dict() for f in plan.flags])}
    job=db.get(AudioJob,b.job_id) if b.job_id else AudioJob(filename="Typed request")
    if not job or job.status=="drafted":
        raise HTTPException(409,"Recording unavailable or already drafted")
    job.status="drafted"
    job.raw_extraction={"extraction":x.model_dump(),"document":b.document,"reviewed_text":b.transcript}
    job.transcript=job.transcript or b.transcript
    db.add(job)
    db.flush()
    if not b.cloud:
        plan.flags.append(Flag("yellow","LOCAL","Local matching can miss items and units. Compare every line with the original request."))
    return {"result":order_view(db,save_draft(db,plan,job.id))}

graph=StateGraph(State)
graph.add_node("interpret",interpret)
graph.add_node("draft",process)
graph.add_node("lookup",process)
graph.add_edge(START,"interpret")
graph.add_conditional_edges("interpret",lambda s:"draft" if s["extraction"].intent=="create_order" else "lookup",["draft","lookup"])
for node in ("draft","lookup"):
    graph.add_edge(node,END)
agent=graph.compile()

@router.post("/assistant")
def assistant(body:Request,db:Session=Depends(get_db)):
    return agent.invoke({"body":body,"db":db})["result"]
