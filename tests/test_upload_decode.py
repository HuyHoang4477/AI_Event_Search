"""Giải nén + tự nhận encoding cho file tải lên."""
import gzip
import io
import zipfile

import pytest

from app.data import upload
from app.data.upload import UploadError, read_upload

VI = "ts,user,msg\n2026-03-07T03:05:12Z,bob,Đăng nhập thất bại\n"


def test_utf8_thuong_va_bom():
    assert read_upload(VI.encode()).encoding == "utf-8"
    d = read_upload(b"\xef\xbb\xbf" + VI.encode())
    assert d.encoding == "utf-8-bom" and d.text == VI


def test_utf16_co_bom_va_khong_bom():
    d = read_upload(VI.encode("utf-16"))                 # có BOM
    assert d.encoding == "utf-16" and d.text == VI
    d = read_upload(VI.encode("utf-16-le"))              # không BOM
    assert d.encoding == "utf-16-le" and d.text == VI


def test_windows_1258_tieng_viet():
    # cp1258 viết "Đỗ Thị Lỗi" bằng â/ê/ô dựng sẵn + dấu thanh tổ hợp.
    raw = ("ts,user,msg\n2026-03-07T03:05:12Z,bob,"
           "\u0110\u00f4\u0303 Thi\u0323 L\u00f4\u0303i\n").encode("cp1258")
    d = read_upload(raw)
    assert d.encoding == "cp1258" and "Đỗ Thị Lỗi" in d.text


def test_gzip():
    d = read_upload(gzip.compress(VI.encode()))
    assert d.compression == "gzip" and d.text == VI


def test_zip_mot_file_va_nhieu_file():
    def mk(files):
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            for n, c in files.items():
                z.writestr(n, c)
        return b.getvalue()

    d = read_upload(mk({"a.csv": VI}))
    assert d.compression == "zip" and d.inner_name == "a.csv" and d.text == VI
    d = read_upload(mk({"a.csv": VI, "b.csv": VI}))
    assert d.notes and "chỉ dùng 'a.csv'" in d.notes[0]


def test_zip_bomb_bi_chan(monkeypatch):
    monkeypatch.setattr(upload, "MAX_UNPACKED", 1000)
    with pytest.raises(UploadError):
        read_upload(gzip.compress(b"A" * 5000))
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("x.log", "A" * 5000)
    with pytest.raises(UploadError):
        read_upload(b.getvalue())


def test_zip_hong_va_nhi_phan():
    with pytest.raises(UploadError):
        read_upload(b"PK\x03\x04garbage")
    with pytest.raises(UploadError, match="nhị phân"):
        read_upload(b"\x89PNG\r\n\x1a\n\x00\x00\x00\x0dIHDR\x00\x00binary\x00\x00")
    # .evtx không còn bị từ chối là "nhị phân": nó được chuyển sang XML. Chưa cài
    # python-evtx thì báo cách xử lý (xem tests/test_templates.py).
    try:
        import Evtx  # noqa: F401
    except ImportError:
        with pytest.raises(UploadError, match="python-evtx"):
            read_upload(b"ElfFile\x00\x00\x00\x00binary\x00\x00data")
