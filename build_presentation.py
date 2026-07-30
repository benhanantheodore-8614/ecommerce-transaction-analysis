"""
build_presentation.py
---------------------
Builds the thesis defence presentation as a PowerPoint file and exports it to
PDF.

The deck is generated from the same figures as the thesis document, so the
charts a viewer sees on screen are identical to those in the written report.
It runs to twenty slides structured for a fifteen-minute presentation followed
by questions:

    1       Title
    2       The problem
    3       Aim and research questions
    4       The dataset
    5       Methodology (CRISP-DM)
    6       The analytical pipeline
    7       Data cleaning
    8       Finding 1 - revenue concentration
    9       Pareto curve
    10      Product portfolio structure
    11      Finding 2 - temporal structure
    12      Seasonal decomposition
    13      The trading week
    14      Finding 3 - customer value
    15      Customer segments
    16      Segment validation
    17      The dashboard
    18      Business recommendations
    19      Contribution and limitations
    20      Conclusion

Usage:
    python build_presentation.py            build the .pptx and export the .pdf
    python build_presentation.py --no-pdf   build the .pptx only
"""

import argparse
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Emu, Inches, Pt

PROJECT_ROOT = Path(__file__).resolve().parent.parent
FIGURES_DIR = PROJECT_ROOT / "figures"
OUTPUT_DIR = PROJECT_ROOT / "outputs"
OUTPUT_DIR.mkdir(exist_ok=True)

PPTX_PATH = OUTPUT_DIR / "Thesis_Presentation.pptx"
PDF_PATH = OUTPUT_DIR / "Thesis_Presentation.pdf"

# 16:9 widescreen.
SLIDE_WIDTH = Inches(13.333)
SLIDE_HEIGHT = Inches(7.5)

FONT = "Times New Roman"

NAVY = RGBColor(0x2B, 0x3A, 0x4A)
BLUE = RGBColor(0x4C, 0x72, 0xB0)
ORANGE = RGBColor(0xDD, 0x84, 0x52)
GREEN = RGBColor(0x55, 0xA8, 0x68)
RED = RGBColor(0xC4, 0x4E, 0x52)
PURPLE = RGBColor(0x81, 0x72, 0xB3)
GREY = RGBColor(0x5B, 0x6B, 0x7C)
LIGHT = RGBColor(0xF4, 0xF6, 0xF8)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)


class DeckBuilder:
    """Thin helper over python-pptx for the layout patterns this deck uses."""

    def __init__(self):
        self.presentation = Presentation()
        self.presentation.slide_width = SLIDE_WIDTH
        self.presentation.slide_height = SLIDE_HEIGHT
        self.blank_layout = self.presentation.slide_layouts[6]
        self.slide_number = 0
        self.missing_figures = []

    # -- primitives --------------------------------------------------------

    def _new_slide(self):
        self.slide_number += 1
        return self.presentation.slides.add_slide(self.blank_layout)

    @staticmethod
    def _textbox(slide, left, top, width, height, text, size=18, bold=False,
                 colour=NAVY, align=PP_ALIGN.LEFT, italic=False, spacing=1.0):
        box = slide.shapes.add_textbox(left, top, width, height)
        frame = box.text_frame
        frame.word_wrap = True
        frame.vertical_anchor = MSO_ANCHOR.TOP

        for index, line in enumerate(text.split("\n")):
            paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
            paragraph.alignment = align
            paragraph.line_spacing = spacing
            run = paragraph.add_run()
            run.text = line
            run.font.name = FONT
            run.font.size = Pt(size)
            run.font.bold = bold
            run.font.italic = italic
            run.font.color.rgb = colour
        return box

    @staticmethod
    def _text_height(text, width_inches, size, bold=False, spacing=1.12):
        """Estimate the rendered height of *text* in inches.

        python-pptx cannot measure text, so a block laid out at a fixed vertical
        step will overlap its neighbour as soon as one entry wraps to more lines
        than the step allows.  This approximates the wrapped line count from the
        character width of the typeface at the given size, which is accurate
        enough to keep successive blocks clear of one another.
        """
        import math

        # Times New Roman averages roughly this many characters per inch at
        # one point; bold sets slightly wider so fits fewer per line.  The
        # figures are deliberately conservative — over-estimating a block's
        # height leaves a harmless gap, whereas under-estimating overlaps the
        # next block, which is the failure that actually shows.
        chars_per_inch = (136.0 if bold else 152.0) / size
        chars_per_line = max(8, int(width_inches * chars_per_inch))

        lines = 0
        for segment in text.split("\n"):
            lines += max(1, math.ceil(len(segment) / chars_per_line))

        line_height = size * 1.2 * spacing / 72.0
        return lines * line_height

    @staticmethod
    def _rectangle(slide, left, top, width, height, colour):
        from pptx.enum.shapes import MSO_SHAPE
        shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, left, top, width, height)
        shape.fill.solid()
        shape.fill.fore_color.rgb = colour
        shape.line.fill.background()
        shape.shadow.inherit = False
        return shape

    def _header(self, slide, title, subtitle=None):
        """Standard slide header: navy rule, title, optional subtitle."""
        self._rectangle(slide, Inches(0), Inches(0), SLIDE_WIDTH, Inches(0.09), BLUE)
        self._textbox(slide, Inches(0.6), Inches(0.3), Inches(12.1), Inches(0.7),
                      title, size=30, bold=True, colour=NAVY)
        if subtitle:
            self._textbox(slide, Inches(0.62), Inches(1.0), Inches(12.1),
                          Inches(0.45), subtitle, size=15, colour=GREY, italic=True)

    def _footer(self, slide):
        self._textbox(slide, Inches(11.9), Inches(6.95), Inches(0.9), Inches(0.35),
                      str(self.slide_number), size=11, colour=GREY,
                      align=PP_ALIGN.RIGHT)

    def _picture(self, slide, name, left, top, width=None, height=None):
        """Place a figure, scaling to fit the given box while keeping aspect."""
        path = FIGURES_DIR / f"{name}.png"
        if not path.exists():
            path = FIGURES_DIR / "dashboard" / f"{name}.png"
        if not path.exists():
            self.missing_figures.append(name)
            print(f"    MISSING FIGURE: {name}")
            return None

        if width and height:
            # Fit inside the box without distorting the image.
            from PIL import Image
            with Image.open(path) as image:
                ratio = image.width / image.height
            box_ratio = width / height
            if ratio > box_ratio:
                final_width, final_height = width, int(width / ratio)
                left_offset, top_offset = 0, int((height - final_height) / 2)
            else:
                final_height, final_width = height, int(height * ratio)
                top_offset, left_offset = 0, int((width - final_width) / 2)
            return slide.shapes.add_picture(
                str(path), left + Emu(left_offset), top + Emu(top_offset),
                width=Emu(final_width), height=Emu(final_height))

        return slide.shapes.add_picture(str(path), left, top, width=width,
                                        height=height)

    # -- slide patterns ----------------------------------------------------

    def title_slide(self, title, subtitle, author, date):
        slide = self._new_slide()
        self._rectangle(slide, Inches(0), Inches(0), SLIDE_WIDTH, SLIDE_HEIGHT, NAVY)
        self._rectangle(slide, Inches(0), Inches(2.72), SLIDE_WIDTH, Inches(0.05), ORANGE)

        self._textbox(slide, Inches(1.0), Inches(1.55), Inches(11.3), Inches(1.2),
                      title, size=36, bold=True, colour=WHITE,
                      align=PP_ALIGN.CENTER, spacing=1.15)
        self._textbox(slide, Inches(1.0), Inches(3.0), Inches(11.3), Inches(0.6),
                      subtitle, size=19, colour=RGBColor(0xC8, 0xD4, 0xE2),
                      align=PP_ALIGN.CENTER, italic=True)
        self._textbox(slide, Inches(1.0), Inches(4.5), Inches(11.3), Inches(0.5),
                      author, size=22, bold=True, colour=WHITE,
                      align=PP_ALIGN.CENTER)
        self._textbox(slide, Inches(1.0), Inches(5.15), Inches(11.3), Inches(0.4),
                      "Final Thesis Report", size=15,
                      colour=RGBColor(0xC8, 0xD4, 0xE2), align=PP_ALIGN.CENTER)
        self._textbox(slide, Inches(1.0), Inches(6.2), Inches(11.3), Inches(0.4),
                      date, size=15, colour=RGBColor(0xC8, 0xD4, 0xE2),
                      align=PP_ALIGN.CENTER)
        return slide

    def bullets_slide(self, title, subtitle, bullets, size=19):
        slide = self._new_slide()
        self._header(slide, title, subtitle)
        width_inches = 11.7
        top = Inches(1.75)
        for text, is_bold in bullets:
            colour = NAVY if is_bold else GREY
            height = self._text_height(text, width_inches, size, is_bold, 1.1)
            self._textbox(slide, Inches(0.85), top, Inches(width_inches),
                          Inches(max(height, 0.35)), text, size=size,
                          bold=is_bold, colour=colour, spacing=1.1)
            # A small gap after each block, slightly larger after a bold lead-in.
            top += Inches(height + (0.14 if is_bold else 0.10))
        self._footer(slide)
        return slide

    def figure_slide(self, title, subtitle, figure_name, caption=None):
        """A full-width figure with an optional takeaway line beneath it."""
        slide = self._new_slide()
        self._header(slide, title, subtitle)

        picture_height = Inches(4.5) if caption else Inches(5.1)
        self._picture(slide, figure_name, Inches(1.4), Inches(1.65),
                      width=Inches(10.5), height=picture_height)

        if caption:
            self._rectangle(slide, Inches(0.85), Inches(6.28), Inches(11.6),
                            Inches(0.72), LIGHT)
            self._rectangle(slide, Inches(0.85), Inches(6.28), Inches(0.07),
                            Inches(0.72), ORANGE)
            self._textbox(slide, Inches(1.12), Inches(6.42), Inches(11.2),
                          Inches(0.55), caption, size=15, bold=True, colour=NAVY)
        self._footer(slide)
        return slide

    def split_slide(self, title, subtitle, figure_name, points):
        """A figure on the left with supporting points on the right."""
        slide = self._new_slide()
        self._header(slide, title, subtitle)

        self._picture(slide, figure_name, Inches(0.55), Inches(1.7),
                      width=Inches(7.5), height=Inches(4.9))

        width_inches = 4.45
        top = Inches(1.9)
        for text, is_bold in points:
            size = 15 if is_bold else 13.5
            height = self._text_height(text, width_inches, size, is_bold, 1.12)
            self._textbox(slide, Inches(8.35), top, Inches(width_inches),
                          Inches(max(height, 0.3)), text, size=size,
                          bold=is_bold, colour=NAVY if is_bold else GREY,
                          spacing=1.12)
            top += Inches(height + (0.16 if is_bold else 0.12))
        self._footer(slide)
        return slide

    def metrics_slide(self, title, subtitle, metrics, footnote=None):
        """A row of large headline figures with captions beneath."""
        slide = self._new_slide()
        self._header(slide, title, subtitle)

        count = len(metrics)
        gap = Inches(0.28)
        total = SLIDE_WIDTH - Inches(1.7)
        card_width = int((total - gap * (count - 1)) / count)
        left = Inches(0.85)
        colours = [BLUE, ORANGE, GREEN, RED, PURPLE]

        for index, (value, label, detail) in enumerate(metrics):
            self._rectangle(slide, left, Inches(2.15), Emu(card_width),
                            Inches(2.75), LIGHT)
            self._rectangle(slide, left, Inches(2.15), Emu(card_width),
                            Inches(0.09), colours[index % len(colours)])
            self._textbox(slide, left, Inches(2.55), Emu(card_width), Inches(1.0),
                          value, size=40, bold=True,
                          colour=colours[index % len(colours)],
                          align=PP_ALIGN.CENTER)
            self._textbox(slide, left, Inches(3.55), Emu(card_width), Inches(0.5),
                          label, size=15, bold=True, colour=NAVY,
                          align=PP_ALIGN.CENTER)
            self._textbox(slide, left, Inches(4.02), Emu(card_width), Inches(0.8),
                          detail, size=12, colour=GREY, align=PP_ALIGN.CENTER,
                          spacing=1.15)
            left = Emu(left + card_width + gap)

        if footnote:
            self._textbox(slide, Inches(0.85), Inches(5.35), Inches(11.6),
                          Inches(1.2), footnote, size=16, colour=GREY,
                          spacing=1.2)
        self._footer(slide)
        return slide

    def closing_slide(self, title, lines):
        slide = self._new_slide()
        self._rectangle(slide, Inches(0), Inches(0), SLIDE_WIDTH, SLIDE_HEIGHT, NAVY)
        self._textbox(slide, Inches(1.0), Inches(1.5), Inches(11.3), Inches(0.9),
                      title, size=34, bold=True, colour=WHITE,
                      align=PP_ALIGN.CENTER)
        self._rectangle(slide, Inches(5.4), Inches(2.6), Inches(2.5), Inches(0.05),
                        ORANGE)
        top = Inches(3.15)
        for line in lines:
            self._textbox(slide, Inches(1.4), top, Inches(10.5), Inches(0.6),
                          line, size=18, colour=RGBColor(0xC8, 0xD4, 0xE2),
                          align=PP_ALIGN.CENTER, spacing=1.15)
            top += Inches(0.62)
        return slide

    def save(self, path):
        self.presentation.save(path)
        print(f"  PPTX written: {path.name}  ({self.slide_number} slides)")


# ---------------------------------------------------------------------------
# Deck content
# ---------------------------------------------------------------------------

def build_deck() -> DeckBuilder:
    deck = DeckBuilder()

    # 1 -------------------------------------------------------------------
    deck.title_slide(
        "Exploratory Analysis of E-Commerce\nTransactional Data",
        "A Methodological Framework for Retail Insights",
        "Benhanan Theodore",
        "July 2026",
    )

    # 2 -------------------------------------------------------------------
    deck.bullets_slide(
        "The Problem", "Retailers hold the data but not the method",
        [
            ("Online retailers collect detailed transaction records as a "
             "by-product of trading.", False),
            ("Turning those records into decisions remains difficult, for four "
             "reasons:", False),
            ("Data quality", True),
            ("22.8% of records in this dataset lack a customer identifier; "
             "cancellations, duplicates and service charges contaminate any "
             "naive calculation.", False),
            ("Analytical method", True),
            ("Knowing which questions to ask is not obvious; monthly revenue "
             "alone supports no decision.", False),
            ("Communication", True),
            ("Findings that never reach a decision-maker in a usable form "
             "change nothing.", False),
            ("Reproducibility", True),
            ("Most published work uses private data and omits the code, so it "
             "cannot be verified or adapted.", False),
        ],
        size=17,
    )

    # 3 -------------------------------------------------------------------
    deck.bullets_slide(
        "Aim and Research Questions", "What the study set out to establish",
        [
            ("Aim", True),
            ("Develop and demonstrate a practical, reproducible methodology for "
             "exploring e-commerce transaction data, combining database "
             "querying, statistical analysis and interactive visualisation.", False),
            ("RQ1  How can these three components be combined into a coherent "
             "workflow?", False),
            ("RQ2  Does a small number of products generate most of the revenue?", False),
            ("RQ3  What temporal patterns exist in the sales data?", False),
            ("RQ4  Can customers be meaningfully segmented by purchasing "
             "behaviour?", False),
            ("RQ5  How can findings be visualised for non-technical "
             "stakeholders?", False),
            ("Deliberately excluded:  predictive modelling, causal inference, "
             "external data.", True),
        ],
        size=17,
    )

    # 4 -------------------------------------------------------------------
    deck.metrics_slide(
        "The Dataset", "UCI Online Retail II  ·  a UK-based online gift retailer",
        [
            ("1.07M", "Raw records", "December 2009 to\nDecember 2011"),
            ("790,704", "After cleaning", "25.9% removed by\nseven documented rules"),
            ("4,620", "Products", "distinct stock codes\nin the catalogue"),
            ("5,852", "Customers", "identified customers\nacross 41 countries"),
            ("£17.4M", "Revenue", "on 10.7 million\nunits sold"),
        ],
        "Selected because it is public, genuinely messy, spans two full "
        "Christmas trading peaks, and carries customer identifiers.\n"
        "Every figure in this presentation can be regenerated from the raw file "
        "by the supplied code.",
    )

    # 5 -------------------------------------------------------------------
    deck.split_slide(
        "Methodology", "CRISP-DM, adapted for descriptive rather than predictive work",
        "figure_3_1_crisp_dm",
        [
            ("Why CRISP-DM", True),
            ("It brackets the technical work with business understanding at the "
             "start and deployment at the end.", False),
            ("Adaptation", True),
            ("The modelling phase becomes the analytical phase; evaluation asks "
             "whether the questions were answered, not whether a model is "
             "accurate.", False),
            ("Iteration in practice", True),
            ("Two feedback loops were exercised: profiling revised the trend "
             "question, and evaluation sent service codes back to cleaning.", False),
        ],
    )

    # 6 -------------------------------------------------------------------
    deck.split_slide(
        "The Analytical Pipeline", "Six modules, each independently executable",
        "figure_3_2_analytical_workflow",
        [
            ("Division of labour", True),
            ("SQL for aggregation, ranking and banding.", False),
            ("Python for statistics, transformation and every figure.", False),
            ("Dash for interrogation of slices not anticipated in advance.", False),
            ("Reproducibility by design", True),
            ("Each stage persists its output, so no stage is recomputed "
             "unnecessarily.", False),
            ("All parameters live in one configuration module; random seeds are "
             "fixed; the recency snapshot is tied to the data, not the clock.", False),
        ],
    )

    # 7 -------------------------------------------------------------------
    deck.bullets_slide(
        "Data Cleaning", "Seven rules, every one audited",
        [
            ("R1  Remove missing Customer ID          −243,007      (87.8% of all "
             "removals)", False),
            ("R2  Remove cancelled invoices             −18,744", False),
            ("R3  Remove non-product stock codes    −2,925", False),
            ("R4  Remove Quantity ≤ 0                            −0", False),
            ("R5  Remove Price ≤ 0                                 −61", False),
            ("R6  Remove exact duplicate rows          −11,930", False),
            ("R7  Remove missing Description             −0", False),
            ("1,067,371  →  790,704 records   (25.9% removed)", True),
            ("Rules 4 and 7 remove nothing because those records are already "
             "contained in earlier exclusions. They are retained because they "
             "document the analytical intent.", False),
            ("The audit is the point: a reader who disagrees with any rule can "
             "see exactly what reversing it would change.", True),
        ],
        size=16,
    )

    # 8 -------------------------------------------------------------------
    deck.metrics_slide(
        "Finding 1: Revenue Is Concentrated", "RQ2  ·  product portfolio structure",
        [
            ("78.3%", "of revenue", "from the top 20%\nof products"),
            ("0.750", "Gini coefficient", "comparable to the most\nunequal income "
                                          "distributions"),
            ("46", "products", "just 1% of the catalogue,\ngenerating 18.8% of revenue"),
            ("−1.71", "power-law exponent", "R² = 0.719 on the\nrank-size fit"),
        ],
        "Half of all revenue comes from 276 products — 6.0% of the catalogue. "
        "The bottom half of the catalogue contributes 4.4%.\n"
        "The tail is long but not fat: assortment breadth and revenue breadth "
        "are different properties.",
    )

    # 9 -------------------------------------------------------------------
    deck.figure_slide(
        "Revenue Concentration", "The Pareto curve, with the 80% threshold marked",
        "figure_4_3_pareto_curve",
        "997 of 4,620 products — 21.6% of the catalogue — generate 80% of revenue.",
    )

    # 10 ------------------------------------------------------------------
    deck.split_slide(
        "Volume Leaders Are Not Revenue Leaders",
        "A divergence the concentration measures do not capture",
        "figure_4_2_top_products_units",
        [
            ("The two rankings share only a minority of their members.", True),
            ("High-volume items are predominantly low-priced consumables. "
             "They consume warehouse handling capacity out of all proportion "
             "to the revenue they contribute.", False),
            ("Why it matters", True),
            ("Inventory and fulfilment planning are driven by units. "
             "Margin management is driven by revenue.", False),
            ("A retailer ranking products on one measure alone will "
             "misallocate either warehouse capacity or promotional attention.", False),
            ("Recommendation: maintain both rankings.", True),
        ],
    )

    # 11 ------------------------------------------------------------------
    deck.metrics_slide(
        "Finding 2: Strong Temporal Structure", "RQ3  ·  three scales, all stable",
        [
            ("55.2%", "of revenue", "in four hours,\n10:00 to 14:00"),
            ("34.3%", "of daily variance", "explained by the weekly\ncycle — more "
                                           "than the trend"),
            ("0.06%", "of revenue", "on Saturdays: effectively\nno trading at all"),
            ("156 / 69", "seasonal index", "November peak against\nFebruary trough"),
        ],
        "Read together, these patterns identify a business-to-business wholesale "
        "profile — office-hours ordering, no weekend trade,\n21.6 products per "
        "order, £475 mean order value. No single measure establishes this; the "
        "combination does.",
    )

    # 12 ------------------------------------------------------------------
    deck.figure_slide(
        "Seasonal Decomposition",
        "Daily revenue separated into trend, weekly cycle and residual",
        "figure_4_11_seasonal_decomposition",
        "The weekly cycle is stable across two years and explains more variance "
        "(34.3%) than the trend (29.1%).",
    )

    # 13 ------------------------------------------------------------------
    deck.figure_slide(
        "The Trading Week", "Where the business actually earns",
        "figure_4_14_weekday_hour_heatmap",
        "Tuesday to Thursday, 10:00 to 15:00. The Saturday row is empty. "
        "Sunday shows a distinct, narrower profile.",
    )

    # 14 ------------------------------------------------------------------
    deck.figure_slide(
        "Finding 3: Customer Value Is More Concentrated Than Product Revenue",
        "RQ4  ·  concentration of customer lifetime value",
        "figure_4_21_customer_value_concentration",
        "The highest-spending 10% of customers — 586 people — generate 64.0% of "
        "all revenue.",
    )

    # 15 ------------------------------------------------------------------
    deck.figure_slide(
        "Customer Segments", "Eleven RFM segments, ordered by revenue contribution",
        "figure_4_19_segment_sizes",
        "Champions: 15.0% of customers, 53.3% of revenue. With Loyal Customers, "
        "36.5% of customers produce 82.5% of revenue.",
    )

    # 16 ------------------------------------------------------------------
    deck.split_slide(
        "Validation and a Retention Priority",
        "An independent clustering, and the segment it isolates",
        "figure_4_23_cluster_profiles",
        [
            ("Independent k-means clustering corroborates the rule-based "
             "segments.", True),
            ("98.2% of Lost and 96.4% of At Risk customers fall into single "
             "clusters. Cluster 2 — 20.2% of customers, 73.4% of revenue — "
             "matches the high-value core.", False),
            ("It does not reproduce the Champions / Loyal boundary, which is a "
             "rule convention rather than a discontinuity in the data. "
             "Reported, not concealed.", False),
            ("Cannot Lose Them: 44 customers", True),
            ("Mean spend £10,571 — identical to Champions — but a mean recency "
             "of 326 days. Small enough to telephone individually.", False),
        ],
    )

    # 17 ------------------------------------------------------------------
    deck.figure_slide(
        "RQ5: The Dashboard", "Overview first, zoom and filter, details on demand",
        "dashboard_overview",
        "Three global filters apply across all four tabs, so a question asked of "
        "one dimension is answered across all of them.",
    )

    # 18 ------------------------------------------------------------------
    deck.bullets_slide(
        "Business Recommendations", "Each traceable to a specific finding",
        [
            ("1.  Guarantee availability on the 997 products generating 80% of "
             "revenue — 21.6% of the catalogue, so operationally feasible.", False),
            ("2.  Maintain volume and revenue rankings separately: warehouse "
             "capacity against one, promotion against the other.", False),
            ("3.  Contact the 44 Cannot Lose Them accounts individually. Champion-"
             "level spend, eleven months inactive.", False),
            ("4.  Plan capacity against the weekly cycle, inventory against the "
             "annual one.", False),
            ("5.  Investigate export market structure before expanding it — "
             "Irish revenue rests on three customers.", False),
            ("6.  Instrument the second purchase: 27.7% of customers bought "
             "exactly once.", False),
            ("All six derived from transaction records alone. No external data, "
             "no predictive model.", True),
        ],
        size=17,
    )

    # 19 ------------------------------------------------------------------
    deck.bullets_slide(
        "Contribution and Limitations", "What this establishes, and what it does not",
        [
            ("Contribution", True),
            ("A documented, executable demonstration of a complete exploratory "
             "workflow — with the between-stage decisions stated, which is "
             "precisely what published accounts omit.", False),
            ("Public data, public code: every figure verifiable, the workflow "
             "adaptable, total software cost zero.", False),
            ("Limitations", True),
            ("No margin data — every concentration result is a revenue result, "
             "not a profit result. This is the most consequential gap.", False),
            ("22.8% of records excluded for lacking a customer identifier.", False),
            ("Single retailer, historical window, cancellations removed rather "
             "than netted, and no user evaluation of the dashboard.", False),
        ],
        size=17,
    )

    # 20 ------------------------------------------------------------------
    deck.closing_slide(
        "Conclusion",
        [
            "A rigorous descriptive analysis — with no predictive model at all —",
            "produced a full characterisation of a business and six operational "
            "recommendations.",
            "",
            "The value came from method, not from algorithmic sophistication:",
            "cleaning deliberately and recording it, choosing aggregations that "
            "answer defined questions,",
            "measuring the same thing several ways, and presenting the result so "
            "it can be acted on.",
            "",
            "Thank you.  Questions welcome.",
        ],
    )

    return deck


def export_pdf(pptx_path: Path, pdf_path: Path) -> bool:
    """Export the deck to PDF using PowerPoint."""
    try:
        import win32com.client as win32
    except ImportError:
        print("  pywin32 not installed; skipping PDF export")
        return False

    powerpoint = None
    presentation = None
    try:
        powerpoint = win32.DispatchEx("PowerPoint.Application")
        presentation = powerpoint.Presentations.Open(str(pptx_path),
                                                     WithWindow=False)
        presentation.SaveAs(str(pdf_path), 32)  # 32 = ppSaveAsPDF
        presentation.Close()
        presentation = None
        powerpoint.Quit()
        powerpoint = None
        print(f"  PDF exported: {pdf_path.name}")
        return True
    except Exception as error:                          # noqa: BLE001
        print(f"  PDF export failed: {error}")
        try:
            if presentation is not None:
                presentation.Close()
            if powerpoint is not None:
                powerpoint.Quit()
        except Exception:                               # noqa: BLE001
            pass
        return False


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-pdf", action="store_true")
    arguments = parser.parse_args()

    print("=" * 70)
    print("BUILDING THESIS PRESENTATION")
    print("=" * 70)

    deck = build_deck()
    deck.save(PPTX_PATH)

    if deck.missing_figures:
        print("  MISSING FIGURES:")
        for name in deck.missing_figures:
            print(f"    - {name}")

    if not arguments.no_pdf:
        print("\nExporting PDF ...")
        export_pdf(PPTX_PATH, PDF_PATH)

    print("\nBuild complete.")


if __name__ == "__main__":
    main()
