from __future__ import annotations
import csv, hashlib, io, json, os, sqlite3, zipfile
from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from uuid import uuid4
from fastapi import FastAPI, Depends, Header, HTTPException, UploadFile, File
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

DATA=Path(os.getenv("OFFICE_DATA_DIR","./office-data")).resolve()
DB=Path(os.getenv("OFFICE_DB_PATH",str(DATA/"office.sqlite3"))).resolve()
DOCS=DATA/"documents"; BACKUPS=DATA/"backups"
for p in (DATA,DOCS,BACKUPS): p.mkdir(parents=True,exist_ok=True)
TOKEN=os.getenv("OFFICE_API_TOKEN","")
app=FastAPI(title="Knetterman's Office API",version="0.1.0")
def db():
 c=sqlite3.connect(DB,timeout=30,isolation_level=None); c.row_factory=sqlite3.Row
 c.execute("PRAGMA foreign_keys=ON"); c.execute("PRAGMA busy_timeout=30000"); c.execute("PRAGMA journal_mode=WAL")
 return c
def auth(authorization:str|None=Header(default=None)):
 if TOKEN and authorization!=f"Bearer {TOKEN}": raise HTTPException(401,"Invalid bearer token")
def ts(): return datetime.now(timezone.utc).isoformat()
def cents(v): return int((Decimal(str(v))*100).quantize(Decimal("1"),rounding=ROUND_HALF_UP))
def init():
 c=db(); c.executescript("""
 CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT NOT NULL);
 CREATE TABLE IF NOT EXISTS customers(id TEXT PRIMARY KEY,name TEXT NOT NULL,email TEXT,phone TEXT,address TEXT,postal_code TEXT,city TEXT,notes TEXT,created_at TEXT NOT NULL);
 CREATE TABLE IF NOT EXISTS vehicles(id TEXT PRIMARY KEY,customer_id TEXT NOT NULL REFERENCES customers(id),make TEXT,model TEXT,registration TEXT,frame_number TEXT,engine_number TEXT,mileage INTEGER,notes TEXT,created_at TEXT NOT NULL);
 CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,customer_id TEXT NOT NULL REFERENCES customers(id),vehicle_id TEXT REFERENCES vehicles(id),title TEXT NOT NULL,description TEXT,status TEXT NOT NULL,opened_on TEXT NOT NULL,closed_on TEXT);
 CREATE TABLE IF NOT EXISTS expenses(id TEXT PRIMARY KEY,supplier TEXT,description TEXT NOT NULL,category TEXT NOT NULL,expense_date TEXT NOT NULL,net_cents INTEGER NOT NULL,vat_cents INTEGER NOT NULL,gross_cents INTEGER NOT NULL,payment_method TEXT,document_id TEXT,notes TEXT,created_at TEXT NOT NULL);
 CREATE TABLE IF NOT EXISTS invoices(id TEXT PRIMARY KEY,customer_id TEXT NOT NULL REFERENCES customers(id),job_id TEXT REFERENCES jobs(id),status TEXT NOT NULL,number TEXT UNIQUE,issue_date TEXT,due_date TEXT,service_date TEXT,net_cents INTEGER NOT NULL,vat_cents INTEGER NOT NULL,gross_cents INTEGER NOT NULL,notes TEXT,created_at TEXT NOT NULL,issued_at TEXT);
 CREATE TABLE IF NOT EXISTS invoice_lines(id TEXT PRIMARY KEY,invoice_id TEXT NOT NULL REFERENCES invoices(id),description TEXT NOT NULL,quantity TEXT NOT NULL,unit_price_cents INTEGER NOT NULL,vat_rate TEXT NOT NULL,net_cents INTEGER NOT NULL,vat_cents INTEGER NOT NULL);
 CREATE TABLE IF NOT EXISTS payments(id TEXT PRIMARY KEY,invoice_id TEXT NOT NULL REFERENCES invoices(id),payment_date TEXT NOT NULL,amount_cents INTEGER NOT NULL CHECK(amount_cents>0),method TEXT NOT NULL,reference TEXT,created_at TEXT NOT NULL);
 CREATE TABLE IF NOT EXISTS work_sessions(id TEXT PRIMARY KEY,customer_id TEXT REFERENCES customers(id),job_id TEXT REFERENCES jobs(id),work_type TEXT NOT NULL,description TEXT,started_at TEXT NOT NULL,ended_at TEXT,break_seconds INTEGER NOT NULL,billable INTEGER NOT NULL,hourly_rate_cents INTEGER);
 CREATE TABLE IF NOT EXISTS inventory_items(id TEXT PRIMARY KEY,sku TEXT UNIQUE,name TEXT NOT NULL,category TEXT,condition TEXT NOT NULL,quantity INTEGER NOT NULL,purchase_cost_cents INTEGER NOT NULL,sale_price_cents INTEGER NOT NULL,location TEXT,notes TEXT,created_at TEXT NOT NULL);
 CREATE TABLE IF NOT EXISTS stock_movements(id TEXT PRIMARY KEY,item_id TEXT NOT NULL REFERENCES inventory_items(id),movement_type TEXT NOT NULL,quantity_delta INTEGER NOT NULL,unit_cost_cents INTEGER,reason TEXT,job_id TEXT REFERENCES jobs(id),occurred_at TEXT NOT NULL);
 CREATE TABLE IF NOT EXISTS documents(id TEXT PRIMARY KEY,original_name TEXT NOT NULL,stored_name TEXT NOT NULL UNIQUE,mime_type TEXT NOT NULL,size_bytes INTEGER NOT NULL,sha256 TEXT NOT NULL,created_at TEXT NOT NULL);
 CREATE INDEX IF NOT EXISTS ix_expenses_date ON expenses(expense_date);
 CREATE INDEX IF NOT EXISTS ix_docs_hash ON documents(sha256);
 """)
 c.execute("INSERT OR IGNORE INTO settings VALUES('invoice_prefix','KMO')")
 c.execute("INSERT OR IGNORE INTO settings VALUES('invoice_next_sequence','1')")
 c.execute("INSERT OR IGNORE INTO settings VALUES('vat_registration_status','not_configured')")
 c.close()
@app.on_event("startup")
def startup(): init()
class Customer(BaseModel):
 name:str; email:str|None=None; phone:str|None=None; address:str|None=None; postal_code:str|None=None; city:str|None=None; notes:str|None=None
class Vehicle(BaseModel):
 customer_id:str; make:str|None=None; model:str|None=None; registration:str|None=None; frame_number:str|None=None; engine_number:str|None=None; mileage:int|None=Field(default=None,ge=0); notes:str|None=None
class Job(BaseModel):
 customer_id:str; vehicle_id:str|None=None; title:str; description:str|None=None; opened_on:date=Field(default_factory=date.today)
class Expense(BaseModel):
 supplier:str|None=None; description:str; category:str; expense_date:date; net:Decimal=Field(ge=0); vat:Decimal=Field(default=Decimal(0),ge=0); payment_method:str|None=None; document_id:str|None=None; notes:str|None=None
class Line(BaseModel):
 description:str; quantity:Decimal=Field(gt=0); unit_price:Decimal=Field(ge=0); vat_rate:Decimal=Field(ge=0,le=100)
class Invoice(BaseModel):
 customer_id:str; job_id:str|None=None; due_date:date|None=None; service_date:date|None=None; notes:str|None=None; lines:list[Line]=Field(min_length=1)
class Payment(BaseModel):
 payment_date:date; amount:Decimal=Field(gt=0); method:str; reference:str|None=None
class Session(BaseModel):
 customer_id:str|None=None; job_id:str|None=None; work_type:str; description:str|None=None; started_at:datetime; ended_at:datetime|None=None; break_seconds:int=Field(default=0,ge=0); billable:bool=True; hourly_rate:Decimal|None=None
class Item(BaseModel):
 sku:str|None=None; name:str; category:str|None=None; condition:str="used"; quantity:int=0; purchase_cost:Decimal=Decimal(0); sale_price:Decimal=Decimal(0); location:str|None=None; notes:str|None=None
class Movement(BaseModel):
 movement_type:str; quantity_delta:int; unit_cost:Decimal|None=None; reason:str|None=None; job_id:str|None=None
@app.get("/health")
def health(): return {"status":"ok","service":"knettermans-office"}
@app.post("/customers",dependencies=[Depends(auth)])
def add_customer(x:Customer):
 i=str(uuid4())
 with db() as c:
  c.execute("INSERT INTO customers(id,name,email,phone,address,postal_code,city,notes,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)",(i,x.name,x.email,x.phone,x.address,x.postal_code,x.city,x.notes,ts(),ts()))
  return dict(c.execute("SELECT * FROM customers WHERE id=?",(i,)).fetchone())
@app.get("/customers",dependencies=[Depends(auth)])
def customers():
 with db() as c:return [dict(r) for r in c.execute("SELECT * FROM customers ORDER BY name")]
@app.post("/vehicles",dependencies=[Depends(auth)])
def add_vehicle(x:Vehicle):
 i=str(uuid4())
 with db() as c:
  if not c.execute("SELECT 1 FROM customers WHERE id=?",(x.customer_id,)).fetchone():raise HTTPException(404,"Customer not found")
  c.execute("INSERT INTO vehicles(id,customer_id,make,model,registration,frame_number,engine_number,mileage,notes,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",(i,x.customer_id,x.make,x.model,x.registration,x.frame_number,x.engine_number,x.mileage,x.notes,ts()))
  return dict(c.execute("SELECT * FROM vehicles WHERE id=?",(i,)).fetchone())
@app.post("/jobs",dependencies=[Depends(auth)])
def add_job(x:Job):
 i=str(uuid4())
 with db() as c:
  if not c.execute("SELECT 1 FROM customers WHERE id=?",(x.customer_id,)).fetchone():raise HTTPException(404,"Customer not found")
  if x.vehicle_id and not c.execute("SELECT 1 FROM vehicles WHERE id=? AND customer_id=?",(x.vehicle_id,x.customer_id)).fetchone():raise HTTPException(422,"Vehicle/customer mismatch")
  c.execute("INSERT INTO jobs(id,customer_id,vehicle_id,title,description,status,opened_on,closed_on,created_at,updated_at) VALUES(?,?,?,?,?,'open',?,NULL,?,?)",(i,x.customer_id,x.vehicle_id,x.title,x.description,x.opened_on.isoformat(),ts(),ts()))
  return dict(c.execute("SELECT * FROM jobs WHERE id=?",(i,)).fetchone())
@app.post("/expenses",dependencies=[Depends(auth)])
def add_expense(x:Expense):
 i=str(uuid4()); n=cents(x.net); v=cents(x.vat)
 with db() as c:
  if x.document_id and not c.execute("SELECT 1 FROM documents WHERE id=?",(x.document_id,)).fetchone():raise HTTPException(404,"Document not found")
  c.execute("INSERT INTO expenses(supplier,description,category,expense_date,net_cents,vat_cents,gross_cents,payment_method,document_id,notes,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",(i,x.supplier,x.description,x.category,x.expense_date.isoformat(),n,v,n+v,x.payment_method,x.document_id,x.notes,ts()))
  return dict(c.execute("SELECT * FROM expenses WHERE id=?",(i,)).fetchone())
def detail(c,i):
 r=c.execute("SELECT * FROM invoices WHERE id=?",(i,)).fetchone()
 if not r:raise HTTPException(404,"Invoice not found")
 d=dict(r);d["lines"]=[dict(z) for z in c.execute("SELECT * FROM invoice_lines WHERE invoice_id=?",(i,))]
 d["paid_cents"]=c.execute("SELECT COALESCE(SUM(amount_cents),0) FROM payments WHERE invoice_id=?",(i,)).fetchone()[0]
 return d
@app.post("/invoices/drafts",dependencies=[Depends(auth)])
def draft(x:Invoice):
 i=str(uuid4()); total=vat=0; prepared=[]
 for l in x.lines:
  n=cents(l.quantity*l.unit_price); v=cents(Decimal(n)*l.vat_rate/100);total+=n;vat+=v
  prepared.append((str(uuid4()),i,l.description,str(l.quantity),cents(l.unit_price),str(l.vat_rate),n,v))
 with db() as c:
  if not c.execute("SELECT 1 FROM customers WHERE id=?",(x.customer_id,)).fetchone():raise HTTPException(404,"Customer not found")
  if x.job_id and not c.execute("SELECT 1 FROM jobs WHERE id=? AND customer_id=?",(x.job_id,x.customer_id)).fetchone():raise HTTPException(422,"Job/customer mismatch")
  c.execute("INSERT INTO invoices(id,customer_id,job_id,status,number,issue_date,due_date,service_date,net_cents,vat_cents,gross_cents,notes,created_at,issued_at) VALUES(?,?,?,'draft',NULL,NULL,?,?,?,?,?,?,?,NULL)",(i,x.customer_id,x.job_id,x.due_date.isoformat() if x.due_date else None,x.service_date.isoformat() if x.service_date else None,total,vat,total+vat,x.notes,ts()))
  c.executemany("INSERT INTO invoice_lines(id,invoice_id,description,quantity,unit_price_cents,vat_rate,net_cents,vat_cents) VALUES(?,?,?,?,?,?,?,?)",prepared)
  return detail(c,i)
@app.post("/invoices/{i}/issue",dependencies=[Depends(auth)])
def issue(i:str):
 c=db()
 try:
  c.execute("BEGIN IMMEDIATE");r=c.execute("SELECT * FROM invoices WHERE id=?",(i,)).fetchone()
  if not r:raise HTTPException(404,"Invoice not found")
  if r["status"]!="draft":raise HTTPException(409,"Only drafts can be issued")
  seq=int(c.execute("SELECT value FROM settings WHERE key='invoice_next_sequence'").fetchone()[0]);prefix=c.execute("SELECT value FROM settings WHERE key='invoice_prefix'").fetchone()[0]
  number=f"{prefix}-{date.today().year}-{seq:04d}"
  c.execute("UPDATE settings SET value=? WHERE key='invoice_next_sequence'",(str(seq+1),))
  c.execute("UPDATE invoices SET status='issued',number=?,issue_date=?,issued_at=? WHERE id=? AND status='draft'",(number,date.today().isoformat(),ts(),i))
  c.commit();return detail(c,i)
 except Exception:c.rollback();raise
 finally:c.close()
@app.get("/invoices/{i}",dependencies=[Depends(auth)])
def get_invoice(i:str):
 with db() as c:return detail(c,i)
@app.post("/invoices/{i}/payments",dependencies=[Depends(auth)])
def pay(i:str,x:Payment):
 with db() as c:
  inv=c.execute("SELECT * FROM invoices WHERE id=?",(i,)).fetchone()
  if not inv or inv["status"]=="draft":raise HTTPException(404,"Issued invoice not found")
  ident=str(uuid4());c.execute("INSERT INTO payments VALUES(?,?,?,?,?,?,?)",(ident,i,x.payment_date.isoformat(),cents(x.amount),x.method,x.reference,ts()))
  paid=c.execute("SELECT SUM(amount_cents) FROM payments WHERE invoice_id=?",(i,)).fetchone()[0]
  if paid>=inv["gross_cents"]:c.execute("UPDATE invoices SET status='paid' WHERE id=? AND status='issued'",(i,))
  return dict(c.execute("SELECT * FROM payments WHERE id=?",(ident,)).fetchone())
@app.post("/work-sessions",dependencies=[Depends(auth)])
def work(x:Session):
 if x.ended_at and x.ended_at<=x.started_at:raise HTTPException(422,"End must follow start")
 i=str(uuid4())
 with db() as c:
  c.execute("INSERT INTO work_sessions(id,customer_id,job_id,work_type,description,started_at,ended_at,break_seconds,billable,hourly_rate_cents) VALUES(?,?,?,?,?,?,?,?,?,?)",(i,x.customer_id,x.job_id,x.work_type,x.description,x.started_at.isoformat(),x.ended_at.isoformat() if x.ended_at else None,x.break_seconds,int(x.billable),cents(x.hourly_rate) if x.hourly_rate is not None else None))
  return dict(c.execute("SELECT * FROM work_sessions WHERE id=?",(i,)).fetchone())
@app.post("/inventory/items",dependencies=[Depends(auth)])
def item(x:Item):
 i=str(uuid4())
 with db() as c:
  c.execute("INSERT INTO inventory_items(id,sku,name,category,condition,quantity,purchase_cost_cents,sale_price_cents,location,notes,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",(i,x.sku,x.name,x.category,x.condition,0,cents(x.purchase_cost),cents(x.sale_price),x.location,x.notes,ts()))
  if x.quantity:c.execute("INSERT INTO stock_movements(id,item_id,movement_type,quantity_delta,unit_cost_cents,reason,job_id,occurred_at) VALUES(?,?,?,?,?,?,?,?)",(str(uuid4()),i,"opening",x.quantity,cents(x.purchase_cost),"Opening stock",None,ts()))
  return dict(c.execute("SELECT * FROM inventory_items WHERE id=?",(i,)).fetchone())
@app.post("/inventory/items/{i}/movements",dependencies=[Depends(auth)])
def movement(i:str,x:Movement):
 with db() as c:
  r=c.execute("SELECT quantity FROM inventory_items WHERE id=?",(i,)).fetchone()
  if not r:raise HTTPException(404,"Item not found")
  if r["quantity"]+x.quantity_delta<0:raise HTTPException(409,"Insufficient stock")
  c.execute("INSERT INTO stock_movements VALUES(?,?,?,?,?,?,?,?)",(str(uuid4()),i,x.movement_type,x.quantity_delta,cents(x.unit_cost) if x.unit_cost is not None else None,x.reason,x.job_id,ts()))
  c.execute("UPDATE inventory_items SET quantity=quantity+? WHERE id=?",(x.quantity_delta,i))
  return dict(c.execute("SELECT * FROM inventory_items WHERE id=?",(i,)).fetchone())
@app.post("/documents",dependencies=[Depends(auth)])
async def upload(file:UploadFile=File(...)):
 name=Path(file.filename or "upload.bin").name;data=await file.read(25*1024*1024+1)
 if len(data)>25*1024*1024:raise HTTPException(413,"Max 25 MiB")
 if not data:raise HTTPException(422,"Empty file")
 digest=hashlib.sha256(data).hexdigest()
 with db() as c:
  old=c.execute("SELECT * FROM documents WHERE sha256=?",(digest,)).fetchone()
  if old:return {"duplicate":True,"document":dict(old)}
  i=str(uuid4());stored=i+Path(name).suffix[:12].lower();tmp=DOCS/("."+stored+".tmp");dest=DOCS/stored
  tmp.write_bytes(data);os.replace(tmp,dest)
  try:c.execute("INSERT INTO documents(id,original_name,stored_name,mime_type,size_bytes,sha256,created_at) VALUES(?,?,?,?,?,?,?)",(i,name,stored,file.content_type or "application/octet-stream",len(data),digest,ts()))
  except Exception:dest.unlink(missing_ok=True);raise
  return {"duplicate":False,"document":dict(c.execute("SELECT * FROM documents WHERE id=?",(i,)).fetchone())}
@app.get("/documents",dependencies=[Depends(auth)])
def docs():
 with db() as c:return [dict(r) for r in c.execute("SELECT * FROM documents ORDER BY created_at DESC")]
@app.get("/reports/summary",dependencies=[Depends(auth)])
def summary(start:date,end:date):
 if end<start:raise HTTPException(422,"Invalid date range")
 with db() as c:
  invoiced=c.execute("SELECT COALESCE(SUM(gross_cents),0) FROM invoices WHERE status IN ('issued','paid') AND issue_date BETWEEN ? AND ?",(start.isoformat(),end.isoformat())).fetchone()[0]
  expenses=c.execute("SELECT COALESCE(SUM(gross_cents),0) FROM expenses WHERE expense_date BETWEEN ? AND ?",(start.isoformat(),end.isoformat())).fetchone()[0]
  received=c.execute("SELECT COALESCE(SUM(amount_cents),0) FROM payments WHERE payment_date BETWEEN ? AND ?",(start.isoformat(),end.isoformat())).fetchone()[0]
  return {"start":start,"end":end,"issued_invoice_gross_cents":invoiced,"expense_gross_cents":expenses,"payments_received_cents":received,"issued_less_expenses_cents":invoiced-expenses,"basis":"Invoice issue date, expense date and payment date are reported separately."}
@app.get("/reports/expenses.csv",dependencies=[Depends(auth)])
def expense_csv(start:date,end:date):
 with db() as c:rows=c.execute("SELECT expense_date,supplier,description,category,net_cents,vat_cents,gross_cents,payment_method FROM expenses WHERE expense_date BETWEEN ? AND ? ORDER BY expense_date",(start.isoformat(),end.isoformat())).fetchall()
 out=io.StringIO();w=csv.writer(out);w.writerow(["date","supplier","description","category","net_cents","vat_cents","gross_cents","payment_method"]);w.writerows([tuple(r) for r in rows])
 return StreamingResponse(iter([out.getvalue()]),media_type="text/csv",headers={"Content-Disposition":'attachment; filename="expenses.csv"'})
@app.post("/admin/backup",dependencies=[Depends(auth)])
def backup():
 stamp=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ");target=BACKUPS/f"kmo-{stamp}.zip";tmp=BACKUPS/f".{stamp}.sqlite"
 src=db();dst=sqlite3.connect(tmp)
 try:src.backup(dst)
 finally:dst.close();src.close()
 manifest=[]
 try:
  with zipfile.ZipFile(target,"w",zipfile.ZIP_DEFLATED) as z:
   z.write(tmp,"database/office.sqlite3");manifest.append({"path":"database/office.sqlite3","sha256":hashlib.sha256(tmp.read_bytes()).hexdigest()})
   for p in sorted(DOCS.iterdir()):
    if p.is_file() and not p.name.startswith("."):
     z.write(p,"documents/"+p.name);manifest.append({"path":"documents/"+p.name,"sha256":hashlib.sha256(p.read_bytes()).hexdigest()})
   z.writestr("manifest.json",json.dumps({"created_at":ts(),"files":manifest},indent=2))
 finally:tmp.unlink(missing_ok=True)
 return {"filename":target.name,"size_bytes":target.stat().st_size,"files":len(manifest),"sha256":hashlib.sha256(target.read_bytes()).hexdigest()}
@app.get("/admin/backup/{filename}",dependencies=[Depends(auth)])
def download_backup(filename:str):
 if Path(filename).name!=filename or not filename.endswith(".zip"):raise HTTPException(400,"Bad filename")
 p=BACKUPS/filename
 if not p.is_file():raise HTTPException(404,"Backup not found")
 return StreamingResponse(p.open("rb"),media_type="application/zip",headers={"Content-Disposition":f'attachment; filename="{filename}"'})
