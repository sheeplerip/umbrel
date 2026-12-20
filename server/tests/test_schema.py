import sqlite3
from office.schema import connect,migrate
def test_baseline_schema_and_invoice_guards(tmp_path):
 c=connect(tmp_path/"office.sqlite");migrate(c)
 names={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
 assert {"customers","vehicles","jobs","suppliers","expenses","recurring_expenses","invoices","invoice_lines","payments","inventory_items","stock_movements","work_sessions","work_breaks","calendar_events","documents","audit_log"}<=names
 c.execute("INSERT INTO customers(id,name,created_at,updated_at) VALUES('c1','Test','now','now')")
 c.execute("INSERT INTO invoices(id,customer_id,status,net_cents,vat_cents,gross_cents,created_at) VALUES('i1','c1','issued',100,21,121,'now')")
 try:c.execute("UPDATE invoices SET gross_cents=999 WHERE id='i1'");assert False
 except sqlite3.IntegrityError:pass
 c.close()
def test_stock_ledger_is_append_only(tmp_path):
 c=connect(tmp_path/"office.sqlite");migrate(c)
 c.execute("INSERT INTO inventory_items(id,name,quantity,purchase_cost_cents,sale_price_cents,created_at,updated_at) VALUES('p1','Carburettor',0,500,1000,'now','now')")
 c.execute("INSERT INTO stock_movements(id,item_id,movement_type,quantity_delta,occurred_at) VALUES('m1','p1','opening',3,'now')")
 assert c.execute("SELECT quantity FROM inventory_items WHERE id='p1'").fetchone()[0]==3
 try:c.execute("DELETE FROM stock_movements WHERE id='m1'");assert False
 except sqlite3.IntegrityError:pass
 c.close()
