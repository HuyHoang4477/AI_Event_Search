from pathlib import Path
p=Path(r'C:\AI_Event_Search\docs\chapter2_restructured\scripts\build_report.py')
s=p.read_text(encoding='utf-8')
s=s.replace("if i==3:s=s.replace", "if i==3:s='\\n'.join(line for line in s.splitlines() if not line.startswith('p(\"Giá trị đang xử lý'))\n if i==3:s=s.replace")
p.write_text(s,encoding='utf-8')
