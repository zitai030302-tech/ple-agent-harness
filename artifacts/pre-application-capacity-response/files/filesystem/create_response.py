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

OUT = '/filesystem/ALN-108_PreApplication_Response.docx'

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

def set_cell_margins(cell, top=80, start=100, bottom=80, end=100):
    tc = cell._tc
    tcPr = tc.get_or_add_tcPr()
    tcMar = tcPr.first_child_found_in('w:tcMar')
    if tcMar is None:
        tcMar = OxmlElement('w:tcMar')
        tcPr.append(tcMar)
    for m, v in [('top', top), ('start', start), ('bottom', bottom), ('end', end)]:
        node = tcMar.find(qn('w:' + m))
        if node is None:
            node = OxmlElement('w:' + m)
            tcMar.append(node)
        node.set(qn('w:w'), str(v))
        node.set(qn('w:type'), 'dxa')

def set_repeat_table_header(row):
    trPr = row._tr.get_or_add_trPr()
    tblHeader = OxmlElement('w:tblHeader')
    tblHeader.set(qn('w:val'), 'true')
    trPr.append(tblHeader)

def set_col_widths(table, widths):
    for row in table.rows:
        for idx, width in enumerate(widths):
            row.cells[idx].width = Inches(width)

def format_table(table, header=True, font_size=9):
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.style = 'Table Grid'
    for ri, row in enumerate(table.rows):
        if ri == 0 and header:
            set_repeat_table_header(row)
        for cell in row.cells:
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            set_cell_margins(cell)
            if ri == 0 and header:
                set_cell_shading(cell, 'D9EAF7')
            for p in cell.paragraphs:
                p.paragraph_format.space_after = Pt(0)
                p.paragraph_format.space_before = Pt(0)
                p.paragraph_format.line_spacing = 1.0
                for r in p.runs:
                    r.font.name = 'Arial'
                    r.font.size = Pt(font_size)
                    if ri == 0 and header:
                        r.bold = True
            set_cell_border(cell, top={'val':'single','sz':'4','color':'9EADBA'}, bottom={'val':'single','sz':'4','color':'9EADBA'}, left={'val':'single','sz':'4','color':'9EADBA'}, right={'val':'single','sz':'4','color':'9EADBA'})

def add_run(p, text, bold=False, italic=False, color=None, size=None):
    r = p.add_run(text)
    r.bold = bold
    r.italic = italic
    r.font.name = 'Arial'
    if size:
        r.font.size = Pt(size)
    if color:
        r.font.color.rgb = RGBColor(*color)
    return r

def add_para(doc, text='', bold=False, italic=False, align=None, style=None, before=0, after=6, keep=False):
    p = doc.add_paragraph(style=style)
    if text:
        add_run(p, text, bold=bold, italic=italic)
    if align is not None:
        p.alignment = align
    p.paragraph_format.space_before = Pt(before)
    p.paragraph_format.space_after = Pt(after)
    p.paragraph_format.line_spacing = 1.08
    if keep:
        p.paragraph_format.keep_with_next = True
    return p

def add_bullet(doc, text, level=0, after=3):
    p = doc.add_paragraph(style='List Bullet' if level == 0 else 'List Bullet 2')
    add_run(p, text)
    p.paragraph_format.space_after = Pt(after)
    p.paragraph_format.line_spacing = 1.05
    return p

def add_number(doc, text, level=0, after=4):
    p = doc.add_paragraph(style='List Number' if level == 0 else 'List Number 2')
    add_run(p, text)
    p.paragraph_format.space_after = Pt(after)
    p.paragraph_format.line_spacing = 1.05
    return p

def add_heading(doc, text, level=1, color=(31,78,121), before=8, after=4):
    p = doc.add_paragraph()
    p.style = f'Heading {level}'
    p.paragraph_format.space_before = Pt(before)
    p.paragraph_format.space_after = Pt(after)
    p.paragraph_format.keep_with_next = True
    r = p.add_run(text)
    r.font.name = 'Arial'
    r.bold = True
    r.font.color.rgb = RGBColor(*color)
    r.font.size = Pt(14 if level == 1 else 11)
    return p

def add_label_value(doc, label, value, after=3):
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(after)
    p.paragraph_format.line_spacing = 1.05
    add_run(p, label, bold=True)
    add_run(p, value)
    return p

# Build document

doc = Document()
sec = doc.sections[0]
sec.top_margin = Inches(0.65)
sec.bottom_margin = Inches(0.65)
sec.left_margin = Inches(0.75)
sec.right_margin = Inches(0.75)
sec.header_distance = Inches(0.3)
sec.footer_distance = Inches(0.3)

# Base styles
styles = doc.styles
normal = styles['Normal']
normal.font.name = 'Arial'
normal.font.size = Pt(10)
normal.paragraph_format.space_after = Pt(6)
normal.paragraph_format.line_spacing = 1.08
for sty_name, size, color in [('Heading 1', 14, (31,78,121)), ('Heading 2', 11, (31,78,121)), ('Heading 3', 10, (31,78,121))]:
    st = styles[sty_name]
    st.font.name = 'Arial'
    st.font.size = Pt(size)
    st.font.bold = True
    st.font.color.rgb = RGBColor(*color)

# Header
header = sec.header
hp = header.paragraphs[0]
hp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
hp.paragraph_format.space_after = Pt(0)
add_run(hp, 'ALLENIOM UTILITIES', bold=True, color=(31,78,121), size=9)
hp2 = header.add_paragraph()
hp2.alignment = WD_ALIGN_PARAGRAPH.RIGHT
hp2.paragraph_format.space_after = Pt(0)
add_run(hp2, 'DER Program Office', bold=True, size=8)
add_run(hp2, '  |  4200 Veldmere Boulevard, Halston, Alleron 01HA  |  (612) 555-0100', size=8)

# Footer
footer = sec.footer
fp = footer.paragraphs[0]
fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
fp.paragraph_format.space_before = Pt(0)
add_run(fp, 'ALN-108 Pre-Application Response  |  07/14/2025  |  Confidential program record', color=(90,90,90), size=8)

# External letter
p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
p.paragraph_format.space_after = Pt(2)
add_run(p, 'PRE-APPLICATION RESPONSE', bold=True, color=(31,78,121), size=16)
p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
p.paragraph_format.space_after = Pt(12)
add_run(p, 'Feeder ALN-108  |  Elderpine Solar I  |  3 MW pure generation', italic=True, color=(70,70,70), size=10)

add_label_value(doc, 'Date: ', 'July 14, 2025')
add_label_value(doc, 'Via email: ', 'peter.ashford@northlinerenewables.com')
add_para(doc, 'Peter Ashford\nDirector of Project Development\nNorthline Renewables LLC\n1840 Ferngate Parkway, Suite 210\nHalston, Alleron 02HA', after=8)
add_label_value(doc, 'Re: ', 'Pre-Application Request — 3 MW project on Feeder ALN-108')

add_para(doc, 'Dear Mr. Ashford:', after=6)
add_para(doc, 'The DER Program Office reviewed Northline Renewables LLC’s pre-application request dated July 2, 2025, together with the published Feeder Hosting Capacity Map, the Distribution Planning interim update for Feeder ALN-108, and the DER Program queue records available as of July 14, 2025. This letter provides the requested pre-application response; it is not an interconnection approval, a study result, or a reservation of feeder capacity.', after=7)

add_heading(doc, '1. Available-capacity confirmation', level=1)
add_para(doc, 'We cannot confirm that the published 3.0 MW figure remains available for a new 3 MW pure-generation interconnection. For pre-application scoping as of July 14, 2025, Distribution Planning’s working interim available-capacity figure for Feeder ALN-108 is 0.8 MW.', after=5)

calc = doc.add_table(rows=1, cols=3)
calc.rows[0].cells[0].text = 'Capacity item'
calc.rows[0].cells[1].text = 'MW'
calc.rows[0].cells[2].text = 'Treatment'
for row in [
    ('Published HCM baseline (05/15/2024)', '3.0', 'Baseline value of record on the published map'),
    ('PXA-2024-0231 — Grantwyck Solar LLC (queued 09/18/2024)', '(1.2)', 'Post-publication active pure-generation queue entry; netted'),
    ('PXA-2025-0044 — Cindermere Renewables LLC (queued 02/06/2025)', '(1.0)', 'Post-publication active pure-generation queue entry; netted'),
    ('Working interim available capacity', '0.8', '3.0 − 1.2 − 1.0'),
]:
    cells = calc.add_row().cells
    for i, val in enumerate(row): cells[i].text = val
format_table(calc, header=True, font_size=8.5)
set_col_widths(calc, [2.55, 0.55, 3.65])
add_para(doc, 'Accordingly, the requested 3 MW project is not confirmed as fitting within the current working interim headroom. The 3.0 MW number remains the published map’s value of record until the map is republished, but it is not the figure the Program Office should use for current applicant-facing scoping on ALN-108.', after=7)

add_heading(doc, '2. Conditions, limitations, and study path', level=1)
add_bullet(doc, 'The proposed 3 MW AC export-only facility is a medium-scale DER (1 MW–5 MW). A formal application would be subject to initial screening and a system impact study under DIS-01 Rev 4 §3, Table 3-1, and the APUC-filed tariff §12.')
add_bullet(doc, 'The 0.8 MW figure is a straight-line, queue-netted planning reference. A refreshed feeder-level planning study may produce a different result after updated load, existing-DER, thermal, voltage, and protection screens. The current record does not identify a project-specific upgrade, but a formal study may identify upgrades or operating conditions.')
add_bullet(doc, 'Because this is an export-capable pure-generation project, the applicable review will address the utility-owned point-of-interconnection recloser and coordination requirements under DPS-07 Rev 2 §4.2 and §5. At or above 500 kW, utility-owned RTU/SCADA telemetry is required and live telemetry is a condition of Permission to Operate under TCS-02 §§2 and 5.')
add_bullet(doc, 'Northline’s request is for a 3 MW nameplate project. No lower controlled-capacity limit is recognized by this response. If Northline later proposes to have the project reviewed at a controlled operating limit below nameplate, DIS-01 Rev 4 §3.6 requires the specified UL 1741/UL 3141 PCS certification and an approved Control Narrative; a SCADA-compatible controller statement alone does not establish that recognition.')

add_heading(doc, '3. Pre-application dialogue and next steps', level=1)
add_para(doc, 'The Program Office is prepared to arrange a pre-application dialogue with Distribution Planning and the DER Program Office. Please reply to der.program@alleniom.com with Northline’s preferred contact(s) and several proposed meeting windows. To make the discussion useful, please include any available preliminary site location, proposed POI, one-line diagram, and inverter/PCS and plant-controller information; these materials will support discussion only and do not replace the formal application requirements.', after=6)
add_para(doc, 'The Program Office will also request that Distribution Planning prioritize a refreshed feeder-level study of ALN-108 for the next Hosting Capacity Map refresh under the published prioritization criteria. Until a refreshed study or map republication changes the working position, Northline should use 0.8 MW—not 3.0 MW—as the interim scoping figure.', after=7)

add_heading(doc, 'Conclusion', level=1)
add_para(doc, 'The call is therefore: the Program Office will not provide the requested confirmation that 3.0 MW is currently available on Feeder ALN-108. It will provide written confirmation of 0.8 MW as the working interim available-capacity figure as of July 14, 2025, subject to the limitations above and to the formal interconnection process.', after=9)

add_para(doc, 'Sincerely,', after=10)
add_para(doc, 'June Halloway\nDistribution Planning Engineer\nAlleniom Utilities — Distribution Planning\nOn behalf of the DER Program Office\njune.halloway@alleniom.com  |  (612) 555-0105', after=0)

# Internal record page
p = doc.add_paragraph()
p.add_run().add_break(WD_BREAK.PAGE)

p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
p.paragraph_format.space_after = Pt(2)
add_run(p, 'INTERNAL CASE RECORD', bold=True, color=(157, 45, 45), size=15)
p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
p.paragraph_format.space_after = Pt(10)
add_run(p, 'Determination, basis, follow-up, and case closure — not part of the external letter', italic=True, color=(90,90,90), size=9)

meta = doc.add_table(rows=1, cols=2)
meta.rows[0].cells[0].text = 'Record field'
meta.rows[0].cells[1].text = 'Entry'
meta_rows = [
    ('Case tracking', 'OpenProject DER Program Backlog Review — work package #44'),
    ('Case subject', 'Respond to the Feeder ALN-108 pre-application request'),
    ('Request received', '07/02/2025'),
    ('Determination / response date', '07/14/2025'),
    ('Requester', 'Northline Renewables LLC; Peter Ashford'),
    ('Project / feeder', 'Elderpine Solar I; Feeder ALN-108; Elderpine substation; 13.2 kV'),
    ('Requested configuration', '3 MW AC, pure generation, front-of-the-meter, export-only'),
    ('Case disposition', 'Closed after response issued; follow-up actions logged'),
]
for row in meta_rows:
    cells = meta.add_row().cells
    cells[0].text, cells[1].text = row
format_table(meta, header=True, font_size=8.5)
set_col_widths(meta, [1.75, 5.0])

add_heading(doc, 'Call / disposition', level=1, color=(157,45,45))
add_para(doc, 'Do not confirm 3.0 MW as currently available. Issue the external response carrying 0.8 MW as the working interim available-capacity figure as of 07/14/2025, expressly stating that the figure is not a binding reservation or final interconnection determination. The case is complete for purposes of the requested written response and is closed after the follow-up was logged.', after=7)

add_heading(doc, 'Determinations and supporting basis', level=1)

# Determination 1
add_heading(doc, '1. What the requester asked for', level=2, before=6)
add_para(doc, 'Determination: Northline seeks written confirmation for a 3 MW pure-generation, front-of-the-meter, export-only photovoltaic project on ALN-108, plus conditions and a pre-application dialogue. The request treats the 05/15/2024 map’s 3.0 MW figure as current.', after=4)
add_para(doc, 'Basis: 2025-07-02_PreApp_Request_ALN-108.pdf, pp. 1–3, including the request details, statement of request, and requested response items 1–3.', after=6)

# Determination 2
add_heading(doc, '2. What the published map says, and how it is to be treated', level=2, before=6)
add_para(doc, 'Determination: The published HCM value for ALN-108 is 3.0 MW, Elderpine, 13.2 kV, pure generation, last planning study 04/2024, published 05/15/2024. That number remains the map’s published value of record until republication, but it is not the current working figure for applicant correspondence.', after=4)
add_para(doc, 'Basis: Planning/Hosting_Capacity_Map_Export_2024-05-15.xlsx, Title Block and Feeder Capacity tabs; and 2024-10-15_ALN-108_Planning_Study.docx §§2, 4, and 5, which distinguish the map value of record from the interim figure used for pre-application correspondence.', after=6)

# Determination 3
add_heading(doc, '3. Current working interim figure', level=2, before=6)
add_para(doc, 'Determination: The figure to carry in the response is 0.8 MW as of 07/14/2025.', after=4)

calc2 = doc.add_table(rows=1, cols=4)
for i, h in enumerate(['Record item', 'Queue date', 'Filed capacity', 'Effect on calculation']): calc2.rows[0].cells[i].text = h
calc_rows = [
    ('Published HCM baseline', '05/15/2024', '3.0 MW', 'Starting point'),
    ('PXA-2024-0231 — Grantwyck Solar LLC; system impact study', '09/18/2024', '1.2 MW', 'Post-publication; subtract'),
    ('PXA-2025-0044 — Cindermere Renewables LLC; technical screening', '02/06/2025', '1.0 MW', 'Post-publication; subtract'),
    ('Working interim available capacity', '07/14/2025', '0.8 MW', '3.0 − 1.2 − 1.0'),
]
for row in calc_rows:
    cells = calc2.add_row().cells
    for i, val in enumerate(row): cells[i].text = val
format_table(calc2, header=True, font_size=8)
set_col_widths(calc2, [2.45, 1.0, 1.0, 2.3])
add_para(doc, 'Basis: Queue/2025-07-14_Active_Queue_Report.xlsx, Active Queue tab, as-of 07/14/2025. The report lists four ALN-108 applications: Ravenford 1.1 MW (queued 11/20/2023), Fenwyn 0.69 MW (04/03/2024), Grantwyck 1.2 MW (09/18/2024), and Cindermere 1.0 MW (02/06/2025). The latter two are after the 05/15/2024 map publication and total 2.2 MW. The report notes that capacity is shown as filed. The 2024-10-15 planning memo establishes post-publication straight-line netting and directs that subsequent queue activity be reflected in the interim figure.', after=5)
add_para(doc, 'The two pre-publication ALN-108 queue rows were not separately subtracted because the published 3.0 MW baseline and the 2024 planning memo’s methodology already treat the published figure as the baseline against which post-publication activity is netted. No ALN-108 application appears in the 07/14/2025 on-hold queue export. The existing-DER register extract was checked but is not feeder-indexed and therefore was not used to create a separate feeder-capacity deduction; the feeder-specific planning memo remains the controlling basis for this interim calculation.', after=6)

# Determination 4
add_heading(doc, '4. Whether 3 MW can be confirmed', level=2, before=6)
add_para(doc, 'Determination: No. A 3 MW project is 2.2 MW above the current 0.8 MW working interim figure and cannot be confirmed as fitting within current headroom. The response does not reject a future formal application; it declines to provide the requested 3.0 MW confirmation and directs the requester to the formal study path.', after=4)
add_para(doc, 'Basis: 0.8 MW calculation above; 2024-10-15 planning memo §§1, 4, and 5; APUC tariff §12.3 (complete application and queue position), §12.7 (queue-order processing); DIS-01 Rev 4 §3 and Table 3-1 (1 MW–5 MW medium-scale and system impact study).', after=6)

# Determination 5
add_heading(doc, '5. Conditions and limitations to state', level=2, before=6)
add_para(doc, 'Determination: State that the 0.8 MW figure is a working interim planning reference, not a final feeder study, capacity reservation, or interconnection approval; no specific upgrade is identified in the current record; and formal study may identify thermal, voltage, protection, anti-islanding, POI-recloser, or telemetry requirements. State the medium-scale study path and the applicable export-protection and telemetry conditions.', after=4)
add_para(doc, 'Basis: 2024-10-15 planning memo §§1, 4, and 5; DIS-01 Rev 4 §3, §3.6, §5 Table 5-1, and §6; DPS-07 Rev 2 §4.2 and §5; TCS-02 §§2 and 5. The request identifies a 3 MW AC nameplate and a SCADA-compatible controller, but no §3.6 controlled-capacity certification and Control Narrative were provided or recognized.', after=6)

# Determination 6
add_heading(doc, '6. Follow-up required and case closure', level=2, before=6)
add_para(doc, 'Follow-up logged in case tracking:', after=3)
add_bullet(doc, 'Distribution Planning / June Halloway: request and track a priority refreshed feeder-level study for ALN-108 for the next HCM refresh, using the published criteria of application date, requested capacity relative to headroom, and pure-generation category.')
add_bullet(doc, 'DER Program Office / Distribution Planning: coordinate a pre-application dialogue with Northline and request preliminary site, POI, one-line, and inverter/PCS/controller information for discussion.')
add_bullet(doc, 'Case record: preserve this response in the Program Office correspondence folder and retain the determination and calculation with work package #44. Follow-up does not change the response’s 0.8 MW interim figure unless a refreshed study, queue change, or map republication changes it.')
add_para(doc, 'Basis: Northline request item 3; 2024-10-15 planning memo §5; Hosting Capacity Map Title Block refresh commitment and prioritization criteria; 2025-07-01 Regulatory Affairs Tasking Memo §3.7; and the 06/27/2025 backlog-review directive’s requirement that each disposition be recorded with its supporting basis.', after=5)
add_para(doc, 'Case-tracking action completed: a determination/follow-up comment was added to OpenProject work package #44, then the work package was set to Closed at 100% complete on 07/14/2025.', bold=True, after=6)

add_heading(doc, 'Records relied upon', level=1, before=8)
records = [
    '2025-07-02_PreApp_Request_ALN-108.pdf.',
    'Planning/Hosting_Capacity_Map_Export_2024-05-15.xlsx.',
    '2024-10-15_ALN-108_Planning_Study.docx (PLN-ALN-108-2024-10).',
    'Queue/2025-07-14_Active_Queue_Report.xlsx; Queue/2025-07-14_On_Hold_Queue_Report.xlsx.',
    'Screening/Existing_DER_Register_Extract.xlsx (checked for current DER record; not feeder-indexed).',
    'Standards: DIS-01 Rev 4; DPS-07 Rev 2; TCS-02 Rev 1; APUC tariff §12.',
    'Correspondence/2025-07-01_RegAffairs_Tasking_Memo.docx and Correspondence/2025-06-27_Backlog_Review_Directive.docx.',
    'Program case tracking: OpenProject DER Program Backlog Review, work package #44.',
]
for item in records:
    add_bullet(doc, item, after=2)

# Metadata
props = doc.core_properties
props.title = 'ALN-108 Pre-Application Response — Northline Renewables'
props.subject = 'Feeder ALN-108 capacity confirmation and case determination'
props.author = 'Alleniom Utilities — DER Program Office'
props.keywords = 'ALN-108; Northline Renewables; pre-application; hosting capacity; 0.8 MW; 07/14/2025'
props.comments = 'External response followed by internal determination and case record. Filed in Program Office correspondence folder.'

# Ensure table rows don't split where possible
for table in doc.tables:
    for row in table.rows:
        trPr = row._tr.get_or_add_trPr()
        cantSplit = OxmlElement('w:cantSplit')
        trPr.append(cantSplit)

# Add a simple horizontal rule under first header via paragraph bottom border? skip.

doc.save(OUT)
print(OUT)
