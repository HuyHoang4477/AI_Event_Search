from pathlib import Path
from docx import Document
from docx.shared import Cm,Pt,RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT,WD_CELL_VERTICAL_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
import json,re,ast,hashlib,shutil,sys
sys.stdout.reconfigure(encoding='utf-8')
ROOT=Path(r'C:\AI_Event_Search\docs\chapter2_restructured')
PACKAGE=Path(r'C:\Users\huyho\Downloads\AI_Event_Search_Bao_cao\Chuong_2')
OLD=ROOT.parent/'chapter2_revision'
SOURCE=Path(r'C:\Users\huyho\Downloads\Chuong_2_Phan_tich_va_Thiet_ke_he_thong_Da_chinh_sua.docx')
OUTPUT=PACKAGE/'01_Bao_cao'/'Chuong_2_Phan_tich_va_Thiet_ke_he_thong.docx'
code=(OLD/'build_chapter2.py').read_text(encoding='utf-8')
doc=Document(SOURCE)
for el in list(doc._element.body):
 if el.tag!=qn('w:sectPr'):doc._element.body.remove(el)
# Reuse the verified chapter typography, table helper and figure numbering.
tab_no=fig_no=0
exec(code[code.index('def p(text,style=None):'):code.index('z=doc.add_paragraph("CH')])
manifest=json.loads((ROOT/'diagram_manifest.json').read_text(encoding='utf-8'))
figs={x['name']:x for x in manifest}
placed=[]
def fig(name,title=None,width=16):
 global fig_no
 info=figs[name];fig_no+=1;placed.append(name)
 q=doc.add_paragraph();q.paragraph_format.first_line_indent=Cm(0);q.alignment=WD_ALIGN_PARAGRAPH.CENTER;q.paragraph_format.keep_with_next=True
 # Long diagrams keep readable text; reserve enough height for caption and heading.
 maxheight=19.5
 if name in ['st_01_luot_dieu_tra','cp_01_kien_truc']:width=14.5
 width=min(width,maxheight*info['width']/info['height'])
 q.add_run().add_picture(info['png'],width=Cm(width))
 cap=p(f'Hình 2.{fig_no}. '+(title or info['title']),'Caption');cap.paragraph_format.first_line_indent=Cm(0);cap.alignment=WD_ALIGN_PARAGRAPH.CENTER
blocks=code[code.index('z=doc.add_paragraph("CH'):code.index('# Ensure no source-document')].split('\npage()\n')
def block(i,replacements=(),remove_fig=False):
 s=blocks[i]
 if i==22:s=s.replace('Chương này xây dựng mô hình phân tích và thiết kế cho AI Event Search từ các yêu cầu điều tra an ninh và quản lý dữ liệu. Phần phân tích xác định ba tác nhân Admin, thành viên SOC, trưởng SOC và 32 use case kèm ma trận quyền, biểu đồ và đặc tả. Phần thiết kế cụ thể hóa kiến trúc, các trạng thái điều phối, QueryIR, công cụ của hai tác tử, mô hình lưu trữ và giao tiếp API.','Chương này phân tích ba tác nhân Admin, thành viên SOC, trưởng SOC và 32 use case. Phần thiết kế cụ thể hóa kiến trúc, tương tác, lớp, dữ liệu, thuật toán xử lý và triển khai của AI Event Search.')
 if i==3:s='\n'.join(line for line in s.splitlines() if not line.startswith('p("Giá trị đang xử lý'))
 if i==3:s=s.replace('Các thực thể chính được rút ra từ kịch bản: tổ chức, người dùng, danh tính, phiên xác thực, phiên hội thoại, lượt chạy, nguồn dữ liệu, quy tắc mapping, công việc nạp và bản ghi kiểm toán. QueryIR, kết quả và nhận định là các cấu trúc gắn với một lượt chạy; không nhất thiết là bảng riêng.','Trạng thái của mỗi lượt điều tra được lưu trong RunState. Mô hình phân biệt điểm chờ phê duyệt, yêu cầu làm rõ và các trạng thái kết thúc.')
 for a,b in replacements:s=s.replace(a,b)
 if remove_fig:s='\n'.join(line for line in s.splitlines() if not line.startswith('fig('))
 exec(s,globals())
def diagram_page(name,heading,note=''):
 page();h(heading,3);fig(name)
 if note:p(note)
# Analysis follows CNPM's two-part chapter organization.
block(0,[('2.1. Đặc tả yêu cầu hệ thống','2.1. Phân tích hệ thống')]);page();block(1);page();block(2)
# Load the existing 32 verified use cases; replace only organization and drawing pages.
us=(OLD/'uc_revision.py').read_text(encoding='utf-8')
t=ast.parse(us)
UCS=[]
for n in t.body:
 if isinstance(n,ast.Assign) and any(isinstance(z,ast.Name) and z.id=='UCS' for z in n.targets):UCS=ast.literal_eval(n.value)
 if isinstance(n,ast.AugAssign) and isinstance(n.target,ast.Name) and n.target.id=='UCS':UCS+=ast.literal_eval(n.value)
u=us[us.index('def build_uc_section():'):]
u=u.replace("    h('2.2. Phân tích hệ thống')\n",'')
for a,b in [('2.2.1.','2.1.4.'),('2.2.2.','2.1.5.'),('2.2.3.','2.1.6.'),('2.2.5.','2.1.8.')]:u=u.replace(a,b)
a=u.index('    diagrams=');b=u.index('    for start in range(0,32,3):',a)
u=u[:a]+'''    for k,(name,note) in enumerate(UC_VIEWS):
        page()
        if k==0:h('2.1.7. Biểu đồ ca sử dụng',3)
        h('2.1.7.'+str(k+1)+'. '+figs[name]['title'],3)
        fig(name)
        p(note)
'''+u[b:]
UC_VIEWS=[
('uc_00_tong_quat','Biểu đồ tổng quát trình bày năm mục tiêu ở mức nhóm và truy vết tới UC01–UC32. Ba tác nhân người sử dụng được thể hiện riêng. Các đường liền là quan hệ tham gia, không biểu diễn thứ tự thực hiện. UC05 thuộc giai đoạn xin gia nhập, trước khi được gán vai trò.'),
('uc_01_xac_thuc','UC01–UC04 áp dụng theo trạng thái xác thực của cả ba vai trò. UC05 áp dụng cho người đang xin gia nhập; không tạo một vai trò nghiệp vụ thứ tư. Google OIDC là dịch vụ hỗ trợ xác minh danh tính, được thể hiện trong biểu đồ tuần tự đăng nhập.'),
('uc_02_quan_tri','UC06–UC09 chỉ dành cho Admin của tenant. Thành viên SOC và trưởng SOC không có quyền gọi nhóm API quản lý thành viên.'),
('uc_03_dieu_tra','Các UC điều tra và quản lý lịch sử dùng chung cho ba vai trò. Câu hỏi làm rõ hoặc hỏi tiếp tạo lượt mới trong cùng phiên; việc xem kết quả không đồng nghĩa phê duyệt truy vấn mới.'),
('uc_04_phe_duyet','UC13 mở rộng UC14 tại điểm quyết định thực thi khi người dùng sửa SQL. Mũi tên «extend» hướng từ UC13 đến UC14. UC14 và UC15 là hai lựa chọn thay thế; không dùng «include» để mô tả thứ tự xem, duyệt và chạy.'),
('uc_05_giam_sat','Trưởng SOC sử dụng dashboard và nhật ký để giám sát hoạt động. Các API hiện cho cả ba vai trò đọc theo tenant, chưa dành độc quyền kiểm toán cho trưởng SOC.'),
('uc_06_chuan_bi_du_lieu','Đọc mẫu, dựng mapping, gợi ý AI và dry-run là các mục tiêu chuẩn bị dữ liệu. Tùy chọn gửi mẫu cho mô hình phải được xem xét trước khi sử dụng.'),
('uc_07_quan_ly_du_lieu','UC29 có hai biến thể nhập tệp và nhập từ CSDL. UC30 quản lý mẫu mapping; UC31–UC32 theo dõi nguồn, lần nạp và chất lượng. Các quyền hiện tại được ghi rõ trong ma trận UC.')]
u=u.replace("    h('2.1.4. Tác nhân và trách nhiệm nghiệp vụ',3)\n",'')
u=u.replace('def build_uc_section():',"def build_uc_section():\n    h('2.1.4. Tác nhân và trách nhiệm nghiệp vụ',3)")
exec(u,globals());page();build_uc_section()
# build_uc_section ends with one page break.
h('2.1.9. Biểu đồ hoạt động',3);h('2.1.9.1. Đăng nhập và hoàn tất MFA',3);fig('ad_01_dang_nhap');p('Làn thể hiện chủ thể thực hiện hành động. Nhánh không hợp lệ bao gồm lỗi danh tính hoặc chưa có tư cách thành viên; phần xét duyệt gia nhập được mô tả bằng UC05–UC07 và biểu đồ tuần tự riêng.')
diagram_page('ad_02_dieu_tra','2.1.9.2. Điều tra và phê duyệt','Biểu đồ thể hiện luồng chính và các nhánh làm rõ, duyệt, từ chối. Lỗi kiểm duyệt hoặc truy vấn được xử lý theo đặc tả UC và mô hình trạng thái; truy vấn kết quả chính chỉ chạy sau quyết định duyệt.')
diagram_page('ad_03_nap_du_lieu','2.1.9.3. Chuẩn hóa và nạp dữ liệu','Dry-run không ghi dữ liệu sự kiện. Khi commit, pipeline kiểm tra lại trước khi thay phân vùng và lưu kết quả lần nạp. Các lỗi dừng quy trình được mô tả trong UC24–UC32.')
diagram_page('cl_01_phan_tich','2.1.10. Mô hình lớp phân tích','Các lớp mô tả khái niệm nghiệp vụ, chưa phải danh sách lớp Python. Thuộc tính vai trò của Người dùng nhận một trong ba giá trị admin, analyst, senior_analyst. Bội số 1 và 0..* cho biết một đối tượng phía 1 có thể liên kết với nhiều đối tượng phía còn lại.')
page();block(3,[('build_uc_section()',''),('2.2.6. Mô hình dữ liệu nghiệp vụ và trạng thái lượt chạy','2.1.11. Mô hình trạng thái lượt điều tra'),('fig("state"','fig("st_01_luot_dieu_tra"')])
# Design: components, interactions, classes, storage, algorithms, API, deployment, protection.
page();block(4,[('2.3. Thiết kế kiến trúc hệ thống','2.2. Thiết kế hệ thống'),('2.3.1. Kiến trúc và trách nhiệm các thành phần','2.2.1. Kiến trúc và biểu đồ thành phần'),('fig("architecture"','fig("cp_01_kien_truc"')])
diagram_page('sq_01_xac_thuc','2.2.2.1. Tuần tự đăng nhập và xác thực','Biểu đồ mô tả nhánh thành công của UC01 và UC03. Backend kiểm tra ID token trước khi tạo phiên tạm; thiết lập TOTP lần đầu và mã khôi phục là các nhánh được đặc tả riêng. Mũi tên đứt nét là thông tin trả về.')
# Insert parent heading before the first sequence heading.
for q in doc.paragraphs:
 if q.text=='2.2.2.1. Tuần tự đăng nhập và xác thực':
  pp=q.insert_paragraph_before('2.2.2. Biểu đồ tuần tự',style='Heading 3');break
for name,title,note in [
('sq_02_lap_ke_hoach','2.2.2.2. Tuần tự lập kế hoạch','Luồng UC10 kết thúc tại SQL chờ duyệt. Các truy vấn metadata và preview giới hạn có thể chạy trước khi người dùng duyệt truy vấn kết quả chính.'),
('sq_03_phe_duyet','2.2.2.3. Tuần tự phê duyệt và phân tích','API trả HTTP 202 trước khi hoàn tất tác vụ nền; giao diện polling để lấy kết quả. SQL sửa phải qua kiểm duyệt. Nhánh từ chối dừng với trạng thái rejected.'),
('sq_04_gia_nhap','2.2.2.4. Tuần tự xét duyệt gia nhập','Biểu đồ thể hiện nhánh Admin phê duyệt yêu cầu. Nhánh từ chối chỉ cập nhật trạng thái và kiểm toán, không cấp tư cách thành viên. Người được duyệt cần đăng nhập và hoàn tất MFA.'),
('sq_05_nap_du_lieu','2.2.2.5. Tuần tự chạy thử và nạp dữ liệu','Biểu đồ kết hợp hai yêu cầu dry-run và commit có quyết định của người dùng ở giữa. Kết quả kiểm tra ở dry-run không thay thế kiểm tra lại trong commit.')]:diagram_page(name,title,note)
page();h('2.2.3. Thiết kế lớp và mô-đun',3);fig('cl_02_thiet_ke');p('Biểu đồ sử dụng các kiểu hiện có trong mã nguồn. Ngăn trên là tên lớp, ngăn giữa là thuộc tính, ngăn dưới là phương thức khi có. Dấu + biểu thị thành phần công khai. Các đường đứt nét mô tả phụ thuộc sử dụng hoặc chuyển đổi dữ liệu; trường ir của RunState được lưu ở dạng dict.')
page();block(16,[('2.4.3. Thiết kế lớp dữ liệu và mô-đun điều khiển','2.2.3.1. Ánh xạ lớp và trách nhiệm mô-đun')],True)
page();block(10,[('2.3.7. Thiết kế lưu trữ sự kiện trong ClickHouse','2.2.4. Thiết kế cơ sở dữ liệu\");h(\"2.2.4.1. Lưu trữ sự kiện trong ClickHouse')])
# PostgreSQL figure and detailed table on separate coherent pages.
diagram_page('er_01_nghiep_vu','2.2.4.2. Quan hệ dữ liệu nghiệp vụ','Lược đồ quan hệ rút gọn thể hiện khóa chính, khóa ngoại và lực lượng quan hệ. Ngoài các bảng trong hình, run_steps, tool_calls, audit_log và các bảng nguồn cùng phục vụ truy vết.')
page();block(11,[('2.3.8. Thiết kế dữ liệu vận hành PostgreSQL','2.2.4.3. Các nhóm bảng vận hành')],True)
diagram_page('er_02_xac_thuc','2.2.4.4. Quan hệ dữ liệu xác thực','Một người dùng có nhiều phiên và mã khôi phục; danh tính và cấu hình TOTP có tối đa một bản ghi theo user_id. Một yêu cầu gia nhập tham chiếu người đăng ký và tenant, chưa thay thế tư cách thành viên.')
page();block(12,[('2.3.9. Dữ liệu xác thực và đăng ký','2.2.4.5. Chi tiết dữ liệu xác thực và đăng ký')])
page();h('2.2.5. Thiết kế xử lý và thuật toán',3);block(6,[('2.3.3.','2.2.5.1.')])
for i,old,new in [(7,'2.3.4.','2.2.5.2.'),(8,'2.3.5.','2.2.5.3.'),(9,'2.3.6.','2.2.5.4.'),(13,'2.3.10.','2.2.5.5.')]:page();block(i,[(old,new)],True)
# Keep the implementation details behind the sequence diagrams as prose.
page();block(14,[('h("2.4. Thiết kế chi tiết hệ thống")',''),('2.4.1.','2.2.5.6.')],True)
block(15,[('2.4.2.','2.2.5.7.')],True)
page();block(17,[('2.4.4.','2.2.6.')])
page();h('2.2.7. Biểu đồ triển khai',3);fig('dp_01_trien_khai');p('Sơ đồ mô tả môi trường phát triển đang được cấu hình, gồm máy trạm, ứng dụng và hai CSDL. Các node kết nối qua đường truyền ghi giao thức và cổng; không suy ra hệ thống đã triển khai HTTPS đầy đủ.')
page();block(18,[('2.4.5.','2.2.7.1.')],True)
page();block(19,[('2.5. Thiết kế bảo mật và Human in the Loop','2.2.8. Thiết kế bảo mật và kiểm soát con người'),('2.5.1.','2.2.8.1.')])
page();block(5,[('2.3.2.','2.2.8.2.')],True)
page();block(20,[('2.5.2.','2.2.8.3.'),('2.5.3.','2.2.8.4.')])
page();block(21,[('2.5.4.','2.2.8.5.')])
page();block(22,[('2.6. Tổng kết chương','2.3. Tổng kết chương')])
p('Phương pháp trình bày tham khảo CNPM_2022 (Chương 2) và BG PTTK HTTT Bưu chính viễn thông (Chương 2–4).')
# Heading levels reflect the numbered outline.
for q in doc.paragraphs:
 if q.style and q.style.name.startswith('Heading'):
  m=re.match(r'^(2(?:\.\d+)+)\.',q.text)
  if m:q.style=doc.styles['Heading '+str(min(4,len(m.group(1).split('.'))))]
doc.core_properties.title='Chương 2 Phân tích và thiết kế hệ thống AI Event Search'
doc.settings.element.append(OxmlElement('w:updateFields'));doc.settings.element[-1].set(qn('w:val'),'true')
doc.save(OUTPUT)
assert len(placed)==23 and len(set(placed))==23
(ROOT/'build_manifest.json').write_text(json.dumps({'output':str(OUTPUT),'figures':fig_no,'tables':tab_no,'placed':placed},ensure_ascii=False,indent=2),encoding='utf-8')
print('DOCX:',OUTPUT,'figures:',fig_no,'tables:',tab_no)
