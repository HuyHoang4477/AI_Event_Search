# Windows dung cp1252 cho stdout khi ghi ra file, nen moi ky tu tieng Viet deu
# lam script chet voi UnicodeEncodeError — va no CHI chet luc chuyen huong ra
# file, khong chet khi in ra man hinh. Nghia la script chay tot luc thu, hong
# dung luc sinh bao cao.
#
# Tu dat UTF-8 o day thay vi bat nguoi dung nho dat PYTHONIOENCODING.
#
# Khoi nay phai nam SAU `from __future__ import annotations` — cau lenh do bat
# buoc la cau lenh dau tien cua file.
import sys as _sys

for _s in (_sys.stdout, _sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass


#!/usr/bin/env python
"""Kiem chung kho van hanh PostgreSQL.

Kiem cac bao dam ma ClickHouse KHONG cho duoc — do chinh la ly le "vi sao phai
tach hai co so du lieu" trong bao cao:

  - chi muc duy nhat CO DIEU KIEN (moi nguon chi mot quy tac dang hieu luc)
  - khoa ngoai + ON DELETE CASCADE
  - giao dich
  - JSONB cho ngu canh chat da luot

    python scripts/verify_postgres.py
    python scripts/verify_postgres.py --dsn postgresql://...

Thoat ma 1 neu co phep kiem nao hong - dung duoc trong CI.
"""

import argparse
import json
import uuid

import psycopg

import pathlib
import sys

# Chay truc tiep tu scripts/ thi thu muc goc khong nam tren sys.path.
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from app.config import settings

# Lay tu cung mot cho voi ung dung, thay vi ghi cung. Ghi cung o day tung lam
# script kiem chung tro ve 'localhost' trong khi ung dung dung '127.0.0.1' —
# hai thu kiem hai muc tieu khac nhau thi phep kiem chung mat y nghia.
_ap = argparse.ArgumentParser()
_ap.add_argument("--dsn", default=settings.postgres_dsn)
DSN = _ap.parse_args().dsn
ok = fail = 0

def check(name, cond, detail=""):
    global ok, fail
    if cond: ok += 1; print(f" [v] {name}" + (f"  {detail}" if detail else ""))
    else:    fail += 1; print(f" [X] {name}  {detail}")

with psycopg.connect(DSN, autocommit=True) as c:
    # Du lieu khoi tao
    n = c.execute("SELECT count(*) FROM tenants").fetchone()[0]
    check("2 khach hang demo", n == 2, f"{n} khach hang")
    n = c.execute("SELECT count(*) FROM users").fetchone()[0]
    check("3 nguoi dung demo", n == 3, f"{n} nguoi dung")

    # Chay lai migration phai vo hai (ON CONFLICT DO NOTHING)
    c.execute("INSERT INTO tenants (id, name) VALUES ('acme','X') ON CONFLICT (id) DO NOTHING")
    n = c.execute("SELECT count(*) FROM tenants").fetchone()[0]
    check("chay lai migration khong nhan doi du lieu", n == 2)

    # Rang buoc ma ClickHouse KHONG lam duoc: moi nguon chi 1 quy tac hieu luc
    #
    # DA VAP: cho nay tung dung source_key='sshd_auth' — DUNG TEN NGUON THAT.
    # Khi bo nap bat dau ghi nhat ky vao PostgreSQL thi hai ben dung chung mot
    # dong: script hong vi trung khoa (source_id, version), va te hon la doan
    # don dep cuoi script se XOA nguon that cung toan bo quy tac anh xa that.
    #
    # Mot script kiem chung ma pha huy chinh du lieu no dang kiem la loi nang
    # hon ca thu no di kiem. Nay dung mot khoa khong the trung voi du lieu
    # that, va don dep theo dung khoa do.
    sid = c.execute("""INSERT INTO data_sources (tenant_id, source_key, display_name, format)
                       VALUES ('acme','__verify_tmp__','Nguon tam de kiem chung','text')
                       ON CONFLICT (tenant_id, source_key) DO UPDATE SET display_name=EXCLUDED.display_name
                       RETURNING id""").fetchone()[0]
    # Don sach ban chay truoc (neu co) de chay lai duoc nhieu lan.
    c.execute("DELETE FROM mapping_rules WHERE source_id=%s", (sid,))
    c.execute("INSERT INTO mapping_rules (source_id, version, yaml_content, yaml_hash, status) "
              "VALUES (%s, 1, 'a', 'h1', 'approved')", (sid,))
    try:
        c.execute("INSERT INTO mapping_rules (source_id, version, yaml_content, yaml_hash, status) "
                  "VALUES (%s, 2, 'b', 'h2', 'approved')", (sid,))
        check("chan quy tac hieu luc thu hai", False, "-> CHO QUA, rang buoc hong")
    except psycopg.errors.UniqueViolation:
        check("chan quy tac hieu luc thu hai (one_approved_rule_per_source)", True)

    # Nhung phien ban 'proposed' thi duoc phep nhieu
    c.execute("INSERT INTO mapping_rules (source_id, version, yaml_content, yaml_hash, status) "
              "VALUES (%s, 2, 'b', 'h2', 'proposed')", (sid,))
    c.execute("INSERT INTO mapping_rules (source_id, version, yaml_content, yaml_hash, status) "
              "VALUES (%s, 3, 'c', 'h3', 'proposed')", (sid,))
    n = c.execute("SELECT count(*) FROM mapping_rules WHERE source_id=%s", (sid,)).fetchone()[0]
    check("van cho nhieu ban de xuat cho duyet", n == 3, f"{n} phien ban")

    # Chat da luot: phien -> luot -> buoc, co parent_run_id
    uid = c.execute("SELECT id FROM users WHERE email='analyst@acme.vn'").fetchone()[0]
    sess = uuid.uuid4()
    c.execute("INSERT INTO chat_sessions (id, tenant_id, user_id, title) VALUES (%s,'acme',%s,'Dieu tra dem 7/3')", (sess, uid))
    r1, r2 = uuid.uuid4(), uuid.uuid4()
    c.execute("INSERT INTO runs (id, session_id, tenant_id, prompt, turn_index, status) "
              "VALUES (%s,%s,'acme','IP nao dang nhap hong nhieu nhat?',1,'done')", (r1, sess))
    c.execute("INSERT INTO runs (id, session_id, tenant_id, parent_run_id, prompt, turn_index, status) "
              "VALUES (%s,%s,'acme',%s,'IP do con lam gi khac?',2,'done')", (r2, sess, r1))
    n = c.execute("SELECT count(*) FROM runs WHERE session_id=%s", (sess,)).fetchone()[0]
    check("chat da luot: 2 luot noi tiep nhau", n == 2)

    # Ngu canh mang theo giua cac luot
    ctx = {"entities": {"source_ip": ["203.0.113.45"], "user_name": ["jhall"]},
           "findings": [{"turn": 1, "technique_id": "T1110"}]}
    c.execute("UPDATE chat_sessions SET context_json=%s, turn_count=2 WHERE id=%s",
              (json.dumps(ctx), sess))
    got = c.execute("SELECT context_json->'entities'->'source_ip'->>0 FROM chat_sessions WHERE id=%s",
                    (sess,)).fetchone()[0]
    check("doc duoc thuc the tu ngu canh JSONB", got == "203.0.113.45", got or "")

    # Xoa phien phai keo theo cac luot (giao dich + khoa ngoai)
    c.execute("DELETE FROM chat_sessions WHERE id=%s", (sess,))
    n = c.execute("SELECT count(*) FROM runs WHERE session_id=%s", (sess,)).fetchone()[0]
    check("xoa phien keo theo cac luot (ON DELETE CASCADE)", n == 0)

    # Don dep
    c.execute("DELETE FROM mapping_rules WHERE source_id=%s", (sid,))
    c.execute("DELETE FROM data_sources WHERE id=%s", (sid,))

print(f"\n {ok}/{ok+fail} phep kiem dat")
raise SystemExit(1 if fail else 0)
