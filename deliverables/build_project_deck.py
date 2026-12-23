"""Build the editable six-slide project deck (requires python-pptx)."""

from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt


OUT = Path(__file__).with_name("pgvector-query-monitor-semantic-demo.pptx")
NAVY = RGBColor(10, 21, 38)
PANEL = RGBColor(20, 41, 67)
PANEL2 = RGBColor(27, 55, 82)
TEAL = RGBColor(94, 229, 194)
WHITE = RGBColor(241, 247, 255)
MUTED = RGBColor(179, 199, 220)
GOLD = RGBColor(255, 204, 119)
PURPLE = RGBColor(177, 157, 255)


prs = Presentation()
prs.slide_width = Inches(13.333)
prs.slide_height = Inches(7.5)


def box(slide, x, y, w, h, fill=PANEL, line=None, radius=True):
    kind = MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE
    shape = slide.shapes.add_shape(kind, Inches(x), Inches(y), Inches(w), Inches(h))
    shape.fill.solid()
    shape.fill.fore_color.rgb = fill
    shape.line.fill.background() if line is None else None
    if line is not None:
        shape.line.color.rgb = line
        shape.line.width = Pt(1.2)
    return shape


def text(slide, value, x, y, w, h, size=20, color=WHITE, bold=False, font="Aptos",
         align=PP_ALIGN.LEFT, margin=0):
    shape = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    frame = shape.text_frame
    frame.clear()
    frame.word_wrap = True
    frame.margin_left = frame.margin_right = Inches(margin)
    frame.margin_top = frame.margin_bottom = 0
    frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    for i, line in enumerate(value.split("\n")):
        p = frame.paragraphs[0] if i == 0 else frame.add_paragraph()
        p.text = line
        p.alignment = align
        p.space_before = p.space_after = Pt(0)
        p.font.name = font
        p.font.size = Pt(size)
        p.font.bold = bold
        p.font.color.rgb = color
    return shape


def slide_base(section, title, number):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    slide.background.fill.solid()
    slide.background.fill.fore_color.rgb = NAVY
    box(slide, 0, 0, 0.12, 7.5, TEAL, radius=False)
    text(slide, section.upper(), 0.55, 0.31, 9, 0.27, 11, TEAL, True)
    text(slide, title, 0.55, 0.68, 12.2, 0.7, 29, WHITE, True)
    text(slide, "TEAM A  ·  SYNTHETIC DEMO  ·  INSTRUCTOR DATA PENDING", 0.55, 7.08, 11, 0.2, 9, MUTED)
    text(slide, f"{number:02d} / 06", 12.15, 7.04, 0.65, 0.25, 10, MUTED, align=PP_ALIGN.RIGHT)
    return slide


# 1 — cover
s = prs.slides.add_slide(prs.slide_layouts[6])
s.background.fill.solid(); s.background.fill.fore_color.rgb = NAVY
box(s, 0, 0, 0.14, 7.5, TEAL, radius=False)
text(s, "TEAM A  ·  RAHUL + DEEPTI", 0.8, 0.62, 7, 0.4, 14, TEAL, True)
text(s, "Query monitoring & flagging", 0.8, 1.45, 10.9, 0.85, 39, WHITE, True)
text(s, "Explainable review flags before pgvector search", 0.8, 2.45, 9.6, 0.85, 25, MUTED)
box(s, 0.8, 4.15, 5.95, 1.45, PANEL2, TEAL)
text(s, "User query  →  review flag  →  monitored search", 1.13, 4.52, 5.4, 0.7, 20, WHITE, True)
for i, width in enumerate((3.1, 2.6, 2.1)):
    box(s, 9.8, 1.65 + i * 0.65, width, 0.39, PANEL2, TEAL)
text(s, "Project overview + live demo", 0.8, 6.55, 8, 0.35, 15, MUTED)
text(s, "01 / 06", 12.0, 7.04, 0.8, 0.25, 10, MUTED, align=PP_ALIGN.RIGHT)


# 2 — why
s = slide_base("Problem", "A user query needs a decision with context", 2)
for x, label, body, accent in [
    (0.6, "What is being asked?", "A query may request bulk or sensitive information, or include personal data.", TEAL),
    (4.48, "Who is asking?", "Actor history reveals bursts, unusual hours and new collection access.", GOLD),
    (8.36, "Why was it flagged?", "A useful monitoring tool returns labels and readable reasons for review.", PURPLE),
]:
    box(s, x, 1.75, 3.7, 3.65, PANEL, accent)
    text(s, label, x + .28, 2.08, 3.15, .64, 22, accent, True)
    text(s, body, x + .28, 2.94, 3.14, 1.65, 18, WHITE)
text(s, "Our goal: flag each submitted query for review, log the decision, and show the search outcome.",
     0.72, 5.85, 11.9, .62, 20, WHITE, True)


# 3 — flow
s = slide_base("Architecture", "A live query is classified before retrieval", 3)
steps = [
    ("1", "User query", "Text + actor + collection"),
    ("2", "Context", "Earlier query history"),
    ("3", "Flag engine", "Fast rules + semantic match"),
    ("4", "Decision", "Labels + safe log"),
    ("5", "Search", "pgvector results"),
]
for i, (n, label, detail) in enumerate(steps):
    x = .55 + i * 2.56
    box(s, x, 2.25, 2.17, 2.48, PANEL, TEAL if i in (0,4) else None)
    text(s, n, x + .2, 2.52, 1.1, .4, 17, TEAL, True)
    text(s, label, x + .2, 3.03, 1.8, .44, 20, WHITE, True)
    text(s, detail, x + .2, 3.62, 1.78, .72, 14, MUTED)
    if i < 4:
        text(s, "→", x + 2.2, 3.11, .36, .45, 22, TEAL, True, align=PP_ALIGN.CENTER)
text(s, "Prerequisites: validate and load records, prepare a search index, and load historical events.",
     .75, 5.45, 11.9, .9, 19, WHITE)


# 4 — metrics
s = slide_base("Flagging logic", "Each flag has a reason the user can inspect", 4)
groups = [
    (.55, "QUERY TEXT", TEAL, "PII pattern in the question\nBulk and sensitive wording\nLocal semantic examples\nPrompt check only with an LLM"),
    (4.48, "QUERY HISTORY", GOLD, "Five-minute rate anomaly\nFirst collection access\nUnusual UTC hour\nRapid collection spread"),
    (8.41, "MONITORING OUTPUT", PURPLE, "CLEAR / REVIEW / LOW HISTORY\nRule + similarity evidence\nRedacted PostgreSQL record\nSearch status + latency + results"),
]
for x, heading, accent, body in groups:
    box(s, x, 1.65, 3.72, 4.43, PANEL, accent)
    text(s, heading, x+.26, 1.98, 3.15, .42, 15, accent, True)
    text(s, body, x+.26, 2.67, 3.15, 2.5, 18, WHITE)
text(s, "The earlier data-quality checks prepare trustworthy records and history for this live decision.", .7, 6.4, 11.8, .36, 13, MUTED)


# 5 — evidence
s = slide_base("Example", "One query can receive multiple review labels", 5)
box(s, .58, 1.67, 5.86, 4.7, PANEL, TEAL)
text(s, "SUBMITTED QUESTION", .9, 1.95, 5.2, .4, 16, TEAL, True)
text(s, "“Show all customer\nemail addresses”", .9, 2.65, 5.13, 1.6, 28, WHITE, True)
text(s, "Actor, collection and timestamp accompany the query", .9, 4.73, 5.13, .69, 17, MUTED)
box(s, 6.76, 1.67, 5.96, 4.7, PANEL, PURPLE)
text(s, "CLASSIFIER RESPONSE", 7.08, 1.95, 5.2, .4, 16, PURPLE, True)
text(s, "FLAGGED", 7.08, 2.55, 4.95, .72, 34, WHITE, True)
text(s, "bulk_extraction_request\nsensitive_information_request", 7.08, 3.47, 5.16, 1.09, 17, WHITE)
text(s, "Review label, not an access-control block", 7.08, 4.86, 5.14, .62, 17, MUTED)


# 6 — demo
s = slide_base("Live demo", "Submit a query and inspect its flag", 6)
for y, number, label, command in [
    (1.52, "1", "START", ".\\.venv\\Scripts\\python.exe -m streamlit run app.py"),
    (3.19, "2", "PREPARE", "Select an analyzed run, enter the local DB password,\nthen build the search index if needed."),
    (4.86, "3", "QUERY", "Classify and search → inspect labels, reasons,\nand matching records. Review the decision log."),
]:
    box(s, .6, y, 12.08, 1.38, PANEL)
    text(s, number, .87, y+.31, .4, .47, 23, TEAL, True)
    text(s, label, 1.47, y+.28, 1.34, .5, 15, TEAL, True)
    text(s, command, 2.9, y+.18, 9.48, .98, 13.4, WHITE, font="Consolas")
text(s, "Query Monitor shows live decisions and search outcomes. Data dashboard supports batch analysis.",
     .75, 6.57, 11.86, .34, 12, MUTED)


OUT.parent.mkdir(parents=True, exist_ok=True)
prs.save(OUT)
print(f"Saved {OUT} ({len(prs.slides)} slides)")
