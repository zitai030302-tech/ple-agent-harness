from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.section import WD_SECTION
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_LINE_SPACING
import math, os

OUT='/filesystem/CFDME-2025-041_transient_solve_disposition_revA.docx'

# ---------- helpers ----------
def set_cell_shading(cell, fill):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = tcPr.find(qn('w:shd'))
    if shd is None:
        shd = OxmlElement('w:shd'); tcPr.append(shd)
    shd.set(qn('w:fill'), fill)

def set_cell_border(cell, **kwargs):
    tc = cell._tc
    tcPr = tc.get_or_add_tcPr()
    tcBorders = tcPr.first_child_found_in('w:tcBorders')
    if tcBorders is None:
        tcBorders = OxmlElement('w:tcBorders'); tcPr.append(tcBorders)
    for edge in ('top','left','bottom','right','insideH','insideV','start','end'):
        if edge in kwargs:
            tag = 'w:{}'.format(edge)
            element = tcBorders.find(qn(tag))
            if element is None:
                element = OxmlElement(tag); tcBorders.append(element)
            for key in ['val','sz','space','color']:
                if key in kwargs[edge]: element.set(qn('w:{}'.format(key)), str(kwargs[edge][key]))

def set_cell_margins(cell, top=100, start=120, bottom=100, end=120):
    tc = cell._tc; tcPr = tc.get_or_add_tcPr(); tcMar = tcPr.first_child_found_in('w:tcMar')
    if tcMar is None:
        tcMar=OxmlElement('w:tcMar'); tcPr.append(tcMar)
    for m,v in [('top',top),('start',start),('bottom',bottom),('end',end)]:
        node=tcMar.find(qn('w:'+m))
        if node is None: node=OxmlElement('w:'+m); tcMar.append(node)
        node.set(qn('w:w'),str(v)); node.set(qn('w:type'),'dxa')

def set_col_widths(table, widths):
    for row in table.rows:
        for i,w in enumerate(widths):
            if i < len(row.cells): row.cells[i].width=Inches(w)

def format_table(table, header=True, font_size=8.5, header_fill='17365D'):
    table.alignment=WD_TABLE_ALIGNMENT.CENTER
    table.style='Table Grid'
    for ri,row in enumerate(table.rows):
        for cell in row.cells:
            cell.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER
            set_cell_margins(cell)
            for p in cell.paragraphs:
                p.paragraph_format.space_after=Pt(0)
                p.paragraph_format.space_before=Pt(0)
                p.paragraph_format.line_spacing=1.0
                for r in p.runs:
                    r.font.name='Arial'; r.font.size=Pt(font_size)
            if ri==0 and header:
                set_cell_shading(cell, header_fill)
                for p in cell.paragraphs:
                    for r in p.runs:
                        r.font.bold=True; r.font.color.rgb=RGBColor(255,255,255)
            else:
                set_cell_border(cell, top={'val':'single','sz':'4','color':'B7C9D6'}, bottom={'val':'single','sz':'4','color':'B7C9D6'}, left={'val':'single','sz':'4','color':'B7C9D6'}, right={'val':'single','sz':'4','color':'B7C9D6'})

def set_repeat_table_header(row):
    trPr = row._tr.get_or_add_trPr(); tblHeader = OxmlElement('w:tblHeader'); tblHeader.set(qn('w:val'), 'true'); trPr.append(tblHeader)

def add_table(doc, headers, rows, widths=None, font_size=8.5, header_fill='17365D'):
    table=doc.add_table(rows=1, cols=len(headers))
    hdr=table.rows[0]
    for i,h in enumerate(headers): hdr.cells[i].text=str(h)
    set_repeat_table_header(hdr)
    for row in rows:
        cells=table.add_row().cells
        for i,v in enumerate(row): cells[i].text=str(v)
    if widths: set_col_widths(table,widths)
    format_table(table,font_size=font_size,header_fill=header_fill)
    doc.add_paragraph().paragraph_format.space_after=Pt(1)
    return table

def add_bullet(doc, text, level=0, bold_prefix=None):
    p=doc.add_paragraph(style='List Bullet' if level==0 else 'List Bullet 2')
    p.paragraph_format.space_after=Pt(2)
    p.paragraph_format.line_spacing=1.05
    if bold_prefix and text.startswith(bold_prefix):
        r=p.add_run(bold_prefix); r.bold=True; p.add_run(text[len(bold_prefix):])
    else: p.add_run(text)
    return p

def add_num(doc, text):
    p=doc.add_paragraph(style='List Number'); p.paragraph_format.space_after=Pt(2); p.paragraph_format.line_spacing=1.05; p.add_run(text); return p

def add_para(doc, text='', style=None, bold=False, italic=False, align=None, space_after=4, size=9.5, color=None):
    p=doc.add_paragraph(style=style) if style else doc.add_paragraph()
    p.paragraph_format.space_after=Pt(space_after); p.paragraph_format.line_spacing=1.07
    if align is not None: p.alignment=align
    r=p.add_run(text); r.bold=bold; r.italic=italic; r.font.size=Pt(size); r.font.name='Arial'
    if color: r.font.color.rgb=RGBColor(*color)
    return p

def add_heading(doc, text, level=1):
    p=doc.add_paragraph(style=f'Heading {level}')
    p.paragraph_format.keep_with_next=True
    p.add_run(text)
    return p

def add_callout(doc, title, text, fill='EAF2F8'):
    table=doc.add_table(rows=1, cols=1); table.alignment=WD_TABLE_ALIGNMENT.CENTER; table.style='Table Grid'; c=table.cell(0,0); set_cell_shading(c,fill); set_cell_margins(c,top=140,start=160,bottom=140,end=160)
    p=c.paragraphs[0]; p.paragraph_format.space_after=Pt(2); r=p.add_run(title); r.bold=True; r.font.name='Arial'; r.font.size=Pt(9.5); r.font.color.rgb=RGBColor(23,54,93)
    p2=c.add_paragraph(); p2.paragraph_format.space_after=Pt(0); p2.paragraph_format.line_spacing=1.04; r2=p2.add_run(text); r2.font.name='Arial'; r2.font.size=Pt(9.2)
    doc.add_paragraph().paragraph_format.space_after=Pt(1)
    return table

def set_page_number(paragraph):
    paragraph.alignment=WD_ALIGN_PARAGRAPH.RIGHT
    run=paragraph.add_run('Page ')
    fldChar1=OxmlElement('w:fldChar'); fldChar1.set(qn('w:fldCharType'),'begin')
    instrText=OxmlElement('w:instrText'); instrText.set(qn('xml:space'),'preserve'); instrText.text='PAGE'
    fldChar2=OxmlElement('w:fldChar'); fldChar2.set(qn('w:fldCharType'),'end')
    run._r.append(fldChar1); run._r.append(instrText); run._r.append(fldChar2)
    for r in paragraph.runs: r.font.name='Arial'; r.font.size=Pt(8); r.font.color.rgb=RGBColor(90,90,90)

def set_font(run, name='Arial', size=9.5, bold=False, italic=False, color=None):
    run.font.name=name; run.font.size=Pt(size); run.bold=bold; run.italic=italic
    if color: run.font.color.rgb=RGBColor(*color)

# ---------- computed values ----------
Dchar=3.0
fstd=1.5/math.sqrt(Dchar)
Tstd=1/fstd
fobs=1/1.15
Tobs=1.15
ferr=abs(fobs-fstd)/fstd*100
Terr=abs(Tobs-Tstd)/Tstd*100
write_raw=Tstd/25
write=math.floor(write_raw*10000)/10000
sim_end=31.10
startup=8.00
analysis=sim_end-startup
cycles=analysis/Tstd
fine_wall_min=345.0
rate_min_per_s=fine_wall_min/40.0
case_wall_min=rate_min_per_s*sim_end
matrix_wall_min=case_wall_min*6
attempt_wall_min=401.0
attempt_vs_case=attempt_wall_min/case_wall_min
attempt_pct=(attempt_vs_case-1)*100
# reference dictionary write interval is 0.1 s; delivered controlDict 100 time steps; delivered archived 500 time steps; use live + archive explicitly

# ---------- document ----------
doc=Document()
sec=doc.sections[0]
sec.top_margin=Inches(0.72); sec.bottom_margin=Inches(0.65); sec.left_margin=Inches(0.78); sec.right_margin=Inches(0.78)
sec.header_distance=Inches(0.28); sec.footer_distance=Inches(0.3)
# styles
styles=doc.styles
styles['Normal'].font.name='Arial'; styles['Normal'].font.size=Pt(9.5)
styles['Normal']._element.rPr.rFonts.set(qn('w:eastAsia'),'Arial')
for nm,size,color in [('Heading 1',14,'17365D'),('Heading 2',11,'1F4E79'),('Heading 3',10,'1F4E79')]:
    st=styles[nm]; st.font.name='Arial'; st.font.size=Pt(size); st.font.bold=True; st.font.color.rgb=RGBColor.from_string(color); st._element.rPr.rFonts.set(qn('w:eastAsia'),'Arial')
    st.paragraph_format.space_before=Pt(8); st.paragraph_format.space_after=Pt(3)
# header/footer
header=sec.header
hp=header.paragraphs[0]; hp.alignment=WD_ALIGN_PARAGRAPH.LEFT; hp.paragraph_format.space_after=Pt(0)
r=hp.add_run('THE CFD ME'); set_font(r,size=10,bold=True,color=(23,54,93)); r2=hp.add_run('   |   Tucson, Arizona   |   AZ PE #48213'); set_font(r2,size=8.5,color=(80,80,80))
# bottom border header
pPr=hp._p.get_or_add_pPr(); pBdr=OxmlElement('w:pBdr'); bottom=OxmlElement('w:bottom'); bottom.set(qn('w:val'),'single'); bottom.set(qn('w:sz'),'8'); bottom.set(qn('w:space'),'2'); bottom.set(qn('w:color'),'17365D'); pBdr.append(bottom); pPr.append(pBdr)
footer=sec.footer; fp=footer.paragraphs[0]; fp.alignment=WD_ALIGN_PARAGRAPH.LEFT
fr=fp.add_run('CFDME-2025-041  |  Transient solve disposition rev A  |  10/10/2025'); set_font(fr,size=8,color=(90,90,90)); fp.add_run(' ' * 4); set_page_number(fp)

# title block
p=doc.add_paragraph(); p.alignment=WD_ALIGN_PARAGRAPH.CENTER; p.paragraph_format.space_after=Pt(1)
r=p.add_run('TECHNICAL NOTE / SIGNED DISPOSITION'); set_font(r,size=9,bold=True,color=(23,54,93))
p=doc.add_paragraph(); p.alignment=WD_ALIGN_PARAGRAPH.CENTER; p.paragraph_format.space_after=Pt(2)
r=p.add_run('Ocotillo Desert-Fire Case — Third Steady-Solve Attempt'); set_font(r,size=18,bold=True,color=(23,54,93))
p=doc.add_paragraph(); p.alignment=WD_ALIGN_PARAGRAPH.CENTER; p.paragraph_format.space_after=Pt(8)
r=p.add_run('Project CFDME-2025-041  |  Date: 10/10/2025  |  Revision A'); set_font(r,size=10.5,bold=True)

meta=add_table(doc,['Field','Entry'],[
    ['Client','Ocotillo Additive Structures'],
    ['Case / run under disposition','Ocotillo desert-fire case — third steady-solve attempt, log dated 10/09/2025'],
    ['Disposition authority','Gordon Selby, PE — Owner & Principal Engineer, The CFD ME (AZ PE #48213)'],
    ['Reviewing Engineer','Marguerite Falk, PE — Technical Director & Reviewing Engineer, The CFD ME (AZ PE #42798)'],
    ['Governing records','CFDME Modeling Standards — Fire & Buoyant Flows rev 4; QA Verification Standard — Mesh & Resolution rev 3; Units and Conversions SOP rev 2; SOW CFDME-2025-041-SOW-01 signed 10/08/2025'],
], widths=[1.65,5.75], font_size=8.7)

add_callout(doc,'DISPOSITION — SIGNED','Do not start a fourth steady solve. Attempt 3 is rejected as a steady-state method for this fire problem. The authorized next run is one transient fireFoam LES case on the fine production mesh, with the time-control block in Section 5 and the case-specific reference values stated there. The disposition authorizes one case; the six-case matrix remains the SOW quantity.', fill='D9EAD3')

add_heading(doc,'1. Executive determination',1)
add_para(doc,'The third attempt did not discover a steady solution. It was a steady SIMPLE/RANS bring-up run placed on a reacting plume that the firm standard defines as intrinsically unsteady. The residual plateau and matching monitor oscillation are the expected signature of the physical puffing mode, not a basis for loosening tolerances until a cycle-averaged field is accepted as “steady.” The case shall proceed as transient LES.',size=9.7)
add_bullet(doc,'Steady existence: No time-invariant steady solution exists for this problem under CFDME Modeling Standards — Fire & Buoyant Flows rev 4 §4. The standard states that a buoyant fire plume necks, sheds, and reforms at finite frequency; no residual-tolerance schedule can converge to a time-invariant flow field. Attempt 3 does not disprove that conclusion; it exhibits the expected finite-frequency limit cycle.')
add_bullet(doc,'Run status: Attempt 3 reached 800 outer iterations and exited normally, but it was not converged. The log records a residual plateau after approximately iteration 400 and operator overrides at iterations 500 and 700.')
add_bullet(doc,'Authorization: The fourth attempt shall not be another steady solve. Run the transient block in Section 5 on the fine production mesh only, subject to the controls and acceptance limits stated below.')

add_heading(doc,'2. Residual plateau and plume frequency',1)
add_para(doc,'The run used a 3.0 m characteristic source segment. The normative Cetegen–Ahmed relation in Modeling Standard rev 4 §4 is f = 1.5·D^(-1/2), with D in metres. The expected and observed values are:',size=9.5)
rows=[
 ['Standard / expected',f'{fstd:.2f} Hz',f'{Tstd:.2f} s','f = 1.5·(3.0 m)^(-1/2)'],
 ['Attempt 3 observed',f'{fobs:.2f} Hz',f'{Tobs:.2f} s','Log: monitor period ≈ 1.15 s; residual/temperature/velocity cycle'],
 ['Difference from expected',f'{ferr:.2f} %',f'{Terr:.2f} %','Frequency and period: absolute relative difference, observed versus standard'],
]
add_table(doc,['Quantity','Frequency','Period','Basis'],rows,widths=[1.55,1.25,1.25,3.35],font_size=8.7)
add_para(doc,'The period comparison is the primary direct run comparison: 1.15 s observed versus 1.15 s expected, a 0.41% absolute difference using unrounded values. Expressed as frequency, the observed period corresponds to 0.87 Hz versus 0.87 Hz expected, a 0.41% absolute difference. Values are shown to two decimals as required; percentages use unrounded values.',size=9.2)
add_para(doc,'Residual plateau:',bold=True,size=9.5,space_after=2)
add_bullet(doc,'On the U-components, the late-run plateau band was approximately 3×10^-4 to 8×10^-4 in initial residual; at the final logged iteration the Ux/Uy/Uz initial residuals were 6.44×10^-4, 6.26×10^-4, and 6.47×10^-4, respectively. The corresponding final residuals were 6.63×10^-6, 6.44×10^-6, and 6.66×10^-6, but the initial residuals/monitors are the relevant plateau evidence.')
add_bullet(doc,'On pressure, the plateau band was approximately 2×10^-5 to 3×10^-5 in initial residual; at the final logged iteration p initial residual was 2.53×10^-5, with final residual 3.62×10^-7.')
add_bullet(doc,'The log records the U tolerance being loosened from 1×10^-5 to 1×10^-4 at iteration 500 and the p tolerance from 1×10^-6 to 1×10^-5 at iteration 700; the residuals still did not settle within the loosened controls.')
add_bullet(doc,'The plume-centreline monitor oscillated at the same ≈1.15 s period, with approximately 40 K peak-to-peak temperature and 2.4 m/s peak-to-peak vertical-velocity variation. That matching period is evidence of a physical limit cycle in the plume, not a converged steady field.')

add_heading(doc,'3. Conformance of the delivered setup',1)
add_para(doc,'The delivered case is non-conforming in several material respects. The issue is not merely that the attempt failed to converge; the delivered setup conflicts with mandatory fire/LES requirements and must not be carried forward as a physics basis. The archived parent block explicitly carries Dry Wash high-altitude values p∞ = 26,500 Pa, T∞ = 223 K, ρ∞ = 0.4 kg/m³, k-omega SST/RAS, no combustion, no radiation, adiabatic walls, and no conjugate regions; these are the non-conforming inherited items.',size=9.5)
rows=[
 ['Requirement','Delivered case / evidence','Disposition'],
 ['Regime and solver','Mixed-convection reacting plume is identified by the project scoping basis, but the attempted setup used a steady SIMPLE/RANS bring-up configuration; the live log selected RAS kEpsilon.','NON-CONFORMING — replace the attempted steady path with fireFoam LES; do not use the steady run as the production method.'],
 ['Transient control','Live controlDict: adjustTimeStep no; writeControl timeStep; writeInterval 100; endTime 2000; no maxCo or maxDeltaT.','NON-CONFORMING — replace with Section 5 block.'],
 ['Turbulence closure','Log: RAS kEpsilon; operator note says it was used as a bring-up device.','NON-CONFORMING — k-epsilon/RANS is prohibited for this fire LES under rev 4 §5.'],
 ['Atmospheric inlet','The log shows atmBoundaryLayerInletVelocity with Uref 8.0 m/s, Zref 6.1 m, z0 0.03 m, flow direction 240°, plus matching k/epsilon inlet fields.','CONFORMING as an inlet form for the logged 8 m/s, 240° case; each production case must carry its own SOW speed/direction.'],
 ['Combustion','Log: EDC selected with reacting chemistry.','PARTLY CONFORMING — model family is correct, but the log does not prove the required finite-rate EDC/reference chemistry stack; rebuild and verify before production.'],
 ['Radiation','Log: fvDOM, greyMeanCombustion, 32 rays.','PARTLY CONFORMING — fvDOM family is correct; the firm reference table requires 4 angular directions (S4-equivalent) and 2 wavelength bands split at 2.5 μm, with participating-media coefficients set to composition. Confirm the production dictionary rather than carrying 32-ray ad hoc settings.'],
 ['Through-wall treatment','Fine mesh log has atmosphere, outerLeaf, cavity, innerLeaf, and ties regions plus coupled face zones; the archived setup explicitly says no conjugate regions and carries adiabatic wall treatment from Dry Wash.','NON-CONFORMING as delivered — production must use the multi-region cht treatment; geometry/cell zones may carry, archived single-region physics may not.'],
 ['Thermophysical properties','Archived setup carries parent high-altitude values and constant-property/adiabatic wall assumptions.','NON-CONFORMING — rebuild fluid and solid properties for ground-level reacting fire; solid k, ρ, c_p must be temperature-dependent.'],
 ['Geometry revision','The mesh-build log is tagged OAS-WUI-01_revC, received with the signed SOW. A later client email transmitted revD, but no revD mesh-build record is present.','CONFORMING for this disposition — revC is the geometry of record for the run. RevD is not carried into this authorization without a written scope/geometry disposition.'],
 ['Mesh quality','Wall-mesh snappyHexMesh log terminates Mesh OK; max non-orthogonality 58.34° < 65°, max skewness 2.14 < 4, max aspect ratio 8.42 advisory, cell openness 3.14×10^-16.','CONFORMING for reported wall-mesh quality checks, subject to the coverage limits in Section 7.'],
]
# Use custom table due header included
add_table(doc,rows[0],rows[1:],widths=[1.35,3.55,2.9],font_size=7.5)
add_para(doc,'Bottom line: geometry and mesh artifacts can be retained only as identified in Sections 7–8. The steady RANS solver, k-epsilon closure, steady control logic, archived parent physics, and any claim that a cycle-averaged field is a steady solution are not conforming and shall not be carried forward.',bold=True,size=9.4)

add_heading(doc,'4. What carries forward from the delivered case',1)
add_para(doc,'The following items are usable downstream, subject to the limits stated; “carry forward” means an artifact or boundary datum, not validation status or a solver/physics block:',size=9.5)
add_bullet(doc,'Geometry of record: OAS-WUI-01_revC, as tagged in the 10/09/2025 mesh-build log and matching the signed SOW package. The client’s later OAS-WUI-01_revD email is a separate geometry revision and is not part of this authorization.')
add_bullet(doc,'Fine production wall-mesh artifact: 11,214,862 cells in a 120.00 m × 120.00 m × 40.00 m external domain, with atmosphere, outerLeaf, cavity, innerLeaf, and ties cell zones. The separate fine fluid-LES study is 11,196,000 cells in a 120.00 m × 120.00 m × 60.00 m domain with 0.50 m background resolution; do not conflate its study block with the wall-mesh cell-zone artifact.')
add_bullet(doc,'Mesh topology/quality record and the three-grid LES sensitivity record, but not a GCI claim. QA Verification Standard rev 3 §4 prohibits GCI for LES; the grid study is a sensitivity/resolution record only. The fine fluid-LES study record is not the same as proof that the steady wall-mesh run used a conforming transient LES setup.')
add_bullet(doc,'Fire source basis: 3.0 m front segment, 30.10 MW total HRR, D* = 3.76 m, and fine-study dx = 0.50 m; the resulting D*/dx = 7.52 on the fine fluid-LES study record.')
add_bullet(doc,'Inlet form and definitions: atmBoundaryLayerInletVelocity with matching atmospheric turbulence fields. The logged case defines Uref = 8.0 m/s at Zref = 6.10 m, z0 = 0.03 m, displacement d = 0.00 m, and flow direction 240°; these are the defining inlet settings for the logged case, not a substitute for the six-case matrix.')
add_bullet(doc,'The inlet matrix that the authorized production set must cover is 240° and 270° at 5 m/s, 8 m/s, and 12 m/s, with ambient 35–42 °C, RH 10–25%, and buffelgrass fuel, per SOW §3.1.')
add_callout(doc,'INLET BOUNDARY — AUTHORIZED CASE TEMPLATE','For the logged 8 m/s, 240° case: Uref = 8.00 m/s at Zref = 6.10 m; z0 = 0.03 m; d = 0.00 m; flow direction = 240°. For the other five cases, change only the case-specific SOW inlet values while retaining the atmospheric-boundary-layer form and matched turbulence boundary conditions.',fill='F3F6F8')

add_heading(doc,'5. Authorized transient run — time-control block',1)
add_para(doc,'The following is the authorized block for one production case. It uses the largest write interval allowed by the firm standard while still providing at least 25 samples per expected puffing period, and the shortest end time allowed by the firm standard after the initial transient has cleared. Simulated time is in seconds.',size=9.5)
block='''application     fireFoam;
startFrom       latestTime;
startTime       0.00 s;
stopAt          endTime;
endTime         31.10 s;
deltaT          0.001 s;          // initial value; adaptive thereafter
writeControl    adjustableRunTime;
writeInterval   0.0461 s;
purgeWrite      0;
writeFormat     ascii;
writePrecision  8;
writeCompression off;
timeFormat      general;
runTimeModifiable true;
adjustTimeStep  yes;
maxCo           0.90;
maxDeltaT       0.0100 s;'''
# code block as table cell
bt=doc.add_table(rows=1,cols=1); bt.alignment=WD_TABLE_ALIGNMENT.CENTER; bt.style='Table Grid'; c=bt.cell(0,0); set_cell_shading(c,'F4F4F4'); set_cell_margins(c,top=130,start=170,bottom=130,end=170); p=c.paragraphs[0]; p.paragraph_format.space_after=Pt(0); p.paragraph_format.line_spacing=1.0
for i,line in enumerate(block.split('\n')):
    if i: p.add_run().add_break()
    rr=p.add_run(line); set_font(rr,name='Courier New',size=8.3)
doc.add_paragraph().paragraph_format.space_after=Pt(1)
# rationale table
add_table(doc,['Entry / condition','Authorized value','Basis'],[
 ['application','fireFoam','Modeling Standard rev 4 §3; reacting buoyant LES.'],
 ['adjustTimeStep','yes','Mandatory adaptive Courant control.'],
 ['maxCo','0.90','Firm ceiling in Modeling Standard rev 4 §4 and reference dictionary.'],
 ['maxDeltaT','0.0100 s','Largest case-specific ceiling in the firm reference dictionary; adaptive run remains Courant-limited.'],
 ['writeControl','adjustableRunTime','Mandatory for uniform simulated-time sampling.'],
 ['writeInterval','0.0461 s','Largest 4-decimal interval not exceeding T_puff/25 = 0.046188… s; gives 25.05 samples per 1.15 s period.'],
 ['endTime','31.10 s','Initial-clear time = 8.00 s plus 20 periods = 23.09 s; 31.10 s is the shortest two-decimal end time that completes at least 20 periods after clearance. The 23.10 s post-clear window is 20.01 periods.'],
],widths=[1.55,1.7,4.55],font_size=8.0)
add_para(doc,'Reference dictionary governing case-specific ceilings: Firm Reference Cases / fireFoam_transient_controlDict.txt sets maxDeltaT = 0.0100 s as the reference ceiling, maxCo = 0.90, adjustableRunTime, and a 0.1000 s example write interval. The firm fire standard does not leave the production write interval at that example value: it requires at least 25 samples per puffing period. Here the physical period is 1.1547 s, so the largest permitted four-decimal write interval is 0.0461 s. The same standard requires a minimum of 20 puffing periods after initial transient clearance; using 8.00 s clearance gives the 31.10 s end time.',size=9.0)

add_heading(doc,'6. Delivered time-control block versus authorization',1)
add_para(doc,'The live delivered Case/system/controlDict is compared below. The archived inherited block is also called out where it differs, because it is the documented parent source of the delivered steady setup.',size=9.3)
add_table(doc,['Entry','Mulshi delivered — live controlDict','Authorized transient block','Difference / required action'],[
 ['application','fireFoam;','fireFoam;','No value difference in the live file; the run log nevertheless used a steady SIMPLE/RANS bring-up path, which is not authorized as production.'],
 ['startFrom','startTime','latestTime','Use explicit latest-time restart behavior.'],
 ['startTime','0 (dimensionless/solver default)','0.00 s','Use a unit-bearing simulated-time value.'],
 ['endTime','2000 (no unit; delivered as steady-style control)','31.10 s','Replace iteration-count end time with physical transient time.'],
 ['deltaT','0.0100 s (delivered fixed value)','0.001 s initial value, adaptive thereafter','Replace fixed value with explicit SI initial time step and enable adaptation; the delivered value is 10× the authorized initial value.'],
 ['adjustTimeStep','no','yes','Must be adaptive.'],
 ['maxCo','not present','0.90','Add Courant ceiling.'],
 ['maxDeltaT','not present','0.0100 s','Add reference-dictionary ceiling.'],
 ['writeControl','timeStep','adjustableRunTime','Required transient sampling mode.'],
 ['writeInterval','100 time steps','0.0461 s','Replace iteration-based writes with largest physically adequate simulated-time interval.'],
 ['purgeWrite','not present (live file)','0','Make retention explicit.'],
 ['writeFormat','ascii','ascii','No value difference.'],
 ['writePrecision','6','8','Use reference precision.'],
 ['writeCompression','off','off','No value difference.'],
 ['timeFormat','general','general','No value difference.'],
 ['runTimeModifiable','true','true','No value difference.'],
 ['Archived parent control block','endTime = 3000 iterations; deltaT = 1 iteration; writeControl = timeStep; writeInterval = 500; purgeWrite = 3; adjustTimeStep = no','Not used','The inherited steady/RANS block is non-conforming and is not a source for the authorized run.'],
],widths=[1.25,2.1,1.8,2.65],font_size=7.4)

add_heading(doc,'7. Mesh used, verification coverage, and limits',1)
add_para(doc,'Attempt 3 ran on the wall-mesh case built by snappyHexMesh from OAS-WUI-01_revC. The solver log and mesh-build log report 11,214,862 cells; the separate fine fluid-LES study reports 11,196,000 cells in a 120.00 m × 120.00 m × 60.00 m domain. The records are not identical and must be reconciled before treating the runtime/resolution study as the authorized production basis. The wall-mesh cell-zone decomposition is:',size=9.4)
add_table(doc,['Region / quantity','Delivered fine production mesh'],[
 ['External domain','120.00 m × 120.00 m × 40.00 m (as bounded by the wall-mesh log)'],
 ['Cells','Fine fluid-study: 11,196,000 cells; wall-mesh solver run: 11,214,862 cells'],
 ['Atmosphere','9,872,108 cells'],
 ['Outer leaf — solid','582,214 cells'],
 ['Cavity — fluid/radiating','212,486 cells'],
 ['Inner leaf — solid','460,872 cells'],
 ['Ties — solid/metal','87,182 cells'],
 ['Plume-core target','Fine fluid-study: dx = 0.50 m; D*/dx = 7.52. Wall-mesh run: no matching transient LES evidence.'],
 ['Localized wall/tie refinement','Wall-mesh log records layered surface regions; do not infer a universal L6/L7 dimension from the fluid-study block. Confirm the tie–concrete refinement and y+ after the transient run.'],
],widths=[2.0,5.8],font_size=8.3)
add_para(doc,'What verification covers:',bold=True,size=9.3,space_after=2)
add_bullet(doc,'Mesh construction and quality: topology, patch topology, cell-zone consistency, openness, volume, non-orthogonality, skewness, and aspect ratio. Both records end with “Mesh OK.” Fine fluid-study record: max non-orthogonality = 45.30°, average = 7.18°, max skewness = 1.52, max aspect ratio = 5.34, and max cell openness = 4.02×10^-15. Wall-mesh attempt record: max non-orthogonality = 58.34°, average = 8.72°, max skewness = 2.14, max aspect ratio = 8.42, and max cell openness = 3.14×10^-16; these are separate verification records.')
add_bullet(doc,'LES plume resolution basis from the three-grid record: Q̇ = 30.10 MW, D* = 3.76 m, representative plume dx = 0.50 m, D*/dx = 7.52, within the required 5–10 band; the fine-grid Pope resolved-TKE fraction is 0.84 = 84%, above the required 80%. The study result is from the fine fluid-LES study record, not an evidence block from the steady wall-mesh attempt.')
add_bullet(doc,'Puffing-period recovery: the fine fluid-LES study grid recovered 1.15 s, consistent with the 1.15 s standard period. The three-grid record is not a GCI because QA Verification Standard rev 3 §4 prohibits GCI for LES.')
add_para(doc,'What verification does not cover:',bold=True,size=9.3,space_after=2)
add_bullet(doc,'It does not verify steady-state convergence; there is no acceptable steady solution to verify for this plume.')
add_bullet(doc,'It does not validate the wildfire prediction. The E119 reference is a comparative furnace exposure and is not a wildfire validation reference. The SOW and External Standards Digest explicitly separate those physical regimes.')
add_bullet(doc,'It does not verify the 10/09/2025 delivered physics stack as conforming. Mesh quality and resolution evidence do not cure the RANS k-epsilon, steady control, archived parent-physics, or missing/incorrect conjugate-physics defects.')
add_bullet(doc,'It does not prove time-step adequacy for the authorized production run because the delivered attempt used fixed/steady-style control. The authorized transient run must record adaptive Δt, Courant histories, and the resolved-TKE/period evidence on the same production mesh.')
add_bullet(doc,'It does not cover OAS-WUI-01_revD. RevD adds a 610 mm parapet, 50 mm coping cap, and 25 mm drip overhang per the client email; no revD mesh or authorization is present here.')

add_heading(doc,'8. Solver wall-clock cost and projection basis',1)
add_para(doc,'Projection basis: Marguerite Falk’s 10/09/2025 runtime note requires solver wall clock to scale linearly with simulated physical time on the fixed production grid, fixed solver stack, and fixed core count. The rate is taken from the fine-grid study run that the production case will actually use: 40.00 s simulated time consumed 5 h 45 min solver wall clock. Queue wait, staging, meshing, decomposition, post-processing, and cloud-provisioning latency are excluded. The study record identifies the fine run as “borrego + cloud burst” but does not state its core count; therefore the fixed-core condition is an explicit assumption to be matched for production, not a verified fact from the study record. Attempt 3 separately records 64 cores on borrego.',size=9.3)
rate_hours_per_s=(fine_wall_min/60)/40
add_table(doc,['Projection item','Calculation','Solver wall clock'],[
 ['Fine-grid measured basis','40.00 s simulated; 5 h 45 min solver wall clock (fine study, cloud burst)','5 h 45 min'],
 ['One authorized case','31.10 s × (5 h 45 min / 40.00 s) = 4.469 h','4 h 28 min'],
 ['Full SOW matrix','6 cases × 4 h 28 min (linear projection before minute rounding)','26 h 49 min'],
 ['Attempt 3 consumed','Recorded SLURM solver wall clock = 6 h 41 min','6 h 41 min'],
],widths=[2.0,3.9,1.9],font_size=8.5)
add_para(doc,'Can the projection basis be met for the authorized run?',bold=True,size=9.4,space_after=2)
add_table(doc,['Projection condition','Status for the authorized run'],[
 ['Fixed production grid','NOT YET MET — the study fine grid is 11,196,000 cells in a 120.00 m × 120.00 m × 60.00 m domain; the wall-mesh attempt is 11,214,862 cells in a 120.00 m × 120.00 m × 40.00 m domain. Reconcile and identify the actual production mesh before relying on the slope.'],
 ['Fixed solver stack','NOT YET MET — the study record is a fine fluid-LES study; Attempt 3 is a steady SIMPLE/RANS k-epsilon path. Rebuild the conforming fireFoam/LES stack before production.'],
 ['Fixed core count','UNKNOWN — the fine-study record does not state its core count; Attempt 3 records 64 cores. Record and match the study count.'],
 ['Linear scaling in simulated time','ASSUMED by firm projection practice, not independently verified by the single 40.00 s timing point; apply only after the grid/stack/core conditions are matched.'],
 ['Cost scope','MET for this figure — it is solver wall clock only; queue, staging, meshing, decomposition, post-processing, and cloud-provisioning latency are excluded.'],
],widths=[1.75,6.05],font_size=7.9)
add_bullet(doc,'Therefore: no, the basis cannot yet be claimed as met for the authorized run. The fine-study record supplies the 40.00 s / 5 h 45 min slope, but the conditions above must be closed first. Until then, 4 h 28 min per case is only a planning estimate, not a basis that is demonstrably met.')
add_bullet(doc,'The fine-grid basis used 5 h 45 min for 40.00 s, or 8.625 min per simulated second. On that basis, 31.10 s projects to 268.15 min = 4 h 28 min; the six-case matrix projects to 1,608.91 min = 26 h 49 min. These are solver wall-clock hours and minutes, not elapsed schedule time.')
add_bullet(doc,'Time-step/Courant implication: the fine study averaged Δt = 0.0022 s, with mean Co = 0.47 and max Co = 0.90 against the 0.90 ceiling. The mean margin is 0.43 Co, or 47.78% of the ceiling; the recorded maximum reaches the ceiling, so there is no maximum-Co headroom at the peak. The authorized maxDeltaT = 0.0100 s is 4.55× the study-average Δt, so adaptation remains governed by local Courant demand. The delivered attempt used a fixed 0.0100 s solver time interpreted as an outer-iteration count and has no qualifying Co evidence.')
add_bullet(doc,'The write interval 0.0461 s is about 20.95 times the study-average Δt and is an output-sampling interval, not a solver time step. It does not relax the Courant control and is excluded from the solver-rate derivation except through the fixed-stack assumption.')
add_para(doc,'Value if the projection basis is not met:',bold=True,size=9.4,space_after=2)
add_para(doc,'If any of the fixed-grid, fixed-stack, fixed-core, or linear-in-simulated-time conditions is not met, the figure is worth only as a planning estimate of 4 h 28 min solver wall clock per authorized case and 26 h 49 min for six cases. It shall not be represented as measured performance, a queue-inclusive schedule, a cloud-cost quote, or a guarantee. Re-baseline from a qualifying run if the mesh, core count, solver stack, or adaptive-step behavior changes materially.',size=9.2)

add_heading(doc,'9. Attempt 3 consumption and downstream usability',1)
add_para(doc,'Attempt 3 consumed 6 h 41 min solver wall clock on 64 cores and ended at 800 outer iterations with exit code 0 because endTime was reached. Against one authorized case estimated at 4 h 28 min, the attempt consumed 2 h 13 min more, or 49.49% more wall clock (1.49× the estimated authorized-case projection). The comparison is solver wall clock only; it does not compare core-hours because the fine-study core count is not recorded in the study file.',size=9.4)
add_table(doc,['Attempt 3 item','Disposition downstream'],[
 ['Residual history and plateau evidence','Usable as a diagnostic record supporting rejection of a steady solve and identification of the ≈1.15 s physical cycle.'],
 ['Monitor oscillation evidence','Usable as corroboration of the plume period; not a steady solution and not an LES production result.'],
 ['Mesh and geometry reference','Usable only to the limits in Sections 4 and 7: revC fine mesh artifact and mesh-quality/resolution records may carry; the physics stack does not.'],
 ['Field data / converged steady field','Not usable as a production initial condition, validated result, or cycle-averaged substitute for transient LES. The log’s recommendation to accept a cycle-averaged field is rejected.'],
 ['Consumed wall clock','No solver result credit against the authorized transient run; do not net it against the projected production cost.'],
 ['Inlet settings','The logged 8.00 m/s, 240° atmospheric inlet definition can carry as the case-specific inlet datum; rebuild the production dictionaries around it and the other five SOW cases.'],
],widths=[2.35,5.45],font_size=8.3)

add_heading(doc,'10. Signed disposition and stamp boundary',1)
add_callout(doc,'DISPOSITION','Returned for correction / transient re-run. A fourth steady solve is not authorized. One transient case is authorized for execution only after the time block in Section 5 is installed, the fine-study versus wall-mesh identity is reconciled, the study core count is recorded or the projection is re-baselined, and conforming fireFoam/EDC/fvDOM/LES and multi-region conjugate heat-transfer physics are rebuilt before execution.',fill='FFF2CC')
add_para(doc,'Stamp boundary language:',bold=True,size=9.4,space_after=2)
add_para(doc,'CFD thermal analysis only. Fire-resistance rating certified separately by others. This disposition does not certify, extend, or modify the assembly’s fire-resistance rating; it does not predict structural collapse, spalling, ember cast, fire spread beyond the modeled envelope, or survival of a particular structure in a particular wildfire. The ASTM E119 result and any Ironwood certification remain separate third-party fire-resistance documents and shall not be interchanged with the wildfire CFD result.',size=9.2)

# signatures table
sig=doc.add_table(rows=4,cols=2); sig.alignment=WD_TABLE_ALIGNMENT.CENTER; sig.style='Table Grid';
entries=[('Disposition by','Gordon Selby, PE — Owner & Principal Engineer\nArizona PE #48213\nSignature: /s/ Gordon Selby, PE\nDate: 10/10/2025'),('Reviewed by','Marguerite Falk, PE — Technical Director & Reviewing Engineer\nArizona PE #42798\nSignature: /s/ Marguerite Falk, PE\nDate: 10/10/2025'),('Disposition','RETURNED FOR CORRECTION / TRANSIENT RE-RUN AUTHORIZED'),('Stamp','[ PE STAMP — CFD THERMAL ANALYSIS ONLY ]')]
for i,(a,b) in enumerate(entries): sig.cell(i,0).text=a; sig.cell(i,1).text=b
set_col_widths(sig,[1.7,6.1]); format_table(sig,header=False,font_size=8.8,header_fill='17365D')
for i,row in enumerate(sig.rows):
    set_cell_shading(row.cells[0],'EAF2F8')
    for r in row.cells[0].paragraphs[0].runs: r.bold=True; r.font.color.rgb=RGBColor(23,54,93)
    if i==2:
        set_cell_shading(row.cells[1],'FFF2CC')
        for r in row.cells[1].paragraphs[0].runs: r.bold=True
    if i==3:
        set_cell_shading(row.cells[1],'F4F4F4')

doc.add_paragraph()
add_heading(doc,'11. Record references',1)
refs=[
'CFDME-2025-041/Case/logs/log.solve_20251009_attempt3.txt — third steady-solve attempt, residual plateau, monitor period, and 6 h 41 min wall clock.',
'CFDME-2025-041/Case/system/controlDict — live delivered control block.',
'CFDME-2025-041/Case/system_archive/OAS_case_setup_from_DWA.txt — inherited parent setup and non-conforming steady/high-altitude/non-reacting carry-forward statements.',
'CFDME-2025-041/Case/logs/log.snappyHexMesh_20251009.txt — revC fine production mesh, cell zones, mesh quality, and mesh-build wall clock.',
'CFDME-2025-041/Case/verification/three_grid_study_outputs.txt — three-grid LES resolution/sensitivity record, fine-grid period, D*/dx, Pope fraction, and 5 h 45 min / 40.00 s runtime basis; its fine-study grid/solver/core identity must be reconciled before using its slope as a production basis.',
'Firm/Standards/Reference_Cases/fireFoam_transient_controlDict.txt — firm reference transient control values.',
'20251009_Falk_runtime_projection_basis.eml — linear solver-wall-clock projection convention.',
'CFDME-2025-041-SOW-01 signed 10/08/2025 — six-case matrix, geometry of record, and scope boundary.'
]
for ref in refs: add_bullet(doc,ref)

# document properties
props=doc.core_properties; props.title='CFDME-2025-041 Transient Solve Disposition rev A'; props.subject='Signed disposition of third steady-solve attempt and transient authorization'; props.author='The CFD ME'; props.keywords='CFDME-2025-041, Ocotillo, transient LES, disposition'; props.comments='Issued 10/10/2025.'
# save
doc.save(OUT)
print(OUT)
