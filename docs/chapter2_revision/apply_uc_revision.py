from pathlib import Path
p=Path(r'C:\AI_Event_Search\docs\chapter2_revision\build_chapter2.py')
s=p.read_text(encoding='utf-8-sig')
a=s.index('# Use-case diagram:')
b=s.index('im,d=diagram("state"',a)
s=s[:a]+"exec((ROOT/'uc_revision.py').read_text(encoding='utf-8-sig'))\n\n"+s[b:]
a=s.index('h("2.2. Phân tích hệ thống")')
b=s.index('h("2.2.5. Mô hình dữ liệu',a)
s=s[:a]+'build_uc_section()\n'+s[b:]
s=s.replace('2.2.5. Mô hình dữ liệu','2.2.6. Mô hình dữ liệu')
s=s.replace('tác nhân, sáu nhóm use case, kịch bản đăng nhập, gia nhập tổ chức, điều tra và nạp log','ba tác nhân Admin, thành viên SOC, trưởng SOC và 32 use case kèm ma trận quyền, biểu đồ và đặc tả')
p.write_text(s,encoding='utf-8')
print('Builder updated for 32 use cases and three roles')
