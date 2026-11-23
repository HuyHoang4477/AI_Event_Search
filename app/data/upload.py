"""Đọc file người dùng tải lên: giải nén + tự nhận encoding.

Trước đây `raw.decode("utf-8", errors="replace")`: file xuất từ Windows
(UTF-16, Windows-1258) cho ra toàn ký tự `�` mà không báo gì, còn `.gz`/`.zip`
bị coi là văn bản rác.

Giới hạn giải nén là bắt buộc (zip bomb): một file 20 MB có thể nở ra hàng GB.
"""

from __future__ import annotations

import gzip
import io
import zipfile
import zlib
from dataclasses import dataclass

MAX_UNPACKED = 100 * 1024 * 1024        # 100 MB sau giải nén
MAX_ZIP_ENTRIES = 50


class UploadError(ValueError):
    """Lỗi người dùng sửa được (thông báo hiện thẳng trên giao diện)."""


@dataclass
class Decoded:
    text: str
    encoding: str
    compression: str          # "" | "gzip" | "zip"
    inner_name: str = ""      # tên file bên trong .zip
    notes: list[str] | None = None


def _gunzip(raw: bytes) -> bytes:
    d = zlib.decompressobj(16 + zlib.MAX_WBITS)
    out = d.decompress(raw, MAX_UNPACKED + 1)
    if len(out) > MAX_UNPACKED or d.unconsumed_tail:
        raise UploadError(
            f"File giải nén vượt {MAX_UNPACKED // 1024 // 1024} MB — chia nhỏ rồi tải lại.")
    return out


def _unzip(raw: bytes) -> tuple[bytes, str, list[str]]:
    try:
        zf = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile:
        raise UploadError("File .zip bị hỏng hoặc không đọc được.") from None
    infos = [i for i in zf.infolist()
             if not i.is_dir() and not i.filename.startswith("__MACOSX/")]
    if not infos:
        raise UploadError("File .zip không chứa file nào.")
    if len(infos) > MAX_ZIP_ENTRIES:
        raise UploadError(f"File .zip có quá {MAX_ZIP_ENTRIES} file.")
    # Kiểm kích thước KHAI BÁO trước, và vẫn giới hạn lúc đọc thật (khai báo
    # có thể nói dối).
    if sum(i.file_size for i in infos) > MAX_UNPACKED:
        raise UploadError(
            f"Nội dung .zip vượt {MAX_UNPACKED // 1024 // 1024} MB sau giải nén.")
    first = infos[0]
    with zf.open(first) as f:
        data = f.read(MAX_UNPACKED + 1)
    if len(data) > MAX_UNPACKED:
        raise UploadError("Nội dung .zip vượt giới hạn sau giải nén.")
    notes = []
    if len(infos) > 1:
        notes.append(
            f"File .zip có {len(infos)} file; chỉ dùng '{first.filename}'. "
            f"Tải từng file riêng nếu cần các file còn lại.")
    return data, first.filename, notes


def decode_bytes(data: bytes) -> tuple[str, str]:
    """Đoán encoding. Trả (văn bản, tên encoding)."""
    if data.startswith(b"\xef\xbb\xbf"):
        return data[3:].decode("utf-8", errors="replace"), "utf-8-bom"
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", errors="replace"), "utf-16"
    # UTF-16 không BOM: văn bản ASCII có byte 0 xen kẽ.
    head = data[:2000]
    if len(head) >= 4 and head.count(b"\x00") > len(head) // 4:
        enc = "utf-16-le" if head[1:2] == b"\x00" else "utf-16-be"
        try:
            return data.decode(enc), enc
        except UnicodeDecodeError:
            pass
    try:
        return data.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        pass
    # Không phải UTF-8: log tiếng Việt từ Windows thường là cp1258, còn lại
    # cp1252. Cả hai đều giải mã được mọi byte nên không bao giờ ném lỗi —
    # vì vậy phải báo rõ encoding đã đoán để người dùng nhận ra nếu sai.
    for enc in ("cp1258", "cp1252"):
        try:
            text = data.decode(enc)
            if enc == "cp1258":
                # cp1258 viết tiếng Việt bằng dấu tổ hợp; gộp lại cho khớp với
                # chuỗi người dùng gõ khi hỏi.
                import unicodedata
                text = unicodedata.normalize("NFC", text)
            return text, enc
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1"), "latin-1"


# ══════════════════════════════════════════════════════════════════════
# .evtx — log sự kiện Windows dạng nhị phân
# ══════════════════════════════════════════════════════════════════════
EVTX_MAGIC = b"ElfFile\x00"
MAX_EVTX_RECORDS = 200_000


def evtx_to_xml(raw: bytes) -> tuple[str, list[str]]:
    """Chuyển .evtx thành XML giống hệt Event Viewer "Save as XML".

    Sau bước này file đi đúng đường của Windows Event XML đã có sẵn: bước dò
    nhận ra `xml`, mẫu `windows_security` / `sysmon` đọc được trường
    `EventID`, `Computer`, `TimeCreated.SystemTime`, `TargetUserName`...

    Thư viện `python-evtx` là TUỲ CHỌN: chỉ nạp khi có người tải .evtx lên.
    Chưa cài thì báo cách xử lý thay vì hỏng cả bước tải lên.
    """
    try:
        from Evtx.Evtx import FileHeader
    except ImportError:
        raise UploadError(
            "Đọc file .evtx cần thư viện python-evtx, máy chủ chưa cài "
            "(quản trị viên: `uv add python-evtx` rồi khởi động lại backend). "
            "Tạm thời: xuất XML bằng Event Viewer → Save All Events As → XML, "
            "hoặc `wevtutil qe <file>.evtx /lf:true /f:xml > out.xml`, rồi tải "
            "file .xml lên.") from None

    try:
        fh = FileHeader(raw, 0x0)
    except Exception:  # noqa: BLE001 — thư viện ném nhiều loại lỗi khác nhau
        raise UploadError("File .evtx bị hỏng hoặc không đọc được.") from None

    parts: list[str] = ["<Events>"]
    size = 0
    count = broken = 0
    notes: list[str] = []
    for chunk in fh.chunks():
        for record in chunk.records():
            try:
                xml = record.xml()
            except Exception:  # noqa: BLE001 — bản ghi hỏng: đếm, bỏ qua, báo
                broken += 1
                continue
            parts.append(xml)
            count += 1
            size += len(xml)
            if count >= MAX_EVTX_RECORDS or size > MAX_UNPACKED:
                notes.append(
                    f"File .evtx quá lớn — chỉ đọc {count:,} sự kiện đầu. Chia "
                    f"nhỏ (wevtutil epl ... /q:\"*[System[TimeCreated...]]\") "
                    f"rồi tải từng phần.")
                break
        else:
            continue
        break
    parts.append("</Events>")
    if count == 0:
        raise UploadError("File .evtx không có sự kiện nào đọc được.")
    notes.insert(0, f"Đã chuyển {count:,} sự kiện từ .evtx sang XML.")
    if broken:
        notes.append(f"{broken} bản ghi hỏng trong .evtx bị bỏ qua.")
    return "\n".join(parts), notes


def read_upload(raw: bytes) -> Decoded:
    compression, inner, notes = "", "", []
    if raw[:2] == b"\x1f\x8b":
        compression, raw = "gzip", _gunzip(raw)
    elif raw[:4] == b"PK\x03\x04":
        compression = "zip"
        raw, inner, notes = _unzip(raw)
    if raw[:8] == EVTX_MAGIC:
        text, ev_notes = evtx_to_xml(raw)
        return Decoded(text=text, encoding="evtx", compression=compression,
                       inner_name=inner, notes=notes + ev_notes)
    text, enc = decode_bytes(raw)
    if "\x00" in text[:2000]:
        raise UploadError(
            "File có vẻ là nhị phân (ví dụ .xlsx), không phải log dạng văn "
            "bản. Hãy xuất ra CSV, JSON hoặc .log rồi tải lại. (.evtx thì tải "
            "thẳng lên được.)")
    return Decoded(text=text, encoding=enc, compression=compression,
                   inner_name=inner, notes=notes or [])
