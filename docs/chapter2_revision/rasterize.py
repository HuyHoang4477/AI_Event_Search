from pathlib import Path
from pdf2image import convert_from_path
from pypdf import PdfReader
import sys
sys.stdout.reconfigure(encoding='utf-8')
r=Path(r'C:\AI_Event_Search\docs\chapter2_revision\render')
for i,img in enumerate(convert_from_path(str(r/'chapter2.pdf'),dpi=110,thread_count=4),1):
 img.save(r/f'page-{i}.png')
print('Pages rendered:',len(PdfReader(r/'chapter2.pdf').pages))
