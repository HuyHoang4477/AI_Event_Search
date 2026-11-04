from pathlib import Path
from pdf2image import convert_from_path
from pypdf import PdfReader
import sys,json
sys.stdout.reconfigure(encoding='utf-8')
r=Path(r'C:\AI_Event_Search\docs\chapter2_restructured\qa')
pages=convert_from_path(str(r/'chapter2.pdf'),dpi=105,thread_count=4)
for i,im in enumerate(pages,1):im.save(r/f'page-{i}.png')
reader=PdfReader(r/'chapter2.pdf')
summary=[]
for i,page in enumerate(reader.pages):
 t=page.extract_text();summary.append({'page':i+1,'chars':len(t),'start':t[:100].replace('\n',' '),'end':t[-100:].replace('\n',' ')})
(r/'page_summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
print('Pages rendered:',len(pages))
print('\n'.join(f"{x['page']} {x['chars']} {x['start']} ... {x['end']}" for x in summary))
