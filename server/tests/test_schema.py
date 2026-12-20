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


def test_migrate_legacy_two_column_settings_table(tmp_path):
    db = tmp_path / "legacy.sqlite"
    c = sqlite3.connect(db)
    c.execute("CREATE TABLE settings(key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    c.execute("INSERT INTO settings(key,value) VALUES('business_name','Old workshop')")
    c.commit()
    c.close()

    c = connect(db)
    migrate(c)
    columns = {r[1] for r in c.execute("PRAGMA table_info(settings)")}
    assert {"key", "value", "updated_at"} <= columns
    assert c.execute("SELECT value FROM settings WHERE key='business_name'").fetchone()[0] == "Old workshop"
    assert c.execute("SELECT value FROM settings WHERE key='invoice_prefix'").fetchone()[0] == "KMO"
    assert c.execute("SELECT count(*) FROM settings").fetchone()[0] >= 8
    c.close()

    # Startup migrations must be safe to run repeatedly.
    c = connect(db)
    migrate(c)
    assert c.execute("SELECT value FROM settings WHERE key='business_name'").fetchone()[0] == "Old workshop"
    c.close()
