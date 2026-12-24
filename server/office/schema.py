"""Versioned SQLite schema for Knetterman's Office."""
import os,sqlite3
from pathlib import Path
SCHEMA_VERSION=5
DDL="""CREATE TABLE IF NOT EXISTS schema_migrations(version INTEGER PRIMARY KEY,applied_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT NOT NULL,updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY,username TEXT UNIQUE NOT NULL,password_hash TEXT NOT NULL,role TEXT NOT NULL CHECK(role IN ('owner','staff','readonly')),active INTEGER NOT NULL DEFAULT 1,created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sessions(id TEXT PRIMARY KEY,user_id TEXT NOT NULL REFERENCES users(id),token_hash TEXT UNIQUE NOT NULL,expires_at TEXT NOT NULL,created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS pairing_codes(id TEXT PRIMARY KEY,user_id TEXT NOT NULL REFERENCES users(id),code_hash TEXT UNIQUE NOT NULL,expires_at TEXT NOT NULL,created_at TEXT NOT NULL,used_at TEXT);
CREATE TABLE IF NOT EXISTS auth_attempts(id TEXT PRIMARY KEY,username TEXT NOT NULL,attempted_at TEXT NOT NULL,success INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS idx_auth_attempts_username_time ON auth_attempts(username,attempted_at);
CREATE TABLE IF NOT EXISTS audit_log(id TEXT PRIMARY KEY,user_id TEXT,action TEXT NOT NULL,entity_type TEXT NOT NULL,entity_id TEXT,before_json TEXT,after_json TEXT,created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS suppliers(id TEXT PRIMARY KEY,name TEXT NOT NULL,email TEXT,phone TEXT,address TEXT,kvk TEXT,vat_id TEXT,notes TEXT,created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS customers(id TEXT PRIMARY KEY,name TEXT NOT NULL,email TEXT,phone TEXT,address TEXT,postal_code TEXT,city TEXT,notes TEXT,created_at TEXT NOT NULL,updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS vehicles(id TEXT PRIMARY KEY,customer_id TEXT NOT NULL REFERENCES customers(id),make TEXT,model TEXT,registration TEXT,frame_number TEXT,engine_number TEXT,year INTEGER,mileage INTEGER CHECK(mileage IS NULL OR mileage>=0),notes TEXT,created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS maintenance_rules(id TEXT PRIMARY KEY,make TEXT,model TEXT,interval_km INTEGER,interval_months INTEGER,description TEXT NOT NULL,active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS maintenance_events(id TEXT PRIMARY KEY,vehicle_id TEXT NOT NULL REFERENCES vehicles(id),job_id TEXT,service_date TEXT NOT NULL,mileage INTEGER,notes TEXT,next_due_date TEXT,next_due_mileage INTEGER,created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,customer_id TEXT NOT NULL REFERENCES customers(id),vehicle_id TEXT REFERENCES vehicles(id),title TEXT NOT NULL,description TEXT,status TEXT NOT NULL DEFAULT 'open',opened_on TEXT NOT NULL,closed_on TEXT,warranty_until TEXT,follow_up_notes TEXT,created_at TEXT NOT NULL,updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS job_notes(id TEXT PRIMARY KEY,job_id TEXT NOT NULL REFERENCES jobs(id),note TEXT NOT NULL,photo_document_id TEXT,created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS expense_categories(id TEXT PRIMARY KEY,name TEXT UNIQUE NOT NULL,kind TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS expenses(id TEXT PRIMARY KEY,client_id TEXT,supplier_id TEXT REFERENCES suppliers(id),supplier_name TEXT,description TEXT NOT NULL,category_id TEXT REFERENCES expense_categories(id),category TEXT NOT NULL,expense_date TEXT NOT NULL,net_cents INTEGER NOT NULL CHECK(net_cents>=0),vat_cents INTEGER NOT NULL CHECK(vat_cents>=0),gross_cents INTEGER NOT NULL,payment_method TEXT,payment_status TEXT NOT NULL DEFAULT 'paid',document_id TEXT,notes TEXT,created_at TEXT NOT NULL,updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS recurring_expenses(id TEXT PRIMARY KEY,supplier_id TEXT REFERENCES suppliers(id),title TEXT NOT NULL,category TEXT NOT NULL,frequency TEXT NOT NULL,amount_cents INTEGER NOT NULL,vat_cents INTEGER NOT NULL DEFAULT 0,payment_method TEXT,start_date TEXT NOT NULL,end_date TEXT,next_due_date TEXT NOT NULL,active INTEGER NOT NULL DEFAULT 1,created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS invoices(id TEXT PRIMARY KEY,customer_id TEXT NOT NULL REFERENCES customers(id),job_id TEXT REFERENCES jobs(id),status TEXT NOT NULL DEFAULT 'draft',number TEXT UNIQUE,issue_date TEXT,service_date TEXT,due_date TEXT,currency TEXT NOT NULL DEFAULT 'EUR',net_cents INTEGER NOT NULL DEFAULT 0,vat_cents INTEGER NOT NULL DEFAULT 0,gross_cents INTEGER NOT NULL DEFAULT 0,paid_cents INTEGER NOT NULL DEFAULT 0,notes TEXT,snapshot_json TEXT,pdf_path TEXT,created_at TEXT NOT NULL,issued_at TEXT);
CREATE TABLE IF NOT EXISTS invoice_lines(id TEXT PRIMARY KEY,invoice_id TEXT NOT NULL REFERENCES invoices(id),description TEXT NOT NULL,quantity TEXT NOT NULL,unit TEXT NOT NULL DEFAULT 'stuk',unit_price_cents INTEGER NOT NULL,vat_rate TEXT NOT NULL,net_cents INTEGER NOT NULL,vat_cents INTEGER NOT NULL,line_type TEXT NOT NULL DEFAULT 'service',inventory_item_id TEXT);
CREATE TABLE IF NOT EXISTS credit_notes(id TEXT PRIMARY KEY,invoice_id TEXT NOT NULL REFERENCES invoices(id),number TEXT UNIQUE NOT NULL,issue_date TEXT NOT NULL,reason TEXT NOT NULL,net_cents INTEGER NOT NULL,vat_cents INTEGER NOT NULL,gross_cents INTEGER NOT NULL,created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS payments(id TEXT PRIMARY KEY,invoice_id TEXT NOT NULL REFERENCES invoices(id),payment_date TEXT NOT NULL,amount_cents INTEGER NOT NULL CHECK(amount_cents>0),method TEXT NOT NULL,reference TEXT,created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS payment_allocations(id TEXT PRIMARY KEY,payment_id TEXT NOT NULL REFERENCES payments(id),invoice_id TEXT NOT NULL REFERENCES invoices(id),amount_cents INTEGER NOT NULL CHECK(amount_cents>0));
CREATE TABLE IF NOT EXISTS inventory_items(id TEXT PRIMARY KEY,sku TEXT UNIQUE,name TEXT NOT NULL,category TEXT,condition TEXT NOT NULL DEFAULT 'used',quantity INTEGER NOT NULL DEFAULT 0,purchase_cost_cents INTEGER NOT NULL DEFAULT 0,sale_price_cents INTEGER NOT NULL DEFAULT 0,location TEXT,supplier_id TEXT REFERENCES suppliers(id),notes TEXT,active INTEGER NOT NULL DEFAULT 1,created_at TEXT NOT NULL,updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS stock_movements(id TEXT PRIMARY KEY,item_id TEXT NOT NULL REFERENCES inventory_items(id),movement_type TEXT NOT NULL,quantity_delta INTEGER NOT NULL CHECK(quantity_delta<>0),unit_cost_cents INTEGER,reason TEXT,job_id TEXT REFERENCES jobs(id),expense_id TEXT REFERENCES expenses(id),invoice_line_id TEXT REFERENCES invoice_lines(id),occurred_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS work_sessions(id TEXT PRIMARY KEY,customer_id TEXT REFERENCES customers(id),job_id TEXT REFERENCES jobs(id),work_type TEXT NOT NULL,description TEXT,started_at TEXT NOT NULL,ended_at TEXT,break_seconds INTEGER NOT NULL DEFAULT 0,billable INTEGER NOT NULL DEFAULT 1,hourly_rate_cents INTEGER,created_at TEXT NOT NULL,CHECK(ended_at IS NULL OR ended_at>started_at));
CREATE TABLE IF NOT EXISTS work_breaks(id TEXT PRIMARY KEY,session_id TEXT NOT NULL REFERENCES work_sessions(id),started_at TEXT NOT NULL,ended_at TEXT,deducted INTEGER NOT NULL DEFAULT 1);
CREATE TRIGGER IF NOT EXISTS one_active_work_session_insert BEFORE INSERT ON work_sessions WHEN NEW.ended_at IS NULL AND EXISTS(SELECT 1 FROM work_sessions WHERE ended_at IS NULL) BEGIN SELECT RAISE(ABORT,'a work session is already running'); END;
CREATE TRIGGER IF NOT EXISTS one_active_work_session_update BEFORE UPDATE OF ended_at ON work_sessions WHEN NEW.ended_at IS NULL AND EXISTS(SELECT 1 FROM work_sessions WHERE ended_at IS NULL AND id<>OLD.id) BEGIN SELECT RAISE(ABORT,'a work session is already running'); END;
CREATE TABLE IF NOT EXISTS calendar_events(id TEXT PRIMARY KEY,title TEXT NOT NULL,event_type TEXT NOT NULL,starts_at TEXT NOT NULL,ends_at TEXT,customer_id TEXT REFERENCES customers(id),vehicle_id TEXT REFERENCES vehicles(id),job_id TEXT REFERENCES jobs(id),invoice_id TEXT REFERENCES invoices(id),notes TEXT,reminder_minutes INTEGER,completed INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS documents(id TEXT PRIMARY KEY,original_name TEXT NOT NULL,stored_name TEXT NOT NULL UNIQUE,mime_type TEXT NOT NULL,size_bytes INTEGER NOT NULL,sha256 TEXT NOT NULL,document_type TEXT NOT NULL DEFAULT 'other',supplier_id TEXT REFERENCES suppliers(id),expense_id TEXT REFERENCES expenses(id),invoice_id TEXT REFERENCES invoices(id),ocr_status TEXT NOT NULL DEFAULT 'pending',ocr_json TEXT,created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS idx_vehicles_customer ON vehicles(customer_id);
CREATE INDEX IF NOT EXISTS idx_jobs_customer ON jobs(customer_id);
CREATE INDEX IF NOT EXISTS idx_expenses_date ON expenses(expense_date);
CREATE INDEX IF NOT EXISTS idx_invoices_dates ON invoices(issue_date,due_date);
CREATE INDEX IF NOT EXISTS idx_sessions_started ON work_sessions(started_at);
CREATE INDEX IF NOT EXISTS idx_calendar_starts ON calendar_events(starts_at);
CREATE INDEX IF NOT EXISTS idx_stock_item ON stock_movements(item_id,occurred_at);
CREATE INDEX IF NOT EXISTS idx_documents_hash ON documents(sha256);
CREATE TRIGGER IF NOT EXISTS invoice_issued_no_update BEFORE UPDATE ON invoices WHEN OLD.status<>'draft' AND (NEW.customer_id<>OLD.customer_id OR NEW.job_id IS NOT OLD.job_id OR NEW.number IS NOT OLD.number OR NEW.issue_date IS NOT OLD.issue_date OR NEW.service_date IS NOT OLD.service_date OR NEW.due_date IS NOT OLD.due_date OR NEW.net_cents<>OLD.net_cents OR NEW.vat_cents<>OLD.vat_cents OR NEW.gross_cents<>OLD.gross_cents OR NEW.snapshot_json IS NOT OLD.snapshot_json) BEGIN SELECT RAISE(ABORT,'issued invoice content is immutable'); END;
CREATE TRIGGER IF NOT EXISTS invoice_line_immutable_insert BEFORE INSERT ON invoice_lines WHEN (SELECT status FROM invoices WHERE id=NEW.invoice_id)<>'draft' BEGIN SELECT RAISE(ABORT,'issued invoice lines are immutable'); END;
CREATE TRIGGER IF NOT EXISTS invoice_line_immutable_update BEFORE UPDATE ON invoice_lines WHEN (SELECT status FROM invoices WHERE id=OLD.invoice_id)<>'draft' BEGIN SELECT RAISE(ABORT,'issued invoice lines are immutable'); END;
CREATE TRIGGER IF NOT EXISTS invoice_line_immutable_delete BEFORE DELETE ON invoice_lines WHEN (SELECT status FROM invoices WHERE id=OLD.invoice_id)<>'draft' BEGIN SELECT RAISE(ABORT,'issued invoice lines are immutable'); END;
CREATE TRIGGER IF NOT EXISTS stock_movement_apply AFTER INSERT ON stock_movements BEGIN UPDATE inventory_items SET quantity=quantity+NEW.quantity_delta,updated_at=NEW.occurred_at WHERE id=NEW.item_id; END;
CREATE TRIGGER IF NOT EXISTS stock_movement_no_update BEFORE UPDATE ON stock_movements BEGIN SELECT RAISE(ABORT,'stock movements are immutable'); END;
CREATE TRIGGER IF NOT EXISTS stock_movement_no_delete BEFORE DELETE ON stock_movements BEGIN SELECT RAISE(ABORT,'stock movements cannot be deleted'); END;
"""
def connect(db_path=None):
 p=Path(db_path or os.getenv("OFFICE_DB_PATH",Path(os.getenv("OFFICE_DATA_DIR","./office-data"))/"office.sqlite3"));p.parent.mkdir(parents=True,exist_ok=True)
 c=sqlite3.connect(p,timeout=30,isolation_level=None);c.row_factory=sqlite3.Row;c.execute("PRAGMA foreign_keys=ON");c.execute("PRAGMA busy_timeout=30000");c.execute("PRAGMA journal_mode=WAL");return c
def migrate(c):
 c.executescript(DDL)
 # Additive compatibility for databases created by the earlier preview. Existing rows are preserved.
 additions={
 "settings":{"updated_at":"TEXT NOT NULL DEFAULT ''"},
 "customers":{"updated_at":"TEXT NOT NULL DEFAULT ''"},
 "vehicles":{"year":"INTEGER"},
 "jobs":{"warranty_until":"TEXT","follow_up_notes":"TEXT","created_at":"TEXT NOT NULL DEFAULT ''","updated_at":"TEXT NOT NULL DEFAULT ''"},
 "expenses":{"client_id":"TEXT","supplier_id":"TEXT","supplier_name":"TEXT","category_id":"TEXT","payment_status":"TEXT NOT NULL DEFAULT 'paid'","updated_at":"TEXT NOT NULL DEFAULT ''"},
 "recurring_expenses":{},
 "invoices":{"currency":"TEXT NOT NULL DEFAULT 'EUR'","paid_cents":"INTEGER NOT NULL DEFAULT 0","snapshot_json":"TEXT","pdf_path":"TEXT"},
 "invoice_lines":{"unit":"TEXT NOT NULL DEFAULT 'stuk'","line_type":"TEXT NOT NULL DEFAULT 'service'","inventory_item_id":"TEXT"},
 "inventory_items":{"supplier_id":"TEXT","active":"INTEGER NOT NULL DEFAULT 1","updated_at":"TEXT NOT NULL DEFAULT ''"},
 "stock_movements":{"expense_id":"TEXT","invoice_line_id":"TEXT"},
 "work_sessions":{"created_at":"TEXT NOT NULL DEFAULT ''"},
 "documents":{"document_type":"TEXT NOT NULL DEFAULT 'other'","supplier_id":"TEXT","expense_id":"TEXT","invoice_id":"TEXT","ocr_status":"TEXT NOT NULL DEFAULT 'pending'","ocr_json":"TEXT"}
 }
 for table,cols in additions.items():
  existing={r[1] for r in c.execute(f"PRAGMA table_info({table})")}
  for name,decl in cols.items():
   if name not in existing:c.execute(f"ALTER TABLE {table} ADD COLUMN {name} {decl}")
 c.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_expenses_client_id ON expenses(client_id) WHERE client_id IS NOT NULL")
 c.execute("INSERT OR IGNORE INTO schema_migrations VALUES(?,datetime('now'))",(SCHEMA_VERSION,))
 defaults={"invoice_prefix":"KMO","invoice_next_sequence":"1","business_name":"Knetterman's Office","business_country":"NL","currency":"EUR","vat_mode":"configurable","work_reminder_interval_minutes":"120","work_reminder_break_minutes":"10"}
 c.executemany("INSERT OR IGNORE INTO settings(key,value,updated_at) VALUES(?,?,datetime('now'))",[(k,v) for k,v in defaults.items()])
 cats=[("stock","Stock / parts for resale","inventory"),("consumed-parts","Parts consumed in jobs","consumed_parts"),("consumables","Consumables","consumables"),("tools","Tools and equipment","asset"),("transport","Transport and fuel","transport"),("online","Online purchases","online"),("private-used","Private / used purchases","private_used"),("other","Other","other")]
 c.executemany("INSERT OR IGNORE INTO expense_categories VALUES(?,?,?)",cats)
