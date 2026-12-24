"""Secure account sessions, documents/OCR, PDFs, exports and backup workflows."""
from __future__ import annotations
import asyncio, base64, csv, hashlib, hmac, io, json, os, re, secrets, shutil, sqlite3, zipfile
from datetime import datetime, timezone, timedelta, date
from pathlib import Path, PurePosixPath
from uuid import uuid4
from fastapi import APIRouter, Depends, Header, HTTPException, UploadFile, File, Form, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from xml.sax.saxutils import escape
from .schema import connect
from .baseline import auth, RESOURCES, now, ident

router=APIRouter(prefix="/api")
DATA=Path(os.getenv("OFFICE_DATA_DIR","/data")).resolve()
DOCS=DATA/"documents"; BACKUPS=DATA/"backups"
MAX_UPLOAD=25*1024*1024
ITERATIONS=310000

def password_hash(password):
    if len(password)<12: raise HTTPException(422,"Password must contain at least 12 characters")
    salt=secrets.token_bytes(16)
    digest=hashlib.pbkdf2_hmac("sha256",password.encode(),salt,ITERATIONS)
    return "pbkdf2_sha256$%d$%s$%s"%(ITERATIONS,base64.urlsafe_b64encode(salt).decode(),base64.urlsafe_b64encode(digest).decode())

def password_ok(password,encoded):
    try:
        algorithm,rounds,salt,digest=encoded.split("$",3)
        actual=hashlib.pbkdf2_hmac("sha256",password.encode(),base64.urlsafe_b64decode(salt),int(rounds))
        return algorithm=="pbkdf2_sha256" and hmac.compare_digest(actual,base64.urlsafe_b64decode(digest))
    except Exception: return False

def ocr_field_candidates(text):
    lines=[line.strip() for line in text.splitlines() if line.strip()]
    def find(pattern):
        match=re.search(pattern,text,re.IGNORECASE)
        return match.group(1).strip() if match else None
    return {
        "supplier_candidate":lines[0][:100] if lines else None,
        "invoice_number_candidate":find(r"(?:factuur(?:nummer)?|invoice(?:\s+number)?|bonnummer)\s*[:#]?\s*([A-Z0-9][A-Z0-9./-]{2,})"),
        "date_candidate":find(r"\b((?:[0-3]?\d[./-][01]?\d[./-](?:20)?\d{2})|(?:20\d{2}-[01]\d-[0-3]\d))\b"),
        "total_candidate":find(r"(?:totaal(?:\s+te\s+betalen)?|total(?:\s+due)?|te betalen|amount due)\s*[:=]?\s*(?:EUR|€)?\s*([0-9][0-9.,]*)"),
        "vat_candidate":find(r"(?:btw|VAT)\s*(?:bedrag)?\s*[:=]?\s*(?:EUR|€)?\s*([0-9][0-9.,]*)"),
        "confidence":"low",
        "review_required":True
    }

def token_hash(token): return hashlib.sha256(token.encode()).hexdigest()
def audit(c,user,action,kind,rid,before=None,after=None):
    c.execute("INSERT INTO audit_log VALUES(?,?,?,?,?,?,?,?)",(ident(),user.get("id") if user else None,action,kind,rid,
        json.dumps(before,default=str) if before is not None else None,json.dumps(after,default=str) if after is not None else None,now()))

def owner(user=Depends(auth)):
    if user.get("role")!="owner": raise HTTPException(403,"Owner permission required")
    return user

class Setup(BaseModel):
    username:str=Field(min_length=3,max_length=80)
    password:str=Field(min_length=12,max_length=256)
class Login(BaseModel):
    username:str
    password:str
class NewUser(BaseModel):
    username:str=Field(min_length=3,max_length=80)
    password:str=Field(min_length=12,max_length=256)
    role:str="staff"
class PasswordChange(BaseModel):
    current_password:str
    new_password:str=Field(min_length=12,max_length=256)

@router.get("/auth/status")
def auth_status():
    c=connect()
    try: return {"setup_required":c.execute("SELECT count(*) FROM users WHERE active=1").fetchone()[0]==0}
    finally:c.close()

@router.post("/auth/setup")
def setup(x:Setup,authorization:str|None=Header(default=None)):
    bootstrap=os.getenv("OFFICE_API_TOKEN","")
    if not bootstrap or not hmac.compare_digest(authorization or "","Bearer "+bootstrap):
        raise HTTPException(401,"Initial setup requires the Umbrel app password")
    c=connect()
    try:
        c.execute("BEGIN IMMEDIATE")
        if c.execute("SELECT 1 FROM users LIMIT 1").fetchone(): raise HTTPException(409,"Owner account already exists")
        uid=ident()
        c.execute("INSERT INTO users VALUES(?,?,?,'owner',1,?)",(uid,x.username.strip(),password_hash(x.password),now()))
        audit(c,{"id":uid},"setup","users",uid,after={"username":x.username,"role":"owner"})
        c.commit();return {"created":True,"username":x.username}
    except sqlite3.IntegrityError:
        c.rollback();raise HTTPException(409,"Username already exists")
    except Exception:
        c.rollback();raise
    finally:c.close()

@router.post("/auth/login")
def login(x:Login,request:Request):
    c=connect()
    try:
        cutoff=(datetime.now(timezone.utc)-timedelta(minutes=15)).isoformat()
        attempts=c.execute("SELECT count(*) FROM auth_attempts WHERE username=? AND success=0 AND attempted_at>?",(x.username.strip(),cutoff)).fetchone()[0]
        if attempts>=10: raise HTTPException(429,"Too many failed sign-in attempts. Try again in 15 minutes.")
        u=c.execute("SELECT * FROM users WHERE username=? AND active=1",(x.username.strip(),)).fetchone()
        if not u or not password_ok(x.password,u["password_hash"]):
            c.execute("INSERT INTO auth_attempts VALUES(?,?,?,0)",(ident(),x.username.strip(),now()))
            raise HTTPException(401,"Invalid username or password")
        c.execute("INSERT INTO auth_attempts VALUES(?,?,?,1)",(ident(),x.username.strip(),now()))
        c.execute("DELETE FROM auth_attempts WHERE attempted_at<?",((datetime.now(timezone.utc)-timedelta(days=30)).isoformat(),))
        token=secrets.token_urlsafe(48)
        c.execute("INSERT INTO sessions VALUES(?,?,?,?,?)",(ident(),u["id"],token_hash(token),(datetime.now(timezone.utc)+timedelta(days=30)).isoformat(),now()))
        audit(c,{"id":u["id"]},"login","sessions",None)
        return {"access_token":token,"token_type":"bearer","expires_in":2592000,"user":{"id":u["id"],"username":u["username"],"role":u["role"]}}
    finally:c.close()

@router.post("/auth/pairing")
def create_phone_pairing(user=Depends(auth)):
    """Create a short-lived, single-use code for pairing the Android companion."""
    if not user.get("id"):
        raise HTTPException(400,"Create the Office owner account before pairing a phone")
    code=secrets.token_hex(5).upper()
    created=datetime.now(timezone.utc)
    expires=(created+timedelta(minutes=10)).isoformat()
    c=connect()
    try:
        c.execute("DELETE FROM pairing_codes WHERE used_at IS NOT NULL OR expires_at<=?",(now(),))
        c.execute("DELETE FROM pairing_codes WHERE user_id=? AND used_at IS NULL",(user["id"],))
        c.execute("INSERT INTO pairing_codes(id,user_id,code_hash,expires_at,created_at,used_at) VALUES(?,?,?,?,?,NULL)",
                  (ident(),user["id"],token_hash(code),expires,created.isoformat()))
        audit(c,user,"create_phone_pairing","sessions",None)
        c.commit()
        return {"code":code,"expires_in":600}
    finally:
        c.close()


class PairingExchange(BaseModel):
    code:str=Field(min_length=10,max_length=10)


@router.post("/auth/pairing/exchange")
def exchange_phone_pairing(x:PairingExchange,request:Request):
    """Exchange a one-time web-generated pairing code for a normal Office session."""
    ip=request.client.host if request.client else "unknown"
    c=connect()
    try:
        cutoff=(datetime.now(timezone.utc)-timedelta(minutes=15)).isoformat()
        attempts=c.execute("SELECT count(*) FROM auth_attempts WHERE username=? AND success=0 AND attempted_at>?",
                           ("pairing:"+ip,cutoff)).fetchone()[0]
        if attempts>=10:
            raise HTTPException(429,"Too many pairing attempts. Try again in 15 minutes.")
        c.execute("BEGIN IMMEDIATE")
        row=c.execute("""SELECT p.id,p.user_id,u.username,u.role
                         FROM pairing_codes p JOIN users u ON u.id=p.user_id
                         WHERE p.code_hash=? AND p.used_at IS NULL AND p.expires_at>? AND u.active=1""",
                      (token_hash(x.code.strip().upper()),now())).fetchone()
        if not row:
            c.execute("INSERT INTO auth_attempts(id,username,attempted_at,success) VALUES(?,?,?,0)",
                      (ident(),"pairing:"+ip,now()))
            c.commit()
            raise HTTPException(401,"Pairing code is invalid or expired. Generate a new code in the Office web app.")
        c.execute("UPDATE pairing_codes SET used_at=? WHERE id=? AND used_at IS NULL",(now(),row["id"]))
        token=secrets.token_urlsafe(48)
        expires=(datetime.now(timezone.utc)+timedelta(days=30)).isoformat()
        c.execute("INSERT INTO sessions(id,user_id,token_hash,expires_at,created_at) VALUES(?,?,?,?,?)",
                  (ident(),row["user_id"],token_hash(token),expires,now()))
        user={"id":row["user_id"],"username":row["username"],"role":row["role"]}
        audit(c,user,"pair_phone","sessions",None)
        c.commit()
        return {"access_token":token,"token_type":"bearer","expires_in":2592000,
                "user":{"id":row["user_id"],"username":row["username"],"role":row["role"]}}
    finally:
        c.close()


@router.post("/auth/logout",dependencies=[Depends(auth)])
def logout(authorization:str|None=Header(default=None)):
    token=(authorization or "").removeprefix("Bearer ").strip()
    c=connect()
    try:c.execute("DELETE FROM sessions WHERE token_hash=?",(token_hash(token),))
    finally:c.close()
    return {"logged_out":True}

@router.get("/auth/me",dependencies=[Depends(auth)])
def whoami(user=Depends(auth)):
    return {"id":user.get("id"),"username":user.get("username"),"role":user.get("role")}

@router.post("/auth/password",dependencies=[Depends(auth)])
def change_password(x:PasswordChange,user=Depends(auth)):
    if not user.get("id"):raise HTTPException(401,"Create an owner account before changing the bootstrap credential")
    c=connect()
    try:
        record=c.execute("SELECT * FROM users WHERE id=? AND active=1",(user["id"],)).fetchone()
        if not record or not password_ok(x.current_password,record["password_hash"]):raise HTTPException(401,"Current password is incorrect")
        c.execute("UPDATE users SET password_hash=? WHERE id=?",(password_hash(x.new_password),user["id"]))
        c.execute("DELETE FROM sessions WHERE user_id=?",(user["id"],))
        token=secrets.token_urlsafe(48)
        c.execute("INSERT INTO sessions VALUES(?,?,?,?,?)",(ident(),user["id"],token_hash(token),(datetime.now(timezone.utc)+timedelta(days=30)).isoformat(),now()))
        audit(c,user,"change_password","users",user["id"])
        return {"access_token":token,"token_type":"bearer","expires_in":2592000}
    finally:c.close()

@router.get("/users",dependencies=[Depends(owner)])
def users():
    c=connect()
    try:return [dict(r) for r in c.execute("SELECT id,username,role,active,created_at FROM users ORDER BY username")]
    finally:c.close()

@router.post("/users",dependencies=[Depends(owner)])
def add_user(x:NewUser,user=Depends(owner)):
    if x.role not in {"staff","readonly"}: raise HTTPException(422,"Role must be staff or readonly")
    c=connect()
    try:
        uid=ident()
        c.execute("INSERT INTO users VALUES(?,?,?,?,1,?)",(uid,x.username.strip(),password_hash(x.password),x.role,now()))
        audit(c,user,"create","users",uid,after={"username":x.username,"role":x.role})
        return {"id":uid,"username":x.username,"role":x.role,"active":True}
    except sqlite3.IntegrityError: raise HTTPException(409,"Username already exists")
    finally:c.close()

@router.patch("/users/{uid}",dependencies=[Depends(owner)])
def edit_user(uid:str,payload:dict,user=Depends(owner)):
    if set(payload)-{"role","active","password"}: raise HTTPException(422,"Unsupported fields")
    if payload.get("role") not in (None,"owner","staff","readonly"): raise HTTPException(422,"Invalid role")
    c=connect()
    try:
        u=c.execute("SELECT * FROM users WHERE id=?",(uid,)).fetchone()
        if not u: raise HTTPException(404,"User not found")
        before={"username":u["username"],"role":u["role"],"active":u["active"]}
        removing_owner=u["role"]=="owner" and (payload.get("role") not in (None,"owner") or payload.get("active") is False)
        if removing_owner and c.execute("SELECT count(*) FROM users WHERE role='owner' AND active=1").fetchone()[0]<=1: raise HTTPException(409,"At least one active owner account must remain")
        if payload.get("active") is False and uid==user["id"]: raise HTTPException(409,"Cannot deactivate your own account")
        if "role" in payload:c.execute("UPDATE users SET role=? WHERE id=?",(payload["role"],uid))
        if "active" in payload:c.execute("UPDATE users SET active=? WHERE id=?",(int(bool(payload["active"])),uid))
        if "password" in payload:
            c.execute("UPDATE users SET password_hash=? WHERE id=?",(password_hash(payload["password"]),uid))
            c.execute("DELETE FROM sessions WHERE user_id=?",(uid,))
        if payload.get("active") is False:c.execute("DELETE FROM sessions WHERE user_id=?",(uid,))
        audit(c,user,"update","users",uid,before,payload)
        return {"updated":True}
    finally:c.close()

@router.patch("/{resource}/{rid}",dependencies=[Depends(auth)])
def update_record(resource:str,rid:str,payload:dict,user=Depends(auth)):
    if resource not in RESOURCES:raise HTTPException(404,"Unknown resource")
    table,allowed=RESOURCES[resource];data={k:v for k,v in payload.items() if k in allowed}
    if not data:raise HTTPException(422,"No editable fields supplied")
    c=connect()
    try:
        c.execute("BEGIN IMMEDIATE");old=c.execute(f"SELECT * FROM {table} WHERE id=?",(rid,)).fetchone()
        if not old:raise HTTPException(404,"Record not found")
        before=dict(old)
        if table=="expenses":
            merged={**before,**data}
            if int(merged["gross_cents"])!=int(merged["net_cents"])+int(merged["vat_cents"]):raise HTTPException(422,"Gross must equal net plus VAT")
        if table=="work_sessions" and data.get("ended_at") and data.get("ended_at")<=data.get("started_at",before["started_at"]):raise HTTPException(422,"End must follow start")
        if "updated_at" in before:data["updated_at"]=now()
        c.execute(f"UPDATE {table} SET "+",".join(k+"=?" for k in data)+" WHERE id=?",[*data.values(),rid])
        after=dict(c.execute(f"SELECT * FROM {table} WHERE id=?",(rid,)).fetchone())
        audit(c,user,"update",table,rid,before,after);c.commit();return after
    except sqlite3.IntegrityError as e:c.rollback();raise HTTPException(422,str(e))
    except Exception:c.rollback();raise
    finally:c.close()

@router.post("/documents",dependencies=[Depends(auth)])
async def upload_document(file:UploadFile=File(...),document_type:str=Form(default="other"),user=Depends(auth)):
    name=Path(file.filename or "upload.bin").name;ext=Path(name).suffix.lower()
    if ext not in {".pdf",".png",".jpg",".jpeg",".webp"}:raise HTTPException(415,"Only PDF, PNG, JPEG and WEBP are accepted")
    data=await file.read(MAX_UPLOAD+1)
    if not data:raise HTTPException(422,"Empty file")
    if len(data)>MAX_UPLOAD:raise HTTPException(413,"Maximum upload size is 25 MiB")
    signatures={".pdf":data.startswith(b"%PDF-"),".png":data.startswith(b"\x89PNG\r\n\x1a\n"),
      ".jpg":data.startswith(b"\xff\xd8\xff"),".jpeg":data.startswith(b"\xff\xd8\xff"),
      ".webp":len(data)>12 and data[:4]==b"RIFF" and data[8:12]==b"WEBP"}
    if not signatures.get(ext,False):raise HTTPException(415,"File content does not match extension")
    if ext!=".pdf":
        from PIL import Image
        try:
            with Image.open(io.BytesIO(data)) as check_image:
                if check_image.width*check_image.height>40000000:raise HTTPException(413,"Image dimensions exceed the 40-megapixel limit")
        except HTTPException:raise
        except Exception:raise HTTPException(415,"Invalid image file")
    digest=hashlib.sha256(data).hexdigest();c=connect()
    try:
        old=c.execute("SELECT * FROM documents WHERE sha256=?",(digest,)).fetchone()
        if old:return {"duplicate":True,"document":dict(old)}
        DOCS.mkdir(parents=True,exist_ok=True);did=ident();stored=did+ext;tmp=DOCS/("."+stored+".tmp");dest=DOCS/stored
        tmp.write_bytes(data);os.replace(tmp,dest);ocr_text="";ocr_status="unavailable";error=None
        try:
            if ext==".pdf":
                from pypdf import PdfReader
                reader=PdfReader(io.BytesIO(data))
                ocr_text="\n".join((p.extract_text() or "") for p in list(reader.pages)[:100])[:100000]
                if not ocr_text.strip():
                    from pdf2image import convert_from_bytes
                    import pytesseract
                    pages=convert_from_bytes(data,dpi=160,first_page=1,last_page=8)
                    ocr_text="\n".join(pytesseract.image_to_string(page,lang="nld+eng") for page in pages)[:100000]
            else:
                from PIL import Image, ImageOps
                import pytesseract
                with Image.open(io.BytesIO(data)) as source_image:
                    oriented_image = ImageOps.exif_transpose(source_image)
                    ocr_text=pytesseract.image_to_string(oriented_image,lang="nld+eng")[:100000]
            ocr_status="review" if ocr_text.strip() else "empty"
        except Exception as e:error=type(e).__name__
        try:
            c.execute("INSERT INTO documents(id,original_name,stored_name,mime_type,size_bytes,sha256,document_type,ocr_status,ocr_json,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
              (did,name,stored,file.content_type or "application/octet-stream",len(data),digest,document_type,ocr_status,json.dumps({"text":ocr_text,"fields":ocr_field_candidates(ocr_text),"error":error,"review_required":True},ensure_ascii=False),now()))
            audit(c,user,"upload","documents",did,after={"filename":name,"ocr_status":ocr_status})
        except Exception:dest.unlink(missing_ok=True);raise
        return {"duplicate":False,"document":dict(c.execute("SELECT * FROM documents WHERE id=?",(did,)).fetchone())}
    finally:c.close()

@router.get("/invoices",dependencies=[Depends(auth)])
def list_invoices():
    c=connect()
    try:
        return [dict(r) for r in c.execute("SELECT i.*,c.name AS customer_name FROM invoices i JOIN customers c ON c.id=i.customer_id ORDER BY i.created_at DESC LIMIT 1000")]
    finally:c.close()

@router.get("/reports/expenses.csv",dependencies=[Depends(auth)])
def expenses_csv(start:date,end:date):
    if end<start:raise HTTPException(422,"Invalid date range")
    c=connect()
    try:
        rows=c.execute("SELECT expense_date,supplier_name,description,category,net_cents,vat_cents,gross_cents,payment_method,payment_status FROM expenses WHERE expense_date BETWEEN ? AND ? ORDER BY expense_date",(start.isoformat(),end.isoformat())).fetchall()
        out=io.StringIO();w=csv.writer(out);w.writerow(["date","supplier","description","category","net_cents","vat_cents","gross_cents","payment_method","payment_status"]);w.writerows([tuple(r) for r in rows])
        return StreamingResponse(iter([out.getvalue()]),media_type="text/csv",headers={"Content-Disposition":'attachment; filename="expenses.csv"'})
    finally:c.close()

@router.get("/documents",dependencies=[Depends(auth)])
def documents():
    c=connect()
    try:return [dict(r) for r in c.execute("SELECT id,original_name,mime_type,size_bytes,sha256,document_type,ocr_status,created_at FROM documents ORDER BY created_at DESC")]
    finally:c.close()

@router.get("/documents/{did}/ocr",dependencies=[Depends(auth)])
def document_ocr(did:str):
    c=connect()
    try:r=c.execute("SELECT ocr_json,ocr_status FROM documents WHERE id=?",(did,)).fetchone()
    finally:c.close()
    if not r:raise HTTPException(404,"Document not found")
    return {"status":r["ocr_status"],"extraction":json.loads(r["ocr_json"] or "{}"),"requires_human_review":True}

@router.get("/documents/{did}/download",dependencies=[Depends(auth)])
def document_download(did:str):
    c=connect()
    try:r=c.execute("SELECT * FROM documents WHERE id=?",(did,)).fetchone()
    finally:c.close()
    if not r:raise HTTPException(404,"Document not found")
    p=DOCS/r["stored_name"]
    if not p.is_file():raise HTTPException(404,"Document file missing")
    return StreamingResponse(p.open("rb"),media_type=r["mime_type"],headers={"Content-Disposition":f'attachment; filename="{Path(r["original_name"]).name}"'})

def invoice_file(iid):
    c=connect()
    try:
        inv=c.execute("SELECT * FROM invoices WHERE id=?",(iid,)).fetchone()
        if not inv:raise HTTPException(404,"Invoice not found")
        if inv["status"]=="draft":raise HTTPException(409,"Issue invoice before creating PDF")
        snap=json.loads(inv["snapshot_json"] or "{}");data=dict(inv)
        customer=snap.get("customer",{});lines=snap.get("lines") or [dict(x) for x in c.execute("SELECT * FROM invoice_lines WHERE invoice_id=?",(iid,))]
    finally:c.close()
    DOCS.mkdir(parents=True,exist_ok=True);p=DOCS/f"invoice-{iid}.pdf";styles=getSampleStyleSheet()
    story=[Paragraph("Knetterman's Office",styles["Title"]),Paragraph("Invoice "+escape(str(data.get("number",""))),styles["Heading2"]),
      Paragraph("Customer: "+escape(str(customer.get("name","")))+"<br/>"+escape(str(customer.get("address","")))+"<br/>"+escape(str(customer.get("postal_code","")))+" "+escape(str(customer.get("city",""))),styles["BodyText"]),Spacer(1,12)]
    rows=[["Description","Qty","Unit price","VAT","Net","VAT amount"]]
    for x in lines:rows.append([str(x.get("description","")),str(x.get("quantity","")),f"€{int(x.get('unit_price_cents',0))/100:.2f}",str(x.get("vat_rate",""))+"%",f"€{int(x.get('net_cents',0))/100:.2f}",f"€{int(x.get('vat_cents',0))/100:.2f}"])
    t=Table(rows,repeatRows=1,colWidths=[190,35,65,40,55,60]);t.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),colors.HexColor("#dceaf0")),("GRID",(0,0),(-1,-1),.4,colors.grey),("FONTSIZE",(0,0),(-1,-1),8)]))
    story += [t,Spacer(1,12),Paragraph(f"Net €{int(data.get('net_cents',0))/100:.2f} | VAT €{int(data.get('vat_cents',0))/100:.2f} | <b>Total €{int(data.get('gross_cents',0))/100:.2f}</b>",styles["BodyText"]),
      Paragraph(f"Issue date: {data.get('issue_date','')} | Due date: {data.get('due_date') or '—'}",styles["BodyText"])]
    SimpleDocTemplate(str(p),pagesize=A4).build(story)
    c=connect()
    try:c.execute("UPDATE invoices SET pdf_path=? WHERE id=?",(str(p.relative_to(DATA)),iid))
    finally:c.close()
    return p

@router.get("/invoices/{iid}/pdf",dependencies=[Depends(auth)])
def invoice_pdf(iid:str):
    p=invoice_file(iid)
    return StreamingResponse(p.open("rb"),media_type="application/pdf",headers={"Content-Disposition":f'attachment; filename="{p.name}"'})

def csv_table(c,table):
    rows=c.execute(f"SELECT * FROM {table}").fetchall();out=io.StringIO()
    if rows:
        w=csv.writer(out);w.writerow(rows[0].keys());w.writerows([tuple(r) for r in rows])
    return out.getvalue().encode("utf-8-sig")

@router.get("/exports/full.zip",dependencies=[Depends(auth)])
def export_all():
    tables=["settings","suppliers","customers","vehicles","maintenance_rules","maintenance_events","jobs","job_notes","expenses","recurring_expenses","invoices","invoice_lines","credit_notes","payments","payment_allocations","inventory_items","stock_movements","work_sessions","work_breaks","calendar_events","documents","audit_log"]
    c=connect();buf=io.BytesIO();manifest=[]
    try:
        with zipfile.ZipFile(buf,"w",zipfile.ZIP_DEFLATED) as z:
            for table in tables:
                csv_bytes=csv_table(c,table);csv_name="csv/"+table+".csv"
                z.writestr(csv_name,csv_bytes);manifest.append({"path":csv_name,"sha256":hashlib.sha256(csv_bytes).hexdigest()})
                records=[dict(r) for r in c.execute(f"SELECT * FROM {table}").fetchall()]
                json_bytes=json.dumps(records,ensure_ascii=False,default=str).encode("utf-8")
                json_name="json/"+table+".json";z.writestr(json_name,json_bytes)
                manifest.append({"path":json_name,"sha256":hashlib.sha256(json_bytes).hexdigest()})
            for r in c.execute("SELECT * FROM documents").fetchall():
                p=DOCS/r["stored_name"]
                if p.is_file():
                    name="documents/"+r["stored_name"];z.write(p,name);manifest.append({"path":name,"sha256":hashlib.sha256(p.read_bytes()).hexdigest()})
            issued=[dict(r) for r in c.execute("SELECT id FROM invoices WHERE status<>'draft'").fetchall()]
            for inv in issued:
                p=invoice_file(inv["id"]);name="invoice-pdfs/"+p.name;z.write(p,name)
                manifest.append({"path":name,"sha256":hashlib.sha256(p.read_bytes()).hexdigest()})
            z.writestr("manifest.json",json.dumps({"created_at":now(),"format":"kmo-export-v1","files":manifest},indent=2))
    finally:c.close()
    buf.seek(0)
    return StreamingResponse(buf,media_type="application/zip",headers={"Content-Disposition":'attachment; filename="knettermans-office-export.zip"'})

@router.get("/exports/full.xlsx",dependencies=[Depends(auth)])
def export_xlsx():
    from openpyxl import Workbook
    tables=["settings","suppliers","customers","vehicles","maintenance_rules","maintenance_events","jobs","job_notes","expenses","recurring_expenses","invoices","invoice_lines","credit_notes","payments","payment_allocations","inventory_items","stock_movements","work_sessions","work_breaks","calendar_events","documents"]
    c=connect();buf=io.BytesIO();wb=Workbook(write_only=True)
    try:
        for table in tables:
            ws=wb.create_sheet(title=table[:31])
            rows=c.execute(f"SELECT * FROM {table}").fetchall()
            if rows:
                ws.append(list(rows[0].keys()))
                for row in rows:ws.append([v.isoformat() if hasattr(v,"isoformat") else v for v in tuple(row)])
        wb.save(buf)
    finally:c.close()
    buf.seek(0)
    return StreamingResponse(buf,media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",headers={"Content-Disposition":'attachment; filename="knettermans-office-export.xlsx"'})

@router.get("/reports/summary.txt",dependencies=[Depends(auth)])
def summary_txt(start:date,end:date):
    if end<start:raise HTTPException(422,"Invalid date range")
    c=connect()
    try:
        q=lambda sql:int(c.execute(sql,(start.isoformat(),end.isoformat())).fetchone()[0] or 0)
        invoiced=q("SELECT SUM(gross_cents) FROM invoices WHERE issue_date BETWEEN ? AND ? AND status IN ('issued','part_paid','paid')")
        expenses=q("SELECT SUM(gross_cents) FROM expenses WHERE expense_date BETWEEN ? AND ?")
        received=q("SELECT SUM(amount_cents) FROM payments WHERE payment_date BETWEEN ? AND ?")
    finally:c.close()
    body=(f"Knetterman's Office — Period summary\\n{start} to {end}\\n"
          f"Issued invoice gross: EUR {invoiced/100:.2f}\\nExpenses gross: EUR {expenses/100:.2f}\\n"
          f"Payments received: EUR {received/100:.2f}\\nIssued invoices less expenses: EUR {(invoiced-expenses)/100:.2f}\\n"
          "Invoice issue date, expense date and payment date are separate bases. Operational report, not a tax return.\\n")
    return StreamingResponse(iter([body]),media_type="text/plain; charset=utf-8",headers={"Content-Disposition":'attachment; filename="office-summary.txt"'})

@router.get("/reports/summary.pdf",dependencies=[Depends(auth)])
def summary_pdf(start:date,end:date):
    if end<start:raise HTTPException(422,"Invalid date range")
    c=connect()
    try:
        q=lambda sql:int(c.execute(sql,(start.isoformat(),end.isoformat())).fetchone()[0] or 0)
        invoiced=q("SELECT SUM(gross_cents) FROM invoices WHERE issue_date BETWEEN ? AND ? AND status IN ('issued','part_paid','paid')")
        expenses=q("SELECT SUM(gross_cents) FROM expenses WHERE expense_date BETWEEN ? AND ?")
        received=q("SELECT SUM(amount_cents) FROM payments WHERE payment_date BETWEEN ? AND ?")
    finally:c.close()
    buf=io.BytesIO();styles=getSampleStyleSheet()
    story=[Paragraph("Knetterman's Office — Period summary",styles["Title"]),Paragraph(f"{start} to {end}",styles["Heading2"]),
      Paragraph(f"Issued invoice gross: €{invoiced/100:.2f}",styles["BodyText"]),Paragraph(f"Expenses gross: €{expenses/100:.2f}",styles["BodyText"]),
      Paragraph(f"Payments received: €{received/100:.2f}",styles["BodyText"]),Paragraph(f"Issued invoices less expenses: €{(invoiced-expenses)/100:.2f}",styles["Heading2"]),
      Paragraph("Invoice issue date, expense date and payment date are separate bases. Operational report, not a tax return.",styles["BodyText"])]
    SimpleDocTemplate(buf,pagesize=A4).build(story);buf.seek(0)
    return StreamingResponse(buf,media_type="application/pdf",headers={"Content-Disposition":'attachment; filename="office-summary.pdf"'})

def make_backup():
    DATA.mkdir(parents=True,exist_ok=True);DOCS.mkdir(parents=True,exist_ok=True);BACKUPS.mkdir(parents=True,exist_ok=True)
    stamp=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ");tmp=BACKUPS/("."+stamp+".sqlite");target=BACKUPS/("kmo-"+stamp+".zip")
    src=connect();dst=sqlite3.connect(tmp)
    try:src.backup(dst)
    finally:dst.close();src.close()
    files=[]
    try:
        with zipfile.ZipFile(target,"w",zipfile.ZIP_DEFLATED) as z:
            z.write(tmp,"database/office.sqlite3");files.append({"path":"database/office.sqlite3","sha256":hashlib.sha256(tmp.read_bytes()).hexdigest()})
            for p in sorted(DOCS.iterdir()):
                if p.is_file() and not p.name.startswith("."):
                    z.write(p,"documents/"+p.name);files.append({"path":"documents/"+p.name,"sha256":hashlib.sha256(p.read_bytes()).hexdigest()})
            z.writestr("manifest.json",json.dumps({"created_at":now(),"format":"kmo-backup-v1","files":files},indent=2))
    finally:tmp.unlink(missing_ok=True)
    old=sorted(BACKUPS.glob("kmo-*.zip"),key=lambda x:x.stat().st_mtime,reverse=True)
    for p in old[14:]:p.unlink(missing_ok=True)
    return target

def verify_backup(p):
    try:
        with zipfile.ZipFile(p) as z:
            names=z.namelist()
            if "manifest.json" not in names or "database/office.sqlite3" not in names:raise ValueError("Missing required entries")
            m=json.loads(z.read("manifest.json"));checked=0
            for item in m["files"]:
                name=item["path"];pure=PurePosixPath(name)
                if pure.is_absolute() or ".." in pure.parts or name not in names:raise ValueError("Unsafe or missing path")
                if hashlib.sha256(z.read(name)).hexdigest()!=item["sha256"]:raise ValueError("Checksum mismatch: "+name)
                checked+=1
            tmp=BACKUPS/("verify-"+uuid4().hex+".sqlite");tmp.write_bytes(z.read("database/office.sqlite3"))
            try:
                c=sqlite3.connect(tmp);ok=c.execute("PRAGMA integrity_check").fetchone()[0];c.close()
                if ok!="ok":raise ValueError("SQLite integrity check: "+str(ok))
            finally:tmp.unlink(missing_ok=True)
            return {"valid":True,"checked_files":checked,"database_integrity":"ok"}
    except Exception as e:raise HTTPException(422,"Backup verification failed: "+str(e))

@router.get("/admin/backups",dependencies=[Depends(owner)])
def backups():
    BACKUPS.mkdir(parents=True,exist_ok=True)
    return [{"filename":p.name,"size_bytes":p.stat().st_size,"modified_at":datetime.fromtimestamp(p.stat().st_mtime,timezone.utc).isoformat()} for p in sorted(BACKUPS.glob("kmo-*.zip"),key=lambda x:x.stat().st_mtime,reverse=True)]

@router.post("/admin/backups",dependencies=[Depends(owner)])
def create_backup():
    p=make_backup();return {"filename":p.name,"size_bytes":p.stat().st_size,"verification":verify_backup(p)}

@router.get("/admin/backups/{filename}/download",dependencies=[Depends(owner)])
def download_backup(filename:str):
    if Path(filename).name!=filename or not filename.endswith(".zip"):raise HTTPException(400,"Invalid filename")
    p=BACKUPS/filename
    if not p.is_file():raise HTTPException(404,"Backup not found")
    return StreamingResponse(p.open("rb"),media_type="application/zip",headers={"Content-Disposition":"attachment; filename="+p.name})

@router.post("/admin/backups/{filename}/verify",dependencies=[Depends(owner)])
def verify_one(filename:str):
    if Path(filename).name!=filename or not filename.endswith(".zip"):raise HTTPException(400,"Invalid filename")
    p=BACKUPS/filename
    if not p.is_file():raise HTTPException(404,"Backup not found")
    return verify_backup(p)

@router.post("/admin/backups/{filename}/restore",dependencies=[Depends(owner)])
def restore(filename:str,payload:dict,user=Depends(owner)):
    if payload.get("confirm") is not True:raise HTTPException(422,"Set confirm=true to restore")
    if Path(filename).name!=filename or not filename.endswith(".zip"):raise HTTPException(400,"Invalid filename")
    archive=BACKUPS/filename
    if not archive.is_file():raise HTTPException(404,"Backup not found")
    checked=verify_backup(archive);stage=DATA/("restore-"+uuid4().hex);stage.mkdir(parents=True)
    try:
        with zipfile.ZipFile(archive) as z:
            dbfile=stage/"database/office.sqlite3";dbfile.parent.mkdir(parents=True);dbfile.write_bytes(z.read("database/office.sqlite3"))
            for name in z.namelist():
                pure=PurePosixPath(name)
                if pure.is_absolute() or ".." in pure.parts:raise HTTPException(422,"Unsafe archive path")
                if name.startswith("documents/"):
                    p=stage/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(z.read(name))
        before=make_backup()
        src=sqlite3.connect(dbfile);dst=connect()
        try:src.backup(dst)
        finally:dst.close();src.close()
        replacement=stage/"documents";replacement.mkdir(parents=True,exist_ok=True);old=DATA/("documents-old-"+uuid4().hex)
        if DOCS.exists():os.replace(DOCS,old)
        os.replace(replacement,DOCS);shutil.rmtree(old,ignore_errors=True)
        c=connect()
        try:audit(c,user,"restore","backup",filename,after={"pre_restore_backup":before.name,"verification":checked})
        finally:c.close()
        return {"restored":True,"source":filename,"pre_restore_backup":before.name,"verification":checked}
    finally:shutil.rmtree(stage,ignore_errors=True)

async def backup_scheduler():
    while True:
        try:
            BACKUPS.mkdir(parents=True,exist_ok=True)
            today=datetime.now(timezone.utc).strftime("%Y%m%d")
            if not any(p.name.startswith("kmo-"+today) for p in BACKUPS.glob("kmo-*.zip")):
                p=await asyncio.to_thread(make_backup);print("Automatic Office backup:",p.name,flush=True)
        except Exception as e:print("Automatic Office backup failed:",type(e).__name__,str(e),flush=True)
        await asyncio.sleep(3600)
