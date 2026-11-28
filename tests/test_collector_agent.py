"""Agent collector: backfill, chuẩn hoá thời gian, checkpoint, xoay log."""
import json
import threading
from datetime import datetime, timedelta, timezone

import pytest

from collector import agent, sshd
from collector.common import Backfill, Config

UTC = timezone.utc
NOW = datetime(2026, 3, 8, 12, 0, tzinfo=UTC)


def cfg(tmp_path, **kw):
    return Config(url="http://x", token="t", source="sshd_auth", state_dir=tmp_path, **kw)


# ── Backfill ─────────────────────────────────────────────────────────
def test_backfill_parse():
    assert Backfill.parse("24h", NOW).since == NOW - timedelta(hours=24)
    assert Backfill.parse("7d", NOW).since == NOW - timedelta(days=7)
    assert Backfill.parse("30d", NOW).since == NOW - timedelta(days=30)
    assert Backfill.parse("all", NOW).since is None
    b = Backfill.parse("custom:2026-03-01T00:00:00Z..2026-03-02T00:00:00Z")
    assert b.since == datetime(2026, 3, 1, tzinfo=UTC) and b.until == datetime(2026, 3, 2, tzinfo=UTC)
    with pytest.raises(ValueError):
        Backfill.parse("2 tuần")
    with pytest.raises(ValueError):
        Backfill.parse("custom:2026-03-02T00:00:00Z..2026-03-01T00:00:00Z")


# ── thời gian ────────────────────────────────────────────────────────
def test_dec31_doc_sau_nua_dem_khong_sang_nam_sau():
    now = datetime(2027, 1, 1, 0, 5, tzinfo=UTC)
    t = sshd.bsd_to_utc("Dec", 31, 23, 59, 58, now, UTC)
    assert t == datetime(2026, 12, 31, 23, 59, 58, tzinfo=UTC)


def test_chuan_hoa_bsd_giu_raw_va_doi_utc():
    tz = timezone(timedelta(hours=7))
    line, t, ok = sshd.normalize_line(
        "Mar  7 03:12:41 mail sshd[1]: Failed password for bob from 1.2.3.4 port 5 ssh2",
        NOW, tz)
    assert ok and t == datetime(2026, 3, 6, 20, 12, 41, tzinfo=UTC)
    assert line.startswith("2026-03-06T20:12:41+00:00 mail sshd[1]:")
    assert line.endswith('aes_raw_ts="Mar  7 03:12:41"')


def test_chuan_hoa_iso_sang_utc():
    line, t, _ = sshd.normalize_line(
        "2026-03-07T10:00:00.5+07:00 h sshd[2]: x", NOW)
    assert t == datetime(2026, 3, 7, 3, 0, 0, 500000, tzinfo=UTC)
    assert 'aes_raw_ts="2026-03-07T10:00:00.5+07:00"' in line


# ── file mode ────────────────────────────────────────────────────────
def L(sec, msg="Failed password for bob from 1.2.3.4 port 5 ssh2"):
    return f"Mar  7 03:00:{sec:02d} h sshd[9]: {msg}\n"


def test_file_khong_tieu_thu_dong_do_dang_va_bo_dong_khong_phai_sshd(tmp_path):
    f = tmp_path / "auth.log"
    f.write_text(L(1) + "Mar  7 03:00:02 h cron[1]: job\n" + L(3).rstrip("\n"))
    c = sshd.read_file({}, f, 100, NOW, UTC)
    assert len(c.items) == 1                       # dòng 1; cron bị lọc; dòng 3 dở dang
    assert c.tail["file_offset"] == len(L(1)) + len("Mar  7 03:00:02 h cron[1]: job\n")
    f.write_text(f.read_text() + "\n")             # dòng 3 hoàn tất
    c2 = sshd.read_file(c.tail, f, 100, NOW, UTC)
    assert len(c2.items) == 1 and 'aes_raw_ts="Mar  7 03:00:03"' in c2.items[0]


def test_file_gioi_han_lo_va_more(tmp_path):
    f = tmp_path / "auth.log"
    f.write_text("".join(L(i) for i in range(10)))
    c = sshd.read_file({}, f, 4, NOW, UTC)
    assert len(c.items) == 4 and c.more
    assert c.marks[-1]["file_offset"] == sum(len(L(i)) for i in range(4))


def test_file_loc_theo_since_va_dung_o_until(tmp_path):
    f = tmp_path / "auth.log"
    f.write_text("".join(L(i) for i in range(10)))
    st = {"backfill": {"since": "2026-03-07T03:00:03+00:00",
                       "until": "2026-03-07T03:00:06+00:00", "done": False}}
    c = sshd.read_file(st, f, 100, NOW, UTC)
    assert len(c.items) == 4                       # giây 3,4,5,6
    assert c.reached_until
    st["backfill"]["done"] = True
    st.update(c.tail)
    assert len(sshd.read_file(st, f, 100, NOW, UTC).items) == 3   # giây 7,8,9


def test_file_xoay_vong_doc_not_file_cu_roi_sang_file_moi(tmp_path):
    f = tmp_path / "auth.log"
    f.write_text(L(1) + L(2))
    c = sshd.read_file({}, f, 100, NOW, UTC)
    state = dict(c.tail)
    f.write_text(f.read_text() + L(3))              # dòng 3 ghi vào file cũ trước khi xoay
    f.rename(tmp_path / "auth.log.1")
    f.write_text(L(4))                              # file mới, inode mới
    seen = []
    for _ in range(3):
        c = sshd.read_file(state, f, 100, NOW, UTC)
        seen += c.items
        state.update(c.marks[-1] if c.marks else {})
        state.update(c.tail)
    assert [s.split("aes_raw_ts=")[1] for s in seen] == [
        '"Mar  7 03:00:03"', '"Mar  7 03:00:04"']


def test_file_bi_cat_ngan_doc_lai_tu_dau(tmp_path):
    f = tmp_path / "auth.log"
    f.write_text(L(1) + L(2))
    st = dict(sshd.read_file({}, f, 100, NOW, UTC).tail)
    f.write_text(L(5))                              # copytruncate: nhỏ hơn offset, cùng inode
    c = sshd.read_file(st, f, 100, NOW, UTC)
    assert len(c.items) == 1


# ── journald ─────────────────────────────────────────────────────────
class FakeProc:
    def __init__(self, records, rc=0, err=""):
        self.stdout = iter(json.dumps(r) + "\n" for r in records)
        self.stderr = type("E", (), {"read": lambda s: err, "close": lambda s: None})()
        self.returncode, self.killed = rc, False

    def kill(self):
        self.killed = True

    def wait(self):
        return self.returncode


def jrec(i, base=1772852400):                       # 2026-03-07T03:00:00Z
    return {"__REALTIME_TIMESTAMP": str((base + i) * 10**6), "__CURSOR": f"c{i}",
            "_HOSTNAME": "h", "SYSLOG_PID": "7",
            "MESSAGE": "Failed password for bob from 1.2.3.4 port 5 ssh2"}


def test_journal_lay_n_ban_ghi_dau_sau_cursor_va_giet_tien_trinh():
    seen = {}

    def popen(args, **kw):
        seen["args"] = args
        seen["p"] = FakeProc([jrec(i) for i in range(10)])
        return seen["p"]

    c = sshd.read_journal({"cursor": "c0"}, 3, popen)
    assert len(c.items) == 3 and c.more and seen["p"].killed
    assert c.tail["cursor"] == "c2"
    assert "--after-cursor" in seen["args"] and "--since" not in seen["args"]
    assert "-n" not in seen["args"]
    assert [seen["args"][i + 1] for i, arg in enumerate(seen["args"]) if arg == "-t"] == [
        "sshd", "sshd-session", "sshd-auth", "ssh",
    ]
    assert c.items[0].startswith("2026-03-07T")


def test_journal_chua_co_cursor_dung_since_va_until_loc_o_python():
    st = {"backfill": {"since": "2026-03-07T00:00:00+00:00",
                       "until": "2026-03-07T03:00:02+00:00", "done": False}}
    seen = {}

    def popen(args, **kw):
        seen["args"] = args
        return FakeProc([jrec(i) for i in range(6)])

    c = sshd.read_journal(st, 100, popen)
    assert "--since" in seen["args"] and "--after-cursor" not in seen["args"]
    assert len(c.items) == 3 and c.reached_until     # giây 0,1,2


def test_journal_loi_thi_nem_ra():
    with pytest.raises(RuntimeError):
        sshd.read_journal({}, 10, lambda a, **k: FakeProc([], rc=1, err="Permission denied"))


def test_log_linux_tu_file_va_journal_khop_mapping(tmp_path):
    from app.data.mapping import spec
    from app.data.pipeline import map_rows

    path = tmp_path / "auth.log"
    path.write_text(
        "Mar  7 10:00:00 h sshd-session[9]: Accepted publickey for bob from 2001:db8::1 port 5 ssh2\n"
        "Mar  7 10:00:01 h cron[9]: printed sshd[1]: Failed password\n"
    )
    file_chunk = sshd.read_file({}, path, 10, NOW, timezone(timedelta(hours=7)))
    record = jrec(0) | {
        "SYSLOG_IDENTIFIER": "sshd-auth",
        "MESSAGE": "pam_unix(sshd-auth:auth): authentication failure; rhost=192.0.2.1 user=bob",
    }
    journal_chunk = sshd.read_journal({}, 10, lambda *a, **kw: FakeProc([record]))
    assert len(file_chunk.items) == len(journal_chunk.items) == 1
    rule = spec.load("mappings/sources/sshd_auth.yaml")
    rows, unparsed, stats = map_rows(rule, file_chunk.items + journal_chunk.items, "acme")

    assert not unparsed and stats.parse_rate == 1.0
    assert [row["event_outcome"] for row in rows] == ["success", "failure"]
    assert [row["source_ip"] for row in rows] == ["2001:db8::1", "192.0.2.1"]
    assert all(row["timestamp"] == datetime(2026, 3, 7, 3, tzinfo=UTC) for row in rows)
    assert rows[1]["auth_failure_reason"] == "bad_password"
    assert 'aes_raw_ts="Mar  7 10:00:00"' in rows[0]["message"]


# ── vòng gửi / checkpoint ────────────────────────────────────────────
class FakeClient:
    def __init__(self, fail_on=()):
        self.calls, self.fail_on = [], set(fail_on)

    def post(self, path, json=None):
        n = len(self.calls)
        self.calls.append((path, json))
        status = 500 if n in self.fail_on else 200
        return type("R", (), {
            "status_code": status,
            "raise_for_status": lambda s: (_ for _ in ()).throw(RuntimeError("500")) if status == 500 else None,
            "json": lambda s: {"accepted": len(json["events"]), "duplicates": 0, "unparsed": 0}})()


def test_state_chi_tien_sau_khi_server_nhan(tmp_path):
    f = tmp_path / "auth.log"
    f.write_text("".join(L(i) for i in range(6)))
    c = cfg(tmp_path, batch_size=2, linux_mode="file", syslog_file=f)
    st = {}
    agent.init_backfill(st, Backfill(None))
    sp = tmp_path / "state.json"
    client = FakeClient(fail_on={1})               # lô thứ 2 hỏng
    with pytest.raises(RuntimeError):
        agent.run_cycle(c, agent.SOURCES["sshd_auth"], client, st, sp, "r", threading.Event())
    saved = json.loads(sp.read_text())
    assert saved["file_offset"] == 2 * len(L(0))   # chỉ lô 1 được ghi nhận
    # chạy lại: gửi tiếp từ đúng lô bị hỏng, tổng cộng đủ 6 dòng, không bỏ sót
    client2 = FakeClient()
    n = agent.run_cycle(c, agent.SOURCES["sshd_auth"], client2, saved, sp, "r", threading.Event())
    assert n == 4 and json.loads(sp.read_text())["file_offset"] == 6 * len(L(0))


def test_backfill_duoc_chot_lan_dau():
    st = {}
    agent.init_backfill(st, Backfill(NOW - timedelta(days=7)))
    first = dict(st["backfill"])
    agent.init_backfill(st, Backfill(NOW - timedelta(hours=1)))   # cấu hình đổi: không ảnh hưởng
    assert st["backfill"] == first


# ── Windows ──────────────────────────────────────────────────────────
def test_windows_checkpoint_theo_record_id_lon_nhat_da_gui_va_loc_until():
    from collector import windows
    evs = [{"RecordId": i, "EventCode": "4625", "TimeCreated": f"2026-03-07T03:00:{i:02d}.1234567Z"}
           for i in (3, 1, 2)]                       # PowerShell trả lộn xộn → agent sắp theo RecordId
    seen = {}

    def runner(env):
        seen.update(env)
        return json.dumps(evs)

    c = windows.read_events({"record_id": 0, "backfill": {
        "since": "2026-03-07T00:00:00+00:00", "until": None, "done": True}}, 3, runner)
    assert [e["RecordId"] for e in c.items] == [1, 2, 3] and c.tail["record_id"] == 3 and c.more
    assert seen["AES_SINCE"] == "2026-03-07T00:00:00.000Z" and "4625" in seen["AES_EVENT_IDS"]
    # đã có checkpoint thì không lọc theo since nữa
    windows.read_events({"record_id": 3, "backfill": {"since": "2026-03-07T00:00:00+00:00",
                                                       "done": True}}, 3, runner)
    assert seen["AES_SINCE"] == ""
    c2 = windows.read_events({"backfill": {"since": None, "until": "2026-03-07T03:00:02+00:00",
                                           "done": False}}, 10, runner)
    assert [e["RecordId"] for e in c2.items] == [1] and c2.reached_until


# ── file cấu hình (dịch vụ nền) ──────────────────────────────────────
def test_doc_file_cau_hinh_bo_chu_thich_ngoac_va_bom(tmp_path):
    f = tmp_path / "collector.env"
    f.write_bytes("﻿# chú thích\n\nAES_URL=https://srv/\nexport AES_BACKFILL=\"7d\"\n"
                  "AES_COLLECTOR_TOKEN='a=b'\nkhông có dấu bằng\n".encode("utf-8"))
    assert agent.read_env_file(f) == {"AES_URL": "https://srv/", "AES_BACKFILL": "7d",
                                      "AES_COLLECTOR_TOKEN": "a=b"}


def test_load_config_env_uu_tien_hon_file(tmp_path, monkeypatch):
    for k in ("AES_URL", "AES_COLLECTOR_TOKEN", "AES_SOURCE", "AES_POLL_SEC", "AES_LOG_FILE",
              "AES_STATE_DIR", "AES_CONFIG"):
        monkeypatch.delenv(k, raising=False)
    f = tmp_path / "collector.env"
    f.write_text(f"AES_URL=https://file/\nAES_COLLECTOR_TOKEN=tok\nAES_SOURCE=sshd_auth\n"
                 f"AES_POLL_SEC=30\nAES_STATE_DIR={tmp_path}\nAES_LOG_FILE={tmp_path}/a.log\n")
    monkeypatch.setenv("AES_POLL_SEC", "60")
    c, a = agent.load_config(["--config", str(f), "--once"])
    assert (c.url, c.token, c.poll_sec, c.state_dir) == ("https://file", "tok", 60, tmp_path)
    assert a.log_file == f"{tmp_path}/a.log" and a.once
    monkeypatch.setenv("AES_CONFIG", str(f))           # AES_CONFIG thay cho --config
    assert agent.load_config([])[0].token == "tok"


def test_load_config_file_khong_ton_tai_bao_loi(tmp_path):
    with pytest.raises(SystemExit):
        agent.load_config(["--config", str(tmp_path / "khong-co.env")])


def test_file_chua_tung_ton_tai_bao_loi_nhung_dang_xoay_vong_thi_bo_qua(tmp_path):
    missing = tmp_path / "khong-co.log"
    with pytest.raises(FileNotFoundError):
        sshd.read_file({}, missing, 10, NOW, UTC)
    assert sshd.read_file({"file_inode": 123, "file_offset": 5}, missing, 10, NOW, UTC).items == []
