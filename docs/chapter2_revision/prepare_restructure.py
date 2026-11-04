from pathlib import Path
from docx import Document
import json,hashlib,zipfile,shutil
root=Path(r'C:\AI_Event_Search\docs\chapter2_restructured')
for p in ['scripts','reference_review','qa']: (root/p).mkdir(parents=True,exist_ok=True)
out=Path(r'C:\Users\huyho\Downloads\AI_Event_Search_Bao_cao\Chuong_2')
for p in ['01_Bao_cao','02_Bieu_do','03_Tai_lieu_tham_khao','04_Nguon_tao_bieu_do']: (out/p).mkdir(parents=True,exist_ok=True)
base=Path(r'C:\Users\huyho\Downloads')
refs=['CNPM_2022.docx','BG PTTK HTTT Buu chinh vien thong.docx']
manifest={}
for n in refs:
    p=base/n; manifest[n]=hashlib.sha256(p.read_bytes()).hexdigest(); shutil.copy2(p,out/'03_Tai_lieu_tham_khao'/n)
    d=Document(p)
    (root/'reference_review'/(p.stem+'.txt')).write_text('\n'.join(x.text for x in d.paragraphs)+'\n\n'+'\n'.join('\n'.join(' | '.join(c.text for c in r.cells) for r in t.rows) for t in d.tables),encoding='utf-8')
d=Document(base/refs[0])
for rid in ['rId21','rId22','rId30','rId35']:
    part=d.part.related_parts[rid]
    (root/'reference_review'/('CNPM_'+rid+Path(str(part.partname)).suffix)).write_bytes(part.blob)
(root/'reference_hashes.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
(root/'artifact.md').write_text('''# Chương 2 theo tài liệu tham khảo
Phạm vi: sắp xếp các mục và tổ chức bộ tài liệu riêng; không thay đổi mã ứng dụng hoặc tài liệu gốc.
Cấu trúc: CNPM_2022, Chương 2, gồm Phân tích và Thiết kế. Bổ sung mô hình lớp, trạng thái, tuần tự, thành phần và triển khai theo các chương 2–4 của giáo trình BG PTTK HTTT.
Định dạng: kế thừa bản Chương 2 đã chỉnh sửa, A4, lề trái 3 cm, các lề còn lại 2 cm, Times New Roman 14, giãn dòng 1.2. Hai tài liệu mới làm căn cứ cấu trúc và ký hiệu, không sao chép phần cứng nhà thông minh hoặc ví dụ thư viện vào đề tài SOC.
Bảo toàn: ba vai trò Admin, thành viên SOC, trưởng SOC; 32 mã UC; hiện trạng phân quyền theo mã nguồn. Không suy diễn tính năng độc quyền cho trưởng SOC.
Biểu đồ: hình gốc được thay toàn bộ, xuất PNG cho Word và SVG/Drawio để chỉnh sửa. Hoạt động có start/end và điều kiện; trạng thái có sự kiện; tuần tự có lifeline và return; lớp có ngăn thuộc tính/phương thức và quan hệ; triển khai thể hiện node và giao thức.
Kiểm chứng: kiểm tra tính đầy đủ UC, đánh số, hình, các trang sau khi render; kiểm tra SHA256 tài liệu tham khảo. Renderer LibreOffice đã được chẩn đoán thiếu binary ở lượt trước, sử dụng Microsoft Word COM để xuất PDF và Poppler để tạo PNG kiểm tra.
''',encoding='utf-8')
print(str(out))
