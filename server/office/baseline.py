"""Cohesive API baseline for Knetterman's Office."""
import hashlib, hmac, json, os, sqlite3, uuid
from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from fastapi import APIRouter, HTTPException, Depends, Header, Request
from .schema import connect, migrate
router=APIRouter(prefix="/api")
def now(): return datetime.now(timezone.utc).isoformat()
def ident(): return str(uuid.uuid4())
def money(v): return int((Decimal(str(v))*100).quantize(Decimal("1"),rounding=ROUND_HALF_UP))
def auth(request:Request,authorization:str|None=Header(default=None)):
    bearer=(authorization or "").removeprefix("Bearer ").strip()
    if not bearer: raise HTTPException(401,"Authentication required")
    c=connect()
    try:
        session=c.execute("SELECT u.id,u.username,u.role,u.active,s.expires_at FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token_hash=?",(hashlib.sha256(bearer.encode()).hexdigest(),)).fetchone()
        if session and session["active"] and session["expires_at"]>now():
            if request and request.method not in {"GET","HEAD","OPTIONS"} and session["role"]=="readonly":
                raise HTTPException(403,"Read-only account")
            return {"id":session["id"],"username":session["username"],"role":session["role"]}
        count=c.execute("SELECT count(*) FROM users").fetchone()[0]
        legacy=os.getenv("OFFICE_API_TOKEN","")
        if count==0 and legacy and hmac.compare_digest(bearer,legacy):
            return {"id":None,"username":"bootstrap","role":"owner"}
        raise HTTPException(401,"Session expired or authentication required")
    finally:c.close()
def init_schema():
    c=connect();migrate(c);c.close()
def rows(sql,args=()):
    c=connect()
    try:return [dict(r) for r in c.execute(sql,args).fetchall()]
    finally:c.close()
def row(sql,args=()):
    a=rows(sql,args);return a[0] if a else None
RESOURCES={
"suppliers":("suppliers",{"name","email","phone","address","kvk","vat_id","notes"}),
"customers":("customers",{"name","email","phone","address","postal_code","city","notes"}),
"vehicles":("vehicles",{"customer_id","make","model","registration","frame_number","engine_number","year","mileage","notes"}),
"maintenance-rules":("maintenance_rules",{"make","model","interval_km","interval_months","description","active"}),
"jobs":("jobs",{"customer_id","vehicle_id","title","description","status","opened_on","closed_on","warranty_until","follow_up_notes"}),
"maintenance-events":("maintenance_events",{"vehicle_id","job_id","service_date","mileage","notes","next_due_date","next_due_mileage"}),
"expenses":("expenses",{"client_id","supplier_id","supplier_name","description","category_id","category","expense_date","net_cents","vat_cents","gross_cents","payment_method","payment_status","document_id","notes"}),
"recurring-expenses":("recurring_expenses",{"supplier_id","title","category","frequency","amount_cents","vat_cents","payment_method","start_date","end_date","next_due_date","active"}),
"calendar":("calendar_events",{"title","event_type","starts_at","ends_at","customer_id","vehicle_id","job_id","invoice_id","notes","reminder_minutes","completed"}),
"inventory":("inventory_items",{"sku","name","category","condition","purchase_cost_cents","sale_price_cents","location","supplier_id","notes","active"}),
"work-sessions":("work_sessions",{"customer_id","job_id","work_type","description","started_at","ended_at","break_seconds","billable","hourly_rate_cents"})}
@router.get("/dashboard",dependencies=[Depends(auth)])
def dashboard():
    c=connect()
    try:
        count=lambda q:c.execute(q).fetchone()[0]
        return {"customers":count("SELECT count(*) FROM customers"),"scooters":count("SELECT count(*) FROM vehicles"),"open_jobs":count("SELECT count(*) FROM jobs WHERE status NOT IN ('completed','invoiced','cancelled')"),"unpaid_invoices":count("SELECT count(*) FROM invoices WHERE status IN ('issued','part_paid')"),"inventory_items":count("SELECT count(*) FROM inventory_items WHERE active=1"),"documents":count("SELECT count(*) FROM documents"),"running_sessions":count("SELECT count(*) FROM work_sessions WHERE ended_at IS NULL")}
    finally:c.close()
@router.get("/{resource}",dependencies=[Depends(auth)])
def list_resource(resource:str):
    if resource not in RESOURCES:raise HTTPException(404,"Unknown resource")
    return rows(f"SELECT * FROM {RESOURCES[resource][0]} ORDER BY rowid DESC LIMIT 1000")
@router.post("/{resource}",dependencies=[Depends(auth)])
def create_resource(resource:str,payload:dict,user=Depends(auth)):
    if resource not in RESOURCES:raise HTTPException(404,"Unknown resource")
    table,allowed=RESOURCES[resource];data={k:v for k,v in payload.items() if k in allowed}
    if table=="expenses" and data.get("client_id"):
        existing=row("SELECT * FROM expenses WHERE client_id=?",(data["client_id"],))
        if existing:return existing
    required={"suppliers":{"name"},"customers":{"name"},"vehicles":{"customer_id"},"maintenance-rules":{"description"},"jobs":{"customer_id","title"},"maintenance-events":{"vehicle_id","service_date"},"expenses":{"description","category","expense_date","net_cents","vat_cents","gross_cents"},"recurring-expenses":{"title","category","frequency","amount_cents","start_date","next_due_date"},"calendar":{"title","event_type","starts_at"},"inventory":{"name"},"work-sessions":{"work_type","started_at"}}[resource]
    missing=required-set(data)
    if missing:raise HTTPException(422,{"missing":sorted(missing)})
    i=ident();stamp=now()
    if table in ("customers","suppliers","vehicles","jobs","expenses","inventory_items","recurring_expenses","maintenance_events","work_sessions"):data["created_at"]=stamp
    if table in ("customers","jobs","expenses","inventory_items"):data["updated_at"]=stamp
    if table=="jobs":data.setdefault("opened_on",date.today().isoformat());data.setdefault("status","open")
    if table=="expenses":
        if int(data["gross_cents"])!=int(data["net_cents"])+int(data["vat_cents"]):raise HTTPException(422,"Gross must equal net plus VAT")
        data.setdefault("payment_status","paid")
    if table=="inventory_items":
        opening=int(payload.get("quantity",0));data.setdefault("condition","used");data.setdefault("purchase_cost_cents",0);data.setdefault("sale_price_cents",0)
        data["quantity"]=0
    else:opening=0
    if table=="work_sessions":
        if data.get("ended_at") and data["ended_at"]<=data["started_at"]:raise HTTPException(422,"End must follow start")
        if not data.get("ended_at") and row("SELECT id FROM work_sessions WHERE ended_at IS NULL"):raise HTTPException(409,"Only one timer can run at once")
        data.setdefault("break_seconds",0);data.setdefault("billable",1)
    data["id"]=i;cols=list(data);c=connect()
    try:
        c.execute("BEGIN IMMEDIATE");c.execute(f"INSERT INTO {table} ({','.join(cols)}) VALUES ({','.join('?' for _ in cols)})",[data[k] for k in cols])
        if table=="inventory_items" and opening:
            c.execute("INSERT INTO stock_movements(id,item_id,movement_type,quantity_delta,unit_cost_cents,reason,job_id,expense_id,invoice_line_id,occurred_at) VALUES(?,?,?,?,?,?,?,?,?,?)",(ident(),i,"opening",opening,int(data.get("purchase_cost_cents",0)),"Opening balance",None,None,None,stamp))
        c.execute("INSERT INTO audit_log VALUES(?,?,?,?,?,?,?,?)",(ident(),user.get("id"),"create",table,i,None,json.dumps(data,default=str),stamp))
        c.commit();return dict(c.execute(f"SELECT * FROM {table} WHERE id=?",(i,)).fetchone())
    except sqlite3.IntegrityError as e:c.rollback();raise HTTPException(422,str(e))
    finally:c.close()
@router.post("/invoices/drafts",dependencies=[Depends(auth)])
def create_invoice(payload:dict):
    lines=payload.get("lines") or []
    if not lines:raise HTTPException(422,"At least one invoice line is required")
    iid=ident();net=vat=0;prepared=[]
    for line in lines:
        try:
            q=Decimal(str(line["quantity"]));price=Decimal(str(line["unit_price"]));rate=Decimal(str(line["vat_rate"]))
            if q<=0 or price<0 or rate<0 or rate>100:raise ValueError()
            ln=money(q*price);lv=int((Decimal(ln)*rate/100).quantize(Decimal("1"),rounding=ROUND_HALF_UP));net+=ln;vat+=lv
            prepared.append((ident(),iid,str(line["description"]),str(q),str(line.get("unit","stuk")),money(price),str(rate),ln,lv,str(line.get("line_type","service")),line.get("inventory_item_id")))
        except Exception:raise HTTPException(422,"Invalid invoice line")
    c=connect()
    try:
        c.execute("BEGIN IMMEDIATE")
        if not c.execute("SELECT id FROM customers WHERE id=?",(payload.get("customer_id"),)).fetchone():raise HTTPException(404,"Customer not found")
        c.execute("INSERT INTO invoices(id,customer_id,job_id,status,due_date,service_date,net_cents,vat_cents,gross_cents,notes,created_at) VALUES(?,?,?,'draft',?,?,?,?,?,?,?)",(iid,payload["customer_id"],payload.get("job_id"),payload.get("due_date"),payload.get("service_date"),net,vat,net+vat,payload.get("notes"),now()))
        c.executemany("INSERT INTO invoice_lines(id,invoice_id,description,quantity,unit,unit_price_cents,vat_rate,net_cents,vat_cents,line_type,inventory_item_id) VALUES(?,?,?,?,?,?,?,?,?,?,?)",prepared);c.commit()
        return {"invoice":dict(c.execute("SELECT * FROM invoices WHERE id=?",(iid,)).fetchone()),"lines":[dict(r) for r in c.execute("SELECT * FROM invoice_lines WHERE invoice_id=?",(iid,))]}
    except sqlite3.IntegrityError as e:c.rollback();raise HTTPException(422,str(e))
    finally:c.close()
@router.post("/invoices/{invoice_id}/issue",dependencies=[Depends(auth)])
def issue_invoice(invoice_id:str):
    c=connect()
    try:
        c.execute("BEGIN IMMEDIATE");inv=c.execute("SELECT * FROM invoices WHERE id=?",(invoice_id,)).fetchone()
        if not inv:raise HTTPException(404,"Invoice not found")
        if inv["status"]!="draft":raise HTTPException(409,"Only draft invoices can be issued")
        lines=[dict(r) for r in c.execute("SELECT * FROM invoice_lines WHERE invoice_id=?",(invoice_id,))]
        if not lines:raise HTTPException(422,"Invoice requires at least one line")
        prefix=c.execute("SELECT value FROM settings WHERE key='invoice_prefix'").fetchone()[0];seq=int(c.execute("SELECT value FROM settings WHERE key='invoice_next_sequence'").fetchone()[0])
        number=f"{prefix}-{date.today().year}-{seq:04d}";customer=dict(c.execute("SELECT * FROM customers WHERE id=?",(inv["customer_id"],)).fetchone())
        snapshot={"invoice":dict(inv),"lines":lines,"customer":customer,"issued_at":now()}
        c.execute("UPDATE settings SET value=?,updated_at=? WHERE key='invoice_next_sequence'",(str(seq+1),now()))
        c.execute("UPDATE invoices SET number=?,status='issued',issue_date=?,issued_at=?,snapshot_json=? WHERE id=?",(number,date.today().isoformat(),now(),json.dumps(snapshot,ensure_ascii=False),invoice_id))
        c.commit();return dict(c.execute("SELECT * FROM invoices WHERE id=?",(invoice_id,)).fetchone())
    except sqlite3.IntegrityError as e:c.rollback();raise HTTPException(409,str(e))
    finally:c.close()
@router.post("/invoices/{invoice_id}/payments",dependencies=[Depends(auth)])
def add_payment(invoice_id:str,payload:dict):
    try:amount=int(payload["amount_cents"]);pdate=str(payload["payment_date"]);method=str(payload["method"])
    except (KeyError,ValueError,TypeError):raise HTTPException(422,"payment_date, amount_cents and method required")
    if amount<=0 or method not in {"cash","card","bank_transfer","other"}:raise HTTPException(422,"Invalid payment")
    c=connect()
    try:
        c.execute("BEGIN IMMEDIATE");inv=c.execute("SELECT * FROM invoices WHERE id=?",(invoice_id,)).fetchone()
        if not inv or inv["status"]=="draft":raise HTTPException(404,"Issued invoice not found")
        outstanding=int(inv["gross_cents"])-int(inv["paid_cents"])
        if amount>outstanding:raise HTTPException(409,{"message":"Payment exceeds outstanding balance","outstanding_cents":outstanding})
        pid=ident();c.execute("INSERT INTO payments VALUES(?,?,?,?,?,?,?)",(pid,invoice_id,pdate,amount,method,payload.get("reference"),now()))
        c.execute("INSERT INTO payment_allocations VALUES(?,?,?,?)",(ident(),pid,invoice_id,amount))
        paid=int(inv["paid_cents"])+amount;c.execute("UPDATE invoices SET paid_cents=?,status=? WHERE id=?",(paid,"paid" if paid==inv["gross_cents"] else "part_paid",invoice_id))
        c.commit();return dict(c.execute("SELECT * FROM payments WHERE id=?",(pid,)).fetchone())
    except sqlite3.IntegrityError as e:c.rollback();raise HTTPException(422,str(e))
    finally:c.close()
@router.post("/inventory/{item_id}/movements",dependencies=[Depends(auth)])
def stock_movement(item_id:str,payload:dict):
    try:delta=int(payload["quantity_delta"]);kind=str(payload["movement_type"])
    except (KeyError,ValueError,TypeError):raise HTTPException(422,"movement_type and quantity_delta required")
    if kind not in {"opening","purchase","sale","job_use","return","adjustment","writeoff"} or delta==0:raise HTTPException(422,"Invalid movement")
    c=connect()
    try:
        c.execute("BEGIN IMMEDIATE");item=c.execute("SELECT quantity FROM inventory_items WHERE id=?",(item_id,)).fetchone()
        if not item:raise HTTPException(404,"Item not found")
        if item["quantity"]+delta<0:raise HTTPException(409,"Insufficient stock")
        c.execute("INSERT INTO stock_movements VALUES(?,?,?,?,?,?,?,?,?,?)",(ident(),item_id,kind,delta,payload.get("unit_cost_cents"),payload.get("reason"),payload.get("job_id"),payload.get("expense_id"),payload.get("invoice_line_id"),now()))
        c.commit();return dict(c.execute("SELECT * FROM inventory_items WHERE id=?",(item_id,)).fetchone())
    except sqlite3.IntegrityError as e:c.rollback();raise HTTPException(422,str(e))
    finally:c.close()
@router.post("/timer/start",dependencies=[Depends(auth)])
def start_timer(payload:dict,user=Depends(auth)):
    if row("SELECT id FROM work_sessions WHERE ended_at IS NULL"):raise HTTPException(409,"A work session is already running")
    payload={**payload,"started_at":now(),"work_type":payload.get("work_type","administration")}
    return create_resource("work-sessions",payload,user)
@router.post("/timer/stop",dependencies=[Depends(auth)])
def stop_timer(payload:dict):
    c=connect()
    try:
        c.execute("BEGIN IMMEDIATE");s=c.execute("SELECT * FROM work_sessions WHERE ended_at IS NULL").fetchone()
        if not s:raise HTTPException(409,"No running session")
        c.execute("UPDATE work_sessions SET ended_at=? WHERE id=?",(now(),s["id"]));c.commit()
        return dict(c.execute("SELECT * FROM work_sessions WHERE id=?",(s["id"],)).fetchone())
    finally:c.close()
@router.get("/reports/overview",dependencies=[Depends(auth)])
def report_overview(start:date,end:date):
    if end<start:raise HTTPException(422,"Invalid date range")
    c=connect()
    try:
        val=lambda q,a:int(c.execute(q,a).fetchone()[0] or 0)
        return {"period":{"start":start.isoformat(),"end":end.isoformat()},"issued_invoice_gross_cents":val("SELECT SUM(gross_cents) FROM invoices WHERE issue_date BETWEEN ? AND ? AND status IN ('issued','part_paid','paid')",(start.isoformat(),end.isoformat())),"payments_received_cents":val("SELECT SUM(amount_cents) FROM payments WHERE payment_date BETWEEN ? AND ?",(start.isoformat(),end.isoformat())),"expenses_gross_cents":val("SELECT SUM(gross_cents) FROM expenses WHERE expense_date BETWEEN ? AND ?",(start.isoformat(),end.isoformat())),"note":"Invoice issue date, payment date and expense date are separate accounting bases. This is an operational overview, not a tax return."}
    finally:c.close()
@router.get("/reports/job-profitability",dependencies=[Depends(auth)])
def job_profitability():
    return rows("SELECT j.id,j.title,j.status,COALESCE((SELECT SUM(i.gross_cents) FROM invoices i WHERE i.job_id=j.id AND i.status<>'draft'),0) revenue_gross_cents,COALESCE((SELECT SUM(-sm.quantity_delta*COALESCE(sm.unit_cost_cents,0)) FROM stock_movements sm WHERE sm.job_id=j.id AND sm.quantity_delta<0),0) parts_cost_cents FROM jobs j ORDER BY j.opened_on DESC")
@router.get("/settings",dependencies=[Depends(auth)])
def get_settings():return {r["key"]:r["value"] for r in rows("SELECT key,value FROM settings")}
