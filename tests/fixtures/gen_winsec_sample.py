"""Sinh dữ liệu mẫu Windows Security 4624/4625.

Dùng chr(92) cho dấu gạch chéo ngược thay vì viết thẳng: chuỗi đi qua nhiều
tầng escape (heredoc của shell, literal của Python, escape của JSON) và rất dễ
biến dạng âm thầm. Đã vấp: "CORP\\alice" viết thẳng bị Python hiểu `\\a` là ký
tự BELL, nên tên người dùng ra "corplice" thay vì "alice".

    python tests/fixtures/gen_winsec_sample.py
"""

import json
import pathlib

BS = chr(92)  # dấu gạch chéo ngược

SVCHOST = f"C:{BS}Windows{BS}System32{BS}svchost.exe"
LSASS = f"C:{BS}Windows{BS}System32{BS}lsass.exe"
WINLOGON = f"C:{BS}Windows{BS}System32{BS}winlogon.exe"


def fail(ts: str, user: str, substatus: str, port: str) -> dict:
    return {
        "EventCode": "4625",
        "TimeCreated": ts,
        "Computer": "DC-01",
        "TargetUserName": user,
        "TargetDomainName": "GLOBEX",
        "LogonType": "3",
        "IpAddress": "198.51.100.8",
        "IpPort": port,
        "Status": "0xC000006D",
        "SubStatus": substatus,
        "AuthenticationPackageName": "NTLM",
        "WorkstationName": "KALI",
        "ProcessName": SVCHOST,
    }


ROWS = [
    # Dò mật khẩu: cùng MỘT tài khoản, SubStatus 0xC000006A = sai mật khẩu.
    # Chữ ký của T1110 cổ điển.
    fail("2026-03-07T09:00:00Z", "administrator", "0xC000006A", "53412"),
    fail("2026-03-07T09:00:05Z", "administrator", "0xC000006A", "53413"),
    fail("2026-03-07T09:00:08Z", "administrator", "0xC000006A", "53416"),

    # Rải mật khẩu: NHIỀU tài khoản, SubStatus 0xC0000064 = user không tồn tại.
    # Chữ ký của T1110.003 — phân biệt được nhờ đúng một cột SubStatus.
    fail("2026-03-07T09:00:10Z", "svc_backup", "0xC0000064", "53414"),
    fail("2026-03-07T09:00:15Z", "jsmith", "0xC0000064", "53415"),
    fail("2026-03-07T09:00:18Z", "test", "0xC0000064", "53417"),

    # Đăng nhập THÀNH CÔNG từ xa ngay sau chuỗi thất bại -> T1078.
    # Tên có tiền tố miền, để kiểm phép biến đổi strip_domain.
    {
        "EventCode": "4624",
        "TimeCreated": "2026-03-07T09:02:00Z",
        "Computer": "DC-01",
        "TargetUserName": f"GLOBEX{BS}svc_backup",
        "TargetDomainName": "GLOBEX",
        "LogonType": "3",
        "IpAddress": "198.51.100.8",
        "IpPort": "53420",
        "AuthenticationPackageName": "NTLM",
        "WorkstationName": "KALI",
        "ProcessName": LSASS,
    },

    # Nhiễu lành tính: đăng nhập TẠI CHỖ (logon_type 2), không có IP nguồn.
    # Kiểm rằng IP thiếu ra NULL chứ không phải "0.0.0.0".
    {
        "EventCode": "4624",
        "TimeCreated": "2026-03-07T08:15:00Z",
        "Computer": "PC-042",
        "TargetUserName": f"CORP{BS}alice",
        "TargetDomainName": "CORP",
        "LogonType": "2",
        "IpAddress": "",
        "IpPort": "",
        "AuthenticationPackageName": "Kerberos",
        "ProcessName": WINLOGON,
    },
]

if __name__ == "__main__":
    out = pathlib.Path(__file__).resolve().parents[2] / (
        "datasets/raw/windows-security/sample_security.jsonl")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in ROWS) + "\n",
        encoding="utf-8")
    print(f"[v] {out} ({len(ROWS)} ban ghi)")
