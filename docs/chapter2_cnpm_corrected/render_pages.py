from pathlib import Path
from pdf2image import convert_from_path
from pypdf import PdfReader
import json
r=Path(r'C:\AI_Event_Search\docs\chapter2_cnpm_corrected\qa')
pages=convert_from_path(str(r/'chapter2.pdf'),dpi=110,thread_count=4)
for i,im in enumerate(pages,1):im.save(r/f'page-{i}.png')
s=[]
for i,p in enumerate(PdfReader(r/'chapter2.pdf').pages,1):
 t=p.extract_text();s.append({'page':i,'chars':len(t),'start':t[:90].replace('\n',' '),'end':t[-90:].replace('\n',' ')})
(r/'page_summary.json').write_text(json.dumps(s,ensure_ascii=False,indent=2),encoding='utf-8')
print('\n'.join(f"{x['page']} {x['chars']} {x['start']} ... {x['end']}" for x in s))
