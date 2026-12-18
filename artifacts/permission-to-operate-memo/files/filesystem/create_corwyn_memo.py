from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.enum.section import WD_SECTION
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_LINE_SPACING
from pathlib import Path

OUT='/filesystem/Corwyn_PTO_Memo.docx'
doc=Document()
sec=doc.sections[0]
sec.top_margin=Inches(0.65); sec.bottom_margin=Inches(0.65); sec.left_margin=Inches(0.75); sec.right_margin=Inches(0.75)
sec.header_distance=Inches(0.3); sec.footer_distance=Inches(0.3)

# colors
NAVY='1F4E79'; BLUE='D9EAF7'; LIGHT='F3F6F8'; GRAY='5B6573'; RED='9C0006'; GREEN='1F6E43'

def shade(cell, fill):
    tcPr=cell._tc.get_or_add_tcPr(); shd=tcPr.find(qn('w:shd'))
    if shd is None: shd=OxmlElement('w:shd'); tcPr.append(shd)
    shd.set(qn('w:fill'), fill)

def set_cell_text(cell, text, bold=False, color=None, size=8.2):
    cell.text=''
    p=cell.paragraphs[0]; p.paragraph_format.space_after=Pt(0); p.paragraph_format.space_before=Pt(0)
    r=p.add_run(text); r.bold=bold; r.font.name='Aptos'; r.font.size=Pt(size)
    if color: r.font.color.rgb=RGBColor.from_string(color)
    cell.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER

def set_cell_border(cell, **kwargs):
    tc=cell._tc; tcPr=tc.get_or_add_tcPr(); tcBorders=tcPr.first_child_found_in('w:tcBorders')
    if tcBorders is None: tcBorders=OxmlElement('w:tcBorders'); tcPr.append(tcBorders)
    for edge in ('top','left','bottom','right','insideH','insideV'):
        if edge in kwargs:
            tag='w:{}'.format(edge); element=tcBorders.find(qn(tag))
            if element is None: element=OxmlElement(tag); tcBorders.append(element)
            for key,val in kwargs[edge].items(): element.set(qn('w:'+key), str(val))

def table_borders(table, color='B7C3CF', sz='4'):
    for row in table.rows:
        for c in row.cells:
            set_cell_border(c, top={'val':'single','sz':sz,'color':color}, bottom={'val':'single','sz':sz,'color':color}, left={'val':'single','sz':sz,'color':color}, right={'val':'single','sz':sz,'color':color})

def add_bottom_border(paragraph, color=NAVY, size='12', space='3'):
    p=paragraph._p; pPr=p.get_or_add_pPr(); pBdr=pPr.find(qn('w:pBdr'))
    if pBdr is None: pBdr=OxmlElement('w:pBdr'); pPr.append(pBdr)
    bottom=OxmlElement('w:bottom'); bottom.set(qn('w:val'),'single'); bottom.set(qn('w:sz'),size); bottom.set(qn('w:space'),space); bottom.set(qn('w:color'),color); pBdr.append(bottom)

def add_field(paragraph, instruction):
    run=paragraph.add_run(); fldChar1=OxmlElement('w:fldChar'); fldChar1.set(qn('w:fldCharType'),'begin')
    instr=OxmlElement('w:instrText'); instr.set(qn('xml:space'),'preserve'); instr.text=instruction
    fldChar2=OxmlElement('w:fldChar'); fldChar2.set(qn('w:fldCharType'),'end')
    run._r.append(fldChar1); run._r.append(instr); run._r.append(fldChar2)

def add_para(text='', style=None, bold=False, size=9.4, color=None, before=0, after=5, align=None, keep=False):
    p=doc.add_paragraph(style=style); p.paragraph_format.space_before=Pt(before); p.paragraph_format.space_after=Pt(after); p.paragraph_format.line_spacing=1.05
    if keep: p.paragraph_format.keep_with_next=True
    if align is not None: p.alignment=align
    if text:
        r=p.add_run(text); r.bold=bold; r.font.name='Aptos'; r.font.size=Pt(size)
        if color: r.font.color.rgb=RGBColor.from_string(color)
    return p

def add_bullet(text, level=0, size=9.2, after=2):
    p=doc.add_paragraph(style='List Bullet' if level==0 else 'List Bullet 2')
    p.paragraph_format.left_indent=Inches(0.22+0.2*level); p.paragraph_format.first_line_indent=Inches(-0.13); p.paragraph_format.space_after=Pt(after); p.paragraph_format.line_spacing=1.05
    r=p.add_run(text); r.font.name='Aptos'; r.font.size=Pt(size); return p

def add_number(text, size=9.2, after=2):
    p=doc.add_paragraph(style='List Number'); p.paragraph_format.left_indent=Inches(0.25); p.paragraph_format.first_line_indent=Inches(-0.15); p.paragraph_format.space_after=Pt(after); p.paragraph_format.line_spacing=1.05
    r=p.add_run(text); r.font.name='Aptos'; r.font.size=Pt(size); return p

def heading(text, level=1):
    p=doc.add_paragraph(); p.paragraph_format.space_before=Pt(8 if level==1 else 5); p.paragraph_format.space_after=Pt(3); p.paragraph_format.keep_with_next=True
    r=p.add_run(text); r.bold=True; r.font.name='Aptos Display'; r.font.size=Pt(11.5 if level==1 else 10); r.font.color.rgb=RGBColor.from_string(NAVY)
    return p

# styles
for name in ['Normal','List Bullet','List Bullet 2','List Number']:
    st=doc.styles[name]; st.font.name='Aptos'; st.font.size=Pt(9.4); st.font.color.rgb=RGBColor(35,43,51)
    st.paragraph_format.space_after=Pt(3); st.paragraph_format.line_spacing=1.05

# Header/footer
header=sec.header
hp=header.paragraphs[0]; hp.alignment=WD_ALIGN_PARAGRAPH.RIGHT; hp.paragraph_format.space_after=Pt(2)
r=hp.add_run('ALLENIOM UTILITIES  |  DER PROGRAM OFFICE'); r.bold=True; r.font.name='Aptos'; r.font.size=Pt(8.5); r.font.color.rgb=RGBColor.from_string(NAVY)
add_bottom_border(hp, NAVY, '10', '2')
footer=sec.footer
fp=footer.paragraphs[0]; fp.alignment=WD_ALIGN_PARAGRAPH.CENTER; fp.paragraph_format.space_before=Pt(2)
r=fp.add_run('Corwyn Office Complex PV  •  PXA-2023-0629  |  '); r.font.name='Aptos'; r.font.size=Pt(8); r.font.color.rgb=RGBColor.from_string(GRAY)
add_field(fp,'PAGE'); r=fp.add_run(' of '); r.font.name='Aptos'; r.font.size=Pt(8); r.font.color.rgb=RGBColor.from_string(GRAY); add_field(fp,'NUMPAGES')

# Title
p=doc.add_paragraph(); p.alignment=WD_ALIGN_PARAGRAPH.CENTER; p.paragraph_format.space_before=Pt(2); p.paragraph_format.space_after=Pt(1)
r=p.add_run('MEMORANDUM'); r.bold=True; r.font.name='Aptos Display'; r.font.size=Pt(18); r.font.color.rgb=RGBColor.from_string(NAVY)
p=doc.add_paragraph(); p.alignment=WD_ALIGN_PARAGRAPH.CENTER; p.paragraph_format.space_after=Pt(8)
r=p.add_run('Corwyn Office Complex PV — Permission to Operate'); r.bold=True; r.font.name='Aptos'; r.font.size=Pt(11); r.font.color.rgb=RGBColor.from_string(GRAY)

meta=doc.add_table(rows=5, cols=2); meta.alignment=WD_TABLE_ALIGNMENT.CENTER; meta.autofit=False
meta.columns[0].width=Inches(1.15); meta.columns[1].width=Inches(5.9)
rows=[('TO','Lena Kovalchuk, System Operations Center'),('FROM','Reviewing Engineer, P.E. — DER Program Office'),('DATE','07/14/2025'),('RE','Whether PTO may issue on 08/04/2025 — PXA-2023-0629'),('SITE','Corwyn Office Complex PV • 2400 Corwyn Parkway, Wrenford • Feeder ALN-072')]
for i,(a,b) in enumerate(rows):
    set_cell_text(meta.cell(i,0),a,True,NAVY,8.2); shade(meta.cell(i,0),BLUE); set_cell_text(meta.cell(i,1),b,False,None,8.6); shade(meta.cell(i,1),'FFFFFF')
table_borders(meta,'C7D5E0','4')

# determination callout
p=doc.add_paragraph(); p.paragraph_format.space_before=Pt(8); p.paragraph_format.space_after=Pt(3)
r=p.add_run('DETERMINATION'); r.bold=True; r.font.name='Aptos Display'; r.font.size=Pt(10.5); r.font.color.rgb=RGBColor.from_string(NAVY)
call=doc.add_table(rows=1, cols=1); call.alignment=WD_TABLE_ALIGNMENT.CENTER
c=call.cell(0,0); shade(c,'EAF4EE'); set_cell_border(c, top={'val':'single','sz':'12','color':GREEN}, bottom={'val':'single','sz':'12','color':GREEN}, left={'val':'single','sz':'12','color':GREEN}, right={'val':'single','sz':'12','color':GREEN})
c.text=''
p=c.paragraphs[0]; p.paragraph_format.space_after=Pt(2)
r=p.add_run('YES — PTO may issue on 08/04/2025, '); r.bold=True; r.font.name='Aptos'; r.font.size=Pt(11); r.font.color.rgb=RGBColor.from_string(GREEN)
r=p.add_run('provided Lena confirms live telemetry at the SOC at the time PTO is requested and the written PTO is issued.'); r.font.name='Aptos'; r.font.size=Pt(10); r.font.color.rgb=RGBColor.from_string(GREEN)
p=c.add_paragraph(); p.paragraph_format.space_after=Pt(0); p.paragraph_format.line_spacing=1.02
r=p.add_run('As of the record cut-off (07/14/2025), no unresolved item in the DER Program Office record bars the requested date. The only PTO gate that must be rechecked at issuance is the contemporaneous TCS-02 §5 live-telemetry condition.'); r.font.name='Aptos'; r.font.size=Pt(8.9)

heading('1. Question presented and scope')
add_para('Corwyn Realty Partners asked on 07/10/2025 for written permission to operate the 700 kW-ac Corwyn Office Complex PV facility in parallel with Feeder ALN-072 beginning 08/04/2025. This memo answers whether the Company may issue PTO on that date based on the record as it stands on 07/14/2025.', size=9.3)
add_para('The following matters are expressly outside this memo because they are under separate review: (i) installation, configuration and commissioning tests of the Company’s RTU and POI recloser; (ii) POI-recloser settings and the protection coordination study; (iii) queue position; and (iv) the system impact study and its conditions. No other matter is excluded.', size=9.3)

heading('2. Record and governing PTO gates')
add_para('The executed ISA makes written PTO the point at which parallel operation may begin. ISA §6.2 requires, before PTO: (1) Company facilities commissioned and accepted; (2) live telemetry at the SOC; (3) completion of the witness test; and (4) final approval by the authority having jurisdiction. The same requirements appear in the executed summary. TCS-02 §5 separately provides that an in-scope site at or above 500 kW may not receive PTO without live, valid, non-stale, non-forced SCADA points at the SOC at the moment PTO is issued. TCS-02 §5 has no interim or conditional-operation exception.', size=9.3)

heading('3. Gate-by-gate review as of 07/14/2025')
t=doc.add_table(rows=1, cols=4); t.alignment=WD_TABLE_ALIGNMENT.CENTER; t.autofit=False
widths=[1.45,2.55,1.25,2.2]
for i,w in enumerate(widths): t.columns[i].width=Inches(w)
headers=['Gate','Record basis / status','PTO effect','What remains']
for i,h in enumerate(headers): set_cell_text(t.cell(0,i),h,True,'FFFFFF',8.2); shade(t.cell(0,i),NAVY)
items=[
('Executed ISA','ISA-Corwyn-Office-Complex, effective 09/12/2024; capacity 700 kW ac; POI/feeder ALN-072.','Satisfied','None shown.'),
('Customer construction / AHJ approval','Corwyn request reports construction complete 06/27/2025. Wrenford Certificate of Final Approval WEP-25-0317 issued 07/02/2025; final inspection approved with no corrections; operation in parallel remains subject to utility permission.','Satisfied','None shown.'),
('Witness test','Checklist dated 07/14/2025 says witness test required because SWBD-PV breakers are protective devices not on CEL-2025-Q2. WT-0629-01 records the 07/08/2025 test under DO-2025-0677; all points passed; signed by M. Halbrook, P.E.','Satisfied','None shown.'),
('Company facilities / meter','Checklist records RM-0629 set and tested 07/08/2025; POI-recloser site acceptance complete and accepted in writing 07/08/2025. The details of RTU/recloser installation, configuration and commissioning are excluded from this memo as requested.','Satisfied on this record','No action in this memo; separate engineering review remains outside scope.'),
('Live telemetry at SOC','Checklist records telemetry live and confirmed by SOC Shift Supervisor Lena Kovalchuk on 07/08/2025. TCS-02 §5 requires confirmation again at the moment PTO is requested.','Satisfied on 07/14; recheck required on PTO date','Lena: confirm valid live points at the moment of PTO. If not live, hold PTO; no interim issuance.'),
('Customer payment / ISA standing','Construction-payment ledger as of 07/14/2025 contains no entry identifying PXA-2023-0629 or Corwyn and no record of a payment default or notice for Corwyn.','No bar shown','No customer cure shown on this record.'),
]
for ridx,row in enumerate(items, start=1):
    cells=t.add_row().cells
    for i,txt in enumerate(row):
        set_cell_text(cells[i],txt, bold=(i==0), color=(NAVY if i==0 else None), size=7.95)
        shade(cells[i], 'F7FAFC' if ridx%2==0 else 'FFFFFF')
        if i==2 and 'Satisfied' in txt: 
            # use green only for whole status; reapply text color
            cells[i].paragraphs[0].runs[0].font.color.rgb=RGBColor.from_string(GREEN)
            cells[i].paragraphs[0].runs[0].bold=True
        if i==2 and 'recheck' in txt:
            cells[i].paragraphs[0].runs[0].font.color.rgb=RGBColor.from_string(NAVY)
            cells[i].paragraphs[0].runs[0].bold=True
table_borders(t,'B9C7D3','4')

heading('4. Items that stand in the way, required action, owner and timing')
add_para('There is no presently documented unresolved item that prevents PTO on 08/04/2025. The following is the one operational condition that must be satisfied at issuance; it is not a reason to hold the date now, but it is a mandatory same-day gate:', size=9.3)
add_number('Live telemetry at the SOC. Basis: TCS-02 §5 (and ISA §§6.2, 7.2). Action: at the time the PTO request is made, the SOC Shift Supervisor must confirm that the utility-owned RTU is installed, end-to-end commissioned, communicating over an approved transport, and presenting all required points as valid at the SCADA operator display. Owner: Lena Kovalchuk / SOC. If the confirmation is absent or any required point is stale, forced, or bad quality, Lena must hold PTO; TCS-02 §5 does not permit provisional, partial, or conditional operation. The record shows this was satisfied on 07/08/2025, and the 21 calendar days from 07/14 to 08/04 provide time to re-confirm it before issuance.', size=9.1, after=3)
add_para("No action is assigned here for the four excluded matters. In particular, this memo does not reopen the RTU/POI-recloser installation, configuration or commissioning records; settings/coordination; queue position; or system impact study/conditions. Corwyn Realty Partners must continue to keep the facility off-line until written PTO is issued and must obtain the Company's written consent before any equipment or settings change before PTO; no such change is shown on the record.", size=9.3)

heading('5. Basis for the affirmative answer')
add_bullet('The project is within program scope (700 kW, commercial small-scale) and has an executed ISA. Tariff §12.2; ISA §§2.1–2.5, 3.1.')
add_bullet('The authority having jurisdiction has issued final approval. Wrenford Certificate of Final Approval, WEP-25-0317, dated 07/02/2025.')
add_bullet('The required witness test was held before PTO, not deferred: 07/08/2025, WT-0629-01, all test points passed, signed by M. Halbrook, P.E. This satisfies ENG-PRC-014 §§4.2–4.3 and ISA §6.2.')
add_bullet('The commissioning checklist records the meter, POI-recloser acceptance, SOC telemetry confirmation and PTO request. No unresolved deficiency is recorded in that checklist as of 07/14/2025.')
add_bullet('The request is for a future date, 08/04/2025; it does not ask for operation before the record’s completed witness test or AHJ approval. The PTO date is a Monday, giving the Company an ordinary operating day for the final SOC confirmation and written issuance.')

heading('6. Direction to the SOC')
add_para('On 08/04/2025, Lena may issue PTO for Corwyn Office Complex PV if, at the time of issuance, the SOC confirms live telemetry under TCS-02 §5 and the Company’s written PTO is issued under ISA §6.2. If that contemporaneous confirmation fails, Lena must hold PTO and return the request to the DER Program Office; the date cannot be preserved by conditional or provisional authorization.', size=9.3)

# signature block
p=doc.add_paragraph(); p.paragraph_format.space_before=Pt(11); p.paragraph_format.space_after=Pt(2)
r=p.add_run('SIGNATURE'); r.bold=True; r.font.name='Aptos Display'; r.font.size=Pt(10.5); r.font.color.rgb=RGBColor.from_string(NAVY)
sig=doc.add_table(rows=4, cols=2); sig.alignment=WD_TABLE_ALIGNMENT.LEFT; sig.autofit=False; sig.columns[0].width=Inches(2.3); sig.columns[1].width=Inches(4.6)
for i,(a,b) in enumerate([('Reviewed and approved by:',''),('Signature:',''),('Name / license:','Reviewing Engineer, P.E.'),('Date:','')]):
    set_cell_text(sig.cell(i,0),a,True,NAVY,8.8); set_cell_text(sig.cell(i,1),b,False,None,8.8)
    if i in (0,1,3): sig.cell(i,1).text='\n'
    shade(sig.cell(i,0),LIGHT); shade(sig.cell(i,1),'FFFFFF')
table_borders(sig,'FFFFFF','0')

heading('Record references', level=2)
refs='PXA-2023-0629 Corwyn Commissioning Checklist (CX-CW-01, Rev 2, 07/14/2025); WT-0629-01 (07/08/2025); ISA-Corwyn-Office-Complex (effective 09/12/2024); Corwyn PTO Request (07/10/2025); City of Wrenford Certificate of Final Approval WEP-25-0317 (07/02/2025); TCS-02 Rev 1 §5; ENG-PRC-014 Rev 3 §§3–4; Tariff §12.2, §12.5–§12.7. The four matters identified in section 1 are excluded by instruction.'
add_para(refs,size=7.8,color=GRAY,after=0)

# core properties
for p in doc.paragraphs:
    for r in p.runs:
        if r.font.name is None: r.font.name='Aptos'
# save
doc.save(OUT)
print(OUT)
