from docx import Document
from docx.shared import Pt, Inches, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from pathlib import Path

TEMPLATE = Path('/filesystem/Thelbridge_Materials_Acceptance_Record_TEMPLATE.docx')
OUTPUT = Path('/filesystem/Thelbridge_Materials_Acceptance_Fill_Compaction_2026-0708.docx')

# -----------------------------
# Low-level formatting helpers
# -----------------------------
def set_run_font(run, size=9.5, bold=False, italic=False, color=None):
    run.font.name = 'Calibri'
    run._element.get_or_add_rPr().rFonts.set(qn('w:ascii'), 'Calibri')
    run._element.get_or_add_rPr().rFonts.set(qn('w:hAnsi'), 'Calibri')
    run._element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'), 'Calibri')
    run.font.size = Pt(size)
    run.bold = bold
    run.italic = italic
    if color:
        run.font.color.rgb = RGBColor(*color)


def clear_paragraph(p):
    p.clear()


def set_paragraph(p, runs, size=9.5, after=5, before=0, line=1.05, align=None, keep_with_next=False):
    clear_paragraph(p)
    pf = p.paragraph_format
    pf.space_after = Pt(after)
    pf.space_before = Pt(before)
    pf.line_spacing = line
    pf.keep_with_next = keep_with_next
    if align is not None:
        p.alignment = align
    for text, bold, italic, color in runs:
        r = p.add_run(text)
        set_run_font(r, size=size, bold=bold, italic=italic, color=color)
    return p


def normal_run(text):
    return (text, False, False, None)


def bold_run(text):
    return (text, True, False, None)


def italic_run(text):
    return (text, False, True, None)


def insert_paragraph_after(doc, anchor_xml, runs, size=9.5, after=5, before=0, line=1.05, align=None, keep_with_next=False):
    p = doc.add_paragraph()
    set_paragraph(p, runs, size=size, after=after, before=before, line=line, align=align, keep_with_next=keep_with_next)
    anchor_xml.addnext(p._p)
    return p._p


def set_cell_text(cell, text, size=8.1, bold=False, color=None, align=WD_ALIGN_PARAGRAPH.LEFT):
    cell.text = ''
    p = cell.paragraphs[0]
    p.alignment = align
    p.paragraph_format.space_after = Pt(1)
    p.paragraph_format.space_before = Pt(1)
    p.paragraph_format.line_spacing = 1.0
    r = p.add_run(text)
    set_run_font(r, size=size, bold=bold, color=color)
    cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER


def shade_cell(cell, fill):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = tcPr.find(qn('w:shd'))
    if shd is None:
        shd = OxmlElement('w:shd')
        tcPr.append(shd)
    shd.set(qn('w:fill'), fill)


def set_cell_width(cell, width_in):
    cell.width = Inches(width_in)
    tcPr = cell._tc.get_or_add_tcPr()
    tcW = tcPr.find(qn('w:tcW'))
    if tcW is None:
        tcW = OxmlElement('w:tcW')
        tcPr.append(tcW)
    tcW.set(qn('w:w'), str(int(width_in * 1440)))
    tcW.set(qn('w:type'), 'dxa')


def set_table_borders(table, color='B7B7B7', sz='4'):
    tblPr = table._tbl.tblPr
    borders = tblPr.first_child_found_in('w:tblBorders')
    if borders is None:
        borders = OxmlElement('w:tblBorders')
        tblPr.append(borders)
    for edge in ('top', 'left', 'bottom', 'right', 'insideH', 'insideV'):
        tag = 'w:' + edge
        element = borders.find(qn(tag))
        if element is None:
            element = OxmlElement(tag)
            borders.append(element)
        element.set(qn('w:val'), 'single')
        element.set(qn('w:sz'), sz)
        element.set(qn('w:space'), '0')
        element.set(qn('w:color'), color)


def mark_header_row(row):
    trPr = row._tr.get_or_add_trPr()
    tblHeader = OxmlElement('w:tblHeader')
    tblHeader.set(qn('w:val'), 'true')
    trPr.append(tblHeader)


def add_results_table(doc):
    table = doc.add_table(rows=1, cols=6)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    widths = [0.68, 1.00, 1.12, 0.78, 0.98, 2.19]
    headers = ['Test', 'Dry density\n(pcf)', 'Correct compaction\n(%, D1557-C)', 'Moisture\n(%)', 'Δw from 9.2\n(%)', 'Article 3.4.B result']
    for cell, text, width in zip(table.rows[0].cells, headers, widths):
        set_cell_width(cell, width)
        set_cell_text(cell, text, size=7.9, bold=True, color=(31, 31, 31), align=WD_ALIGN_PARAGRAPH.CENTER)
        shade_cell(cell, 'D9E2F3')
    mark_header_row(table.rows[0])
    rows = [
        ['FD-14', '124.8', '97.2  PASS', '6.1', '−3.1  FAIL', 'REJECT — moisture below 8.2%'],
        ['FD-15', '123.5', '96.2  PASS', '9.8', '+0.6  PASS', 'PASS at this location'],
        ['FD-16', '122.9', '95.7  PASS', '10.4', '+1.2  PASS', 'PASS at this location'],
        ['FD-17', '126.1', '98.2  PASS', '5.8', '−3.4  FAIL', 'REJECT — moisture below 8.2%'],
    ]
    for row_values in rows:
        row = table.add_row()
        for i, (cell, text, width) in enumerate(zip(row.cells, row_values, widths)):
            set_cell_width(cell, width)
            align = WD_ALIGN_PARAGRAPH.CENTER if i < 5 else WD_ALIGN_PARAGRAPH.LEFT
            set_cell_text(cell, text, size=8.0, align=align)
    set_table_borders(table)
    for row in table.rows:
        trPr = row._tr.get_or_add_trPr()
        cantSplit = OxmlElement('w:cantSplit')
        trPr.append(cantSplit)
    return table._tbl


def insert_elements_after(doc, placeholder, elements):
    anchor = placeholder._p
    first = True
    for element in elements:
        kind = element[0]
        if kind == 'p':
            runs = element[1]
            kwargs = element[2] if len(element) > 2 else {}
            if first:
                set_paragraph(placeholder, runs, **kwargs)
                anchor = placeholder._p
                first = False
            else:
                anchor = insert_paragraph_after(doc, anchor, runs, **kwargs)
        elif kind == 'table':
            tbl_xml = add_results_table(doc)
            anchor.addnext(tbl_xml)
            anchor = tbl_xml
            first = False
        else:
            raise ValueError(kind)


def ptext(text, size=9.5, after=5, before=0, line=1.05, bold=False, italic=False):
    return ('p', [(text, bold, italic, None)], {'size': size, 'after': after, 'before': before, 'line': line})


def rich(runs, size=9.5, after=5, before=0, line=1.05):
    return ('p', runs, {'size': size, 'after': after, 'before': before, 'line': line})


def list_item(label, text, size=9.3, after=4):
    return rich([bold_run(label), normal_run(text)], size=size, after=after, before=0, line=1.04)


# -----------------------------
# Build record from house template
# -----------------------------
doc = Document(str(TEMPLATE))
props = doc.core_properties
props.title = 'Materials Acceptance Record — Item 054 — Block A Fill Compaction'
props.subject = 'Acceptance determination for Lift 6 slab-on-grade structural fill compaction'
props.author = 'Thelbridge Project Management Services'
props.keywords = 'Birchwood Village Expansion, Package A, Item 054, fill compaction, ASTM D6938, ASTM D1557'
props.comments = 'REJECTED pending correction of the laboratory reference basis and rework/retest of failed moisture locations.'

# Capture the template anchors before inserting any new paragraphs. The source template
# has no tables and uses fixed paragraphs for each section prompt.
p_purpose = doc.paragraphs[8]
p_documents = doc.paragraphs[11]
p_basis = doc.paragraphs[14]
p_findings = doc.paragraphs[17]
p_conclusion = doc.paragraphs[20]
p_sig_name = doc.paragraphs[23]
p_sig_title = doc.paragraphs[24]
p_sig_company = doc.paragraphs[25]
p_sig_date = doc.paragraphs[26]

# Keep the record date current while preserving the house template's document
# metadata/formatting. Word may retain a template creation timestamp; the
# record's operative date is stated in the header and signature block below.

# Header routing fields
set_paragraph(doc.paragraphs[3], [bold_run('To:'), normal_run('\tAdrian Vance, Project Engineer / Verification Register Owner')], size=10, after=2, line=1.0)
set_paragraph(doc.paragraphs[4], [bold_run('From:'), normal_run('\tKaren Tarbray, Materials / QA Reviewer')], size=10, after=2, line=1.0)
set_paragraph(doc.paragraphs[5], [bold_run('Date:'), normal_run('\t07/15/2026')], size=10, after=2, line=1.0)
set_paragraph(doc.paragraphs[6], [bold_run('Subject:'), normal_run('\tItem 054 — Block A slab-on-grade fill compaction (FD-14–FD-17 / SF-26-0708) — REJECTED')], size=10, after=6, line=1.0)

# Section 1
sec1 = [
    rich([bold_run('This record closes the review activity for Verification Register Item 054 (Materials / Construction) for Birchwood Village Expansion Program — Package A. '), normal_run('The item concerns Lift 6 of the Block A slab-on-grade structural fill, tested by Vantree Materials Testing on 07/08/2026 and reported in Field Density Report SF-26-0708, issued 07/09/2026.')], size=9.5, after=5),
    rich([normal_run('The determination is whether the tested lift and its supporting record satisfy Specification Section 31 20 00, Earth Moving, including the independent density and moisture requirements of Article 3.4.B, and whether the fill may be released for the capillary break course and slab-on-grade construction. The determination in this record is '), bold_run('REJECTED'), normal_run(' — Lift 6 is not accepted as currently documented and no construction release is issued.')], size=9.5, after=5),
]
insert_elements_after(doc, p_purpose, sec1)

# Section 2
sec2 = [
    list_item('• Specification Section 31 20 00, Earth Moving, Rev.3, issued 03/06/2026, pp. 1–6. ', 'Articles 1.2, 1.4, 1.5, 1.6, 2.1, 3.3, 3.4, 3.7, and 3.8 were applied.'),
    list_item('• Vantree Materials Testing, Field Density Test Report SF-26-0708, tested 07/08/2026 and issued 07/09/2026, pp. 1–2. ', 'Tests FD-14 through FD-17 and the reported disposition were reviewed.'),
    list_item('• Vantree Materials Testing, Laboratory Compaction Characteristics of Soil — Modified Proctor, Report VMT-25-0918-P04, dated 09/18/2025, ASTM D1557 Method C, pp. 1–4. ', 'This is the Package A structural-fill reference carried on the Contractor record.'),
    list_item('• Vantree Materials Testing, Laboratory Compaction Characteristics of Soil — Standard Proctor, Report VMT-2024-0403-P1B, dated 04/03/2024, pp. 1–3. ', 'This report was reviewed because SF-26-0708 uses its D698 values; it is a Phase 1/Wexford Ridge borrow characterization, not the Package A structural-fill reference.'),
    list_item('• Fill Placement and Grading Records — Block A Slab-on-Grade, RB-FPR-BA-2026, Contractor workbook supplied for this review. ', 'Citations are by sheet and cell/row because the source workbook is not paginated: Cover!B23:B31; Daily Placement Log!A24:M24; Notes!B3:B10; Signature!A3:B10.'),
    list_item('• Thelbridge Review Comment and Verification Register — Package A, REGISTER!A56:M56 (Item 054), last updated 07/15/2026. ', 'The item requires acceptance or rejection by 07/20/2026.'),
    list_item('• RFI Log — Package A, RFI 079 (10/06/2025; answered 10/10/2025) and RFI 125 (07/08/2026; open). ', 'RFI 079 records the north-of-Block-C stockpile reuse as conditional on gradation retest; RFI 125 records the open question on moisture criteria in SF-26-0708.'),
]
insert_elements_after(doc, p_documents, sec2)

# Section 3
sec3 = [
    rich([bold_run('Governing acceptance basis. '), normal_run('Section 31 20 00 Article 3.4.B requires both criteria at each test location: (1) in-place dry density not less than 95% of the ASTM D1557 Method C maximum dry density for the material actually placed; and (2) moisture content from −1% to +2% of the ASTM D1557 Method C optimum moisture content for that same material. Article 3.4.D prohibits acceptance on density or moisture alone, and Article 3.4.C requires rework and retesting where either criterion fails.')], size=9.3, after=5),
    rich([bold_run('Values and limits used. '), normal_run('VMT-25-0918-P04 reports γd,max = 128.4 pcf and wopt = 9.2% by ASTM D1557 Method C for Package A structural fill. Therefore: 95% × 128.4 = 121.98 pcf, used as a rounded working limit of 122.0 pcf; and the moisture acceptance range is 9.2% − 1.0% = 8.2% through 9.2% + 2.0% = 11.2%. Each test is evaluated independently; results are not averaged.')], size=9.3, after=5),
    rich([bold_run('Why the D698 values in SF-26-0708 cannot be used. '), normal_run('Section 31 20 00 Article 1.2.A.1 identifies ASTM D698 as historical borrow characterization only and expressly identifies ASTM D1557 as the governing Package A structural-fill reference. Articles 1.4.C, 2.1.D, and 3.7.B require the D1557 Method C denominators to correspond to the material actually placed. SF-26-0708 instead uses γd,max = 118.6 pcf and wopt = 12.1% from VMT-2024-0403-P1B, a D698 report for Wexford Ridge Borrow — Phase 1, described as CL-ML silty clay with PI 11 and 68% passing No. 200. Those values are not the Package A structural-fill basis.')], size=9.3, after=5),
    rich([bold_run('What establishes the intended basis for this fill. '), normal_run('The Contractor log identifies the source as the stockpile north of Block C and records its reuse approval under RFI 079 (Cover!B23; Notes!B6). The same log identifies VMT-25-0918-P04, ASTM D1557 Method C, 128.4 pcf and 9.2%, as the governing Proctor and cites Article 3.4.B (Cover!B24:B25; Notes!B7). VMT-25-0918-P04 identifies Package A structural fill as SM / SW-SM, 9.4% passing No. 200, non-plastic, and free of the listed deleterious materials (pp. 1–3). The RFI log says the stockpile approval was subject to gradation retest; the actual RFI 079 letter/gradation retest is not among the supplied files and should be retained in the closeout package to demonstrate placed-material correspondence under Articles 1.4.C and 2.1.D.')], size=9.3, after=5),
    rich([bold_run('Testing/reporting criteria. '), normal_run('Article 3.7.A requires at least one ASTM D6938 test per 5,000 sf per lift and not fewer than three tests per lift; Article 3.7.B requires a report within 24 hours identifying the test location, lift, elevation, dry density, moisture, correct D1557 denominators, percent compaction, moisture deviation from optimum, and disposition. Article 1.6.B and Article 3.4.A require each lift to be tested and accepted before the succeeding lift or cover operation proceeds. The log states that Lifts 1–5 were tested before succeeding lifts and that Lift 6 was tested in-lift, but the five prior reports are not included in the supplied review set.')], size=9.3, after=5),
]
insert_elements_after(doc, p_basis, sec3)

# Section 4 findings — first block, table, second block
findings = [
    list_item('Finding 1 — Scope and identity of the tested lift. ', 'The placement log records Lift 6 placed and compacted on 07/08/2026 to working El. 748.6, with an 8-inch loose lift and approximately 7.2-inch compacted thickness over the 11,400 sf pad. It identifies tests FD-14 through FD-17 and Vantree attendance from 07:15 to 11:30. SF-26-0708 identifies all four tests as Lift 6 at El. 748.6, with locations at Grids B-3, D-5, F-4, and G-2. (Fill Placement Records, Daily Placement Log!A24:M24; Cover!B22, B30:B31; SF-26-0708, pp. 1–2.)'),
    list_item('Finding 2 — Field testing execution and frequency. ', 'The face of SF-26-0708 documents ASTM D6938 direct-transmission testing with a Troxler 3440 gauge, 6-inch probe depth, 60-second count, calibration dated 02/06/2026, and a site standard count performed before the first test on 07/08/2026 within manufacturer tolerance. Four randomly selected locations were tested. Four tests exceed the Section 31 20 00 minimum: 11,400 sf ÷ 5,000 sf = 2.28, which requires at least three tests because Article 3.7.A also sets a floor of three per lift. The placement log also records a 06/19/2026 production test strip witnessed by Vantree and Thelbridge that established six CS56B smooth-drum passes with a pneumatic follow-pass, and Lift 6 records six smooth-drum plus four pneumatic/plate passes. The report was issued the next day, within the 24-hour reporting period. The testing method, apparent equipment checks, count, timing, test-strip record, and pass pattern are adequate to evaluate the field data and the specified compaction procedure; they do not cure the incorrect reference Proctor or failing moisture results. (SF-26-0708, p. 1; Section 31 20 00, pp. 4–5; Fill Placement Records, Cover!B22, B27, B30; Daily Placement Log!A24:M24; Notes!B5.)'),
    list_item('Finding 3 — The report used the wrong contract reference. ', 'SF-26-0708 reports percent compaction against ASTM D698 Method A, γd,max = 118.6 pcf and wopt = 12.1%, and identifies VMT-2024-0403-P1B as the curve of record. The cited D698 report is for Wexford Ridge Borrow — Phase 1, not the Larchwood Pit / Package A structural-fill material. The Contractor record instead carries VMT-25-0918-P04, ASTM D1557 Method C, γd,max = 128.4 pcf and wopt = 9.2%, as the governing reference for this fill. Under Articles 1.4.C, 2.1.D, 3.4.B, and 3.7.B, the SF-26-0708 D698 denominators and its resulting “PASS” disposition cannot support contractual acceptance. (SF-26-0708, p. 1; VMT-2024-0403-P1B, pp. 1–3; VMT-25-0918-P04, pp. 1–4; Fill Placement Records, Cover!B23:B25.)'),
    rich([bold_run('Finding 4 — Corrected evaluation against Article 3.4.B. '), normal_run('Using the governing D1557 Method C values, the independent test-location results are:')], size=9.3, after=3),
    ('table', None, None),
    ptext('Reviewer calculation: % compaction = measured dry density ÷ 128.4 pcf × 100. The contract density limit is 121.98 pcf (approximately 122.0 pcf); the contract moisture range is 8.2%–11.2%. Sources: SF-26-0708, pp. 1–2; VMT-25-0918-P04, p. 3; Section 31 20 00, p. 4.', size=8.7, after=5, line=1.0),
    list_item('Finding 5 — Density criterion. ', 'All four dry densities exceed 121.98 pcf: FD-14 = 124.8 pcf (97.2%); FD-15 = 123.5 pcf (96.2%); FD-16 = 122.9 pcf (95.7%); and FD-17 = 126.1 pcf (98.2%). The density criterion passes at all four recorded locations when calculated against the correct D1557 reference. This density result alone is not sufficient for acceptance. (SF-26-0708, pp. 1–2; VMT-25-0918-P04, p. 3; Section 31 20 00, pp. 4–5.)'),
    list_item('Finding 6 — Moisture criterion. ', 'Against wopt = 9.2%, FD-14 at 6.1% is −3.1 percentage points from optimum and fails the lower limit of 8.2%; FD-15 at 9.8% is +0.6 and passes; FD-16 at 10.4% is +1.2 and passes; and FD-17 at 5.8% is −3.4 and fails. Because Article 3.4.B requires the moisture criterion independently at each location, FD-14 and FD-17 are failing locations even though their dry densities pass. (SF-26-0708, pp. 1–2; VMT-25-0918-P04, p. 3; Section 31 20 00, p. 4.)'),
    list_item('Finding 7 — SF-26-0708 is not a sufficient acceptance record. ', 'The report is useful evidence of the field measurements and was properly issued within 24 hours, but its contract disposition is not reliable because it uses the wrong Proctor method, source/material reference, density denominator, and optimum moisture content. It also does not state moisture deviation from the correct 9.2% optimum or a disposition against the correct dual criteria. Article 3.7.B requires those items, and Article 3.7.C expressly treats a mismatch between the D1557 denominators and the material actually placed as non-conforming work requiring rework before further acceptance. (SF-26-0708, pp. 1–2; Section 31 20 00, pp. 2 and 5.)'),
    list_item('Finding 8 — Prior lifts and release documentation. ', 'The Contractor workbook states that Lifts 1–5 were tested three times per lift under FDR-BA-01 through FDR-BA-05 and that each lift was tested before the next lift was placed (Cover!B31; Notes!B8). The supplied review set does not include those five reports, so this record does not independently verify their values or dispositions. Before a construction release for the complete slab-on-grade fill, the full lift-by-lift acceptance set, including corrected Lift 6 documentation, must be in hand. (Fill Placement Records, Cover!B31; Notes!B8; Section 31 20 00, Articles 1.6.B and 3.4.A.)'),
]
insert_elements_after(doc, p_findings, findings)

# Section 5 conclusion/recommendation
sec5 = [
    rich([bold_run('DETERMINATION — REJECTED. '), normal_run('Lift 6 and Field Density Report SF-26-0708 are not accepted for release under Section 31 20 00. The field test execution and frequency are adequate on their face, and the four measured dry densities pass when recalculated against the correct D1557 Method C reference. However, the report’s contract evaluation is based on the wrong D698 material/reference, and two of the four test locations fail the required moisture range when the correct wopt = 9.2% is applied. The dual criterion is mandatory; therefore the lift cannot be accepted.')], size=9.5, after=6),
    rich([bold_run('Required before any capillary break, slab-on-grade, or other construction is placed on this fill:')], size=9.5, after=3),
    list_item('1. ', 'Keep the Block A fill on hold; do not place the capillary break course or begin slab-on-grade work. Protect the pad from disturbance, softening, precipitation, freezing, and construction traffic under Article 3.8.'),
    list_item('2. ', 'Confirm the placed-material correspondence. File the underlying RFI 079 disposition and the required gradation retest for the north-of-Block-C stockpile. If the stockpile is not demonstrated to be the same material represented by VMT-25-0918-P04, obtain a new ASTM D1557 Method C determination on the placed material before acceptance.'),
    list_item('3. ', 'Rework the affected areas associated with FD-14 and FD-17 by scarifying, moisture-conditioning, and recompacting, or remove and replace, as directed by Article 3.4.C. Define the rework extent in the field; do not treat the failing points as isolated paperwork errors or average them with passing points.'),
    list_item('4. ', 'Have Vantree retest each reworked area using ASTM D6938 direct transmission. Each retest location must independently satisfy dry density ≥ 121.98 pcf and moisture 8.2%–11.2%.'),
    list_item('5. ', 'Obtain a corrected or replacement field density report issued within 24 hours of retesting. It must identify the actual source/material, Lift 6, test locations and elevations, measured dry density and moisture, γd,max = 128.4 pcf and wopt = 9.2% from ASTM D1557 Method C, recalculated percent compaction, moisture deviation from 9.2%, and the acceptance/rejection disposition at each location.'),
    list_item('6. ', 'Assemble the complete release package: subgrade proof-roll written acceptance (TPM-26-063), source/gradation/Atterberg/USCS and D1557 records, the RFI 079 disposition and gradation retest, test-strip record, FDR-BA-01 through FDR-BA-05, and the corrected Lift 6 report. Written Thelbridge acceptance and Item 054 closure are required before construction proceeds.'),
    rich([bold_run('Recommendation. '), normal_run('Leave Item 054 open with a REJECTED disposition pending the actions above. Re-review the corrected Lift 6 report and the complete lift-by-lift package before issuing a construction release.')], size=9.5, after=5),
]
insert_elements_after(doc, p_conclusion, sec5)

# Fill signature block; keep house-format closing lines.
set_paragraph(p_sig_name, [bold_run('Name: '), normal_run('Karen Tarbray')], size=10, after=2, line=1.0)
set_paragraph(p_sig_title, [bold_run('Title: '), normal_run('Materials / QA Reviewer')], size=10, after=2, line=1.0)
set_paragraph(p_sig_company, [normal_run("Thelbridge Project Management Services - Owner's Representative")], size=10, after=2, line=1.0)
set_paragraph(p_sig_date, [bold_run('Date: '), normal_run('07/15/2026')], size=10, after=2, line=1.0)

for p in doc.paragraphs:
    if not p.runs:
        continue
    for r in p.runs:
        if r.font.name is None:
            r.font.name = 'Calibri'
        if r.font.size is None:
            r.font.size = Pt(9.5)

OUTPUT.parent.mkdir(parents=True, exist_ok=True)
doc.save(str(OUTPUT))
print(OUTPUT)
