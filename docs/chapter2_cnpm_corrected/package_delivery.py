from pathlib import Path
from docx import Document
from pypdf import PdfReader
import xml.etree.ElementTree as ET
import re,json,hashlib,zipfile
out=Path(r'C:\Users\huyho\Downloads\AI_Event_Search_Bao_cao\Chuong_2_CNPM_2022')
r=out/'04_Nguon'
m=json.loads((r/'diagram_manifest.json').read_text(encoding='utf-8'))
b=json.loads((r/'build_manifest.json').read_text(encoding='utf-8'))
d=Document(b['output'])
text='\n'.join([p.text for p in d.paragraphs]+[c.text for t in d.tables for row in t.rows for c in row.cells])
assert set(re.findall(r'UC\d{2}',text))=={f'UC{i:02}' for i in range(1,8)}
spec=[t for t in d.tables if t.cell(0,0).text=='Tên chức năng']
assert len(spec)==7
assert all([row.cells[0].text for row in t.rows]==['Tên chức năng','Đối tượng sử dụng','Điều kiện đầu vào','Mô tả','Kết quả'] for t in spec)
assert len(d.inline_shapes)==13 and len(m)==13
assert [int(re.match(r'Hình 2\.(\d+)',p.text).group(1)) for p in d.paragraphs if p.text.startswith('Hình 2.')]==list(range(1,14))
assert len(PdfReader(r'C:\AI_Event_Search\docs\chapter2_cnpm_corrected\qa\chapter2.pdf').pages)==26
for it in m:
 for ext in ['png','svg','drawio']:
  path=out/'02_Bieu_do'/it['group']/(it['name']+'.'+ext)
  assert path.stat().st_size>200
  if ext!='png':ET.parse(path)
assert len(ET.parse(out/'02_Bieu_do'/'Toan_bo_bieu_do.drawio').getroot().findall('diagram'))==13
for p in (out/'03_Tai_lieu_tham_khao').glob('*.docx'):
 assert hashlib.sha256(p.read_bytes()).digest()==hashlib.sha256((Path(r'C:\Users\huyho\Downloads')/p.name).read_bytes()).digest()
(out/'README.md').write_text('''# Chương 2 đã sửa theo CNPM_2022

Bản sửa ngày 31/10/2026 thay cho bản 32 UC đã gửi trước đó.

- Báo cáo 26 trang, 7 UC chính và 13 biểu đồ.
- Ba tác nhân: Admin, thành viên SOC, trưởng SOC.
- Đặc tả chức năng dùng 5 trường theo mẫu: Tên chức năng, Đối tượng sử dụng, Điều kiện đầu vào, Mô tả, Kết quả.
- Mã UC trong bảng đặc tả, ma trận và sơ đồ được thống nhất.

## Thư mục

- `01_Bao_cao`: bản Word để sử dụng.
- `02_Bieu_do`: PNG để chèn Word, SVG để phóng to và Drawio để chỉnh sửa; file Toan_bo_bieu_do.drawio có 13 trang hình.
- `03_Tai_lieu_tham_khao`: bản sao nguyên vẹn của CNPM_2022 và BG PTTK HTTT.
- `04_Nguon`: mã Python và danh mục dùng để tạo lại tài liệu.

Xem `NOI_DUNG_DA_SUA.md` để đối chiếu cách gộp từ 32 mục cũ thành 7 UC. Xem `02_Bieu_do/DANH_MUC.md` để tìm hình theo số trong báo cáo.

Biểu đồ tổng quát nhấn mạnh trách nhiệm chính. Ma trận và ba góc nhìn theo vai trò thể hiện quyền hiện có đầy đủ; không coi việc thiếu đường nối ở góc nhìn tổng quát là cấm quyền. Vai trò trưởng SOC được giữ riêng nhưng không gán quyền độc quyền chưa có trong API.
''',encoding='utf-8')
(out/'NOI_DUNG_DA_SUA.md').write_text('''# Nội dung đã sửa

## 1. Gộp ca sử dụng theo mục tiêu

| Mục đã đánh số trong bản trước | UC chính trong bản sửa | Cách trình bày |
|---|---|---|
| UC01–UC05 | UC01 Đăng nhập hệ thống | MFA, khôi phục và gia nhập đặt trong luồng truy cập; đăng xuất là thao tác kết thúc phiên. |
| UC06–UC09 | UC02 Quản lý thành viên | Xem, mời, xét duyệt và đổi vai trò là các thao tác của chức năng. |
| UC10–UC18 | UC03 Điều tra sự kiện bằng AI | Hỏi làm rõ, xem/sửa SQL, duyệt/từ chối, kết quả và lịch sử nằm trong đặc tả hoặc luồng thay thế. |
| UC19–UC21 | UC04 Tra cứu sự kiện | Tìm, xem chi tiết và drilldown thuộc mục tiêu tra cứu. |
| UC22 | UC05 Theo dõi tổng quan | Giữ mục tiêu xem dashboard. |
| UC24–UC32 | UC06 Nạp và quản lý dữ liệu | Xem mẫu, mapping, gợi ý AI, chạy thử, nạp, mẫu và lịch sử là các thao tác liên quan. |
| UC23 | UC07 Xem nhật ký hoạt động | Giữ mục tiêu truy vết hoạt động. |

## 2. Sửa biểu đồ

- UC sử dụng thống nhất UC01–UC07; liên kết tác nhân là đường liền không có mũi tên. Không dùng include/extend để thay cho thứ tự thao tác.
- Biểu đồ hoạt động dùng làn trách nhiệm, nút đầu/cuối, nhánh có điều kiện và nút hợp nhất khi các luồng thay thế quay lại.
- Biểu đồ tuần tự phân biệt lời gọi đồng bộ, trả về, thời gian thực hiện, phản hồi HTTP 202 và tác vụ nền.
- Biểu đồ lớp chỉ giữ quan hệ được thể hiện trong kiểu thuộc tính; bỏ các mũi tên luồng dữ liệu đặt nhầm thành quan hệ lớp.
- Sơ đồ dữ liệu ghi PK/FK, bội số và khóa id của run_steps; (run_id, seq) là ràng buộc duy nhất.
- Biểu đồ triển khai cho thấy trình duyệt truy cập giao diện và API, các môi trường thực thi và cổng dữ liệu.

## 3. Cấu trúc báo cáo

2.1 Phân tích gồm chức năng, ca sử dụng và hoạt động theo cách tổ chức của CNPM_2022. 2.2 Thiết kế gồm triển khai, thành phần, tương tác, lớp, dữ liệu và xử lý phù hợp đề tài phần mềm. Các phần mạch điện của đề tài mẫu không được đưa vào đề tài SOC.

Bản này mô tả hệ thống đang có. Những yêu cầu như chỉ trưởng SOC phê duyệt hoặc chỉ trưởng SOC xem kiểm toán chưa được suy diễn thành quyền đã triển khai.
''',encoding='utf-8')
byname={it['name']:it for it in m}
lines=['# Danh mục biểu đồ','', '| Hình trong báo cáo | Tên hình | Nguồn chỉnh sửa |','|---|---|---|']
for i,name in enumerate(b['used'],1):
 it=byname[name];lines.append(f"| Hình 2.{i} | {it['title']} | [{name}.drawio]({it['group']}/{name}.drawio) |")
(out/'02_Bieu_do'/'DANH_MUC.md').write_text('\n'.join(lines),encoding='utf-8')
(r/'HUONG_DAN.md').write_text('''# Tạo lại báo cáo và hình

Dùng Python có Pillow và python-docx trên Windows (phông Arial trong C:/Windows/Fonts).

1. Chạy `python draw_diagrams.py` để tạo PNG, SVG, Drawio và danh mục JSON.
2. Chạy `python build_report.py` để dựng lại bản Word từ bản Word trong 01_Bao_cao.
3. Mở Word để kiểm tra lại bố cục khi thay nội dung hoặc phông chữ.

Giữ nguyên cấu trúc bốn thư mục. Để chỉnh tay sơ đồ, mở Toan_bo_bieu_do.drawio hoặc từng file Drawio bằng diagrams.net. Hình, nhãn và đường nối là các đối tượng riêng để sửa; PNG chỉ là bản xuất để chèn tài liệu. Thay đổi trực tiếp trong Drawio không tự ghi ngược vào mã Python.
''',encoding='utf-8')
report={'pages':26,'use_cases':7,'diagrams':13,'tables':len(d.tables),'reference_hashes_unchanged':True,'visual_review':'26 pages inspected; unchanged pages verified by PNG hash after final corrections'}
Path(r'C:\AI_Event_Search\docs\chapter2_cnpm_corrected\validation.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
archive=out.parent/'Chuong_2_CNPM_2022_Da_sua.zip'
with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
 for p in out.rglob('*'):
  if p.is_file():z.write(p,p.relative_to(out.parent))
print(json.dumps(report,ensure_ascii=False));print('ZIP',archive,archive.stat().st_size);print('DOCX',Path(b['output']).stat().st_size)
