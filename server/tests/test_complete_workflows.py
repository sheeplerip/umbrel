import json
import pytest
from fastapi import HTTPException
from starlette.requests import Request
from office.schema import connect, migrate
from office import baseline, complete

def test_owner_setup_login_and_session_auth(tmp_path, monkeypatch):
    monkeypatch.setenv("OFFICE_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("OFFICE_API_TOKEN", "bootstrap-secret")
    c=connect();migrate(c);c.close()
    result=complete.setup(complete.Setup(username="owner",password="correct horse battery staple"),"Bearer bootstrap-secret")
    assert result["created"] is True
    request=Request({"type":"http","method":"POST","path":"/api/auth/login","headers":[],"query_string":b"","server":("test",80),"client":("test",1),"scheme":"http"})
    login=complete.login(complete.Login(username="owner",password="correct horse battery staple"),request)
    assert login["token_type"]=="bearer"
    request=Request({"type":"http","method":"GET","path":"/api/dashboard","headers":[],"query_string":b"","server":("test",80),"client":("test",1),"scheme":"http"})
    principal=baseline.auth(request,"Bearer "+login["access_token"])
    assert principal["username"]=="owner"
    assert principal["role"]=="owner"
    changed=complete.change_password(complete.PasswordChange(current_password="correct horse battery staple",new_password="a different strong password"),principal)
    assert changed["access_token"]
    with pytest.raises(HTTPException):baseline.auth(request,"Bearer "+login["access_token"])
    assert baseline.auth(request,"Bearer "+changed["access_token"])["username"]=="owner"

def test_password_hash_is_not_plaintext_and_verifies():
    encoded=complete.password_hash("correct horse battery staple")
    assert "correct horse battery staple" not in encoded
    assert complete.password_ok("correct horse battery staple",encoded)
    assert not complete.password_ok("wrong password",encoded)

def test_backup_checksum_and_database_integrity(tmp_path, monkeypatch):
    monkeypatch.setenv("OFFICE_DATA_DIR",str(tmp_path))
    complete.DATA=tmp_path
    complete.DOCS=tmp_path/"documents"
    complete.BACKUPS=tmp_path/"backups"
    complete.DOCS.mkdir()
    (complete.DOCS/"receipt-test.pdf").write_bytes(b"%PDF-1.4 test fixture")
    c=connect();migrate(c)
    c.execute("INSERT INTO customers(id,name,created_at,updated_at) VALUES('test-customer','Test customer','now','now')")
    c.close()
    backup=complete.make_backup()
    checked=complete.verify_backup(backup)
    assert checked["valid"] is True
    assert checked["database_integrity"]=="ok"
    assert checked["checked_files"]==2

def test_restore_creates_safety_backup_and_restores_database(tmp_path, monkeypatch):
    monkeypatch.setenv("OFFICE_DATA_DIR",str(tmp_path))
    complete.DATA=tmp_path
    complete.DOCS=tmp_path/"documents"
    complete.BACKUPS=tmp_path/"backups"
    complete.DOCS.mkdir()
    (complete.DOCS/"original.txt").write_text("original document")
    c=connect();migrate(c)
    c.execute("INSERT INTO customers(id,name,created_at,updated_at) VALUES('restore-customer','Before restore','now','now')")
    c.close()
    backup=complete.make_backup()
    c=connect()
    c.execute("UPDATE customers SET name='After backup' WHERE id='restore-customer'")
    c.close()
    result=complete.restore(backup.name,{"confirm":True},{"id":"owner","role":"owner"})
    assert result["restored"] is True
    c=connect()
    assert c.execute("SELECT name FROM customers WHERE id='restore-customer'").fetchone()[0]=="Before restore"
    c.close()
    assert (complete.DOCS/"original.txt").read_text()=="original document"
    assert (complete.BACKUPS/result["pre_restore_backup"]).is_file()

def test_only_one_active_work_timer_can_exist(tmp_path, monkeypatch):
    import sqlite3
    monkeypatch.setenv("OFFICE_DATA_DIR",str(tmp_path))
    c=connect();migrate(c)
    c.execute("INSERT INTO work_sessions(id,work_type,started_at,break_seconds,billable,created_at) VALUES('timer-1','repair','2026-12-20T10:00:00+00:00',0,1,'now')")
    try:
        c.execute("INSERT INTO work_sessions(id,work_type,started_at,break_seconds,billable,created_at) VALUES('timer-2','repair','2026-12-20T10:01:00+00:00',0,1,'now')")
        assert False, "second active timer should be rejected"
    except sqlite3.IntegrityError:
        pass
    c.execute("UPDATE work_sessions SET ended_at='2026-12-20T11:00:00+00:00' WHERE id='timer-1'")
    c.execute("INSERT INTO work_sessions(id,work_type,started_at,break_seconds,billable,created_at) VALUES('timer-2','repair','2026-12-20T11:01:00+00:00',0,1,'now')")
    c.close()

def test_ocr_field_suggestions_are_low_confidence_and_review_required():
    text="Scooter Parts BV\nFactuurnummer: F2026-001\nDatum: 20-12-2026\nTotaal te betalen: EUR 12,34\nBTW bedrag: EUR 2,14"
    fields=complete.ocr_field_candidates(text)
    assert fields["supplier_candidate"]=="Scooter Parts BV"
    assert fields["invoice_number_candidate"]=="F2026-001"
    assert fields["date_candidate"]=="20-12-2026"
    assert fields["total_candidate"]=="12,34"
    assert fields["vat_candidate"]=="2,14"
    assert fields["confidence"]=="low"
    assert fields["review_required"] is True
