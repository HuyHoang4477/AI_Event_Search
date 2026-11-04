from pathlib import Path
root=Path(r'C:\AI_Event_Search\docs\chapter2_restructured\scripts')
p=root/'draw_diagrams.py';s=p.read_text(encoding='utf-8')
s=s.replace('[(1055,550),(1055,670),(455,670),(455,575)]','[(1055,550),(940,630),(455,630),(455,575)]')
s=s.replace('[(180,130),(180,100),(1010,100),(1010,440)]','[(180,130),(180,100),(1170,100),(1170,490),(1150,490)]')
s=s.replace('QueryIR và Guardrail','QueryIR / Guardrail / Executor')
a=s.index('def rel(c,a,b,lab=');b=s.index("c=Canvas('er_01",a)
s=s[:a]+'''def rel(c,a,b,lab='1 : 0..*',mid=None):
 c.line([a,b]);one,many=lab.split(' : ')
 if a[0]==b[0]:
  sg=1 if b[1]>a[1] else -1
  c.text(a[0]+40,a[1]+sg*24,one,20,bg=True);c.text(b[0]+40,b[1]-sg*24,many,20,bg=True)
 else:
  sg=1 if b[0]>a[0] else -1
  c.text(a[0]+sg*18,a[1]-23,one,20,bg=True);c.text(b[0]-sg*28,b[1]-23,many,20,bg=True)
'''+s[b:]
s=s.replace("c.text(320,310,'1 : 0..*',20,bg=True)","c.text(545,265,'1',20,bg=True);c.text(235,425,'0..*',20,bg=True)")
p.write_text(s,encoding='utf-8')
p=root/'build_report.py';s=p.read_text(encoding='utf-8')
s=s.replace("maxheight=19.5", "maxheight=19.5\n if name in ['st_01_luot_dieu_tra','cp_01_kien_truc']:width=14.5")
s=s.replace("exec(u,globals());page();build_uc_section()", "u=u.replace(\"    h('2.1.4. Tác nhân và trách nhiệm nghiệp vụ',3)\\n\",'')\nu=u.replace('def build_uc_section():',\"def build_uc_section():\\n    h('2.1.4. Tác nhân và trách nhiệm nghiệp vụ',3)\")\nexec(u,globals());page();build_uc_section()")
long='Các thực thể chính được rút ra từ kịch bản: tổ chức, người dùng, danh tính, phiên xác thực, phiên hội thoại, lượt chạy, nguồn dữ liệu, quy tắc mapping, công việc nạp và bản ghi kiểm toán. QueryIR, kết quả và nhận định là các cấu trúc gắn với một lượt chạy; không nhất thiết là bảng riêng.'
s=s.replace("s=blocks[i]", "s=blocks[i]\n if i==3:s=s.replace("+repr(long)+",'Trạng thái của mỗi lượt điều tra được lưu trong RunState. Mô hình phân biệt điểm chờ phê duyệt, yêu cầu làm rõ và các trạng thái kết thúc.')")
a=s.index("p('Cấu trúc chương tham khảo");b=s.index('\n# Heading levels',a)
s=s[:a]+"p('Phương pháp trình bày tham khảo CNPM_2022 (Chương 2) và BG PTTK HTTT Bưu chính viễn thông (Chương 2–4).')"+s[b:]
s=s.replace("if i==3:s=s.replace", "if i==22:s=s.replace('Chương này xây dựng mô hình phân tích và thiết kế cho AI Event Search từ các yêu cầu điều tra an ninh và quản lý dữ liệu. Phần phân tích xác định ba tác nhân Admin, thành viên SOC, trưởng SOC và 32 use case kèm ma trận quyền, biểu đồ và đặc tả. Phần thiết kế cụ thể hóa kiến trúc, các trạng thái điều phối, QueryIR, công cụ của hai tác tử, mô hình lưu trữ và giao tiếp API.','Chương này phân tích ba tác nhân Admin, thành viên SOC, trưởng SOC và 32 use case. Phần thiết kế cụ thể hóa kiến trúc, tương tác, lớp, dữ liệu, thuật toán xử lý và triển khai của AI Event Search.')\n if i==3:s=s.replace")
p.write_text(s,encoding='utf-8')
