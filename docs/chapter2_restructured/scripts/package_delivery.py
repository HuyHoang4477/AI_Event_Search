from pathlib import Path
import json,ast,hashlib,xml.etree.ElementTree as ET,copy,zipfile,re,sys
from docx import Document
from pypdf import PdfReader
sys.stdout.reconfigure(encoding='utf-8')
r=Path(r'C:\AI_Event_Search\docs\chapter2_restructured')
out=Path(r'C:\Users\huyho\Downloads\AI_Event_Search_Bao_cao\Chuong_2')
man=json.loads((r/'diagram_manifest.json').read_text(encoding='utf-8'));bm=json.loads((r/'build_manifest.json').read_text(encoding='utf-8'));by={x['name']:x for x in man}
# Preserve a portable diagram generator, independent of the workspace history.
s=(r/'scripts'/'draw_diagrams.py').read_text(encoding='utf-8')
a=s.index('ROOT=');b=s.index("FIG=",a)
s=s[:a]+"ROOT=Path(__file__).resolve().parent\nOUT=ROOT.parent\n"+s[b:]
a=s.index('# Catalogue only;');b=s.index('assert len(UCS)==32',a)
s=s[:a]+"UCS=json.loads((ROOT/'uc_catalog.json').read_text(encoding='utf-8'))\n"+s[b:]
(out/'04_Nguon_tao_bieu_do'/'draw_diagrams.py').write_text(s,encoding='utf-8')
t=ast.parse((r.parent/'chapter2_revision'/'uc_revision.py').read_text(encoding='utf-8'));ucs=[]
for n in t.body:
 if isinstance(n,ast.Assign) and any(isinstance(x,ast.Name) and x.id=='UCS' for x in n.targets):ucs=ast.literal_eval(n.value)
 if isinstance(n,ast.AugAssign) and isinstance(n.target,ast.Name) and n.target.id=='UCS':ucs+=ast.literal_eval(n.value)
(out/'04_Nguon_tao_bieu_do'/'uc_catalog.json').write_text(json.dumps(ucs,ensure_ascii=False,indent=2),encoding='utf-8')
(out/'04_Nguon_tao_bieu_do'/'HUONG_DAN.md').write_text('''# Nguồn biểu đồ
Mỗi hình có PNG để chèn Word, SVG dạng vector và Drawio với các hình, chữ, đường nối chỉnh sửa riêng được.
Mở 02_Bieu_do/Toan_bo_bieu_do.drawio trong diagrams.net để sửa toàn bộ 23 trang hình, hoặc mở từng file Drawio theo nhóm.
Mã draw_diagrams.py dùng Python 3 và Pillow trên Windows, với Arial/Arial Bold trong C:/Windows/Fonts. Chạy từ thư mục này bằng: python draw_diagrams.py.
Script đọc uc_catalog.json và ghi lại PNG, SVG, Drawio trong 02_Bieu_do. Thay đổi thủ công file Drawio không tự đồng bộ về mã Python hoặc hình trong Word; sau khi sửa, cần xuất lại hình và thay hình tương ứng trong báo cáo.
''',encoding='utf-8')
master=ET.Element('mxfile',host='app.diagrams.net');index=['# Danh mục biểu đồ','', '| Hình trong báo cáo | Nội dung | Tệp nguồn |','|---|---|---|']
for i,name in enumerate(bm['placed'],1):
 info=by[name];path=out/'02_Bieu_do'/info['group']/(name+'.drawio');diagram=ET.parse(path).getroot().find('diagram');master.append(copy.deepcopy(diagram));index.append(f"| Hình 2.{i} | {info['title']} | [{name}]({info['group']}/{name}.drawio) |")
ET.ElementTree(master).write(out/'02_Bieu_do'/'Toan_bo_bieu_do.drawio',encoding='utf-8',xml_declaration=True)
(out/'02_Bieu_do'/'DANH_MUC.md').write_text('\n'.join(index),encoding='utf-8')
(out/'README.md').write_text('''# Chương 2 AI Event Search

Bản báo cáo đã sắp xếp thành 2.1 Phân tích hệ thống, 2.2 Thiết kế hệ thống và 2.3 Tổng kết chương; giữ đủ Admin, thành viên SOC, trưởng SOC và 32 UC. Có 23 biểu đồ mới, đánh số theo vị trí trong Word.

## Cấu trúc thư mục

- 01_Bao_cao: bản Word hoàn chỉnh.
- 02_Bieu_do: PNG, SVG và Drawio chia thành 8 nhóm; DANH_MUC.md đối chiếu số hình trong Word; Toan_bo_bieu_do.drawio mở toàn bộ hình.
- 03_Tai_lieu_tham_khao: bản sao nguyên trạng CNPM_2022 và BG PTTK HTTT Bưu chính viễn thông.
- 04_Nguon_tao_bieu_do: mã vẽ, danh mục UC và hướng dẫn tái tạo hình.

## Cách sử dụng

Mở bản Word trong 01_Bao_cao để tiếp tục viết báo cáo. Dùng file Drawio khi cần sửa riêng tác nhân, ký hiệu, chữ hoặc đường nối. Dùng SVG khi cần ảnh vector; PNG đã được chèn trong Word.

## Căn cứ sắp xếp

CNPM_2022, Chương 2: tách Phân tích và Thiết kế; trình bày chức năng, use case, hoạt động và triển khai.
BG PTTK HTTT, Chương 2–4: ranh giới hệ thống, tác nhân, use case và kịch bản; lớp phân tích, trạng thái; tuần tự, lớp thiết kế, thành phần và triển khai. Các ví dụ nhà thông minh và thư viện không được chuyển thành chức năng của AI Event Search.

## Phạm vi quyền

admin tương ứng Admin, analyst là thành viên SOC, senior_analyst là trưởng SOC. Mô tả phân biệt trách nhiệm nghiệp vụ với kiểm tra quyền hiện có; chưa coi duyệt SQL hoặc xem kiểm toán là quyền độc quyền của trưởng SOC.

Các file gốc trong Downloads và mã ứng dụng không bị di chuyển hoặc thay đổi. Bộ tài liệu này được tổ chức riêng để tránh làm hỏng đường dẫn trong dự án.
''',encoding='utf-8')
# Structural validation before creating the delivery archive.
d=Document(bm['output']);ids=[p.text.split()[0] for p in d.paragraphs if p.style and p.style.name.startswith('Heading') and re.match(r'^UC\d{2} ',p.text)]
assert ids==[f'UC{i:02d}' for i in range(1,33)]
assert len(d.inline_shapes)==23
caps=[p.text for p in d.paragraphs if re.match(r'^Hình 2\.\d+\.',p.text)]
assert len(caps)==23
for i,c in enumerate(caps,1):assert c.startswith(f'Hình 2.{i}. ')
assert len(PdfReader(r/'qa'/'chapter2.pdf').pages)==59
for n,h in json.loads((r/'reference_hashes.json').read_text(encoding='utf-8')).items():
 assert hashlib.sha256((Path(r'C:\Users\huyho\Downloads')/n).read_bytes()).hexdigest()==h
 assert hashlib.sha256((out/'03_Tai_lieu_tham_khao'/n).read_bytes()).hexdigest()==h
for info in man:
 for ext in ['png','svg','drawio']:
  p=out/'02_Bieu_do'/info['group']/(info['name']+'.'+ext);assert p.exists()
  if ext in ['svg','drawio']:ET.parse(p)
print('PASS: 32 UC; 23 diagrams/captions; 59 pages; references unchanged; 69 diagram files valid.')
zip_path=out.parent/'Chuong_2_AI_Event_Search.zip'
with zipfile.ZipFile(zip_path,'w',zipfile.ZIP_DEFLATED) as z:
 for p in out.rglob('*'):
  if p.is_file():z.write(p,Path('Chuong_2')/p.relative_to(out))
print('Archive:',zip_path,'bytes:',zip_path.stat().st_size)
