import os
from typing import TypedDict
from fastapi import APIRouter, Depends, HTTPException, UploadFile, Header
from .cloud import cloud_extract, GroqFailure
import logging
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

from .recognition import local_parse

class State(TypedDict,total=False):
    key:str
    db:Session
    body:Request
    extraction:Extraction
    result:dict

def interpret(s):
    b=s["body"]
    try:
        if b.cloud and (s.get("key") or os.getenv("GROQ_API_KEY")):
            result=cloud_extract(b.transcript,s["key"] or os.environ["GROQ_API_KEY"])
            logging.getLogger("uvicorn.error").info("Groq extraction validated model=%s credential=%s",
                result.model,"session" if s["key"] else "server")
            return {"extraction":result.extraction}
        return {"extraction":extract(b.transcript).extraction if b.cloud else local_parse(s["db"],b.transcript)}
    except GroqFailure as e:
        raise HTTPException(502,str(e)) from None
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
def assistant(body:Request,db:Session=Depends(get_db),x_groq_key:str|None=Header(None,max_length=256)):
    return agent.invoke({"body":body,"db":db,"key":x_groq_key if isinstance(x_groq_key,str) else ""})["result"]



