from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape
import math,json,ast
ROOT=Path(r'C:\AI_Event_Search\docs\chapter2_restructured')
OUT=Path(r'C:\Users\huyho\Downloads\AI_Event_Search_Bao_cao\Chuong_2')
FIG=OUT/'02_Bieu_do'
MAN=[]
FONT=r'C:\Windows\Fonts\arial.ttf'; BOLD=r'C:\Windows\Fonts\arialbd.ttf'
class Canvas:
 def __init__(self,name,group,title,w=1200,h=1000):
  self.name=name;self.group=group;self.title=title;self.w=w;self.h=h
  self.im=Image.new('RGB',(w*2,h*2),'white');self.d=ImageDraw.Draw(self.im)
  self.svg=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}"><rect width="100%" height="100%" fill="white"/>']
  self.mx=ET.Element('mxfile',host='app.diagrams.net');di=ET.SubElement(self.mx,'diagram',name=title,id=name);mo=ET.SubElement(di,'mxGraphModel',page='1',pageWidth=str(w),pageHeight=str(h),grid='1');self.root=ET.SubElement(mo,'root');ET.SubElement(self.root,'mxCell',id='0');ET.SubElement(self.root,'mxCell',id='1',parent='0');self.id=1
 def cell(self,value,style,x,y,w,h):
  self.id+=1;c=ET.SubElement(self.root,'mxCell',id=str(self.id),value=value,style=style,vertex='1',parent='1');ET.SubElement(c,'mxGeometry',x=str(x),y=str(y),width=str(w),height=str(h),attrib={'as':'geometry'});return c
 def line(self,pts,dash=False,arrow=False,width=1.6):
  pts=[tuple(p) for p in pts]; color='#252525'
  for a,b in zip(pts,pts[1:]):
   if dash:
    le=math.dist(a,b);steps=max(1,int(le/7))
    for k in range(0,steps,2):
     u=k/steps;v=min(k+1,steps)/steps;self.d.line([(2*(a[0]+(b[0]-a[0])*u),2*(a[1]+(b[1]-a[1])*u)),(2*(a[0]+(b[0]-a[0])*v),2*(a[1]+(b[1]-a[1])*v))],fill=color,width=max(2,int(width*2)))
   else:self.d.line([(a[0]*2,a[1]*2),(b[0]*2,b[1]*2)],fill=color,width=max(2,int(width*2)))
  sd=' stroke-dasharray="7 5"' if dash else ''
  self.svg.append('<polyline points="'+' '.join(f'{x},{y}' for x,y in pts)+f'" fill="none" stroke="{color}" stroke-width="{width}"{sd}/>')
  if arrow:
   a,b=pts[-2:];ang=math.atan2(b[1]-a[1],b[0]-a[0]);aa=(b[0]-11*math.cos(ang-.45),b[1]-11*math.sin(ang-.45));bb=(b[0]-11*math.cos(ang+.45),b[1]-11*math.sin(ang+.45));self.line([aa,b,bb],width=width)
  self.id+=1;c=ET.SubElement(self.root,'mxCell',id=str(self.id),style=f'endArrow={"open" if arrow else "none"};strokeColor={color};strokeWidth={width};dashed={int(dash)};rounded=0;',edge='1',parent='1');g=ET.SubElement(c,'mxGeometry',relative='1',attrib={'as':'geometry'});ET.SubElement(g,'mxPoint',x=str(pts[0][0]),y=str(pts[0][1]),attrib={'as':'sourcePoint'});ET.SubElement(g,'mxPoint',x=str(pts[-1][0]),y=str(pts[-1][1]),attrib={'as':'targetPoint'});
  if len(pts)>2:
   arr=ET.SubElement(g,'Array',attrib={'as':'points'})
   for x,y in pts[1:-1]:ET.SubElement(arr,'mxPoint',x=str(x),y=str(y))
 def text(self,x,y,txt,size=24,bold=False,maxw=None,bg=False):
  f=ImageFont.truetype(BOLD if bold else FONT,size*2);lines=[]
  for para in txt.split('\n'):
   line=''
   for word in para.split():
    trial=(line+' '+word).strip()
    if maxw and line and self.d.textlength(trial,font=f)>maxw*2:lines.append(line);line=word
    else:line=trial
   lines.append(line)
  lh=size*1.22;top=y-len(lines)*lh/2
  for k,s in enumerate(lines):
   tw=self.d.textlength(s,font=f)/2;yy=top+k*lh
   if bg:self.shape(x-tw/2-5,yy-1,tw+10,lh,'rect','white',stroke='none')
   self.d.text(((x-tw/2)*2,yy*2),s,font=f,fill='#161616')
   self.svg.append(f'<text x="{x}" y="{yy+size}" text-anchor="middle" font-family="Arial" font-size="{size}" font-weight="{"bold" if bold else "normal"}" fill="#161616">{escape(s)}</text>')
  self.cell('\n'.join(lines),f'text;html=0;whiteSpace=wrap;align=center;verticalAlign=middle;fontFamily=Arial;fontSize={size};fontStyle={int(bold)};strokeColor=none;fillColor=none;',x-(maxw or 500)/2,top,maxw or 500,len(lines)*lh+4)
 def shape(self,x,y,w,h,kind='rect',fill='white',stroke='#252525'):
  r=(x*2,y*2,(x+w)*2,(y+h)*2);outline=None if stroke=='none' else stroke
  if kind=='ellipse':self.d.ellipse(r,fill=fill,outline=outline,width=3);sv=f'<ellipse cx="{x+w/2}" cy="{y+h/2}" rx="{w/2}" ry="{h/2}"';style='ellipse;'
  elif kind=='diamond':
   ps=[(x+w/2,y),(x+w,y+h/2),(x+w/2,y+h),(x,y+h/2)];self.d.polygon([(a*2,b*2) for a,b in ps],fill=fill,outline=outline,width=3);sv='<polygon points="'+' '.join(f'{a},{b}' for a,b in ps)+'"';style='rhombus;'
  else:
   self.d.rounded_rectangle(r,radius=20 if kind=='round' else 0,fill=fill,outline=outline,width=3);sv=f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{10 if kind=="round" else 0}"';style=f'rounded={int(kind=="round")};'
  self.svg.append(sv+f' fill="{fill}" stroke="{stroke}" stroke-width="1.5"/>');self.cell('',style+f'fillColor={fill};strokeColor={stroke};strokeWidth=1.5;',x,y,w,h)
 def box(self,x,y,w,h,txt,kind='round',size=24,fill='white'):
  self.shape(x,y,w,h,kind,fill);self.text(x+w/2,y+h/2,txt,size,maxw=w-24)
 def actor(self,x,y,txt):
  self.shape(x-16,y-57,32,32,'ellipse');self.line([(x,y-25),(x,y+28)]);self.line([(x-31,y-3),(x+31,y-3)]);self.line([(x,y+28),(x-27,y+65)]);self.line([(x,y+28),(x+27,y+65)]);self.text(x,y+96,txt,23,maxw=190)
 def dot(self,x,y,final=False):
  if final:self.shape(x-15,y-15,30,30,'ellipse')
  self.shape(x-10,y-10,20,20,'ellipse','#161616')
 def cls(self,x,y,w,h,title,attrs,methods=None):
  self.shape(x,y,w,h);self.text(x+w/2,y+29,title,23,True,maxw=w-16);self.line([(x,y+57),(x+w,y+57)])
  split=y+h-72 if methods else y+h
  self.text(x+w/2,(y+57+split)/2,attrs,21,maxw=w-18)
  if methods:self.line([(x,split),(x+w,split)]);self.text(x+w/2,split+36,methods,20,maxw=w-18)
 def save(self):
  dest=FIG/self.group;dest.mkdir(parents=True,exist_ok=True)
  self.im.save(dest/(self.name+'.png'));(dest/(self.name+'.svg')).write_text('\n'.join(self.svg)+ '\n</svg>',encoding='utf-8');ET.ElementTree(self.mx).write(dest/(self.name+'.drawio'),encoding='utf-8',xml_declaration=True)
  MAN.append({'name':self.name,'group':self.group,'title':self.title,'png':str(dest/(self.name+'.png')),'width':self.w,'height':self.h})
# Catalogue only; do not execute the previous authoring script.
tree=ast.parse((ROOT.parent/'chapter2_revision'/'uc_revision.py').read_text(encoding='utf-8-sig'))
UCS=[]
for node in tree.body:
 if isinstance(node,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='UCS' for t in node.targets):UCS=ast.literal_eval(node.value)
 if isinstance(node,ast.AugAssign) and isinstance(node.target,ast.Name) and node.target.id=='UCS':UCS+=ast.literal_eval(node.value)
assert len(UCS)==32
def common_uc(name,ids,title,admin_only=False):
 c=Canvas(name,'01_Use_case',title,h=1040)
 c.shape(260,35,700,950);c.text(610,76,'AI Event Search',28,True)
 ys=[170+i*145 for i in range(len(ids))]
 if admin_only:
  c.actor(105,470,'Admin')
  for y in ys:c.line([(138,470),(300,y)])
 else:
  c.actor(105,260,'Admin');c.actor(105,760,'Thành viên SOC');c.actor(1095,510,'Trưởng SOC')
  for y in ys:
   c.line([(138,260),(300,y)]);c.line([(138,760),(300,y)]);c.line([(1060,510),(920,y)])
 for no,y in zip(ids,ys):c.box(300,y-48,620,96,f'UC{no:02d}  '+UCS[no-1][0],'ellipse',25)
 c.save()
c=Canvas('uc_00_tong_quat','01_Use_case','Use case tổng quát',h=1050)
c.shape(265,25,690,985);c.text(610,65,'AI Event Search',28,True)
cs=[(170,'Tiếp cận hệ thống\nUC01–UC05'),(340,'Quản lý thành viên\nUC06–UC09'),(510,'Điều tra và quyết định truy vấn\nUC10–UC18'),(680,'Tra cứu và giám sát\nUC19–UC23'),(850,'Nạp và quản lý dữ liệu\nUC24–UC32')]
c.actor(100,290,'Admin');c.actor(100,790,'Thành viên SOC');c.actor(1095,540,'Trưởng SOC')
for y,t in cs:
 c.line([(135,290),(305,y)])
 if y!=340:c.line([(135,790),(305,y)]);c.line([(1060,540),(915,y)])
for y,t in cs:c.box(305,y-56,610,112,t,'ellipse',27)
c.save()
common_uc('uc_01_xac_thuc',[1,2,3,4,5],'Xác thực và gia nhập')
common_uc('uc_02_quan_tri',[6,7,8,9],'Quản lý thành viên',True)
common_uc('uc_03_dieu_tra',[10,11,16,17,18],'Điều tra và lịch sử hội thoại')
# Explicit optional extension: editing is not a mandatory part of approval.
c=Canvas('uc_04_phe_duyet','01_Use_case','Xem xét và quyết định truy vấn',h=1080)
c.shape(255,20,700,1030);c.text(605,67,'AI Event Search',28,True)
c.actor(100,220,'Admin');c.actor(100,810,'Thành viên SOC');c.actor(1090,550,'Trưởng SOC')
for y in [215,520,850]:
 c.line([(135,220),(290,y-12)]);c.line([(135,810),(290,y+12)])
 c.line([(1055,550),(920,y)])
c.box(290,165,630,100,'UC12 Xem xét SQL và kết quả kiểm duyệt','ellipse',25)
c.box(290,470,330,105,'UC14 Phê duyệt\ntruy vấn','ellipse',25)
c.box(660,470,260,105,'UC13\nChỉnh sửa SQL','ellipse',25)
c.box(290,800,630,100,'UC15 Từ chối thực thi truy vấn','ellipse',25)
c.line([(790,470),(790,365),(455,365),(455,470)],dash=True,arrow=True)
c.text(620,332,'«extend» [cần sửa SQL]',23,bg=True)
c.line([(1055,550),(940,630),(455,630),(455,575)])
c.text(610,965,'UC14 và UC15 là hai lựa chọn thay thế.\nTrạng thái chờ duyệt là tiền điều kiện.',23,maxw=630)
c.save()
common_uc('uc_05_giam_sat',[19,20,21,22,23],'Tra cứu sự kiện và giám sát')
common_uc('uc_06_chuan_bi_du_lieu',[24,25,26,27,28],'Chuẩn bị dữ liệu và mapping')
common_uc('uc_07_quan_ly_du_lieu',[29,30,31,32],'Nạp và theo dõi dữ liệu')

def lanes(name,title,heads,h=1400):
 c=Canvas(name,'02_Hoat_dong',title,h=h)
 for i,t in enumerate(heads):
  c.shape(15+i*390,15,390,h-40);c.text(210+i*390,49,t,25,True,maxw=360)
 c.line([(15,85),(1185,85)])
 return c
c=lanes('ad_01_dang_nhap','Hoạt động đăng nhập và MFA',['Người sử dụng','AI Event Search','Google OIDC'])
c.dot(210,130);c.box(65,175,290,80,'Chọn đăng nhập');c.line([(210,140),(210,175)],arrow=True)
c.box(455,290,290,88,'Tạo state, nonce\nvà PKCE');c.line([(210,255),(210,334),(455,334)],arrow=True)
c.box(845,415,290,85,'Xác minh danh tính');c.line([(745,334),(990,334),(990,415)],arrow=True)
c.box(455,545,290,85,'Kiểm tra ID token\nvà thành viên');c.line([(990,500),(990,587),(745,587)],arrow=True)
c.box(535,690,130,80,'Hợp lệ?','diamond',20);c.line([(600,630),(600,690)],arrow=True)
c.box(65,690,290,82,'Nhận lỗi hoặc chuyển\nsang yêu cầu gia nhập',size=22);c.line([(535,730),(355,730)],arrow=True);c.text(440,702,'[không]',21,bg=True);c.dot(210,855,True);c.line([(210,772),(210,840)],arrow=True)
c.box(455,845,290,90,'Tạo phiên chờ MFA');c.line([(600,770),(600,845)],arrow=True);c.text(660,807,'[có]',21,bg=True)
c.box(65,980,290,90,'Thiết lập TOTP hoặc\nnhập mã xác thực',size=23);c.line([(455,890),(210,890),(210,980)],arrow=True)
c.box(455,980,290,90,'Kiểm tra mã MFA');c.line([(355,1025),(455,1025)],arrow=True)
c.box(535,1120,130,80,'Mã đúng?','diamond',19);c.line([(600,1070),(600,1120)],arrow=True)
c.line([(535,1160),(210,1160),(210,1070)],arrow=True);c.text(373,1131,'[sai / đã dùng]',20,bg=True)
c.box(455,1240,290,80,'Thay phiên; MFA hoàn tất',size=22);c.line([(600,1200),(600,1240)],arrow=True);c.text(686,1220,'[đúng]',20,bg=True)
c.dot(600,1350,True);c.line([(600,1320),(600,1335)],arrow=True);c.save()

c=lanes('ad_02_dieu_tra','Hoạt động điều tra và phê duyệt',['Người sử dụng','API và các tác tử','Kho dữ liệu'],h=1510)
c.dot(210,125);c.box(65,165,290,80,'Nhập câu hỏi');c.line([(210,135),(210,165)],arrow=True)
c.box(455,280,290,90,'Lập QueryIR\nBiên dịch và kiểm duyệt');c.line([(210,245),(210,325),(455,325)],arrow=True)
c.box(530,420,140,85,'Đủ dữ kiện?','diamond',19);c.line([(600,370),(600,420)],arrow=True)
c.box(65,420,290,90,'Bổ sung thông tin\nTạo lượt mới');c.line([(530,462),(355,462)],arrow=True);c.text(435,435,'[không]',20,bg=True);c.line([(210,420),(210,325)],arrow=True)
c.box(455,570,290,90,'Lưu SQL chờ duyệt');c.line([(600,505),(600,570)],arrow=True);c.text(660,540,'[có; đạt kiểm tra]',19,bg=True)
c.box(65,710,290,90,'Xem SQL và quyết định');c.line([(455,615),(210,615),(210,710)],arrow=True)
c.box(140,850,140,85,'Duyệt?','diamond',21);c.line([(210,800),(210,850)],arrow=True)
c.box(455,850,290,85,'Lưu rejected');c.line([(280,892),(455,892)],arrow=True);c.text(369,864,'[từ chối]',20,bg=True);c.dot(600,1000,True);c.line([(600,935),(600,985)],arrow=True)
c.box(65,1035,290,90,'Gửi duyệt\nkèm SQL sửa nếu có');c.line([(210,935),(210,1035)],arrow=True);c.text(267,981,'[duyệt]',20,bg=True)
c.box(455,1035,290,90,'Kiểm lại SQL sửa\nThực thi truy vấn');c.line([(355,1080),(455,1080)],arrow=True)
c.box(845,1035,290,90,'Trả AggregateResult');c.line([(745,1080),(845,1080)],arrow=True)
c.box(455,1215,290,90,'Dựng biểu đồ\nĐánh giá an ninh');c.line([(990,1125),(990,1260),(745,1260)],arrow=True)
c.box(65,1215,290,90,'Xem kết quả\nhoặc thông báo lỗi');c.line([(455,1260),(355,1260)],arrow=True);c.dot(210,1420,True);c.line([(210,1305),(210,1405)],arrow=True)
c.text(985,1400,'Lỗi lập kế hoạch hoặc truy vấn:\nđánh dấu failed và báo lỗi.',21,maxw=350);c.save()

c=lanes('ad_03_nap_du_lieu','Hoạt động nạp dữ liệu',['Người sử dụng','Pipeline và mapping','CSDL đích'])
c.dot(210,125);c.box(65,170,290,85,'Chọn tệp hoặc CSDL');c.line([(210,135),(210,170)],arrow=True)
c.box(455,295,290,85,'Đọc mẫu và nhận diện');c.line([(210,255),(210,338),(455,338)],arrow=True)
c.box(65,440,290,90,'Sửa mapping\nCó thể dùng gợi ý AI');c.line([(455,338),(405,338),(405,485),(355,485)],arrow=True)
c.box(455,440,290,90,'Chạy thử và kiểm tra');c.line([(355,485),(455,485)],arrow=True)
c.box(535,600,130,80,'Đạt?','diamond',21);c.line([(600,530),(600,600)],arrow=True)
c.line([(535,640),(210,640),(210,530)],arrow=True);c.text(377,612,'[không]',21,bg=True)
c.box(455,750,290,85,'Kiểm tra lại khi commit');c.line([(600,680),(600,750)],arrow=True);c.text(735,715,'[đạt; người dùng xác nhận]',19,bg=True)
c.box(845,875,290,90,'Thay phân vùng\nGhi sự kiện và log gốc');c.line([(600,835),(600,920),(845,920)],arrow=True)
c.box(845,1040,290,90,'Lưu nguồn, job\nvà chất lượng');c.line([(990,965),(990,1040)],arrow=True)
c.box(65,1190,290,90,'Xem kết quả lần nạp');c.line([(990,1130),(990,1235),(355,1235)],arrow=True);c.dot(210,1330,True);c.line([(210,1280),(210,1315)],arrow=True)
c.text(600,1090,'Lỗi kiểm tra: dừng trước ghi.\nLỗi tác vụ: lưu trạng thái lỗi.',22,maxw=350);c.save()

c=Canvas('cl_01_phan_tich','03_Lop','Lớp phân tích nghiệp vụ',h=1050)
for x,y,title,attrs in [(50,70,'Tổ chức','mã tổ chức\ntrạng thái'),(700,70,'Người dùng','mã người dùng\nvai trò'),(700,405,'Phiên điều tra','mã phiên\nngữ cảnh'),(700,760,'Lượt điều tra','câu hỏi, trạng thái\nquyết định, kết quả'),(50,405,'Nguồn dữ liệu','mã nguồn\nloại dữ liệu'),(50,760,'Công việc nạp','trạng thái\nkết quả chất lượng')]:c.cls(x,y,450,210,title,attrs)
for a,b,lab in [((500,175),(700,175),'có'),((925,280),(925,405),'mở'),((925,615),(925,760),'chứa'),((275,280),(275,405),'quản lý'),((275,615),(275,760),'có')]:
 c.line([a,b]);mx=(a[0]+b[0])/2;my=(a[1]+b[1])/2;c.text(mx-70 if a[0]==b[0] else mx,my-26,lab,21,bg=True)
 if a[0]==b[0]:c.text(a[0]+35,a[1]+20,'1',20);c.text(b[0]+40,b[1]-20,'0..*',20)
 else:c.text(a[0]+22,a[1]-24,'1',20);c.text(b[0]-37,b[1]-24,'0..*',20)
c.save()

c=Canvas('st_01_luot_dieu_tra','04_Trang_thai','Trạng thái lượt điều tra',h=1100)
c.dot(145,65);c.box(40,130,280,90,'planning');c.line([(145,75),(145,130)],arrow=True)
c.box(460,130,300,90,'awaiting_approval');c.line([(320,175),(460,175)],arrow=True);c.text(390,135,'SQL đạt',20,bg=True)
c.box(870,130,280,90,'rejected');c.line([(760,175),(870,175)],arrow=True);c.text(815,133,'từ chối',20,bg=True)
c.box(40,440,280,100,'needs_clarification',size=22);c.line([(180,220),(180,440)],arrow=True);c.text(180,329,'thiếu dữ kiện',20,bg=True)
c.box(460,440,300,100,'executing');c.line([(610,220),(610,440)],arrow=True);c.text(610,329,'phê duyệt',21,bg=True)
c.box(460,760,300,100,'analyzing');c.line([(610,540),(610,760)],arrow=True);c.text(610,646,'có kết quả',21,bg=True)
c.box(870,760,280,100,'done');c.line([(760,810),(870,810)],arrow=True);c.text(815,715,'kết thúc\nphân tích',20,bg=True)
c.box(870,440,280,100,'failed');c.line([(760,490),(870,490)],arrow=True);c.text(814,447,'lỗi',21,bg=True)
c.line([(180,130),(180,100),(1170,100),(1170,490),(1150,490)],arrow=True);c.text(812,75,'lỗi lập kế hoạch',20,bg=True)
c.text(570,995,'needs_clarification kết thúc lượt hiện tại; câu trả lời tạo lượt mới.\nSecurity Agent lỗi có thể vẫn kết thúc done và không có assessment.',23,maxw=1100);c.save()
def sequence_new(name,title,heads,msgs):
 h=190+len(msgs)*92;c=Canvas(name,'05_Tuan_tu',title,h=h)
 xs=[95+i*1010/(len(heads)-1) for i in range(len(heads))]
 for x,head in zip(xs,heads):
  c.box(x-89,20,178,85,head,'rect',22);c.line([(x,105),(x,h-30)],dash=True,width=1)
 for i,(a,b,txt,ret) in enumerate(msgs):
  y=185+i*92
  if not ret:c.shape(xs[b]-5,y-4,10,40,'rect','#f1f1f1')
  c.line([(xs[a],y),(xs[b],y)],dash=ret,arrow=True)
  width=max(170,abs(xs[a]-xs[b])-22)
  c.text((xs[a]+xs[b])/2,y-38,f'{i+1}. '+txt,20,maxw=width,bg=True)
 c.save()
sequence_new('sq_01_xac_thuc','Tuần tự đăng nhập và MFA',['Người dùng','Giao diện','API xác thực','Google','PostgreSQL'],[
(0,1,'Chọn đăng nhập',False),(1,2,'GET google/start',False),(2,1,'URL có state, PKCE',True),(1,3,'Xác thực Google',False),(3,2,'Callback có code',False),(2,3,'Đổi code lấy token',False),(3,2,'ID token',True),(2,4,'Tra danh tính; tạo phiên tạm',False),(2,1,'Yêu cầu MFA',True),(0,1,'Nhập mã TOTP',False),(1,2,'POST mfa/verify',False),(2,4,'Kiểm mã; thay phiên',False),(2,1,'Cookie MFA hoàn tất',True)])
sequence_new('sq_02_lap_ke_hoach','Tuần tự lập kế hoạch truy vấn',['Người dùng','API chat','Data Agent','Compiler và\nGuardrail','Kho dữ liệu'],[
(0,1,'Câu hỏi, phiên, nguồn và mô hình',False),(1,2,'plan(context)',False),(2,4,'Tra lược đồ / đếm giới hạn',False),(4,2,'Metadata được phép',True),(2,3,'QueryIR → SQL → check_all',False),(3,2,'SQL đạt hoặc lỗi kiểm tra',True),(2,1,'Kế hoạch chờ quyết định',True),(1,4,'Lưu trạng thái và dấu vết',False),(1,0,'SQL và awaiting_approval',True)])
sequence_new('sq_03_phe_duyet','Tuần tự phê duyệt và phân tích',['Người dùng','API và\nđiều phối','ClickHouse','Security\nAgent','PostgreSQL'],[
(0,1,'POST approve; SQL sửa tùy chọn',False),(1,4,'Lưu executing',False),(1,0,'HTTP 202',True),(1,2,'Kiểm SQL sửa; run_aggregate',False),(2,1,'AggregateResult',True),(1,3,'Số liệu và ngữ cảnh giới hạn',False),(3,2,'Probe và công cụ thống kê',False),(2,3,'Bằng chứng thống kê',True),(3,1,'Assessment đã đối chiếu',True),(1,4,'Lưu kết quả và kiểm toán',False),(0,1,'GET run (polling)',False),(1,0,'Trạng thái và kết quả',True)])
sequence_new('sq_04_gia_nhap','Tuần tự xét duyệt thành viên',['Người đăng ký','API đăng ký','PostgreSQL','API quản trị','Admin'],[
(0,1,'Gửi tenant và ghi chú',False),(1,2,'Lưu yêu cầu pending',False),(1,0,'Trạng thái chờ duyệt',True),(4,3,'Xem yêu cầu của tenant',False),(3,2,'Đọc danh sách yêu cầu',False),(3,4,'Danh sách',True),(4,3,'Duyệt và chọn vai trò',False),(3,2,'Kiểm admin; khóa và cấp quyền',False),(2,3,'approved; lưu audit',True),(3,4,'Kết quả xét duyệt',True)])
sequence_new('sq_05_nap_du_lieu','Tuần tự nạp log',['Người dùng','API ingest','Pipeline','ClickHouse','PostgreSQL'],[
(0,1,'Tệp và mapping',False),(1,2,'Parse; chuẩn hóa; kiểm tra',False),(2,1,'Bản xem trước và chất lượng',True),(1,0,'Kết quả dry-run',True),(0,1,'Xác nhận commit',False),(1,2,'Chạy lại pipeline',False),(2,3,'Thay phân vùng; ghi dữ liệu',False),(3,2,'Kết quả ghi',True),(2,4,'Nguồn, mapping, job và DQ',False),(2,1,'Kết quả lần nạp',True),(1,0,'Thành công hoặc lỗi',True)])

c=Canvas('cp_01_kien_truc','06_Thanh_phan','Kiến trúc thành phần',h=1100)
parts=[(375,30,450,130,'«component»\nGiao diện Next.js / React'),(375,295,450,140,'«component»\nAPI và xác thực FastAPI'),(40,600,340,150,'«component»\nĐiều phối và tác tử AI'),(450,600,340,150,'«component»\nQueryIR / Guardrail / Executor'),(860,600,300,150,'«component»\nMapping và ingestion'),(40,920,340,130,'«database»\nPostgreSQL'),(450,920,340,130,'«database»\nClickHouse'),(860,920,300,130,'«external»\nLLM / Google OIDC')]
for x,y,w,h,t in parts:c.box(x,y,w,h,t,'rect',24)
c.line([(600,160),(600,295)],arrow=True);c.text(600,226,'HTTP / JSON',22,bg=True)
for x in [210,620,1010]:c.line([(600,435),(600,515),(x,515),(x,600)],arrow=True)
c.line([(210,750),(210,920)],arrow=True);c.text(210,835,'lưu trạng thái',21,bg=True)
c.line([(620,750),(620,920)],arrow=True);c.text(620,835,'truy vấn',21,bg=True)
c.line([(1010,750),(1010,835),(790,835),(790,985)],arrow=True);c.text(888,804,'ghi dữ liệu',20,bg=True)
c.line([(380,675),(450,675)],dash=True,arrow=True)
c.line([(375,365),(15,365),(15,1090),(1175,1090),(1175,985),(1160,985)],dash=True,arrow=True)
c.save()

c=Canvas('cl_02_thiet_ke','03_Lop','Các lớp và kiểu thiết kế',h=1270)
items=[(35,30,'RunState','+ run_id: str\n+ status: RunStatus\n+ ir: dict | None\n+ steps: list[StepLog]','+ public(): dict\n+ fail(msg): None'),(440,30,'QueryIR','+ intent: str\n+ metrics: list\n+ filters: list\n+ limit: int',None),(845,30,'GuardrailReport','+ passed: bool\n+ violations: list\n+ canonical_sql: str',None),(35,475,'GraphContext','+ provider: LLMProvider\n+ catalog: SchemaCatalog\n+ save: Callable',None),(440,475,'AggregateResult','+ columns: list\n+ rows: list\n+ aggregate_only_verified',None),(845,475,'RowResult','+ columns: list\n+ rows: list\n+ next_cursor',None),(35,920,'«protocol»\nLLMProvider','+ name: str','+ structured(...)\n+ call_with_tools(...)'),(440,920,'SecurityAssessment','+ technique_id: str\n+ confidence\n+ evidence: list',None),(845,920,'StepLog','+ seq: int\n+ node: str\n+ ok: bool',None)]
for x,y,t,a,m in items:c.cls(x,y,320,285,t,a,m)
c.line([(355,170),(440,170)],dash=True,arrow=True);c.text(400,130,'lưu dict',18,bg=True)
c.line([(195,475),(195,315)],dash=True,arrow=True);c.text(195,390,'điều phối',20,bg=True)
c.line([(195,760),(195,920)],dash=True,arrow=True);c.text(195,840,'dùng',20,bg=True)
c.line([(600,760),(600,920)],dash=True,arrow=True);c.text(600,840,'phân tích',20,bg=True)
c.line([(355,230),(400,230),(400,880),(1005,880),(1005,920)]);c.text(1038,896,'0..*',20,bg=True);c.text(375,205,'1',20,bg=True)
c.text(1005,835,'RowResult không vào\nto_llm_context()',19,maxw=300,bg=True)
c.save()

def erd_box(c,x,y,title,attrs):c.cls(x,y,310,200,title,attrs)
def rel(c,a,b,lab='1 : 0..*',mid=None):
 c.line([a,b]);one,many=lab.split(' : ')
 if a[0]==b[0]:
  sg=1 if b[1]>a[1] else -1
  c.text(a[0]+40,a[1]+sg*24,one,20,bg=True);c.text(b[0]+40,b[1]-sg*24,many,20,bg=True)
 else:
  sg=1 if b[0]>a[0] else -1
  c.text(a[0]+sg*18,a[1]-23,one,20,bg=True);c.text(b[0]-sg*28,b[1]-23,many,20,bg=True)
c=Canvas('er_01_nghiep_vu','07_Co_so_du_lieu','Dữ liệu điều tra và nguồn',h=1130)
for x,y,t,a in [(40,30,'tenants','PK id'),(445,30,'users','PK id\nFK tenant_id'),(850,30,'chat_sessions','PK id\nFK tenant_id, user_id'),(40,430,'data_sources','PK id\nFK tenant_id'),(445,430,'mapping_rules','PK id\nFK source_id'),(850,430,'runs','PK id\nFK session_id\nFK parent_run_id'),(40,845,'ingest_jobs','PK id\nFK source_id'),(445,845,'dq_results','PK id\nFK job_id'),(850,845,'run_steps','PK id\nFK run_id')]:erd_box(c,x,y,t,a)
rel(c,(350,130),(445,130));rel(c,(755,130),(850,130));rel(c,(195,230),(195,430),mid=(260,330));rel(c,(350,530),(445,530));rel(c,(1005,230),(1005,430),mid=(1080,330));rel(c,(195,630),(195,845),mid=(270,735));rel(c,(350,945),(445,945));rel(c,(1005,630),(1005,845),mid=(1080,735))
c.text(600,1090,'Lược đồ rút gọn; tool_calls và audit_log tiếp tục tham chiếu lượt chạy/người dùng.',20,maxw=1120);c.save()
c=Canvas('er_02_xac_thuc','07_Co_so_du_lieu','Dữ liệu xác thực và gia nhập',h=1160)
for x,y,t,a in [(40,40,'auth_identities','PK user_id\nissuer, subject'),(445,40,'users','PK id\nFK tenant_id; role'),(850,40,'auth_totp','PK/FK user_id\nsecret, enabled'),(40,450,'auth_sessions','PK token_hash\nFK user_id; mfa'),(445,450,'auth_recovery_codes','FK user_id\ncode_hash'),(850,450,'auth_invitations','PK token_hash\nFK tenant_id; email'),(40,865,'auth_applicants','PK id\nissuer, subject'),(445,865,'auth_join_requests','PK id\nFK applicant_id\nFK tenant_id'),(850,865,'tenants','PK id\nstatus')]:erd_box(c,x,y,t,a)
rel(c,(445,140),(350,140),'1 : 0..1');rel(c,(755,140),(850,140),'1 : 0..1');c.line([(520,240),(520,340),(195,340),(195,450)]);c.text(545,265,'1',20,bg=True);c.text(235,425,'0..*',20,bg=True);rel(c,(600,240),(600,450),mid=(675,350));rel(c,(350,965),(445,965),'1 : 0..1');rel(c,(850,965),(755,965),'1 : 0..*');rel(c,(1005,865),(1005,650),mid=(1080,760));c.text(600,1115,'Các bảng OIDC, phiên đăng ký và throttle được mô tả trong bảng thiết kế.',20,maxw=1120);c.save()

c=Canvas('dp_01_trien_khai','08_Trien_khai','Triển khai môi trường phát triển',h=1050)
def node(c,x,y,w,h,title,inside):
 c.line([(x,y),(x+18,y-18),(x+w+18,y-18),(x+w+18,y+h-18),(x+w,y+h)])
 c.shape(x,y,w,h);c.line([(x+w,y),(x+w+18,y-18)]);c.text(x+w/2,y+36,title,24,True,maxw=w-20);c.box(x+22,y+80,w-44,h-100,inside,'rect',22)
node(c,30,55,290,220,'«device» Máy trạm','«artifact»\nTrình duyệt SOC')
node(c,470,55,330,220,'«node» Máy phát triển','«executionEnvironment»\nNext.js :3000\nFastAPI :8000')
node(c,925,55,245,220,'«external»','Google OIDC\nLLM API / local')
node(c,190,650,345,245,'«container» ClickHouse','Host :8123 / :9000\nSự kiện, log gốc, gold')
node(c,705,650,345,245,'«container» PostgreSQL','Host :5433 → :5432\nPhiên, quyền, trạng thái')
c.line([(320,170),(470,170)]);c.text(395,137,'HTTP',21,bg=True)
c.line([(800,170),(925,170)]);c.text(862,137,'HTTPS/API',19,bg=True)
c.line([(560,275),(560,430),(362,430),(362,650)]);c.text(395,394,'HTTP 8123',22,bg=True)
c.line([(710,275),(710,460),(877,460),(877,650)]);c.text(840,424,'TCP 5433',22,bg=True)
c.text(600,970,'Kết nối giữa các container dùng cổng nội bộ 5432.\nHTTPS và reverse proxy cần cấu hình riêng khi vận hành.',23,maxw=1100);c.save()
(ROOT/'diagram_manifest.json').write_text(json.dumps(MAN,ensure_ascii=False,indent=2),encoding='utf-8')
print('Diagrams:',len(MAN))
