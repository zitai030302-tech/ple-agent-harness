from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.section import WD_SECTION
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_LINE_SPACING

OUT = '/filesystem/Halbray_Backfeed_Reply.docx'

def set_cell_shading(cell, fill):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = tcPr.find(qn('w:shd'))
    if shd is None:
        shd = OxmlElement('w:shd')
        tcPr.append(shd)
    shd.set(qn('w:fill'), fill)

def set_cell_border(cell, **kwargs):
    tc = cell._tc
    tcPr = tc.get_or_add_tcPr()
    tcBorders = tcPr.first_child_found_in('w:tcBorders')
    if tcBorders is None:
        tcBorders = OxmlElement('w:tcBorders')
        tcPr.append(tcBorders)
    for edge in ('top', 'left', 'bottom', 'right', 'insideH', 'insideV'):
        if edge in kwargs:
            tag = 'w:{}'.format(edge)
            element = tcBorders.find(qn(tag))
            if element is None:
                element = OxmlElement(tag)
                tcBorders.append(element)
            for key in ['val', 'sz', 'space', 'color']:
                if key in kwargs[edge]:
                    element.set(qn('w:{}'.format(key)), str(kwargs[edge][key]))

def set_cell_margins(cell, top=90, start=110, bottom=90, end=110):
    tc = cell._tc
    tcPr = tc.get_or_add_tcPr()
    tcMar = tcPr.first_child_found_in('w:tcMar')
    if tcMar is None:
        tcMar = OxmlElement('w:tcMar')
        tcPr.append(tcMar)
    for m, v in [('top', top), ('start', start), ('bottom', bottom), ('end', end)]:
        node = tcMar.find(qn('w:'+m))
        if node is None:
            node = OxmlElement('w:'+m)
            tcMar.append(node)
        node.set(qn('w:w'), str(v))
        node.set(qn('w:type'), 'dxa')

def set_repeat_table_header(row):
    trPr = row._tr.get_or_add_trPr()
    tblHeader = OxmlElement('w:tblHeader')
    tblHeader.set(qn('w:val'), 'true')
    trPr.append(tblHeader)

def add_bottom_border(paragraph, color='1F4E79', size='14'):
    p = paragraph._p
    pPr = p.get_or_add_pPr()
    pBdr = pPr.find(qn('w:pBdr'))
    if pBdr is None:
        pBdr = OxmlElement('w:pBdr')
        pPr.append(pBdr)
    bottom = OxmlElement('w:bottom')
    bottom.set(qn('w:val'), 'single')
    bottom.set(qn('w:sz'), size)
    bottom.set(qn('w:space'), '1')
    bottom.set(qn('w:color'), color)
    pBdr.append(bottom)

def add_run(p, text, bold=False, italic=False, color=None, size=None):
    r = p.add_run(text)
    r.bold = bold
    r.italic = italic
    if color:
        r.font.color.rgb = RGBColor(*color)
    if size:
        r.font.size = Pt(size)
    return r

def set_paragraph_spacing(p, before=0, after=6, line=1.08):
    fmt = p.paragraph_format
    fmt.space_before = Pt(before)
    fmt.space_after = Pt(after)
    fmt.line_spacing = line

def add_bullet(doc, text, level=0, after=4):
    p = doc.add_paragraph(style='List Bullet' if level == 0 else 'List Bullet 2')
    p.paragraph_format.left_indent = Inches(0.25 + 0.22*level)
    p.paragraph_format.first_line_indent = Inches(-0.14)
    set_paragraph_spacing(p, after=after, line=1.05)
    p.add_run(text)
    return p

def add_numbered_item(doc, number, title, body, after=6):
    p = doc.add_paragraph()
    p.paragraph_format.left_indent = Inches(0.27)
    p.paragraph_format.first_line_indent = Inches(-0.27)
    set_paragraph_spacing(p, after=after, line=1.06)
    add_run(p, f'{number}. ', bold=True, color=(31,78,121))
    add_run(p, title, bold=True)
    add_run(p, ' ' + body)
    return p

# Document setup
doc = Document()
section = doc.sections[0]
section.top_margin = Inches(0.62)
section.bottom_margin = Inches(0.62)
section.left_margin = Inches(0.78)
section.right_margin = Inches(0.78)
section.header_distance = Inches(0.3)
section.footer_distance = Inches(0.3)

styles = doc.styles
styles['Normal'].font.name = 'Aptos'
styles['Normal']._element.rPr.rFonts.set(qn('w:eastAsia'), 'Aptos')
styles['Normal'].font.size = Pt(10.25)
styles['Normal'].font.color.rgb = RGBColor(31, 31, 31)
styles['Normal'].paragraph_format.space_after = Pt(6)
styles['Normal'].paragraph_format.line_spacing = 1.08

for style_name in ['List Bullet', 'List Bullet 2']:
    st = styles[style_name]
    st.font.name = 'Aptos'
    st._element.rPr.rFonts.set(qn('w:eastAsia'), 'Aptos')
    st.font.size = Pt(10.0)

# Header
header = section.header
hp = header.paragraphs[0]
hp.alignment = WD_ALIGN_PARAGRAPH.LEFT
set_paragraph_spacing(hp, after=2, line=1.0)
add_run(hp, 'ALLENIOM UTILITIES', bold=True, color=(31,78,121), size=15)
add_run(hp, '  |  DER PROGRAM OFFICE', bold=True, color=(89,89,89), size=9.5)
add_bottom_border(hp, color='1F4E79', size='14')

hp2 = header.add_paragraph()
set_paragraph_spacing(hp2, before=2, after=0, line=1.0)
add_run(hp2, '4200 Veldmere Boulevard  ·  Halston, Alleron 01HA  ·  (612) 555-0100  ·  der.program@alleniom.com', color=(89,89,89), size=8.2)

# Footer
footer = section.footer
fp = footer.paragraphs[0]
fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
set_paragraph_spacing(fp, after=0, line=1.0)
add_run(fp, 'Halbray Field Solar Site 3  ·  PXA-2024-0002  ·  Pre-PTO backfeed response', color=(100,100,100), size=8)

# Date and addressee
p = doc.add_paragraph()
set_paragraph_spacing(p, before=10, after=12, line=1.0)
add_run(p, 'July 14, 2025', size=10.5)

p = doc.add_paragraph()
set_paragraph_spacing(p, after=0, line=1.0)
add_run(p, 'Imogen Strathe', bold=True)
p = doc.add_paragraph()
set_paragraph_spacing(p, after=0, line=1.0)
add_run(p, 'Project Manager')
p = doc.add_paragraph()
set_paragraph_spacing(p, after=0, line=1.0)
add_run(p, 'Halbray Community Solar LP')
p = doc.add_paragraph()
set_paragraph_spacing(p, after=0, line=1.0)
add_run(p, '6120 Halbray Road')
p = doc.add_paragraph()
set_paragraph_spacing(p, after=12, line=1.0)
add_run(p, 'Kelloway Township, Alleron 07KT')

p = doc.add_paragraph()
set_paragraph_spacing(p, before=2, after=10, line=1.0)
add_run(p, 'Re: ', bold=True, color=(31,78,121))
add_run(p, 'Pre-PTO backfeed request — Halbray Field Solar Site 3 (PXA-2024-0002), feeder ALN-159', bold=True)

p = doc.add_paragraph()
set_paragraph_spacing(p, after=8, line=1.08)
add_run(p, 'Dear Ms. Strathe:')

p = doc.add_paragraph()
set_paragraph_spacing(p, after=8, line=1.08)
p.add_run('We received your July 9 request to energize Halbray Field Solar Site 3’s 2,500 kVA step-up transformer and 800 V ac collection system from feeder ALN-159 on July 29, 2025, so your contractor can perform inverter pre-start checks on utility power, with the inverters disabled.')

# Decision callout
callout = doc.add_table(rows=1, cols=1)
callout.alignment = WD_TABLE_ALIGNMENT.CENTER
callout.autofit = False
callout.columns[0].width = Inches(6.65)
cell = callout.cell(0,0)
set_cell_shading(cell, 'EAF2F8')
set_cell_margins(cell, top=130, start=160, bottom=130, end=160)
set_cell_border(cell, left={'val':'single','sz':'18','color':'1F4E79'}, top={'val':'single','sz':'4','color':'B4C7E7'}, bottom={'val':'single','sz':'4','color':'B4C7E7'}, right={'val':'single','sz':'4','color':'B4C7E7'})
cp = cell.paragraphs[0]
set_paragraph_spacing(cp, after=3, line=1.02)
add_run(cp, 'Decision as of July 14, 2025: ', bold=True, color=(31,78,121), size=10.5)
add_run(cp, 'No—not on the record as it stands today. We cannot authorize or confirm the July 29 backfeed yet. July 29 can remain the requested target only if, before the switching window, Kelloway Township has issued final approval under EP-25-0418 and Distribution Operations has approved its switching order.', size=10.2)

p = doc.add_paragraph()
set_paragraph_spacing(p, before=10, after=5, line=1.0)
add_run(p, 'Basis for that answer', bold=True, color=(31,78,121), size=11.5)

add_bullet(doc, 'The executed ISA (ISA-Halbray-Field-Site-3, dated November 18, 2024) permits the Company to energize the customer facilities from the feeder for construction and commissioning power before PTO. It requires the generating facility to remain disabled and not operate in parallel; Distribution Operations performs the switching under its own switching order.')
add_bullet(doc, 'Electrical Permit EP-25-0418 covers the PV system, ac collection system, 2,500 kVA step-up transformer, and 13.2 kV interconnection. The permit expressly states: “No permitted work shall be energized before final approval.”')
add_bullet(doc, 'The commissioning checklist, current as of July 14, records the Kelloway Township final electrical inspection as booked for July 24. It does not record that the inspection has occurred or that the Township has issued final approval. Construction completion reported for July 3 is not a substitute for that approval.')

p = doc.add_paragraph()
set_paragraph_spacing(p, before=8, after=5, line=1.0)
add_run(p, 'What must be settled before July 29', bold=True, color=(31,78,121), size=11.5)

add_numbered_item(doc, 1, 'Obtain Kelloway Township’s final approval.', 'Tamsworth Electrical Constructors Inc., the permit holder, must complete the final inspection under EP-25-0418, and Kelloway Township’s Building Department must issue final approval. Halbray should send the written approval or final-approval certificate to the DER Program Office/Commissioning as soon as it is issued. Without that approval, the permitted transformer and collection-system work cannot be energized on July 29.')
add_numbered_item(doc, 2, 'Complete the utility switching authorization.', 'Distribution Operations must schedule and approve its switching order for the ALN-159 backfeed. The ISA places this switching decision with Distribution Operations; a customer request by itself does not authorize a field close. Halbray and Tamsworth must be ready to follow that order and provide the qualified site representative and access requested by the switching crew.')
add_numbered_item(doc, 3, 'Maintain the no-parallel operating condition.', 'Halbray and its contractor must keep all inverter skids disabled throughout the backfeed. No inverter may be placed in service, and no parallel operation may begin, unless and until Alleniom issues separate written Permission to Operate.')

p = doc.add_paragraph()
p.paragraph_format.keep_with_next = True
set_paragraph_spacing(p, before=8, after=5, line=1.0)
add_run(p, 'Items already recorded and items that remain PTO-only', bold=True, color=(31,78,121), size=11.5)

p = doc.add_paragraph()
p.paragraph_format.keep_together = True
set_paragraph_spacing(p, after=5, line=1.08)
p.add_run('The current commissioning record does not identify an outstanding customer technical deficiency in the utility equipment needed for the requested non-parallel backfeed: the utility RTU and end-to-end test are recorded as accepted by SCADA/EMS Engineering on July 2; POI recloser site acceptance is recorded as accepted by Distribution Protection Engineering on July 7; revenue meter RM-0002 was set on July 8; and the installed NG-XT-225 and NG-XT-125 inverter models are located in the current CEL-2025-Q2.')

p = doc.add_paragraph()
set_paragraph_spacing(p, after=6, line=1.08)
p.add_run('The witness-test determination and SOC confirmation of live telemetry are listed for the Permission-to-Operate request. They remain prerequisites to PTO under ENG-PRC-014 and TCS-02 §5, but they do not convert this pre-PTO, no-parallel backfeed into PTO and do not authorize inverter operation. The recloser settings and protection-coordination study remain with Distribution Protection Engineering; switching remains with Distribution Operations; queue administration remains with Interconnection Studies; and the system impact study and its conditions remain with Interconnection Studies. Those separate workstreams are not being treated as the present AHJ blocker in this reply.')

p = doc.add_paragraph()
set_paragraph_spacing(p, before=8, after=8, line=1.08)
p.add_run('Accordingly, please treat July 29 as unconfirmed until the written Kelloway Township final approval is on file and Distribution Operations confirms its switching order. Once those conditions are satisfied, we will provide written confirmation of the authorized backfeed date and operating instructions. Until then, please do not direct anyone to energize the site.')

p = doc.add_paragraph()
set_paragraph_spacing(p, after=2, line=1.0)
add_run(p, 'Sincerely,')

p = doc.add_paragraph()
set_paragraph_spacing(p, before=12, after=0, line=1.0)
add_run(p, '/s/ S. Rennick', bold=True)
p = doc.add_paragraph()
set_paragraph_spacing(p, after=0, line=1.0)
add_run(p, 'S. Rennick')
p = doc.add_paragraph()
set_paragraph_spacing(p, after=0, line=1.0)
add_run(p, 'Commissioning, DER Program Office')
p = doc.add_paragraph()
set_paragraph_spacing(p, after=0, line=1.0)
add_run(p, 'Alleniom Utilities')

# Small record note
p = doc.add_paragraph()
set_paragraph_spacing(p, before=12, after=0, line=1.0)
add_run(p, 'Record basis: documents available to the DER Program Office as of July 14, 2025.', italic=True, color=(100,100,100), size=8.2)

# Set core properties
doc.core_properties.title = 'Pre-PTO Backfeed Reply — Halbray Field Solar Site 3'
doc.core_properties.subject = 'Response to July 9, 2025 request for July 29, 2025 pre-PTO backfeed'
doc.core_properties.author = 'Alleniom Utilities — DER Program Office'
doc.core_properties.keywords = 'Halbray, PXA-2024-0002, ALN-159, pre-PTO backfeed, EP-25-0418'

doc.save(OUT)
print(OUT)
