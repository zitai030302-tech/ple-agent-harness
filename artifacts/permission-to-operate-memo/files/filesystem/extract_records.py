from pathlib import Path
import json, re, sys, os, zipfile
from datetime import datetime
out=Path('/filesystem/exports/text')
out.mkdir(parents=True, exist_ok=True)
root=Path('/filesystem')

try:
 import fitz
except Exception: fitz=None
try:
 import openpyxl
except Exception: openpyxl=None
try:
 from docx import Document
except Exception: Document=None
from email import policy
from email.parser import BytesParser

for p in sorted(root.rglob('*')):
 if not p.is_file() or 'exports' in p.parts: continue
 ext=p.suffix.lower()
 txt=[]
 txt.append(f'FILE: {p}\n')
 try:
  if ext=='.pdf' and fitz:
   d=fitz.open(p)
   txt.append(f'PAGES: {len(d)}\n')
   for i,page in enumerate(d):
    txt.append(f'--- PAGE {i+1} ---\n{page.get_text()}\n')
  elif ext=='.docx' and Document:
   d=Document(p)
   txt.append('--- PARAGRAPHS ---\n')
   for i,para in enumerate(d.paragraphs):
    if para.text.strip(): txt.append(f'P{i+1}: {para.text}\n')
   for ti,table in enumerate(d.tables):
    txt.append(f'--- TABLE {ti+1} ---\n')
    for row in table.rows:
     txt.append(' | '.join(c.text.replace('\n',' / ') for c in row.cells)+'\n')
  elif ext=='.xlsx' and openpyxl:
   d=openpyxl.load_workbook(p,data_only=False,read_only=False)
   txt.append('SHEETS: '+', '.join(d.sheetnames)+'\n')
   for ws in d.worksheets:
    txt.append(f'--- SHEET {ws.title} state={ws.sheet_state} max={ws.max_row}x{ws.max_column} ---\n')
    for row in ws.iter_rows():
     vals=[]
     anyv=False
     for c in row:
      v=c.value
      if v is not None: anyv=True
      if isinstance(v,datetime): v=v.isoformat()
      vals.append(str(v) if v is not None else '')
     if anyv: txt.append(' | '.join(vals)+'\n')
  elif ext=='.eml':
   msg=BytesParser(policy=policy.default).parsebytes(p.read_bytes())
   for h in ['From','To','Cc','Date','Subject']:
    txt.append(f'{h}: {msg.get(h)}\n')
   for part in msg.walk():
    if part.get_content_type()=='text/plain':
     try: txt.append('--- TEXT ---\n'+part.get_content()+'\n')
     except: pass
  else:
   continue
  (out/(p.name+'.txt')).write_text(''.join(txt),encoding='utf-8')
 except Exception as e:
  (out/(p.name+'.ERROR.txt')).write_text(''.join(txt)+f'ERROR {type(e).__name__}: {e}\n',encoding='utf-8')
  print('ERR',p,e,file=sys.stderr)
print('wrote',len(list(out.glob('*'))),'files')
