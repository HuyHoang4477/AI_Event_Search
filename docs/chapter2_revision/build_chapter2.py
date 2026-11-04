import sys, os, math, hashlib, json
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8")
from docx import Document
from docx.shared import Cm, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from PIL import Image, ImageDraw, ImageFont

ROOT=Path(r"C:\AI_Event_Search\docs\chapter2_revision")
ROOT.mkdir(parents=True,exist_ok=True)
FIG=ROOT/"figures"; FIG.mkdir(exist_ok=True)
SRC=Path(r"C:\Users\huyho\Downloads\Chuong_2_Phan_tich_va_Thiet_ke_he_thong.docx")
OUT=Path(r"C:\Users\huyho\Downloads\Chuong_2_Phan_tich_va_Thiet_ke_he_thong_Da_chinh_sua.docx")
REF=Path(r"C:\Users\huyho\Downloads\Mau Bao cao Thuc tap co so V2.docx")
original_hash=hashlib.sha256(SRC.read_bytes()).hexdigest()
(ROOT/"artifact.md").write_text(
"# Hợp đồng chỉnh sửa Chương 2\n"
f"Source: {SRC}\nSHA256: {original_hash}\nFormatting reference: {REF}\n"
"Scope: replace the chapter body and obsolete Mermaid source with verified prose, tables and rendered diagrams; retain A4 section geometry. Source remains unchanged.\n"
"One portrait section, A4, left 3 cm, right/top/bottom 2 cm; Times New Roman 14, 1.2 lines, before 6pt after 0, first-line 1cm, justified. Black headings. Table/figure captions italic; tables above, figures below. Tables use 13pt for long identifiers, repeated header and no split rows. Footer centered PAGE field. Existing chapter heading styles reused. Body is wholly editable; no external reference numbering retained because bibliography context is absent.\n"
"Source source-code blocks and conceptual classes with no implementation are replaced. Numbered headings follow the report reference. Page breaks organize coherent report units, subject to rendered pagination review.\n",
encoding="utf-8")

FONT=r"C:\Windows\Fonts\arial.ttf"
BOLD=r"C:\Windows\Fonts\arialbd.ttf"
def diagram(name, w=1800,h=1000):
    im=Image.new("RGB",(w,h),"white"); d=ImageDraw.Draw(im)
    return im,d
def font(n=34,b=False): return ImageFont.truetype(BOLD if b else FONT,n)
def wrapped(d,text,maxw,f):
    out=[]
    for para in text.split("\n"):
        line=""
        for word in para.split():
            trial=(line+" "+word).strip()
            if line and d.textlength(trial,font=f)>maxw: out.append(line); line=word
            else: line=trial
        out.append(line)
    return out
def label(d,xy,text,n=34,b=False,maxw=None,align="center"):
    f=font(n,b); lines=wrapped(d,text,maxw,f) if maxw else text.split("\n")
    lh=n*1.25; x,y=xy; y-=len(lines)*lh/2
    for s in lines:
        tw=d.textlength(s,font=f)
        d.text((x-tw/2 if align=="center" else x,y),s,font=f,fill="#111111"); y+=lh
def box(d,rect,text,n=34,ellipse=False):
    if ellipse:d.ellipse(rect,outline="#334155",width=3,fill="#f4f6f8")
    else:d.rounded_rectangle(rect,12,outline="#334155",width=3,fill="#f4f6f8")
    x0,y0,x1,y1=rect; label(d,((x0+x1)/2,(y0+y1)/2),text,n,maxw=x1-x0-28)
def arrow(d,a,b,txt="",n=29,dash=False):
    if dash:
        length=math.dist(a,b); steps=max(1,int(length/16))
        for i in range(0,steps,2):
            p=(a[0]+(b[0]-a[0])*i/steps,a[1]+(b[1]-a[1])*i/steps)
            q=(a[0]+(b[0]-a[0])*min(i+1,steps)/steps,a[1]+(b[1]-a[1])*min(i+1,steps)/steps)
            d.line([p,q],fill="#475569",width=3)
    else:d.line([a,b],fill="#475569",width=3)
    ang=math.atan2(b[1]-a[1],b[0]-a[0]); l=18
    d.polygon([b,(b[0]-l*math.cos(ang-.45),b[1]-l*math.sin(ang-.45)),(b[0]-l*math.cos(ang+.45),b[1]-l*math.sin(ang+.45))],fill="#475569")
    if txt:label(d,((a[0]+b[0])/2,(a[1]+b[1])/2-27),txt,n)
def save(im,name): im.save(FIG/(name+".png"))
def actor(d,x,y,name):
    d.ellipse((x-22,y-65,x+22,y-21),outline="#111111",width=4)
    d.line([(x,y-20),(x,y+48)],fill="black",width=4)
    d.line([(x-43,y+4),(x+43,y+4)],fill="black",width=4)
    d.line([(x,y+48),(x-36,y+96)],fill="black",width=4)
    d.line([(x,y+48),(x+36,y+96)],fill="black",width=4)
    label(d,(x,y+143),name,29)

exec((ROOT/'uc_revision.py').read_text(encoding='utf-8-sig'))

im,d=diagram("state",1800,900)
states=[((70,90,530,200),"planning"),((670,90,1130,200),"awaiting_approval"),
((1270,90,1730,200),"rejected"),((670,350,1130,460),"executing"),
((670,600,1130,710),"analyzing"),((1270,600,1730,710),"done"),
((70,600,530,710),"failed"),((70,350,530,460),"needs_clarification")]
for r,t in states:box(d,r,t,35)
arrow(d,(530,145),(670,145),"đạt")
arrow(d,(1130,145),(1270,145),"từ chối")
arrow(d,(900,200),(900,350),"duyệt")
arrow(d,(900,460),(900,600),"có kết quả")
arrow(d,(1130,655),(1270,655),"hoàn tất")
arrow(d,(300,200),(300,350),"hỏi lại")
arrow(d,(670,405),(530,655),"lỗi",dash=True)
label(d,(900,810),"Trả lời làm rõ tạo lượt chạy mới; không có trạng thái expired.",31)
save(im,"state")

im,d=diagram("architecture",1800,1080)
box(d,(270,20,1530,155),"Giao diện Next.js / React\nChat · Phê duyệt · Dashboard · Nạp log · Người dùng",36)
box(d,(270,260,1530,410),"API FastAPI và xác thực phiên\nĐiều phối · Guardrail · Compiler · Executor · Ingestion",36)
box(d,(40,535,840,710),"Các mô-đun AI\nData Agent · Security Agent · ToolRegistry",35)
box(d,(960,535,1760,710),"Dịch vụ mô hình và tri thức\nLLMProvider · kho JSON cục bộ",35)
box(d,(100,855,850,1025),"ClickHouse\nSự kiện · log gốc · số liệu tổng hợp",35)
box(d,(950,855,1700,1025),"PostgreSQL\nPhiên · lượt chạy · xác thực · kiểm toán",35)
arrow(d,(900,155),(900,260),"REST / JSON")
arrow(d,(480,410),(480,535))
arrow(d,(840,620),(960,620))
d.line([(285,410),(25,410),(25,940),(100,940)],fill="#475569",width=3)
arrow(d,(100,940),(150,940))
arrow(d,(1330,410),(1330,535),"gọi provider")
d.line([(1530,335),(1780,335),(1780,940)],fill="#475569",width=3)
arrow(d,(1780,940),(1700,940))
save(im,"architecture")

def sequence(name,heads,messages,note=""):
    h=180+len(messages)*110+100
    im,d=diagram(name,1800,h)
    xs=[100+(1600*i/(len(heads)-1)) for i in range(len(heads))]
    for x,t in zip(xs,heads):
        box(d,(x-95,20,x+95,135),t,28)
        for y in range(140,h-85,24):d.line([(x,y),(x,y+12)],fill="#94a3b8",width=2)
    for i,(a,b,t) in enumerate(messages):
        y=220+i*110
        arrow(d,(xs[a],y),(xs[b],y),f"{i+1}. {t}",29)
    if note:label(d,(900,h-40),note,28)
    save(im,name)

sequence("auth",["Người\ndùng","Giao diện","API","Google","PostgreSQL"],[
(0,1,"Chọn đăng nhập"),(1,2,"GET /auth/google/start"),(2,3,"state, nonce, PKCE"),
(3,2,"callback và ID token"),(2,4,"Liên kết (issuer, subject); tạo phiên chờ MFA"),
(0,2,"Nhập TOTP hoặc mã khôi phục"),(2,4,"Kiểm tra mã; thay phiên"),(2,1,"Cookie phiên đã hoàn tất MFA")])
sequence("plan",["Chuyên\nviên","API","Data\nAgent","Guardrail\nCompiler","Kho dữ\nliệu"],[
(0,1,"POST /api/chat: câu hỏi, phiên, nguồn"),(1,2,"plan + ngữ cảnh giới hạn"),
(2,4,"Công cụ lược đồ / cận thời gian / đếm"),
(2,3,"QueryIR: validate_ir → compile_ir → check_all"),
(3,2,"SQL hợp lệ hoặc lỗi để sửa"),(2,1,"Kế hoạch đã kiểm duyệt"),
(1,4,"Lưu RunState tại PostgreSQL"),(1,0,"awaiting_approval + SQL")],
"POST /chat xử lý đồng bộ đến điểm dừng; chưa chạy truy vấn kết quả chính.")
sequence("approve",["Chuyên\nviên","API / máy\ntrạng thái","ClickHouse","Security\nAgent","PostgreSQL"],[
(0,1,"POST approve: edited_sql tùy chọn"),(1,4,"Lưu executing; phản hồi HTTP 202"),
(1,2,"Nền: kiểm SQL sửa rồi run_aggregate"),
(2,1,"AggregateResult"),(1,3,"Kết quả tổng hợp + ngữ cảnh"),
(3,2,"Probe và công cụ thống kê cố định"),(3,1,"Assessment + báo cáo bằng chứng"),
(1,4,"Lưu kết quả, bước chạy và kiểm toán"),(0,1,"GET run: nhận trạng thái và kết quả")])
im,d=diagram("ingestion",1800,930)
items=[((50,60,540,210),"Tệp log hoặc\nCSDL nguồn"),
((655,60,1145,210),"Phân tích định dạng\nvà nhận diện trường"),
((1260,60,1750,210),"Bảng mapping\nhoặc YAML"),
((1260,380,1750,530),"Chạy thử\nkiểm tra chất lượng"),
((655,380,1145,530),"Người dùng xác nhận\nnạp dữ liệu"),
((50,380,540,530),"Pipeline dùng chung\nchuẩn hóa UTC"),
((50,700,540,850),"ClickHouse\nsự kiện + event_raw"),
((655,700,1145,850),"Materialized view\ncập nhật gold_*"),
((1260,700,1750,850),"PostgreSQL\nnguồn, job, chất lượng")]
for r,t in items:box(d,r,t,35)
for a,b in [((540,135),(655,135)),((1145,135),(1260,135)),((1505,210),(1505,380)),
((1260,455),(1145,455)),((655,455),(540,455)),((295,530),(295,700)),((540,775),(655,775))]:arrow(d,a,b)
d.line([(500,530),(500,620),(1505,620)],fill="#475569",width=3); arrow(d,(1505,620),(1505,700)); label(d,(1020,590),"Nhật ký của lần nạp thật",29)
save(im,"ingestion")

im,d=diagram("classes",1800,1140)
boxes=[
((20,40,550,270),"RunState\nrun_id, status, next\nir, result, assessment\npublic(), fail(), log()"),
((650,40,1160,270),"QueryIR\nmetrics, dimensions, filters\ntime_range, chart\noutput_columns"),
((1260,40,1780,270),"GuardrailReport\nviolations, checks\ncanonical_sql, passed"),
((20,435,550,665),"GraphContext\nprovider, catalog, cfg\nsession_context, save"),
((650,435,1160,665),"AggregateResult\ncolumns, rows, provenance\naggregate_only_verified"),
((1260,435,1780,665),"RowResult\ncolumns, rows, sql\nnext_cursor"),
((20,830,550,1060),"LLMProvider\nstructured()\ncall_with_tools()"),
((650,830,1160,1060),"SecurityAssessment\ntechnique_id, evidence\nconfidence, actions"),
((1260,830,1780,1060),"ToolRegistry\nToolSpec · ToolContext\nSimpleTool")]
for r,t in boxes:box(d,r,t,32)
arrow(d,(550,155),(650,155),"IR dạng dict",24,dash=True)
arrow(d,(1160,155),(1260,155),"kiểm",25,dash=True)
arrow(d,(285,435),(285,270),"điều phối",25,dash=True)
arrow(d,(285,665),(285,830),"dùng",25,dash=True)
arrow(d,(550,550),(650,550),"thực thi",25,dash=True)
arrow(d,(905,665),(905,830),"phân tích",25,dash=True)
label(d,(1500,750),"RowResult không vào\nto_llm_context()",29)
save(im,"classes")

im,d=diagram("erd",1800,1030)
for r,t in [
((40,40,540,190),"tenants\nPK id"),
((650,40,1150,190),"users\nPK id · FK tenant_id"),
((1260,40,1760,190),"chat_sessions\nPK id · FK user_id, tenant_id"),
((1260,360,1760,530),"runs\nPK id · FK session_id\nFK parent_run_id"),
((650,360,1150,530),"auth_identities / auth_totp\nPK và FK user_id"),
((40,360,540,530),"data_sources\nPK id · FK tenant_id"),
((40,720,540,890),"mapping_rules / ingest_jobs\nFK source_id"),
((650,720,1150,890),"auth_sessions\nPK token_hash · FK user_id"),
((1260,720,1760,890),"run_steps / tool_calls\nFK run_id")]:box(d,r,t,34)
arrow(d,(540,115),(650,115),"1 : N",29)
arrow(d,(1150,115),(1260,115),"1 : N",29)
arrow(d,(1510,190),(1510,360),"1 : N",29)
arrow(d,(900,190),(900,360),"1 : 0..1",29)
arrow(d,(290,190),(290,360),"1 : N",29)
arrow(d,(290,530),(290,720),"1 : N",29)
arrow(d,(1510,530),(1510,720),"1 : N",29)
label(d,(900,970),"Lược đồ rút gọn; auth_sessions liên kết users theo user_id.",30)
save(im,"erd")

im,d=diagram("deploy",1800,850)
box(d,(40,70,450,250),"Máy trạm SOC\nTrình duyệt",36)
box(d,(650,30,1190,290),"Ứng dụng tại máy phát triển\nNext.js :3000\nFastAPI :8000",34)
box(d,(1380,30,1780,290),"Dịch vụ ngoài\nGoogle OIDC\nLLM API hoặc local",34)
box(d,(430,540,970,760),"Docker ClickHouse\nHost :8123 / :9000",35)
box(d,(1130,540,1670,760),"Docker PostgreSQL\nHost :5433 → :5432",35)
arrow(d,(450,160),(650,160),"HTTP",29)
arrow(d,(1190,160),(1380,160),"API",29)
arrow(d,(800,290),(700,540),"HTTP 8123",29)
arrow(d,(1070,290),(1390,540),"TCP 5433",29)
label(d,(900,815),"Triển khai HTTPS / reverse proxy là yêu cầu khi vận hành thật.",30)
save(im,"deploy")

# Retain source package style base and page geometry, replace chapter body.
doc=Document(SRC)
body=doc._element.body
for el in list(body):
    if el.tag!=qn("w:sectPr"):body.remove(el)
sec=doc.sections[0]
sec.page_width=Cm(21);sec.page_height=Cm(29.7)
sec.top_margin=sec.bottom_margin=sec.right_margin=Cm(2);sec.left_margin=Cm(3)
sec.header_distance=Cm(.8);sec.footer_distance=Cm(.9)
for name in ["Normal","Title","Heading 1","Heading 2","Heading 3","Heading 4","Caption"]:
    st=doc.styles[name] if name in doc.styles else doc.styles.add_style(name, 1)
    st.font.name="Times New Roman";st.font.size=Pt(14);st.font.color.rgb=RGBColor(0,0,0)
    pf=st.paragraph_format;pf.space_before=Pt(6);pf.space_after=Pt(0);pf.line_spacing=1.2
    pf.keep_with_next=name!="Normal"
    pf.first_line_indent=Cm(0 if name!="Normal" else 1)
    pf.page_break_before=False
    if name in ["Title","Heading 1","Heading 2","Heading 3","Heading 4"]:st.font.bold=True
doc.styles["Title"].font.size=Pt(16)
doc.styles["Caption"].font.italic=True
doc.styles["Caption"].paragraph_format.keep_with_next=False
for p in sec.header.paragraphs:p.text=""
for p in sec.footer.paragraphs:p.text=""
fp=sec.footer.paragraphs[0];fp.alignment=WD_ALIGN_PARAGRAPH.CENTER
fld=OxmlElement("w:fldSimple");fld.set(qn("w:instr"),"PAGE");fp._p.append(fld)
num=OxmlElement("w:pgNumType");num.set(qn("w:start"),"1");sec._sectPr.append(num)
doc.core_properties.title="Chương 2 Phân tích và thiết kế hệ thống AI Event Search"
doc.core_properties.subject="Phân tích và thiết kế theo mã nguồn hiện hành"
doc.core_properties.author=""
doc.core_properties.comments=""
tab_no=0; fig_no=0
def p(text,style=None):
    z=doc.add_paragraph(text,style or "Normal")
    z.alignment=WD_ALIGN_PARAGRAPH.JUSTIFY
    z.paragraph_format.widow_control=True
    return z
def h(text,level=2):
    z=doc.add_paragraph(text,style=f"Heading {level}")
    z.alignment=WD_ALIGN_PARAGRAPH.LEFT
    return z
def page():doc.add_page_break()
def table(title,headers,rows,widths=None):
    global tab_no
    tab_no+=1
    cp=p(f"Bảng 2.{tab_no}. {title}","Caption");cp.paragraph_format.first_line_indent=Cm(0);cp.paragraph_format.keep_with_next=True;cp.alignment=WD_ALIGN_PARAGRAPH.CENTER
    t=doc.add_table(rows=1,cols=len(headers));t.alignment=WD_TABLE_ALIGNMENT.CENTER;t.autofit=False
    widths=widths or [16/len(headers)]*len(headers)
    for c,w in zip(t.columns,widths):c.width=Cm(w)
    for i,head in enumerate(headers):t.rows[0].cells[i].text=head
    for row in rows:
        cells=t.add_row().cells
        for c,txt in zip(cells,row):c.text=str(txt)
    for ri,row in enumerate(t.rows):
        trpr=row._tr.get_or_add_trPr()
        no=OxmlElement("w:cantSplit");trpr.append(no)
        if ri==0:
            repeat=OxmlElement("w:tblHeader");trpr.append(repeat)
        for ci,c in enumerate(row.cells):
            c.width=Cm(widths[ci]);c.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER
            tcpr=c._tc.get_or_add_tcPr()
            margins=OxmlElement("w:tcMar")
            for side,val in [("top","85"),("bottom","85"),("left","100"),("right","100")]:
                node=OxmlElement("w:"+side);node.set(qn("w:w"),val);node.set(qn("w:type"),"dxa");margins.append(node)
            tcpr.append(margins)
            borders=OxmlElement("w:tcBorders")
            for side in ["top","left","bottom","right"]:
                node=OxmlElement("w:"+side);node.set(qn("w:val"),"single");node.set(qn("w:sz"),"4");node.set(qn("w:color"),"D9D9D9");borders.append(node)
            tcpr.append(borders)
            if ri==0:
                sh=OxmlElement("w:shd");sh.set(qn("w:fill"),"E9EDF1");tcpr.append(sh)
            for z in c.paragraphs:
                z.alignment=WD_ALIGN_PARAGRAPH.LEFT
                pf=z.paragraph_format;pf.first_line_indent=Cm(0);pf.space_before=Pt(0);pf.space_after=Pt(0);pf.line_spacing=1.08
                for r in z.runs:r.font.name="Times New Roman";r.font.size=Pt(13);r.font.bold=ri==0;r.font.color.rgb=RGBColor(0,0,0)
    return t
def fig(name,title,width=16):
    global fig_no
    fig_no+=1
    z=doc.add_paragraph();z.paragraph_format.first_line_indent=Cm(0);z.alignment=WD_ALIGN_PARAGRAPH.CENTER;z.paragraph_format.keep_with_next=True
    z.add_run().add_picture(str(FIG/(name+".png")),width=Cm(width))
    cp=p(f"Hình 2.{fig_no}. {title}","Caption");cp.paragraph_format.first_line_indent=Cm(0);cp.alignment=WD_ALIGN_PARAGRAPH.CENTER
def step(title,txt):p(title+" "+txt)
def scenario(code,name,actor_,pre,flow,alt,post):
    h(code+" "+name,3)
    p("Tác nhân: "+actor_+". Tiền điều kiện: "+pre)
    for i,s in enumerate(flow,1):step(str(i)+".",s)
    p("Luồng thay thế và ngoại lệ: "+alt)
    p("Hậu điều kiện: "+post)

z=doc.add_paragraph("CHƯƠNG 2\nPHÂN TÍCH VÀ THIẾT KẾ HỆ THỐNG",style="Title");z.alignment=WD_ALIGN_PARAGRAPH.CENTER
p("AI Event Search hỗ trợ chuyên viên SOC đặt câu hỏi về sự kiện an ninh, xem truy vấn trước khi thực thi và nhận số liệu tổng hợp cùng nhận định theo MITRE ATT&CK. Chương này xác định yêu cầu, mô hình nghiệp vụ, kiến trúc và thiết kế các thành phần của hệ thống. Trọng tâm là phối hợp hai tác tử AI với cơ chế kiểm duyệt truy vấn, quyết định của con người và phân tách đường truy cập dữ liệu.")
p("Phân tích nghiệp vụ được trình bày trước thiết kế chi tiết. Các biểu đồ mô tả ranh giới hệ thống, đối tượng dữ liệu và trình tự xử lý; tên trạng thái, kiểu dữ liệu và điểm vào API sử dụng thống nhất với phần hiện thực. Các yêu cầu chất lượng là tiêu chí để kiểm chứng ở Chương 3, không được xem là kết quả thực nghiệm.")
h("2.1. Đặc tả yêu cầu hệ thống")
h("2.1.1. Bài toán và phạm vi nghiệp vụ",3)
p("Đầu vào gồm câu hỏi tiếng Việt, lựa chọn nguồn dữ liệu, khoảng thời gian và ngữ cảnh điều tra. Log được nạp và chuẩn hóa vào ClickHouse trước khi truy vấn. Data Agent lập phiếu QueryIR; bộ biên dịch tạo SQL; chuyên viên quyết định duyệt, sửa hoặc từ chối. Sau khi duyệt, hệ thống thực thi truy vấn chính, dựng biểu đồ và gọi Security Agent để đánh giá các dấu hiệu phù hợp phạm vi hỗ trợ.")
p("Phạm vi nhận định chính gồm T1046, T1110, T1110.001, T1110.003, T1078, T1078.002 và T1078.003; giá trị none biểu thị không có phép kiểm tra phát hiện nào kích hoạt. Hệ thống đưa ra khuyến nghị cho chuyên viên, chưa tự chặn IP, khóa tài khoản hoặc điều khiển thiết bị phòng thủ. DoS và một kho vector độc lập không thuộc chức năng đang được mô tả.")
h("2.1.2. Các nhóm yêu cầu chức năng",3)
p("Các yêu cầu được chia theo mục tiêu của người sử dụng: tiếp cận hệ thống, điều tra, tra cứu, nạp dữ liệu và quản trị. Lược đồ, công cụ AI và kiểm duyệt là thành phần thực hiện các mục tiêu đó.")

page()
table("Yêu cầu chức năng và điểm vào chính",["Mã","Yêu cầu","Điểm vào hoặc thành phần"],[
("FR01","Đăng nhập Google, hoàn tất TOTP hoặc dùng mã khôi phục; đăng xuất.","/api/auth/google/*; /api/auth/mfa/*"),
("FR02","Gửi yêu cầu gia nhập tổ chức; quản trị viên duyệt hoặc từ chối và gán vai trò.","/api/auth/join-request; /api/admin/join-requests"),
("FR03","Mời người dùng, xem danh sách và đổi vai trò trong tổ chức.","/api/auth/invitations; /api/admin/users"),
("FR04","Hỏi bằng ngôn ngữ tự nhiên, chọn nguồn và hỏi tiếp trong cùng phiên.","POST /api/chat"),
("FR05","Sinh QueryIR, tra lược đồ và ví dụ; biên dịch và kiểm duyệt SQL.","Data Agent; compiler; guardrail"),
("FR06","Duyệt, từ chối hoặc sửa SQL trước khi chạy truy vấn chính.","/api/runs/{id}/approve; /reject"),
("FR07","Trả bảng, biểu đồ và đánh giá MITRE có bằng chứng.","executor; chart; Security Agent"),
("FR08","Tra cứu sự kiện, xem chi tiết và đào sâu từ kết quả tổng hợp.","/api/events/*; /drilldown"),
("FR09","Mở lại phiên; xóa ngữ cảnh nhưng giữ lịch sử lượt chạy.","/api/sessions/*"),
("FR10","Xem dashboard và nhật ký hoạt động theo tenant.","/api/dashboard/*; /api/audit"),
("FR11","Phân tích nguồn, ánh xạ trường, chạy thử và nạp dữ liệu.","/api/ingest/*; /api/mapping/*"),
("FR12","Quản lý mẫu mapping; xem nguồn, công việc nạp và chất lượng.","/api/mapping/templates; /api/sources; /api/ingest/jobs")],[1.5,9,5.5])
p("Nạp tri thức MITRE và thay đổi cấu hình kết nối được thực hiện bằng mô-đun dòng lệnh hoặc cấu hình vận hành. Việc lựa chọn nhà cung cấp, mô hình cho lượt hỏi đã có trên giao diện; điều này không đồng nghĩa có một màn hình quản trị toàn bộ cấu hình hệ thống.")

page()
h("2.1.3. Yêu cầu phi chức năng",3)
table("Yêu cầu chất lượng và cách kiểm chứng",["Mã","Yêu cầu","Tiêu chí kiểm chứng"],[
("NFR01","Giới hạn dữ liệu chuyển cho LLM trong luồng điều tra.","RowResult bị từ chối; AggregateResult phải có cờ đã kiểm chứng; rà soát prompt và công cụ."),
("NFR02","Truy vấn AI có cấu trúc và nằm trong danh sách cho phép.","Thử SQL phá hoại, lấy bản ghi, bảng lạ và SQL sửa tay; kiểm tra nguyên nhân chặn."),
("NFR03","Cô lập tenant và xác thực đầy đủ.","Phiên hợp lệ, MFA hoàn tất, CSRF cho thao tác ghi; thử truy cập chéo tổ chức."),
("NFR04","Theo dõi được việc hỏi, duyệt, nạp và quản trị.","Đối chiếu runs, run_steps, tool_calls, audit_log và lịch sử nạp."),
("NFR05","Kiểm soát thời gian và khối lượng truy vấn.","Đo riêng lập kế hoạch, thực thi, phân tích; ghi timeout, số dòng và cấu hình giới hạn."),
("NFR06","Suy giảm có kiểm soát khi thành phần AI lỗi.","Lỗi Security Agent vẫn giữ bảng và biểu đồ; lỗi lập kế hoạch không được bỏ qua chốt duyệt."),
("NFR07","Mở rộng và kiểm thử độc lập.","Thêm mapping hợp lệ; thay provider qua giao diện trừu tượng; dùng FakeProvider kiểm thử."),
("NFR08","Bảo vệ phiên và dữ liệu khi vận hành.","HTTPS, cookie Secure, bảo vệ khóa mã hóa và giới hạn mạng được kiểm tra trong môi trường triển khai.")],[2.1,6.0,7.9])
p("Các giới hạn mặc định trong Settings gồm tối đa 1.000 dòng kết quả theo QueryIR, thời gian thực thi ClickHouse 30 giây và tối đa 5.000 dòng kết quả. Hai giới hạn ClickHouse tương ứng được cưỡng chế bởi hồ sơ tài khoản AI trong migration phân quyền. Đây là cấu hình kiểm soát tài nguyên, không phải cam kết độ trễ hay kết quả đo tải.")
p("Không suy ra tuân thủ pháp lý hoặc chứng nhận an toàn từ việc có Guardrail và MFA. Đánh giá bảo mật phải xét cả dữ liệu trong câu hỏi, giá trị định danh ở nhóm thống kê, tùy chọn gửi mẫu khi mapping và quyền của các tài khoản vận hành.")

page()
build_uc_section()
h("2.2.6. Mô hình dữ liệu nghiệp vụ và trạng thái lượt chạy",3)
p("Các thực thể chính được rút ra từ kịch bản: tổ chức, người dùng, danh tính, phiên xác thực, phiên hội thoại, lượt chạy, nguồn dữ liệu, quy tắc mapping, công việc nạp và bản ghi kiểm toán. QueryIR, kết quả và nhận định là các cấu trúc gắn với một lượt chạy; không nhất thiết là bảng riêng.")
fig("state","Các trạng thái nghiệp vụ chính của RunState")
table("Các trạng thái dừng và cách tiếp tục",["Trạng thái","Ý nghĩa"],[
("awaiting_approval","Vòng điều phối dừng để chờ một yêu cầu duyệt hoặc từ chối riêng."),
("needs_clarification","Lượt hiện tại dừng; câu trả lời tiếp theo tạo lượt mới có parent_run_id."),
("done","Luồng xử lý đã kết thúc; có thể thiếu nhận định nếu Security Agent lỗi."),
("failed / rejected","Lượt chạy thất bại hoặc bị người dùng từ chối; không tự chạy lại.")],[5,11])
p("Giá trị đang xử lý là planning, executing và analyzing. Không có expired trong RunStatus. Trạng thái dừng trong vòng lặp bao gồm awaiting_approval, nhưng trạng thái này không phải kết thúc nghiệp vụ vĩnh viễn.")

page()
h("2.3. Thiết kế kiến trúc hệ thống")
h("2.3.1. Kiến trúc và trách nhiệm các thành phần",3)
p("Hệ thống được tổ chức thành bốn nhóm trách nhiệm: giao diện, API và điều phối, xử lý AI, lưu trữ và thực thi dữ liệu. Đây là cách phân chia logic; không áp dụng quy tắc cứng rằng mọi thành phần chỉ được gọi tầng ngay bên dưới. Các công cụ có thể gọi lớp thực thi để lấy metadata hoặc thống kê theo quyền đã định.")
fig("architecture","Kiến trúc logic và các đường truy cập chính")
p("Frontend dùng Next.js 15, React 19, Tailwind và Recharts. Backend FastAPI xác thực phiên, điều phối quy trình và kiểm duyệt đầu vào. ClickHouse lưu dữ liệu sự kiện; PostgreSQL lưu thông tin vận hành cần giao dịch và ràng buộc quan hệ. Kho tri thức JSON được đọc trong tiến trình ứng dụng, không cần một máy chủ ChromaDB.")
p("Hai đường đọc được tách rõ: điều tra bằng AI sử dụng AggregateResult; tra cứu cho con người sử dụng RowResult. Đường ghi qua ingestion dùng tài khoản quản trị dữ liệu và không được đăng ký thành công cụ của tác tử.")

page()
h("2.3.2. Thiết kế xác thực và quản lý thành viên",3)
fig("auth","Trình tự đăng nhập Google và hoàn tất MFA")
p("ID token của Google được kiểm tra chữ ký, issuer, audience, thời hạn, nonce và trạng thái email đã xác minh. Danh tính gắn với cặp issuer–subject; không tự liên kết tài khoản chỉ vì email trùng nhau. PKCE và giao dịch OIDC gắn với trình duyệt hỗ trợ kiểm soát luồng đổi mã.")
p("Cookie aes_session chứa giá trị ngẫu nhiên; cơ sở dữ liệu lưu giá trị băm của token và tra người dùng ở mỗi yêu cầu. Cookie có HttpOnly và SameSite=Lax; cờ Secure phụ thuộc cấu hình. Phiên chờ MFA có thời hạn ngắn; hoàn tất MFA thay bằng phiên mới. TOTP chống dùng lại mã; bí mật được mã hóa và mã khôi phục được lưu dạng băm.")
p("current_user() yêu cầu phiên đã hoàn tất MFA và tenant active. Với thao tác thay đổi dữ liệu, hệ thống kiểm Origin và X-CSRF-Token. Các endpoint đăng nhập demo cũ trả 410; Bearer dạng tenant:user_id không còn là cơ chế xác thực nghiệp vụ.")

page()
h("2.3.3. Thiết kế điều phối và ngữ cảnh hội thoại",3)
table("Sáu nút của máy trạng thái",["Nút","Trách nhiệm và đầu ra"],[
("plan","Gọi Data Agent; nhận QueryIR, SQL đã kiểm tra hoặc yêu cầu làm rõ."),
("await_approval","Gán awaiting_approval và dừng vòng điều phối; bước tiếp theo là revalidate_edit."),
("revalidate_edit","Nếu có edited_sql thì chạy check_all(); nếu không có thì dùng SQL đã kiểm tra khi lập kế hoạch."),
("execute","Gọi run_aggregate(); lỗi truy vấn chuyển failed."),
("chart","Dựng dữ liệu biểu đồ theo ir.chart và tên cột; không gọi LLM."),
("security","Chạy phân tích an ninh; lưu assessment, evidence_verification và nhật ký; kết thúc done.")],[4.6,11.4])
p("run_graph() thực hiện nút được chỉ ra bởi state.next, ghi StepLog và gọi hàm save sau từng nút. Các hàm plan() và analyse() hiện là hàm trong mô-đun; không có cây kế thừa BaseAgent trong phần hiện thực. LLMProvider và ToolRegistry cung cấp phần trừu tượng dùng chung.")
p("Ngữ cảnh hội thoại được giới hạn mặc định ở năm lượt, ba dòng kết quả mỗi lượt, tối đa hai mươi thực thể mỗi loại và 8.000 byte. Thông tin mang theo gồm thực thể, bộ lọc, khoảng thời gian và nhận định đã tóm tắt. Xóa ngữ cảnh không xóa lịch sử lượt chạy.")
p("Lưu trạng thái cho phép mở lại lượt chờ duyệt sau khi Backend khởi động lại. Tác vụ đã duyệt hiện chạy bằng BackgroundTasks trong tiến trình, chưa phải hàng đợi bền vững có cơ chế tự khôi phục tác vụ đang thực thi. Không đồng nhất lưu checkpoint với bảo đảm mọi công việc tự chạy tiếp sau sự cố.")

page()
h("2.3.4. Thiết kế Data Agent và truy xuất ví dụ",3)
p("Data Agent nhận câu hỏi, danh mục lược đồ và ngữ cảnh giới hạn. Vòng gọi công cụ mặc định cho phép tối đa năm lần theo cấu hình. Agent được phép nộp QueryIR hoặc hỏi làm rõ; không có công cụ chạy SQL tùy ý, đọc tệp hoặc gọi URL do mô hình tự cung cấp.")
table("Tám công cụ của Data Agent",["Công cụ","Chức năng"],[
("list_columns","Liệt kê cột theo bảng và vai trò."),
("describe_column","Mô tả kiểu, phép tính, phép lọc và ý nghĩa một cột."),
("get_distinct_values","Lấy giá trị phân biệt kèm số lượng với giới hạn theo cột."),
("get_time_bounds","Lấy mốc sự kiện sớm nhất và muộn nhất."),
("search_examples","Tìm câu hỏi mẫu và QueryIR tương ứng."),
("preview_query","Kiểm tra, biên dịch và chạy thử; trả số dòng kết quả, không trả nội dung các dòng."),
("submit_query","Nộp QueryIR cuối cùng và kết thúc vòng công cụ."),
("ask_clarification","Trả câu hỏi làm rõ cùng gợi ý trả lời.")],[5.4,10.6])
p("Lược đồ do SchemaCatalog cung cấp từ cấu trúc dữ liệu trong mã nguồn. Ví dụ được đọc từ data/rag/sql_examples.json. LexicalRetriever là lựa chọn mặc định, chuẩn hóa dấu tiếng Việt và xếp hạng từ trùng có trọng số IDF. EmbeddingRetriever là lựa chọn tùy chọn dùng fastembed cục bộ khi thư viện có sẵn.")
p("Không có ba collection ChromaDB cho schema, SQL và MITRE. Việc thêm một hệ thống vector trong tương lai cần được xem là thay đổi kiến trúc truy xuất, không mô tả như thành phần đã triển khai.")

page()
h("2.3.5. Thiết kế Security Agent và tri thức MITRE",3)
p("Security Agent chạy các probe trước. Nếu không có probe kích hoạt thì trả none và không gọi LLM. Khi có dấu hiệu, hệ thống lấy tri thức đúng mã kỹ thuật từ data/mitre/attack_subset.json, dựng ngữ cảnh từ kết quả tổng hợp, câu hỏi và các nhận định trước; sau đó cho phép mô hình gọi bộ công cụ an ninh.")
table("Sáu công cụ của Security Agent",["Công cụ","Mục đích"],[
("correlate_entity","Tổng hợp hoạt động của IP, máy hoặc tài khoản theo loại sự kiện và thời gian."),
("check_baseline","So sánh chỉ số hiện tại với lịch sử của cùng thực thể."),
("run_probe","Chạy một probe có tham số giới hạn trên khoảng thời gian khác."),
("search_attack_knowledge","Tra tri thức theo mã kỹ thuật và loại nội dung."),
("get_technique_details","Lấy mô tả kỹ thuật và các biện pháp giảm thiểu."),
("submit_assessment","Nộp nhận định có cấu trúc và kết thúc vòng công cụ.")],[6,10])
p("SecurityAssessment gồm mã kỹ thuật, tên, tactic, độ tin cậy, mức độ nghiêm trọng, thực thể ảnh hưởng, bằng chứng, chuỗi hành vi, lập luận, hành động khuyến nghị và khả năng báo động giả. Trường technique_id giới hạn trong tập mã hỗ trợ; các trường diễn giải và chuỗi hành vi vẫn cần được người dùng xem xét.")
p("verify_evidence() là hàm kiểm tra sau khi nhận kết luận, không phải công cụ trong registry. Hàm đối chiếu giá trị số trong evidence với kết quả probe; nếu không khớp thì hạ confidence xuống low và thêm cảnh báo. Cơ chế hiện tại không xóa toàn bộ kết luận và chưa chứng minh đầy đủ sự khớp giữa từng số, cột, thực thể và thời gian.")
p("Thêm một kỹ thuật mới cần cập nhật probe hoặc chữ ký, phạm vi đầu ra, tri thức và kiểm thử. Chỉ nạp thêm tài liệu MITRE chưa đủ để mở rộng khả năng phát hiện.")

page()
h("2.3.6. Thiết kế hợp đồng truy vấn QueryIR",3)
p("QueryIR là đối tượng Pydantic có extra=forbid, tách ý định do LLM sinh khỏi ngôn ngữ SQL thực thi. Bộ biên dịch dùng cấu trúc AST để sinh câu truy vấn ClickHouse và chèn tenant từ ngữ cảnh tin cậy.")
table("Các trường và ràng buộc QueryIR",["Trường","Ý nghĩa và giới hạn"],[
("intent","aggregate, timeseries, topn hoặc distribution; không có search trả bản ghi."),
("table","Tên bảng hoặc view logic trong tập cho phép; không có event_raw và eval_ground_truth."),
("metrics","Từ một đến năm phép tính; bí danh không trùng; phép tính phù hợp vai trò cột."),
("dimensions","Tối đa ba chiều nhóm; không dùng cột văn bản làm chiều."),
("time_range / time_bucket","Khoảng thời gian và độ rộng bucket; timeseries phải có time_bucket."),
("filters / having","Tối đa mười bộ lọc và ba điều kiện số liệu sau tổng hợp."),
("order_by / limit","Khóa sắp xếp phải thuộc đầu ra; limit từ 1 đến 1.000."),
("chart / explanation","Cấu hình biểu đồ nhất quán với đầu ra và giải thích tối đa 600 ký tự.")],[5.5,10.5])
p("Luồng kiểm tra gồm validate_ir(), compile_ir() và check_all() trên SQL sinh ra. Lỗi có thể sửa được cho phép lập lại trong giới hạn; lỗi nghiêm trọng dừng lượt. SQL chuyên viên sửa được xem là đầu vào không tin cậy và phải đi lại qua kiểm tra AST cùng tính tổng hợp.")
p("QueryIR và danh mục còn khai báo v_auth_events, v_network_events và v_process_events, nhưng các migration đang xét chưa tạo và cấp quyền cho ba view này. Bộ biên dịch giữ tên bảng trong SQL, không tự thay bằng bảng chuẩn. Khi sử dụng cần bổ sung triển khai tương ứng hoặc giới hạn danh mục về các bảng và view đã được tạo.")

page()
h("2.3.7. Thiết kế lưu trữ sự kiện trong ClickHouse",3)
p("ClickHouse lưu sự kiện chuẩn hóa, log gốc và các số liệu tổng hợp tính trước. Bộ schema trong ứng dụng có 57 cột mô tả các nhóm thời gian, định danh, máy chủ, mạng, xác thực, web, tiến trình và trường bổ sung. raw_source được tách khỏi danh sách cột ghi vào bảng chuẩn trong pipeline.")
table("Các đối tượng dữ liệu ClickHouse",["Đối tượng","Mục đích"],[
("soc_unified_events","Sự kiện chuẩn hóa; trường message vẫn có thể chứa nội dung sự kiện."),
("event_raw","Lưu nội dung gốc theo event_id, tenant, nguồn và thời gian."),
("raw_staging","Vùng lưu dữ liệu thô trong lược đồ; không cấp cho tài khoản AI."),
("gold_scan_1m / v_scan_1m","Trạng thái tổng hợp và view thống kê dấu hiệu rà quét."),
("gold_auth_1m / v_auth_1m","Tổng hợp xác thực thành công, thất bại và tài khoản."),
("gold_session_1m / v_session_1m","Tổng hợp hoạt động nhiều loại sự kiện theo thực thể và thời gian."),
("mv_scan_1m, mv_auth_1m, mv_session_1m","Materialized view chuyển dữ liệu mới từ bảng chuẩn sang các bảng gold."),
("port_service / eval_ground_truth","Tra cứu dịch vụ cổng; dữ liệu đối chiếu đánh giá được tách khỏi quyền AI.")],[7,9])
p("Bảng chuẩn và event_raw dùng phân vùng gắn với tenant, nguồn và tháng. Các view tổng hợp dùng cơ chế quyền của bên gọi; row policy đặt trên bảng cơ sở và các bảng gold để ràng buộc tenant khi đọc.")
p("Tài khoản soc_ai_<tenant> được cấp SELECT trên bảng chuẩn và các bảng/view tổng hợp được khai báo, không có quyền trên event_raw. Quyền SELECT trên bảng chuẩn không tự ép truy vấn phải tổng hợp; lớp AST, danh mục cột và kiểm soát đầu ra vẫn là thành phần bắt buộc để bảo vệ nội dung message và trường văn bản.")

page()
h("2.3.8. Thiết kế dữ liệu vận hành PostgreSQL",3)
fig("erd","Quan hệ chính giữa các nhóm dữ liệu vận hành")
table("Nhóm bảng vận hành",["Nhóm","Bảng và thông tin chính"],[
("Tổ chức và thành viên","tenants, users: trạng thái tổ chức, email và vai trò."),
("Nguồn và nạp dữ liệu","data_sources, mapping_rules, collectors, ingest_jobs, dq_results, uploads, mapping_templates."),
("Điều tra","chat_sessions, runs: lịch sử, ngữ cảnh, QueryIR, SQL, phê duyệt và kết quả JSON."),
("Truy vết","run_steps, tool_calls, audit_log: bước thực thi, công cụ và hành động nghiệp vụ.")],[4.5,11.5])
p("Một tenant có nhiều người dùng, nguồn dữ liệu và phiên hội thoại. Một phiên chứa nhiều lượt chạy; lượt làm rõ có thể tham chiếu lượt trước bằng parent_run_id. run_steps và tool_calls tham chiếu runs. Mỗi nguồn có nhiều phiên bản mapping; chỉ mục một phần giới hạn tối đa một quy tắc approved cho nguồn.")
p("Cấu trúc tổng hợp, biểu đồ và assessment được lưu trong các cột JSONB của runs. Các quan hệ trong biểu đồ là mô hình dữ liệu rút gọn; chúng không biến mọi cấu trúc Python thành bảng SQL riêng.")

page()
h("2.3.9. Dữ liệu xác thực và đăng ký",3)
table("Các bảng phục vụ quản lý truy cập",["Bảng","Nội dung và quan hệ"],[
("auth_identities","user_id làm khóa và tham chiếu users; cặp issuer–subject duy nhất."),
("auth_invitations","Băm token lời mời, tenant, email, vai trò, hạn dùng và thời điểm đã sử dụng."),
("auth_oidc_transactions","State đã băm, liên kết trình duyệt, nonce, PKCE verifier mã hóa và thời hạn."),
("auth_sessions","Băm token phiên, user_id, CSRF token, trạng thái MFA và thời hạn."),
("auth_totp","Bí mật mã hóa, trạng thái kích hoạt và bộ đếm TOTP gần nhất theo user_id."),
("auth_recovery_codes","Các mã khôi phục đã băm; xóa bản ghi khi sử dụng thành công."),
("auth_throttle","Bộ đếm thử và thời điểm hết hạn theo bucket."),
("auth_applicants","Danh tính người đăng ký chưa trở thành thành viên."),
("auth_registration_sessions","Phiên đăng ký và CSRF token, tham chiếu applicant."),
("auth_join_requests","Mỗi applicant có một yêu cầu hiện hành; tenant, trạng thái và người xét duyệt.")],[6.7,9.3])
p("Phiên đăng ký không thay thế phiên thành viên và không vượt qua current_user(). Việc duyệt yêu cầu được xử lý trong giao dịch; Backend kiểm lại quyền quản trị trong tenant trước khi thay đổi thành viên. Người bị từ chối có thể gửi lại yêu cầu theo quy tắc của endpoint.")
p("Thiết kế phân biệt định danh và phân quyền: Google xác minh ai đang đăng nhập; dữ liệu users, tenant và trạng thái MFA quyết định quyền sử dụng ứng dụng. Đổi vai trò được đọc lại từ cơ sở dữ liệu ở các yêu cầu tiếp theo.")

page()
h("2.3.10. Thiết kế nạp dữ liệu và mapping",3)
fig("ingestion","Luồng nạp dữ liệu qua quy tắc mapping dùng chung")
p("MappingRule mô tả nguồn, cách parse, dấu hiệu nhận diện, ánh xạ cột và kiểm tra chất lượng. Một FieldSpec chọn nguồn giá trị từ from, const, rules hoặc concat; sau đó có thể áp dụng lookup, transform, parse và ép kiểu. Điều kiện rút gọn được phân tích thành cấu trúc cho phép, không dùng eval().")
p("Các nguồn mẫu hiện có quy tắc cho Apache access, Linux sshd, pfSense và Windows Security. Phần nạp nhận tệp và bản ghi từ CSDL rồi chuẩn hóa trước khi điều tra. Không thực thi câu hỏi AI trực tiếp trên CSDL nguồn bên ngoài.")
p("dry-run dùng pipeline nhưng không ghi dữ liệu; commit chạy lại kiểm tra chất lượng, chuẩn hóa thời gian UTC, xóa các phân vùng liên quan rồi ghi dữ liệu mới. Cách nạp này phù hợp với thay thế tập dữ liệu của nguồn trong tháng; một tệp chỉ chứa phần bổ sung không bảo đảm giữ toàn bộ dữ liệu cũ của cùng phân vùng.")
p("AI chỉ hỗ trợ đề xuất mapping. Mặc định đề xuất có thể dùng tên trường; khi include_samples bật, một số giá trị mẫu được đưa vào prompt. Dữ liệu ở bước này phải được xét riêng với cam kết giới hạn đầu ra của luồng điều tra.")

page()
h("2.4. Thiết kế chi tiết hệ thống")
h("2.4.1. Trình tự lập kế hoạch và chờ duyệt",3)
fig("plan","Luồng từ câu hỏi đến SQL chờ người dùng duyệt")
p("POST /api/chat chạy đồng bộ đến khi có SQL chờ duyệt, yêu cầu làm rõ hoặc lỗi. Trước khi tạo lượt, Backend kiểm tra nguồn do người dùng chọn thuộc tenant; mốc now của ngữ cảnh hiện được lấy theo thời điểm dữ liệu mới nhất để phục vụ điều tra dữ liệu mẫu.")
p("Data Agent có thể gọi công cụ lấy metadata và preview_query trong giai đoạn lập kế hoạch. Vì vậy câu mô tả đúng là truy vấn kết quả chính cần phê duyệt; không phải mọi truy vấn ClickHouse đều chờ người dùng. Những công cụ này có hợp đồng đầu vào/đầu ra riêng và không nhận SQL tùy ý.")
p("Khi cần làm rõ, hệ thống ghi needs_clarification và trả câu hỏi. Khi người dùng trả lời, API tạo lượt mới trong phiên và gắn parent_run_id theo lịch sử. Trạng thái của lượt cũ không bị đổi ngược về planning.")

page()
h("2.4.2. Trình tự phê duyệt và phân tích kết quả",3)
fig("approve","Luồng xử lý sau khi chuyên viên phê duyệt")
p("Backend chỉ nhận duyệt khi lượt thuộc tenant và đang awaiting_approval; trạng thái khác trả 409. API lưu một bản sao ở executing, phản hồi 202 rồi chạy tác vụ nền. Hàm approve() giữ kiểm tra trạng thái trên đối tượng ban đầu, ghi người duyệt và thời điểm trước khi tiếp tục máy trạng thái.")
p("Nếu không có SQL sửa, revalidate_edit đi thẳng đến execute vì câu đã qua kiểm duyệt ở bước lập kế hoạch. Nếu có edited_sql, check_all() kiểm lại cú pháp và tính tổng hợp trước khi chạy. Nhánh reject lưu lý do và kết thúc mà không thực thi truy vấn chính.")
p("Security Agent lỗi không làm mất bảng và biểu đồ đã tạo. Một lượt done cần được đọc cùng assessment và nhật ký bước để biết phần nhận định có thành công hay không. Không suy diễn trạng thái done thành bảo đảm có kết luận an ninh hợp lệ.")

page()
h("2.4.3. Thiết kế lớp dữ liệu và mô-đun điều khiển",3)
fig("classes","Các kiểu dữ liệu và quan hệ phụ thuộc chính")
p("Biểu đồ dùng các kiểu tồn tại trong mã nguồn. RunState lưu ir, result và assessment dưới dạng từ điển có thể chuyển thành JSON; các mũi tên tới kiểu dữ liệu thể hiện phụ thuộc logic, không phải thuộc tính đối tượng Python có quan hệ composition trực tiếp.")
p("LLMProvider là giao diện trừu tượng gọi mô hình, có các cài đặt tương thích OpenAI, Anthropic và FakeProvider. ToolRegistry chứa các công cụ với ToolSpec, schema tham số và hàm xử lý. Data Agent và Security Agent sử dụng các bộ registry khác nhau.")
table("Ánh xạ trách nhiệm sang mô-đun",["Trách nhiệm","Vị trí hiện thực"],[
("Biên giao diện và API","frontend/src/app, frontend/src/components; app/api"),
("Điều phối và lưu lượt","app/agents/graph.py, state.py, store.py"),
("Truy vấn và kiểm duyệt","app/query/ir.py, compiler.py, guardrail.py, executor.py"),
("AI, công cụ và tri thức","app/agents, app/tools, app/llm, app/rag"),
("Chuẩn hóa và lưu trữ","app/data; database/clickhouse; database/postgres")],[6,10])

page()
h("2.4.4. Thiết kế giao tiếp API và giao diện",3)
table("Các hợp đồng API chính",["Nhóm","Phương thức và đường dẫn"],[
("Trạng thái đăng nhập","GET /api/auth/status; GET /api/auth/me; POST /api/auth/logout"),
("Thiết lập và kiểm tra MFA","POST /api/auth/mfa/setup; /confirm; /verify; /recovery"),
("Thành viên","POST /api/auth/join-request; GET /api/admin/join-requests; POST /api/admin/join-requests/{id}/review"),
("Quản trị người dùng","GET /api/admin/users; PATCH /api/admin/users/{id}/role; POST /api/auth/invitations"),
("Điều tra","POST /api/chat; GET /api/runs/{id}; POST /api/runs/{id}/approve; /reject; /drilldown"),
("Tra cứu và hội thoại","POST /api/events/search; GET /api/events/{id}; GET /api/sessions; GET /api/sessions/{id}; DELETE /api/sessions/{id}/context"),
("Nạp dữ liệu","POST /api/ingest/analyze; /dry-run; /commit; /db-preview; /db-import"),
("Mapping","GET /api/mapping/columns; POST /api/mapping/build-yaml; /propose; GET/POST /api/mapping/templates; GET/DELETE /api/mapping/templates/{id}")],[4.6,11.4])
p("Các đường dẫn rút gọn sau dấu chấm phẩy giữ cùng tiền tố trong nhóm. Dashboard cung cấp summary, timeline, distribution, top, recent; kiểm toán dùng GET /api/audit. Nguồn và công việc nạp có các endpoint xem danh sách, chi tiết và chất lượng.")
p("Giao diện có trang đăng nhập, điều tra, dashboard, nạp dữ liệu, kiểm toán, chi tiết sự kiện và quản lý người dùng. ApprovalPanel hiển thị SQL và kết quả Guardrail; các panel kết quả trình bày bảng, biểu đồ, nhận định, bằng chứng và các bước tác tử. Trang quản lý người dùng được giới hạn cho admin ở cả giao diện và API.")
p("HTTP 401 biểu thị thiếu phiên hoặc chưa hoàn tất MFA; 403 cho yêu cầu không đủ quyền hoặc CSRF không hợp lệ; 404 cho tài nguyên không tìm thấy trong phạm vi truy cập; 409 cho xung đột trạng thái. Sau phê duyệt, giao diện dùng polling để lấy kết quả từ /api/runs/{id}.")

page()
h("2.4.5. Thiết kế triển khai và các điều kiện vận hành",3)
fig("deploy","Mô hình triển khai phát triển phù hợp cấu hình ứng dụng")
p("Ứng dụng có thể chạy Next.js và Uvicorn tại máy phát triển, còn ClickHouse và PostgreSQL chạy bằng Docker Compose. PostgreSQL ánh xạ cổng 5433 của host đến 5432 trong container; ClickHouse công bố 8123 và 9000. Kết nối giữa các container phải dùng tên dịch vụ và cổng nội bộ tương ứng.")
p("Cấu hình Compose hiện còn phần frontend dùng biến VITE_API_URL và tham số lệnh theo cách chạy Vite, trong khi package frontend đã chuyển sang Next.js. Phần backend đặt POSTGRES_PORT=5433 khi kết nối đến tên dịch vụ postgres cũng chưa khớp cổng nội bộ 5432. Do đó sơ đồ không khẳng định cấu hình Compose toàn bộ ứng dụng đã hoàn thiện.")
p("Nginx, HTTPS đầu cuối và ClickHouse TLS chưa được khai báo trong tệp Compose đang xét. Khi vận hành thật cần cấu hình TLS, giới hạn các cổng cơ sở dữ liệu, đặt cookie Secure phù hợp và quản lý khóa bí mật ngoài mã nguồn. Kết nối bên ngoài bao gồm Google OIDC và nhà cung cấp LLM; không chỉ có dịch vụ LLM.")
p("Khả năng thay nhà cung cấp nằm ở LLMProvider và registry cấu hình. Mô hình cục bộ có thể giảm việc chuyển ngữ cảnh điều tra ra dịch vụ bên ngoài, nhưng không thay thế kiểm soát quyền truy cập, Guardrail và bảo vệ dữ liệu tại ứng dụng.")

page()
h("2.5. Thiết kế bảo mật và Human in the Loop")
h("2.5.1. Các lớp kiểm soát truy vấn",3)
table("Cơ chế kiểm soát và giới hạn bảo vệ",["Lớp","Kiểm soát","Giới hạn cần hiểu đúng"],[
("L1","validate_ir: danh mục bảng, cột, phép tính, bộ lọc và giới hạn.","Kiểm QueryIR; không thay thế kiểm SQL sửa tay."),
("L2","validate_sql: phân tích AST, SELECT đơn, danh sách bảng/hàm và giới hạn.","Không chỉ so khớp từ khóa; đầu vào ngoài tập cho phép bị chặn."),
("L3","assert_aggregate_only: phép tổng hợp, chiều nhóm, cột văn bản và ngưỡng nhóm định danh.","GROUP BY đơn thuần không đủ. Ngưỡng đếm áp dụng theo loại bảng và cột."),
("L4","Quyền chỉ đọc, GRANT theo tài khoản và row policy tenant tại ClickHouse.","Không tự ép SELECT trên bảng chuẩn phải tổng hợp; bảng chuẩn vẫn có cột nội dung."),
("Đầu ra","to_llm_context chỉ nhận AggregateResult có cờ đã kiểm chứng.","Cờ phản ánh đường thực thi tin cậy; không phải bộ phân loại nội dung độc lập."),
("Con người","Xem SQL, duyệt, sửa hoặc từ chối trước truy vấn chính.","Duyệt không bỏ qua kiểm duyệt; không bảo đảm nhận định AI luôn đúng.")],[2,7,7])
p("Với cột định danh trên dữ liệu sự kiện, bộ biên dịch và kiểm tra dùng ngưỡng nhóm tối thiểu mặc định k=5. Các bảng tổng hợp sẵn có xử lý riêng. Không gọi cơ chế này là ẩn danh hoàn toàn: IP, tên tài khoản hoặc tên máy có thể vẫn xuất hiện trong kết quả nhóm và bằng chứng.")
p("Điểm chờ phê duyệt kiểm soát việc chạy truy vấn do AI đề xuất. Các công cụ probe sau đó dùng truy vấn đã định sẵn và có tham số giới hạn; chuyên viên vẫn cần xem kết quả và quyết định hành động ứng cứu.")

page()
h("2.5.2. Cô lập tenant và phân tách đường dữ liệu",3)
table("Các loại tài khoản dữ liệu",["Tài khoản","Mục đích và quyền"],[
("soc_ai_<tenant>","Đọc bảng chuẩn và các bảng/view được cấp; không đọc event_raw, raw_staging, eval_ground_truth; không ghi."),
("soc_explorer_<tenant>","Đọc sự kiện và log gốc cho giao diện con người; áp dụng row policy theo tenant."),
("Tài khoản nạp và migration","Tạo cấu trúc hoặc ghi, thay thế dữ liệu; chỉ dùng ở đường vận hành dữ liệu."),
("Tài khoản PostgreSQL của Backend","Đọc ghi dữ liệu vận hành, trạng thái, xác thực và kiểm toán theo logic ứng dụng.")],[6.5,9.5])
p("Ở API nghiệp vụ, tenant lấy từ phiên; bộ biên dịch bổ sung bộ lọc tenant; kết nối ClickHouse sử dụng tài khoản riêng; row policy tiếp tục giới hạn hàng. Các kiểm tra trên PostgreSQL dùng điều kiện tenant trong truy vấn tài nguyên. Không giả định hệ thống có PostgreSQL row-level security nếu migration chưa cấu hình.")
p("Đường xem sự kiện và drilldown trả RowResult cho trình duyệt. Kiểu này bị to_llm_context() từ chối. Tuy nhiên dữ liệu trong câu hỏi do người dùng nhập vẫn được gửi cho mô hình; nếu người dùng tự dán log hoặc thông tin bí mật vào câu hỏi thì cơ chế phân tách kết quả không tự loại bỏ nội dung đó.")
h("2.5.3. Kiểm toán và giới hạn của bằng chứng",3)
p("runs lưu kế hoạch, quyết định, SQL và kết quả; run_steps ghi từng bước cùng thời gian; tool_calls ghi công cụ và tham số; audit_log lưu các hành động nghiệp vụ. Các bản ghi hỗ trợ truy vết và đánh giá, nhưng chưa có cơ chế niêm phong hay lưu trữ bất biến để khẳng định chống sửa bởi quản trị cơ sở dữ liệu.")
p("Không dùng câu khẳng định tuyệt đối rằng LLM không thể thấy log trong mọi chức năng. Bảo đảm của luồng điều tra là không tự chuyển RowResult vào ngữ cảnh AI; tùy chọn include_samples của mapping, câu hỏi tự do và các giá trị định danh cần được quản lý theo chính sách dữ liệu riêng.")

page()
h("2.5.4. Các rủi ro cần kiểm chứng",3)
table("Rủi ro và đối sách trong thiết kế",["Rủi ro","Đối sách hiện có và phạm vi kiểm chứng"],[
("SQL hoặc prompt vượt quyền","IR đóng, AST, công cụ giới hạn và tài khoản chỉ đọc; kiểm thử cả SQL do con người sửa."),
("Truy cập chéo tenant","Phiên, bộ lọc tài nguyên, tài khoản riêng và row policy; thử trực tiếp API với mã của tenant khác."),
("Phiên giả hoặc yêu cầu ghi giả mạo","Google OIDC, TOTP, token phiên ngẫu nhiên, CSRF và Origin; kiểm hết hạn, phát lại và sai danh tính."),
("Mẫu dữ liệu bị gửi ra ngoài","Tùy chọn include_samples và thông báo ở giao diện; cần kiểm soát sử dụng khi chọn LLM đám mây."),
("Nhận định không có căn cứ","Probe trước LLM, phạm vi mã chính, đối chiếu số và cảnh báo; chuyên viên kiểm tra bằng chứng."),
("Mất tác vụ hoặc trùng yêu cầu duyệt","Checkpoint và kiểm trạng thái đã có; hàng đợi bền vững và khóa nguyên tử cho phê duyệt cần được kiểm chứng, hoàn thiện."),
("Nạp làm mất dữ liệu cũ","Nêu rõ cơ chế thay phân vùng; kiểm tra tập dữ liệu đầy đủ trước commit và phương án phục hồi.")],[5.5,10.5])
p("Nhóm API quản trị thành viên có kiểm tra admin; các nhóm ingestion, mapping và audit chưa có phân quyền chi tiết theo vai trò. Nếu yêu cầu vận hành chỉ cho một số vai trò nạp hoặc xem kiểm toán, cần bổ sung kiểm tra tại Backend, không chỉ ẩn nút trên giao diện.")
p("Thiết kế bảo mật cần được đánh giá trên cả đường thành công và đường lỗi. Những nội dung chưa được cơ chế hiện tại bảo đảm phải trở thành hạng mục kiểm thử hoặc hoàn thiện, không thay bằng tuyên bố hệ thống đã an toàn tuyệt đối.")

page()
h("2.6. Tổng kết chương")
p("Chương này xây dựng mô hình phân tích và thiết kế cho AI Event Search từ các yêu cầu điều tra an ninh và quản lý dữ liệu. Phần phân tích xác định ba tác nhân Admin, thành viên SOC, trưởng SOC và 32 use case kèm ma trận quyền, biểu đồ và đặc tả. Phần thiết kế cụ thể hóa kiến trúc, các trạng thái điều phối, QueryIR, công cụ của hai tác tử, mô hình lưu trữ và giao tiếp API.")
p("Điểm thiết kế trung tâm là tách ý định truy vấn khỏi SQL, kết hợp kiểm duyệt nhiều lớp với phê duyệt của con người và tách đường dữ liệu AI khỏi đường xem bản ghi. ClickHouse thực hiện các phép tính tại nơi lưu sự kiện; PostgreSQL quản lý phiên, trạng thái, quyền thành viên và dấu vết hoạt động. Kho tri thức cục bộ hỗ trợ suy luận mà không yêu cầu một dịch vụ vector riêng.")
table("Truy vết từ yêu cầu tới kiểm chứng ở Chương 3",["Yêu cầu","Thành phần","Kịch bản cần kiểm chứng"],[
("FR01–FR03","auth, registration, routes_users","Google → MFA; đăng ký → xét duyệt; đổi vai trò; truy cập sai tenant."),
("FR04–FR07","agents, tools, query","Câu hỏi → SQL chờ duyệt; SQL sửa bị chặn; kết quả và nhận định."),
("FR08–FR10","events, sessions, dashboard","Tra cứu thủ công, drilldown, mở lại phiên và kiểm toán."),
("FR11–FR12","mapping, pipeline, registry","Chạy thử; lỗi chất lượng; thay phân vùng; lịch sử nguồn và job."),
("NFR01–NFR08","Guardrail, DB grants, phiên và vận hành","Thử vượt rào, cô lập, lỗi dịch vụ, hiệu năng và khôi phục.")],[3,5.3,7.7])
p("Chương 3 trình bày cách triển khai, bộ dữ liệu, các phép thử và kết quả đo thực tế. Việc đánh giá cần phân biệt kiểm thử bằng provider giả với lời gọi LLM thật, kiểm thử đơn vị với kiểm thử tích hợp, và cấu hình thiết kế với trạng thái đang chạy. Cách trình bày này cho phép đối chiếu mỗi kết quả với một yêu cầu cụ thể.")
p("Các hướng cần hoàn thiện gồm phân quyền nghiệp vụ chi tiết hơn, kiểm soát dữ liệu mẫu gửi mô hình, kiểm chứng bằng chứng theo từng thực thể, khôi phục tác vụ nền và chuẩn hóa cấu hình triển khai. Đây là cơ sở để giới hạn phạm vi kết luận và xây dựng kế hoạch phát triển tiếp theo.")

# Ensure no source-document instructions, source code placeholders, or stale citation index.
doc.settings.element.append(OxmlElement("w:updateFields"))
doc.settings.element[-1].set(qn("w:val"),"true")
doc.save(OUT)
assert hashlib.sha256(SRC.read_bytes()).hexdigest()==original_hash
(ROOT/"build_manifest.json").write_text(json.dumps({"output":str(OUT),"tables":tab_no,"figures":fig_no,"source_sha256":original_hash},ensure_ascii=False,indent=2),encoding="utf-8")
print(json.dumps({"output":str(OUT),"tables":tab_no,"figures":fig_no,"paragraphs":len(doc.paragraphs)},ensure_ascii=False))





