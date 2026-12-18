from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.section import WD_SECTION
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_LINE_SPACING
from docx.enum.table import WD_ROW_HEIGHT_RULE
from docx.enum.section import WD_ORIENT
from decimal import Decimal, getcontext
from pathlib import Path

out = Path('/filesystem/Memo_to_Callaway_Spillway_2026-10-31.docx')

def shade(cell, fill):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = tcPr.find(qn('w:shd'))
    if shd is None:
        shd = OxmlElement('w:shd'); tcPr.append(shd)
    shd.set(qn('w:fill'), fill)

def set_cell_margins(cell, top=80, start=100, bottom=80, end=100):
    tc = cell._tc; tcPr = tc.get_or_add_tcPr()
    tcMar = tcPr.first_child_found_in('w:tcMar')
    if tcMar is None:
        tcMar = OxmlElement('w:tcMar'); tcPr.append(tcMar)
    for m, v in [('top',top),('start',start),('bottom',bottom),('end',end)]:
        node = tcMar.find(qn(f'w:{m}'))
        if node is None:
            node = OxmlElement(f'w:{m}'); tcMar.append(node)
        node.set(qn('w:w'), str(v)); node.set(qn('w:type'), 'dxa')

def set_cell_text(cell, text, bold=False, color=None, size=9.0):
    cell.text=''
    p=cell.paragraphs[0]
    p.paragraph_format.space_after=Pt(0)
    p.paragraph_format.space_before=Pt(0)
    p.paragraph_format.line_spacing=1.0
    r=p.add_run(text)
    r.bold=bold; r.font.size=Pt(size); r.font.name='Arial'
    if color: r.font.color.rgb=RGBColor(*color)
    cell.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER
    set_cell_margins(cell)

def set_repeat_table_header(row):
    trPr = row._tr.get_or_add_trPr()
    tblHeader = OxmlElement('w:tblHeader'); tblHeader.set(qn('w:val'), 'true'); trPr.append(tblHeader)

def set_col_widths(table, widths):
    for row in table.rows:
        for cell, width in zip(row.cells, widths):
            cell.width = Inches(width)
            tcPr = cell._tc.get_or_add_tcPr()
            tcW = tcPr.find(qn('w:tcW'))
            if tcW is None:
                tcW=OxmlElement('w:tcW'); tcPr.append(tcW)
            tcW.set(qn('w:w'), str(int(width*1440))); tcW.set(qn('w:type'),'dxa')

def set_repeat_header(row):
    trPr = row._tr.get_or_add_trPr()
    el = OxmlElement('w:tblHeader'); el.set(qn('w:val'), 'true'); trPr.append(el)

def add_bullet(doc, text, level=0):
    p=doc.add_paragraph(style='List Bullet' if level==0 else 'List Bullet 2')
    p.paragraph_format.space_after=Pt(2)
    p.paragraph_format.line_spacing=1.08
    p.add_run(text)
    return p

def add_para(doc, text='', bold_prefix=None, italic=False, space_after=5, first_indent=0):
    p=doc.add_paragraph()
    p.paragraph_format.space_after=Pt(space_after)
    p.paragraph_format.line_spacing=1.10
    if first_indent: p.paragraph_format.first_line_indent=Inches(first_indent)
    if bold_prefix and text.startswith(bold_prefix):
        r=p.add_run(bold_prefix); r.bold=True
        p.add_run(text[len(bold_prefix):])
    else:
        r=p.add_run(text); r.italic=italic
    return p

def add_heading(doc, text, level=1):
    p=doc.add_paragraph(style=f'Heading {level}')
    p.paragraph_format.space_before=Pt(8 if level==1 else 5)
    p.paragraph_format.space_after=Pt(3)
    p.add_run(text)
    return p

def add_callout(doc, title, body, fill='EAF2F8'):
    t=doc.add_table(rows=1, cols=1); t.alignment=WD_TABLE_ALIGNMENT.CENTER
    t.autofit=False; set_col_widths(t,[6.7])
    c=t.cell(0,0); shade(c,fill); set_cell_margins(c,top=120,bottom=120,start=140,end=140)
    c.text=''; p=c.paragraphs[0]; p.paragraph_format.space_after=Pt(2); p.paragraph_format.line_spacing=1.08
    r=p.add_run(title); r.bold=True; r.font.size=Pt(10); r.font.name='Arial'; r.font.color.rgb=RGBColor(31,78,121)
    p2=c.add_paragraph(); p2.paragraph_format.space_after=Pt(0); p2.paragraph_format.line_spacing=1.08
    r=p2.add_run(body); r.font.size=Pt(9.5); r.font.name='Arial'
    doc.add_paragraph().paragraph_format.space_after=Pt(0)
    return t

# Decimal computations for exact source-derived checks
getcontext().prec=80
A=[Decimal(str(x)) for x in [29450,32380,35420,38600,41910,45340,48900,52250,54480,57180]]
Z=[Decimal(x) for x in ['2851.00','2852.00','2853.00','2854.00','2855.00','2856.00','2857.00','2857.91','2858.50','2859.20']]
cum=Decimal('0'); incs=[]
for i in range(len(A)-1):
    inc=(A[i]+A[i+1])/Decimal('2')*(Z[i+1]-Z[i])/Decimal('43560')
    cum += inc; incs.append(inc)
Vwsel=cum # through 2857.91 index 7
Vwsel=sum(incs[:7])
Vcrest=sum(incs[:8])
Vberm=sum(incs)
# broad crested check: use actual WSEL-to-crest head 0.59 ft; separate crest-to-berm clearance is 0.70 ft
Cw=Decimal('3.09'); Lw=Decimal('20'); H=Decimal('0.59'); Hclear=Decimal('0.70'); Qcap=Cw*Lw*(H**Decimal('1.5')); Qcap_clear=Cw*Lw*(Hclear**Decimal('1.5'))
Qdesign=Decimal('41.5'); Qdef=Qdesign-Qcap
Lreq=Qdesign/(Cw*(H**Decimal('1.5')))
Hreq=(Qdesign/(Cw*Lw))**(Decimal(2)/Decimal(3))
Q24=Cw*Decimal('24')*(H**Decimal('1.5')); Q24_clear=Cw*Decimal('24')*(Hclear**Decimal('1.5'))
# Freeboards
fb_100=Decimal('2859.20')-Decimal('2857.91')
fb_spill=Decimal('2859.20')-Decimal('2858.50')
spill_above_wse=Decimal('2858.50')-Decimal('2857.91')
# exact storage surplus
surplus=Vwsel-Decimal('6.4')
# display helper
def d(x, places=2): return f'{x:.{places}f}'
def unit(x, u, places=2): return f'{d(Decimal(x) if not isinstance(x,Decimal) else x, places)} {u}'

# doc setup
doc=Document()
sec=doc.sections[0]
sec.top_margin=Inches(0.62); sec.bottom_margin=Inches(0.62); sec.left_margin=Inches(0.72); sec.right_margin=Inches(0.72)
sec.header_distance=Inches(0.28); sec.footer_distance=Inches(0.3)
styles=doc.styles
styles['Normal'].font.name='Arial'; styles['Normal'].font.size=Pt(9.5)
styles['Normal']._element.rPr.rFonts.set(qn('w:eastAsia'),'Arial')
for sname in ['Heading 1','Heading 2','Heading 3']:
    st=styles[sname]; st.font.name='Arial'; st._element.rPr.rFonts.set(qn('w:eastAsia'),'Arial')
styles['Heading 1'].font.size=Pt(13); styles['Heading 1'].font.bold=True; styles['Heading 1'].font.color.rgb=RGBColor(31,78,121)
styles['Heading 2'].font.size=Pt(11); styles['Heading 2'].font.bold=True; styles['Heading 2'].font.color.rgb=RGBColor(31,78,121)
styles['Heading 3'].font.size=Pt(10); styles['Heading 3'].font.bold=True; styles['Heading 3'].font.color.rgb=RGBColor(68,68,68)
for st in [styles['List Bullet'], styles['List Bullet 2']]:
    st.font.name='Arial'; st.font.size=Pt(9.5)
# header/footer
header=sec.header.paragraphs[0]
header.alignment=WD_ALIGN_PARAGRAPH.RIGHT
rh=header.add_run('PRIVILEGED PROJECT DESIGN MEMORANDUM  |  2201-03')
rh.font.name='Arial'; rh.font.size=Pt(8); rh.font.color.rgb=RGBColor(110,110,110)
footer=sec.footer.paragraphs[0]; footer.alignment=WD_ALIGN_PARAGRAPH.CENTER
rf=footer.add_run('Desert Sage Ranch Phase 3  •  Spillway / C-9  •  10/31/2026  •  ')
rf.font.name='Arial'; rf.font.size=Pt(8); rf.font.color.rgb=RGBColor(110,110,110)
field=OxmlElement('w:fldSimple'); field.set(qn('w:instr'),'PAGE'); footer._p.append(field)

# title
p=doc.add_paragraph(); p.alignment=WD_ALIGN_PARAGRAPH.CENTER; p.paragraph_format.space_after=Pt(2)
r=p.add_run('MEMORANDUM'); r.bold=True; r.font.name='Arial'; r.font.size=Pt(17); r.font.color.rgb=RGBColor(31,78,121)
p=doc.add_paragraph(); p.alignment=WD_ALIGN_PARAGRAPH.CENTER; p.paragraph_format.space_after=Pt(10)
r=p.add_run('Emergency Spillway — Phase 3 Improvement Plan Sheet C-9'); r.bold=True; r.font.name='Arial'; r.font.size=Pt(12)

meta=doc.add_table(rows=5, cols=2); meta.alignment=WD_TABLE_ALIGNMENT.CENTER; meta.autofit=False; set_col_widths(meta,[1.05,5.65])
for row,(a,b) in zip(meta.rows,[('TO','Callaway Land Partners — Garrett Nokes, VP Land Development'),('FROM','Project design review / drainage technical memorandum for signature'),('DATE','October 31, 2026'),('RE','Dale Yeoman comment G-4; adequacy of emergency spillway shown on C-9'),('PROJECT','Desert Sage Ranch Phase 3  |  Job No. 2201-03  |  IP-26-100288 / FM-26-100290')]):
    set_cell_text(row.cells[0],a,bold=True,color=(31,78,121),size=9); shade(row.cells[0],'EAF2F8'); set_cell_text(row.cells[1],b,size=9)
doc.add_paragraph().paragraph_format.space_after=Pt(0)

add_callout(doc,'Disposition — do not answer G-4 with the sheet as currently drawn.','The detention allocation and 100-year water-surface/freeboard basis are supportable, but the emergency spillway detail is not construction-ready: its stated 20-foot crest length does not pass the stated 41.5-cubic-feet-per-second overflow check at the actual 0.59-foot WSEL-to-crest head, and the drawing does not dimension the freeboard or give a complete downstream section/erosion-protection path. Revise C-9 and reissue the supporting spillway calculation before responding “resolved.”','FCE4D6')

add_heading(doc,'1. Executive answer',1)
add_para(doc,'The spillway as drawn does not hold up for a professional response to G-4. The C-9 geometry is internally consistent with the accepted master study at the 100-year storage point, but the spillway discharge calculation implied by the supporting routing and the drawn 20-foot crest length is not adequate. The issue is fixable at the Phase 3 plan level without changing the accepted master-study allocation, tributary basis, basin location, or shared outfall allowance.')

# direct answers table
add_heading(doc,'2. Direct answers to the questions presented',1)
rows=[
('Can we answer G-4 with the sheet today?','NO. The response should be “revise and resubmit,” not “resolved.” The sheet needs dimensioned freeboard, an explicit spillway section, a sizing calculation, and a complete downstream apron/erosion-protection tie to the receiving grade. Record: CC-PW_1stReview_Comments_10092026.pdf, G-4; DSR_Ph3_Improvement_Plans_C1-C9.pdf, C-9.'),
('Do the revisions trigger an amendment to the accepted master study?','NO. The recommended revision is a phase-level detail correction that preserves the accepted Phase 3 40.0-acre tributary area, 42% impervious cover, 6.4 acre-feet allocation, basin location, accepted storm criteria, and full-site Q100 ≤ 78 cubic feet per second cap. It therefore remains within the accepted basis. A formal amendment would be required only if the revision changes one of those accepted planning inputs or the basin/outfall arrangement. Record: FCD_MDS_Acceptance_Letter.pdf, “Amendments”; DSR_Master_Drainage_Study.pdf, Sections 4.4 and 7.3.'),
('What must revised C-9 say?','It must state the 6.4 acre-feet required allocation, the verified volume provided to the 100-year water surface, the governing accepted study/title/date, the 100-year WSEL, top-of-berm elevation, both freeboard dimensions, spillway crest and width, design overflow, equation/assumptions, apron dimensions/material, and the downstream flow path. Record: CC-PW_1stReview_Comments_10092026.pdf, G-3/G-4; DSR_Ph3_Improvement_Plans_C1-C9.pdf, C-9.'),
('What must the basin notes say?','They must distinguish the required 6.4 acre-feet below the 100-year WSEL from reserve volume above it; identify Common-Area Parcel “E” ownership/maintenance; state the 100-year WSEL 2,857.91 feet NAVD 88; top of berm 2,859.20 feet NAVD 88; 1.29 feet total design freeboard; spillway crest 2,858.50 feet NAVD 88; and the post-spillway discharge path/maintenance obligation. Record: DSR_Ph3_Improvement_Plans_C1-C9.pdf, C-9; DSR_Master_Drainage_Study.pdf, Appendix D.'),
('Where does overflow end up?','After leaving the east berm, it crosses the downstream apron, enters the open swale in Common-Area Parcel “E,” and runs to the Windmill Lane gutter line. It is not the controlled 30-inch RCP outlet path to the southwest shared outfall. The revised sheet must show this flow path and confirm safe containment/tie-in. Record: DSR_Ph3_Improvement_Plans_C1-C9.pdf, C-6 and C-9.')]
t=doc.add_table(rows=1, cols=2); t.alignment=WD_TABLE_ALIGNMENT.CENTER; t.autofit=False; set_col_widths(t,[1.70,5.00])
for j,h in enumerate(['Question','Disposition']): set_cell_text(t.rows[0].cells[j],h,bold=True,color=(255,255,255),size=9); shade(t.rows[0].cells[j],'1F4E79')
set_repeat_header(t.rows[0])
for q,a in rows:
    cells=t.add_row().cells; set_cell_text(cells[0],q,bold=True,size=8.7); set_cell_text(cells[1],a,size=8.7)
    shade(cells[0],'EAF2F8')

doc.add_paragraph().paragraph_format.space_after=Pt(0)
add_heading(doc,'3. Record review and controlling design basis',1)
add_para(doc,'The following records were used as the controlling project record set. Units are stated here and throughout the memo. The preliminary detention workbook was reviewed but was not used to override the accepted master-study basis because it is expressly marked preliminary/internal and conflicts with the accepted allocation and hydrologic inputs.')
records=[
('C-9 / Improvement Plans','DSR_Ph3_Improvement_Plans_C1-C9.pdf, Sheet C-9, issued 08/21/2026','Shows basin bottom elevation 2,851.00 feet NAVD 88, 100-year WSEL 2,857.91 feet NAVD 88, spillway crest 2,858.50 feet NAVD 88, top of berm 2,859.20 feet NAVD 88, 20-foot weir, and 15-foot by 20-foot grouted rip-rap apron with D50 = 12 inches.'),
('Accepted master study','DSR_Master_Drainage_Study.pdf, Revision 1 dated February 2022, accepted by CCRFCD 02/28/2022','Sets 100-year, 6-hour depth at 2.38 inches for peak/storm-drain sizing; 100-year, 24-hour depth at 3.18 inches for detention sizing; Phase 3 at 40.0 acres, 42% impervious, 6.4 acre-feet; full-site shared outfall cap Q100 ≤ 78 cubic feet per second.'),
('Acceptance letter','FCD_MDS_Acceptance_Letter.pdf, dated 02/28/2022','Confirms the master study governs Phase 3 plans and that changes to detention allocation, outfall allowance, tributary assumptions, hydrologic method, storage-indication input, phase boundary, basin location, or shared outfall cap require formal amendment and District re-review.'),
('Phase 3 hydrology','DSR_Ph3_Hydrology_Worksheet.xlsx, issued 07/2026','Carries the accepted Phase 3 sub-basins and 40.0-acre total; its area-weighted impervious cover is 42%, its 100-year 6-hour depth is 2.38 inches, and its timing-adjusted basin inflow is 88.4 cubic feet per second.'),
('Storm-drain HGL','DSR_Ph3_StormDrain_HGL.xlsx, issued 07/2026','Uses the accepted 2,857.91-foot tailwater at S-15; reports minimum freeboard 1.29 feet at S-15 and maximum velocity 14.25 feet per second in R14, below the stated 15 feet per second limit.'),
('Preliminary detention workbook','DSR_Ph3_Detention_Calc_prelim.xlsx, dated 09/25/2026','Marked preliminary/internal and not used as the controlling accepted master-study basis; it uses 65% impervious cover, a 2.42-inch 100-year 6-hour depth, and reports 8.1 acre-feet required storage, which conflicts with the accepted 6.4-acre-foot Phase 3 allocation.'),
('QA/QC checklist','DSR_Ph3_QAQC_Checklist.xlsx, cover dated 08/18/2026','Marked C-9 spillway detail, crest elevation, basin section, freeboard, and cross-references internally consistent, but the checklist did not substitute for the later County G-4 request for sizing calculations and downstream details.'),
('County G-4 comment','CC-PW_1stReview_Comments_10092026.pdf, dated 10/09/2026','Requires freeboard dimensioning, downstream apron details, sizing calculations, spillway section, and erosion protection consistent with the RFCD manual.'),
('Phase 2 interface record','DSR_Ph2_AsBuilts.pdf, 02/2025 record drawings','Confirms prior-phase improvements and the existing shared-outfall context; Phase 2 acceptance letter dated 03/17/2025 is limited to offsite improvements and does not accept the Phase 3 spillway.')]
t=doc.add_table(rows=1, cols=3); t.alignment=WD_TABLE_ALIGNMENT.CENTER; t.autofit=False; set_col_widths(t,[1.35,2.15,3.20])
for j,h in enumerate(['Record','Record/date','Relevant result']): set_cell_text(t.rows[0].cells[j],h,bold=True,color=(255,255,255),size=8.5); shade(t.rows[0].cells[j],'1F4E79')
set_repeat_header(t.rows[0])
for a,b,c in records:
    cells=t.add_row().cells; set_cell_text(cells[0],a,bold=True,size=8.0); set_cell_text(cells[1],b,size=8.0); set_cell_text(cells[2],c,size=8.0); shade(cells[0],'EAF2F8')

doc.add_page_break()
add_heading(doc,'4. Sizing and freeboard check',1)
add_heading(doc,'4.1 Storage and freeboard — acceptable basis',2)
add_para(doc,f'The C-9 average-end-area table is adequate for the allocation check. Recomputing the tabulated contour areas and elevations without rounding intermediate values gives {d(Vwsel,6)} acre-feet from the basin bottom at {d(Z[0],2)} feet NAVD 88 through the 100-year WSEL at {d(Z[7],2)} feet NAVD 88. This exceeds the accepted Phase 3 allocation of 6.4 acre-feet by {d(surplus,6)} acre-feet ({d(surplus*Decimal(43560),2)} square feet of storage equivalent at 1 acre-foot = 43,560 cubic feet). The plan’s stated 6.4 acre-feet is therefore supportable as the required allocated volume, subject to reporting the computed provided volume and the governing study reference on C-9. Note that the printed C-9 table rounds cumulative storage to 6.40 acre-feet; the unrounded recomputation is 6.401475 acre-feet.')
add_para(doc,f'The vertical checks are: total freeboard above the 100-year WSEL = 2,859.20 feet − 2,857.91 feet = {d(fb_100,2)} feet; spillway crest above the 100-year WSEL = 2,858.50 feet − 2,857.91 feet = {d(spill_above_wse,2)} feet; and crest-to-berm clearance = 2,859.20 feet − 2,858.50 feet = {d(fb_spill,2)} feet. The plan’s C-9 note currently says the crest is 0.60 feet above WSEL, but the elevations as drawn produce {d(spill_above_wse,2)} feet. That discrepancy must be corrected rather than carried forward.')
add_para(doc,'Conclusion on storage/freeboard: retain the accepted allocation and basin elevations; revise the dimensioning and correct the crest-above-WSEL note to the value computed from the stated elevations. Record: DSR_Ph3_Improvement_Plans_C1-C9.pdf, C-9; DSR_Master_Drainage_Study.pdf, Table 4-1 and Appendix D; FCD_MDS_Acceptance_Letter.pdf.')
add_para(doc,'The 09/25/2026 preliminary detention workbook is not a basis to change this disposition: it is marked PRELIMINARY — internal working file and reports 8.1 acre-feet required storage using 65% impervious cover and a 2.42-inch 100-year, 6-hour depth. Those inputs conflict with the accepted Master Drainage Study and the accepted-basis Phase 3 Hydrology Worksheet, which carry 42% impervious cover, a 2.38-inch 100-year, 6-hour depth, and a 6.4-acre-foot Phase 3 allocation. It should be corrected or clearly superseded before resubmittal; it does not trigger a master-study amendment by itself.')

add_heading(doc,'4.2 Emergency spillway hydraulics — not acceptable as drawn',2)
add_para(doc,'The master-study stage/storage/discharge table identifies 41.5 cubic feet per second at elevation 2,858.50 feet NAVD 88 (the emergency spillway crest; the same table reports 27.9 cubic feet per second at the 100-year WSEL). The drawn spillway is a 20-foot broad-crested weir. Using the stated elevations, the head from the 100-year WSEL to the crest is 0.59 feet; the 0.70-foot value is the separate crest-to-top-of-berm clearance. Using the standard broad-crested weir check in U.S. customary units, Q = Cw L H^(3/2), and the conservative coefficient Cw = 3.09 used for this screening check, the drawn capacity at the actual 0.59-foot head is:')
# equation callout
eq=doc.add_table(rows=1,cols=1); eq.alignment=WD_TABLE_ALIGNMENT.CENTER; eq.autofit=False; set_col_widths(eq,[6.7]); c=eq.cell(0,0); shade(c,'F2F2F2'); set_cell_margins(c,top=150,bottom=150,start=180,end=180); c.text=''; p=c.paragraphs[0]; p.alignment=WD_ALIGN_PARAGRAPH.CENTER; p.paragraph_format.space_after=Pt(3); r=p.add_run(f'Qcapacity = 3.09 × 20.00 feet × (0.59 feet)^(3/2) = {d(Qcap,6)} cubic feet per second'); r.bold=True; r.font.size=Pt(10); r.font.name='Arial'
p=c.add_paragraph(); p.alignment=WD_ALIGN_PARAGRAPH.CENTER; p.paragraph_format.space_after=Pt(0); r=p.add_run(f'Qdesign = 41.5 cubic feet per second  →  shortfall = {d(Qdef,6)} cubic feet per second'); r.font.size=Pt(9.5); r.font.name='Arial'; r.bold=True; r.font.color.rgb=RGBColor(192,0,0)
doc.add_paragraph().paragraph_format.space_after=Pt(0)
add_para(doc,f'At the actual 0.59-foot head from WSEL to crest, the required effective crest length is {d(Lreq,6)} feet, not 20.00 feet. Equivalently, the required head over a 20.00-foot crest is {d(Hreq,6)} feet, which would place the water surface at approximately {d(Decimal("2858.50")+Hreq,2)} feet NAVD 88—above the top of berm at 2,859.20 feet NAVD 88. The drawn 20-foot spillway therefore cannot pass the 41.5-cubic-feet-per-second overflow check without exceeding the berm. Record: DSR_Ph3_Improvement_Plans_C1-C9.pdf, C-9; DSR_Master_Drainage_Study.pdf, Appendix D, D-2.')
add_para(doc,'This is the controlling reason G-4 cannot be answered with the current sheet. The 15-foot by 20-foot rip-rap apron is also not enough information to establish a safe discharge detail: C-9 does not show the spillway longitudinal section, crest width in the flow direction, finished apron elevations/slope, toe tie-in, side containment, geotextile/filter section, or the receiving swale cross-section and capacity.')

add_heading(doc,'4.3 Required revision — one disposition',2)
add_para(doc,'Revise Detail 4/C-9 to provide a minimum 30.00-foot effective crest length at the actual 0.59-foot head from the 100-year WSEL to the stated spillway crest, subject to the drainage lead’s final signed calculation and confirmation of the adopted RFCD coefficient. With the same screening coefficient, the revised capacity is:')
add_callout(doc,'Required minimum plan revision',f'Use a 30.00-foot minimum effective broad-crested weir length at crest elevation 2,858.50 feet NAVD 88, with 0.59 feet of head from the 100-year WSEL, yielding {d(Cw*Decimal('30')*(H**Decimal('1.5')),6)} cubic feet per second by the same screening equation. This provides {d(Cw*Decimal('30')*(H**Decimal('1.5'))-Qdesign,6)} cubic feet per second of screening capacity above the 41.5-cubic-feet-per-second overflow check. The separate 0.70-foot dimension is the crest-to-top-of-berm clearance; at that clearance the 30.00-foot check would be {d(Cw*Decimal('30')*(Hclear**Decimal('1.5')),6)} cubic feet per second, but it is not the WSEL-to-crest head. Do not reduce the length below 30.00 feet unless the sealed calculation uses a demonstrably more appropriate coefficient and still provides the complete downstream erosion and containment design.','FFF2CC')
add_para(doc,'The revised detail shall show: broad-crested crest length and flow-direction width; crest, toe, and adjacent berm elevations; dimensioned 1.29-foot total freeboard, 0.70-foot crest-to-berm clearance, and 0.59-foot crest-above-WSEL clearance; concrete block or other approved overflow surface over a filter/geotextile system; apron length and width; rip-rap gradation and thickness; side-key/edge treatment; downstream grade to the swale; and a section/callout to the receiving open swale in Common-Area Parcel “E.” The design should retain the 12-inch D50 rip-rap only if the sealed erosion calculation supports it; otherwise revise the gradation and section.')

add_heading(doc,'5. What the revised C-9 and basin notes must say',1)
add_heading(doc,'5.1 Spillway detail — required plan language',2)
for text in [
    '“Emergency spillway: broad-crested overflow weir on east berm; crest elevation = 2,858.50 feet NAVD 88; effective crest length = 30.00 feet minimum; crest width in direction of flow and finished crest surface per detail.”',
    '“Design overflow check: Q = Cw L H^(3/2); Qdesign = 41.5 cubic feet per second; H = 0.59 feet from 100-year WSEL 2,857.91 feet NAVD 88 to spillway crest 2,858.50 feet NAVD 88; sealed calculation to identify adopted Cw and confirm capacity ≥ 41.5 cubic feet per second.”',
    '“Freeboard: 100-year WSEL = 2,857.91 feet NAVD 88; spillway crest = 2,858.50 feet NAVD 88; crest-to-WSEL = 0.59 feet; top of berm = 2,859.20 feet NAVD 88; crest-to-top-of-berm = 0.70 feet; total WSEL-to-top-of-berm = 1.29 feet.”',
    '“Overflow surface and erosion protection: articulate concrete block or approved equivalent over filter geotextile; downstream grouted rip-rap apron, minimum 30.00 feet wide at the weir and 20.00 feet long unless the signed erosion calculation requires larger dimensions; D50 = 12 inches minimum only where verified by calculation; extend to the receiving grade and key/contain both edges. The revised plan detail shall supersede the as-drawn 15.00-foot by 20.00-foot apron.”',
    '“Overflow route: east berm apron → open swale in Common-Area Parcel ‘E’ → Windmill Lane gutter line. Provide continuous positive grade, no discharge toward adjacent lots, and show the swale tie-in and section.”']:
    add_bullet(doc,text)

add_heading(doc,'5.2 Basin notes — required plan language',2)
for text in [
    '“Required Phase 3 detention allocation = 6.4 acre-feet, per Master Drainage Study — Desert Sage Ranch (140 acres), Revision 1 dated February 2022, Table 4-1, accepted by the Clark County Regional Flood Control District by letter dated 02/28/2022.”',
    f'“Provided storage to 100-year WSEL = {d(Vwsel,6)} acre-feet by average-end-area computation from basin bottom elevation 2,851.00 feet NAVD 88 to WSEL 2,857.91 feet NAVD 88; required allocation = 6.4 acre-feet.”',
    '“Governing design storms: 100-year, 6-hour storm with rainfall depth 2.38 inches for peak flow/storm-drain sizing; 100-year, 24-hour storm with rainfall depth 3.18 inches for detention storage.”',
    '“100-year WSEL = 2,857.91 feet NAVD 88; top of berm = 2,859.20 feet NAVD 88; total freeboard = 1.29 feet; emergency spillway crest = 2,858.50 feet NAVD 88; crest is 0.59 feet above the 100-year WSEL and 0.70 feet below the top of berm.”',
    '“Common-Area Parcel ‘E’ and basin appurtenances shall be owned, inspected, maintained, and kept clear by the Desert Sage Ranch Community Association. Inspect the spillway, apron, swale, outlet control, trash rack, and basin after each design event and remove sediment/debris before the next storm season.”',
    '“Emergency spillway overflow is a secondary, uncontrolled safety path and is separate from the controlled 30-inch RCP outlet to the southwest shared outfall. Overflow leaves the east berm through the protected apron and continues in the open swale to the Windmill Lane gutter line.”']:
    add_bullet(doc,text)

add_heading(doc,'6. Master-study amendment determination',1)
add_para(doc,'No amendment to the accepted master study is triggered by the recommended C-9 revision. The reason is substantive, not procedural: the revision corrects the phase-level emergency overflow detail while retaining every accepted planning control identified in the District acceptance record—Phase 3 tributary area 40.0 acres, 42% impervious cover, 6.4 acre-feet allocated storage, the accepted hydrologic/routing basis, basin location in Common-Area Parcel “E,” and the shared outfall allowance of Q100 ≤ 78 cubic feet per second for the full 140-acre subdivision.')
add_para(doc,'The amendment boundary is clear. Stop and obtain formal CCRFCD amendment/re-review before construction if the revised design changes the 6.4 acre-feet allocation, tributary area or impervious-cover assumptions, design-storm methodology, storage-indication inputs, accepted basin location, phase boundary, or shared outfall cap/arrangement. That is the direct rule in the acceptance letter and Master Drainage Study Sections 4.4 and 7.3. A larger or better-detailed emergency spillway serving the same accepted basin does not by itself change those items.')

add_heading(doc,'7. Overflow destination and interface controls',1)
add_para(doc,'The controlled normal drainage path is the west-end outlet control structure, through the 30-inch RCP, to the existing shared outfall stub at the southwest corner of the parent parcel. The emergency path is different: it leaves the east berm, crosses the downstream apron, enters the open swale within Common-Area Parcel “E,” and exits at the Windmill Lane gutter line. The current C-9 narrative says this destination, but the sheet does not yet demonstrate it with a continuous profile, swale section, capacity check, or no-impact tie-in. Record: DSR_Ph3_Improvement_Plans_C1-C9.pdf, C-6/C-9.')
add_para(doc,'The revised C-9/C-6 package should show the overflow line graphically and call out the Windmill Lane gutter tie. It should also state that the emergency spillway is not a substitute for the controlled outlet and that no overflow may be directed toward lots, the Phase 2 temporary access stub, or the north boundary. The Phase 2 record drawings and the 03/17/2025 County letter establish prior-phase interfaces but do not accept the Phase 3 spillway; the Phase 3 revision remains subject to County review under IP-26-100288.')

add_heading(doc,'8. Sign-off recommendation',1)
add_callout(doc,'Recommended signature disposition','Return the following single response to Dale Yeoman on G-4: “Not resolved on the first submittal. C-9 will be revised to add the sealed emergency-spillway sizing calculation, dimensioned freeboard, a complete spillway/apron longitudinal and transverse section, erosion protection, and the overflow route to the Windmill Lane gutter line. The revision preserves the accepted Phase 3 6.4-acre-foot detention allocation and does not require an amendment to the accepted Master Drainage Study.”','E2F0D9')
add_para(doc,'This disposition is consistent with the 10/09/2026 County comment letter, the accepted 02/28/2022 District letter, the accepted master study, the Phase 3 hydrology and HGL worksheets, the QA/QC cross-reference record, and the Phase 2 as-built/acceptance records. It gives the drainage lead one clear assignment: revise the spillway detail and supporting calculation before the 11/30/2026 resubmittal target shown in the Phase 3 resubmittal tracker.')

# signature
p=doc.add_paragraph(); p.paragraph_format.space_before=Pt(18); p.paragraph_format.space_after=Pt(2)
p.add_run('Prepared for signature by:').bold=True
p=doc.add_paragraph(); p.paragraph_format.space_after=Pt(0); p.add_run('\n')
p.add_run('______________________________________________').font.size=Pt(10)
p=doc.add_paragraph('Callaway Land Partners — Authorized Signatory'); p.paragraph_format.space_after=Pt(0)
p=doc.add_paragraph('Date: _________________________________________'); p.paragraph_format.space_after=Pt(0)

# appendix source notes
add_heading(doc,'Appendix A — calculation record',1)
add_para(doc,'The following values are carried with their source records so the resubmittal response can be audited:')
calc=[
('2,851.00 feet NAVD 88','C-9 basin bottom; DSR_Ph3_Improvement_Plans_C1-C9.pdf, C-9.'),
('2,857.91 feet NAVD 88','100-year WSEL/tailwater; DSR_Ph3_Improvement_Plans_C1-C9.pdf, C-9; DSR_Master_Drainage_Study.pdf, Appendix D; DSR_Ph3_StormDrain_HGL.xlsx, Inputs/HGL Summary.'),
('2,858.50 feet NAVD 88','Spillway crest; DSR_Ph3_Improvement_Plans_C1-C9.pdf, C-6/C-9.'),
('2,859.20 feet NAVD 88','Top of berm; DSR_Ph3_Improvement_Plans_C1-C9.pdf, C-6/C-9; DSR_Master_Drainage_Study.pdf, Appendix D.'),
('6.4 acre-feet','Accepted Phase 3 allocation; DSR_Master_Drainage_Study.pdf, Table 4-1; FCD_MDS_Acceptance_Letter.pdf.'),
('88.4 cubic feet per second','Timing-adjusted Phase 3 basin inflow; DSR_Ph3_Hydrology_Worksheet.xlsx, Peak Flows, cell B13; DSR_Master_Drainage_Study.pdf, Appendix C.'),
('41.5 cubic feet per second','Emergency-spillway routing check at crest; DSR_Master_Drainage_Study.pdf, Appendix D, D-2.'),
('20.00 feet','As-drawn weir length; DSR_Ph3_Improvement_Plans_C1-C9.pdf, C-9.'),
('15.00 feet by 20.00 feet; D50 = 12 inches','As-drawn downstream apron; DSR_Ph3_Improvement_Plans_C1-C9.pdf, C-9.'),
('Q100 ≤ 78 cubic feet per second','Accepted full-site shared-outfall cap; DSR_Master_Drainage_Study.pdf, Section 5; FCD_MDS_Acceptance_Letter.pdf.'),
('8.1 acre-feet (preliminary)','DSR_Ph3_Detention_Calc_prelim.xlsx, dated 09/25/2026; preliminary/internal workbook, not controlling and conflicts with accepted 6.4-acre-foot allocation.')]
t=doc.add_table(rows=1, cols=2); t.alignment=WD_TABLE_ALIGNMENT.CENTER; t.autofit=False; set_col_widths(t,[2.0,4.7])
for j,h in enumerate(['Value / unit','Record source']): set_cell_text(t.rows[0].cells[j],h,bold=True,color=(255,255,255),size=8.5); shade(t.rows[0].cells[j],'1F4E79')
set_repeat_header(t.rows[0])
for a,b in calc:
    cells=t.add_row().cells; set_cell_text(cells[0],a,bold=True,size=8.2); set_cell_text(cells[1],b,size=8.2); shade(cells[0],'EAF2F8')

# core properties
for p in doc.paragraphs:
    for r in p.runs:
        if r.font.name is None: r.font.name='Arial'
# metadata
doc.core_properties.title='Memo to Callaway — Emergency Spillway / C-9 — 2026-10-31'
doc.core_properties.subject='Disposition of Dale comment G-4 and master drainage study amendment determination'
doc.core_properties.author='Sundial Engineering & Survey'
doc.core_properties.keywords='Desert Sage Ranch; Phase 3; C-9; emergency spillway; G-4; drainage'
doc.save(out)
print(out)
print('storage',Vwsel,'spillway cap',Qcap,'Q24',Q24,'Lreq',Lreq,'Hreq',Hreq)
