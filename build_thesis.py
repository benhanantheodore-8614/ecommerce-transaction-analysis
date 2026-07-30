"""
build_thesis.py
---------------
Assembles the final thesis document from the plain-text content files in
`thesis/content/`, applying the formatting mandated by the programme's
formatting guide, and exports it to PDF.

Formatting applied (taken from the supplied `formatting guide/` templates):

    Paper           A4 (210 x 297 mm)
    Margins         left 3.0 cm, right 2.0 cm, top 2.5 cm, bottom 2.5 cm
    Header/footer   1.25 cm
    Body font       Times New Roman 12 pt
    Chapter titles  Times New Roman 16 pt bold, centred
    Line spacing    1.5 throughout the body
    Alignment       justified
    Page numbers    centred in the footer; roman for front matter,
                    arabic restarting at 1 for the body
    Page breaks     before every chapter title
    Captions        figure captions below the figure, table captions above
                    the table

The content files use a small markup language so that the prose stays readable
and easy to edit:

    # CHAPTER 4|ANALYSIS          new chapter (forces a page break)
    ## 4.1 Section title          first-level section
    ### 4.1.1 Sub-section         second level
    #### 4.1.1.1 Sub-sub-section  third level
    @ FRONT Abstract              unnumbered front-matter heading
    plain text                    a justified body paragraph
    - item                        bullet
    1. item                       numbered item
    [FIG name | caption | width]  figure from figures/, caption below
    [TAB name | caption | opts]   table from tables/,  caption above
    [TOC] [LOT] [LOF]             auto-updating field placeholders
    [PAGEBREAK] [SECTION-BODY]    layout controls

Usage:
    python build_thesis.py            build the .docx and export the .pdf
    python build_thesis.py --no-pdf   build the .docx only
"""

import argparse
import re
import sys
from pathlib import Path

import pandas as pd
from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CONTENT_DIR = Path(__file__).resolve().parent / "content"
FIGURES_DIR = PROJECT_ROOT / "figures"
TABLES_DIR = PROJECT_ROOT / "tables"
OUTPUT_DIR = PROJECT_ROOT / "outputs"
OUTPUT_DIR.mkdir(exist_ok=True)

DOCX_PATH = OUTPUT_DIR / "Final_Thesis.docx"
PDF_PATH = OUTPUT_DIR / "Final_Thesis.pdf"

# Content files are assembled in this order.
CONTENT_FILES = [
    "00_front_matter.txt",
    "01_chapter1.txt",
    "02_chapter2.txt",
    "03_chapter3.txt",
    "04_chapter4.txt",
    "05_chapter5.txt",
    "06_chapter6.txt",
    "07_references.txt",
    "08_appendices.txt",
]

FONT_NAME = "Times New Roman"
BODY_SIZE = Pt(12)
CHAPTER_SIZE = Pt(16)
CAPTION_SIZE = Pt(11)
TABLE_SIZE = Pt(9)
LINE_SPACING = 1.5

# Usable text width with 3 cm and 2 cm side margins on A4.
USABLE_WIDTH_CM = 21.0 - 3.0 - 2.0

# Default figure width.  Narrower than the full text column: at full width the
# landscape figures used here consume close to half a page each, which across
# 29 figures costs more pages than the added detail is worth.
DEFAULT_FIGURE_WIDTH_CM = 9.0

# Maximum rendered height of a figure.  Width alone does not bound how much of
# a page a figure consumes: a square figure at 9 cm wide is 9 cm tall, half
# again as deep as a landscape chart at the same width.  Capping the height
# keeps the tall and square figures — the process diagrams and the dashboard
# screenshots — from dominating their pages.
MAX_FIGURE_HEIGHT_CM = 7.5

# Heading indents taken from the formatting guide.
INDENT_LEVEL_2 = Cm(1.27)
INDENT_LEVEL_3 = Cm(1.90)

# Source-code listings are emitted in chunks of this many lines per paragraph.
# See ThesisBuilder.code_block for why this matters.
CODE_LINES_PER_PARAGRAPH = 40


# ===========================================================================
# Low-level Word XML helpers
# ===========================================================================

def set_run_font(run, size=BODY_SIZE, bold=False, italic=False,
                 name=FONT_NAME) -> None:
    """Force a font on a run, including the East-Asian slot.

    Setting only `run.font.name` leaves the East-Asian font unset, which lets
    Word substitute a different typeface for some characters.  Writing the
    rFonts element directly avoids that.
    """
    run.font.size = size
    run.bold = bold
    run.italic = italic
    run.font.name = name
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    for attribute in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        rfonts.set(qn(attribute), name)


def add_field(paragraph, instruction: str, placeholder: str = "") -> None:
    """Insert a Word field code such as PAGE or TOC into *paragraph*.

    The field is written as the begin/instrText/separate/result/end run
    sequence Word expects.  The placeholder text is what appears until the
    field is updated; `update_fields_and_export_pdf` refreshes them all.
    """
    run = paragraph.add_run()
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    run._element.append(begin)

    run = paragraph.add_run()
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = instruction
    run._element.append(instr)

    run = paragraph.add_run()
    separate = OxmlElement("w:fldChar")
    separate.set(qn("w:fldCharType"), "separate")
    run._element.append(separate)

    if placeholder:
        text_run = paragraph.add_run(placeholder)
        set_run_font(text_run)

    run = paragraph.add_run()
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._element.append(end)


def set_page_numbering(section, number_format: str, start=None,
                       restart: bool = False) -> None:
    """Configure the page-number format and restart behaviour of *section*.

    `number_format` is an OOXML numbering format such as "decimal" or
    "lowerRoman".  Passing `restart=True` with a `start` value makes numbering
    begin again at that value in this section, which is how the body of the
    thesis restarts at arabic 1 after the roman-numbered front matter.
    """
    sect_pr = section._sectPr
    for existing in sect_pr.findall(qn("w:pgNumType")):
        sect_pr.remove(existing)

    pg_num = OxmlElement("w:pgNumType")
    # w:fmt must be written before w:start: Word validates pgNumType attributes
    # in schema order and silently drops attributes that appear out of sequence.
    pg_num.set(qn("w:fmt"), number_format)
    if restart and start is not None:
        pg_num.set(qn("w:start"), str(start))

    # pgNumType must sit after pgMar in the element ordering Word accepts.
    pg_mar = sect_pr.find(qn("w:pgMar"))
    if pg_mar is not None:
        pg_mar.addnext(pg_num)
    else:
        sect_pr.append(pg_num)


def add_footer_page_number(section) -> None:
    """Put a centred PAGE field in the footer of *section*."""
    section.footer.is_linked_to_previous = False
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    footer.paragraph_format.space_before = Pt(0)
    footer.paragraph_format.space_after = Pt(0)
    for run in list(footer.runs):
        run._element.getparent().remove(run._element)
    add_field(footer, " PAGE ", "1")
    for run in footer.runs:
        set_run_font(run)


def clear_footer(section) -> None:
    """Remove any footer content, used for the cover page."""
    section.footer.is_linked_to_previous = False
    for paragraph in section.footer.paragraphs:
        for run in list(paragraph.runs):
            run._element.getparent().remove(run._element)


def configure_page(section) -> None:
    """Apply the mandated A4 page size and margins."""
    section.page_width = Cm(21.0)
    section.page_height = Cm(29.7)
    section.left_margin = Cm(3.0)
    section.right_margin = Cm(2.0)
    section.top_margin = Cm(2.5)
    section.bottom_margin = Cm(2.5)
    section.header_distance = Cm(1.25)
    section.footer_distance = Cm(1.25)


def set_cell_background(cell, colour: str) -> None:
    """Shade a table cell, used for header rows."""
    shading = OxmlElement("w:shd")
    shading.set(qn("w:val"), "clear")
    shading.set(qn("w:fill"), colour)
    cell._tc.get_or_add_tcPr().append(shading)


def keep_with_next(paragraph, value: bool = True) -> None:
    """Stop a caption being separated from its figure or table by a page break."""
    paragraph.paragraph_format.keep_with_next = value


# ===========================================================================
# Document styling
# ===========================================================================

def build_styles(document: Document) -> None:
    """Define the paragraph styles used throughout the thesis."""
    styles = document.styles

    normal = styles["Normal"]
    normal.font.name = FONT_NAME
    normal.font.size = BODY_SIZE
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), FONT_NAME)
    paragraph_format = normal.paragraph_format
    paragraph_format.line_spacing = LINE_SPACING
    paragraph_format.space_after = Pt(8)
    paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY

    # Heading styles drive the automatic table of contents, so the built-in
    # Heading 1-3 styles are restyled rather than replaced.
    heading_specifications = [
        ("Heading 1", CHAPTER_SIZE, True, WD_ALIGN_PARAGRAPH.CENTER, Cm(0)),
        ("Heading 2", BODY_SIZE, True, WD_ALIGN_PARAGRAPH.LEFT, Cm(0)),
        ("Heading 3", BODY_SIZE, True, WD_ALIGN_PARAGRAPH.LEFT, INDENT_LEVEL_2),
        ("Heading 4", BODY_SIZE, True, WD_ALIGN_PARAGRAPH.LEFT, INDENT_LEVEL_3),
    ]
    for name, size, bold, alignment, indent in heading_specifications:
        style = styles[name]
        style.font.name = FONT_NAME
        style.font.size = size
        style.font.bold = bold
        style.font.italic = False
        style.font.color.rgb = RGBColor(0, 0, 0)
        style.element.rPr.rFonts.set(qn("w:eastAsia"), FONT_NAME)
        style.paragraph_format.alignment = alignment
        style.paragraph_format.left_indent = indent
        style.paragraph_format.line_spacing = LINE_SPACING
        style.paragraph_format.space_before = Pt(12)
        style.paragraph_format.space_after = Pt(10)
        style.paragraph_format.keep_with_next = True

    # Two distinct caption styles so the List of Figures and the List of Tables
    # can be generated as separate tables of contents keyed on style name.
    for name in ("CaptionFigure", "CaptionTable"):
        style = styles.add_style(name, 1)  # 1 = paragraph style
        style.base_style = styles["Normal"]
        style.font.name = FONT_NAME
        style.font.size = CAPTION_SIZE
        style.font.bold = False
        style.element.rPr.rFonts.set(qn("w:eastAsia"), FONT_NAME)
        style.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
        style.paragraph_format.line_spacing = 1.0
        style.paragraph_format.space_before = Pt(6)
        style.paragraph_format.space_after = Pt(4)

    # The explanatory body of a caption sits in its own style so that the List
    # of Figures and List of Tables, which are built from the two caption styles
    # above, carry only the short titles.  Were the full explanation held in the
    # caption style, each list entry would run to a paragraph and the lists
    # would be longer than the chapters they index.
    detail = styles.add_style("CaptionDetail", 1)
    detail.base_style = styles["Normal"]
    detail.font.name = FONT_NAME
    detail.font.size = CAPTION_SIZE
    detail.element.rPr.rFonts.set(qn("w:eastAsia"), FONT_NAME)
    detail.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    detail.paragraph_format.line_spacing = 1.0
    detail.font.size = Pt(10)
    detail.paragraph_format.left_indent = Cm(1.2)
    detail.paragraph_format.right_indent = Cm(1.2)
    detail.paragraph_format.space_before = Pt(0)
    detail.paragraph_format.space_after = Pt(10)

    # The table of contents, list of tables and list of figures are generated by
    # Word from these built-in styles.  Left at the body default of 1.5 line
    # spacing the three lists run to six pages between them, which is out of
    # proportion to a thesis of this length, so they are set single-spaced.
    # The styles are absent from a blank document, so they are created here.
    # Word resolves the entry styles of a TOC field by name, so a style defined
    # under the built-in name is picked up when the field is updated.
    for level in range(1, 4):
        try:
            toc_style = styles[f"TOC {level}"]
        except KeyError:
            toc_style = styles.add_style(f"TOC {level}", 1)
            toc_style.base_style = styles["Normal"]
        toc_style.font.name = FONT_NAME
        toc_style.font.size = Pt(10.5)
        toc_style.element.rPr.rFonts.set(qn("w:eastAsia"), FONT_NAME)
        toc_style.paragraph_format.line_spacing = 1.0
        toc_style.paragraph_format.space_before = Pt(0)
        toc_style.paragraph_format.space_after = Pt(0)

    # Reference list entries: single-spaced with a hanging indent, which is the
    # conventional setting for a bibliography and makes author surnames scan
    # down the left margin.
    reference = styles.add_style("ReferenceEntry", 1)
    reference.base_style = styles["Normal"]
    reference.font.name = FONT_NAME
    reference.font.size = BODY_SIZE
    reference.element.rPr.rFonts.set(qn("w:eastAsia"), FONT_NAME)
    reference.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
    reference.paragraph_format.line_spacing = 1.0
    reference.paragraph_format.space_after = Pt(8)
    reference.paragraph_format.left_indent = Cm(1.27)
    reference.paragraph_format.first_line_indent = Cm(-1.27)

    # Unnumbered front-matter headings (ABSTRACT, REFERENCES, and so on).
    # Two visually identical styles are defined: entries in "FrontHeading" are
    # picked up by the table of contents, while "FrontHeadingNoTOC" is used for
    # the contents page itself and the two list pages, which should not list
    # themselves.
    for name in ("FrontHeading", "FrontHeadingNoTOC"):
        front = styles.add_style(name, 1)
        front.base_style = styles["Normal"]
        front.font.name = FONT_NAME
        front.font.size = CHAPTER_SIZE
        front.font.bold = True
        front.element.rPr.rFonts.set(qn("w:eastAsia"), FONT_NAME)
        front.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
        front.paragraph_format.space_after = Pt(18)
        front.paragraph_format.line_spacing = LINE_SPACING


# ===========================================================================
# Content builders
# ===========================================================================

class ThesisBuilder:
    """Parses the markup content files and writes them into the document."""

    def __init__(self, document: Document):
        self.document = document
        # True once at least one chapter has been written.  Used to suppress the
        # page break before the very first chapter, which already begins a new
        # page by virtue of starting the body section.
        self.chapter_written = False
        self.figure_count = 0
        self.table_count = 0
        self.source_line_count = 0
        self.missing_assets = []
        # When set, plain paragraphs are emitted as reference-list entries.
        self.reference_mode = False

    # -- primitives --------------------------------------------------------

    def paragraph(self, text: str, style=None, alignment=None,
                  size=BODY_SIZE, bold=False, italic=False, indent=None,
                  space_after=None, spacing=LINE_SPACING):
        para = self.document.add_paragraph(style=style)
        if alignment is not None:
            para.alignment = alignment
        if indent is not None:
            para.paragraph_format.left_indent = indent
        if space_after is not None:
            para.paragraph_format.space_after = space_after
        para.paragraph_format.line_spacing = spacing

        # Inline bold markers (**text**) are the only inline markup supported.
        for segment, is_bold in self._split_inline(text):
            run = para.add_run(segment)
            set_run_font(run, size=size, bold=bold or is_bold, italic=italic)
        return para

    @staticmethod
    def _split_inline(text: str):
        """Split *text* into (segment, is_bold) pairs on ** markers."""
        parts = re.split(r"\*\*(.+?)\*\*", text)
        return [(part, index % 2 == 1)
                for index, part in enumerate(parts) if part]

    def blank_line(self, count: int = 1) -> None:
        for _ in range(count):
            para = self.document.add_paragraph()
            para.paragraph_format.space_after = Pt(0)
            set_run_font(para.add_run(""))

    def page_break(self) -> None:
        para = self.document.add_paragraph()
        para.add_run().add_break(WD_BREAK.PAGE)

    # -- structural elements ----------------------------------------------

    def chapter(self, number_text: str, title: str) -> None:
        """Start a new chapter on a fresh page.

        The chapter number and title occupy a single Heading 1 paragraph
        separated by a line break, which reproduces the two-line centred layout
        of the formatting guide while still yielding one clean table-of-contents
        entry.
        """
        if self.chapter_written:
            self.page_break()
        self.chapter_written = True

        heading = self.document.add_paragraph(style="Heading 1")
        heading.alignment = WD_ALIGN_PARAGRAPH.CENTER
        heading.paragraph_format.space_before = Pt(0)
        heading.paragraph_format.space_after = Pt(24)

        run = heading.add_run(number_text)
        set_run_font(run, size=CHAPTER_SIZE, bold=True)
        run.add_break()
        run = heading.add_run(title)
        set_run_font(run, size=CHAPTER_SIZE, bold=True)

    def section_heading(self, text: str, level: int) -> None:
        style = {2: "Heading 2", 3: "Heading 3", 4: "Heading 4"}[level]
        heading = self.document.add_paragraph(style=style)

        # Split "4.1 Title" into a number and a title separated by a tab, which
        # reproduces the hanging-number layout of the formatting guide.
        match = re.match(r"^([\d.]+)\s+(.*)$", text)
        if match:
            run = heading.add_run(match.group(1))
            set_run_font(run, bold=True)
            run = heading.add_run("\t" + match.group(2))
            set_run_font(run, bold=True)
        else:
            set_run_font(heading.add_run(text), bold=True)

    def front_heading(self, text: str, in_contents: bool = True) -> None:
        """Add an unnumbered front-matter heading.

        Pass `in_contents=False` for the contents page and the two list pages,
        which should not appear as entries within themselves.
        """
        style = "FrontHeading" if in_contents else "FrontHeadingNoTOC"
        para = self.document.add_paragraph(style=style)
        set_run_font(para.add_run(text.upper()), size=CHAPTER_SIZE, bold=True)

    def bullet(self, text: str) -> None:
        para = self.document.add_paragraph(style="List Bullet")
        para.paragraph_format.left_indent = Cm(1.27)
        para.paragraph_format.line_spacing = LINE_SPACING
        para.paragraph_format.space_after = Pt(6)
        para.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        for segment, is_bold in self._split_inline(text):
            set_run_font(para.add_run(segment), bold=is_bold)

    def numbered(self, text: str) -> None:
        para = self.document.add_paragraph(style="List Number")
        para.paragraph_format.left_indent = Cm(1.27)
        para.paragraph_format.line_spacing = LINE_SPACING
        para.paragraph_format.space_after = Pt(6)
        para.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        for segment, is_bold in self._split_inline(text):
            set_run_font(para.add_run(segment), bold=is_bold)

    def code_block(self, lines: list) -> None:
        """Render source code in a monospaced, single-spaced block.

        Lines are grouped into chunked paragraphs joined by line breaks rather
        than given one paragraph each.  The rendered result is identical, but
        Word repaginates a few dozen paragraphs orders of magnitude faster than
        several thousand, which is the difference between a PDF export that
        takes seconds and one that takes hours on a code appendix this size.
        """
        for start in range(0, len(lines), CODE_LINES_PER_PARAGRAPH):
            chunk = lines[start:start + CODE_LINES_PER_PARAGRAPH]

            para = self.document.add_paragraph()
            para.paragraph_format.line_spacing = 1.0
            para.paragraph_format.space_after = Pt(0)
            para.paragraph_format.space_before = Pt(0)
            para.paragraph_format.left_indent = Cm(0.5)
            para.alignment = WD_ALIGN_PARAGRAPH.LEFT

            run = para.add_run()
            set_run_font(run, size=Pt(8.5), name="Consolas")
            for index, line in enumerate(chunk):
                if index:
                    run.add_break()
                # A run cannot hold an empty line, so blank lines become a
                # single space to preserve the code's vertical rhythm.
                run.add_text(line if line.strip() else " ")

    @staticmethod
    def split_caption(caption: str) -> tuple:
        """Split a caption into its short title and its explanatory remainder.

        The split falls at the end of the first sentence, skipping the
        "Figure 4.1" / "Table 3.2" prefix so its full stops are not mistaken for
        a sentence boundary.  The title becomes the list entry; the remainder is
        set beneath it as explanatory text.
        """
        match = re.match(r"^((?:Figure|Table)\s+[\d.]+\s+)(.*)$", caption,
                         re.DOTALL)
        prefix, body = (match.group(1), match.group(2)) if match else ("", caption)

        # First sentence: up to a full stop followed by a space and a capital,
        # so decimals and abbreviations do not trigger a split.
        sentence = re.match(r"^(.+?\.)(?:\s+(?=[A-Z“\"'])|$)", body, re.DOTALL)
        if not sentence:
            return prefix + body, ""

        title = prefix + sentence.group(1)
        remainder = body[sentence.end():].strip()
        return title, remainder

    def caption_detail(self, text: str) -> None:
        """Set the explanatory remainder of a caption beneath its title."""
        if not text:
            return
        para = self.document.add_paragraph(style="CaptionDetail")
        for segment, is_bold in self._split_inline(text):
            set_run_font(para.add_run(segment), size=Pt(10), bold=is_bold)

    def source_listing(self, relative_path: str) -> None:
        """Reproduce a project source file verbatim as a code listing.

        Reading the appendices straight from the working source files means the
        code printed in this thesis is by construction the code that produced
        its results; there is no opportunity for a pasted copy to fall out of
        step with the pipeline.
        """
        path = PROJECT_ROOT / relative_path
        if not path.exists():
            self.missing_assets.append(f"source: {relative_path}")
            print(f"    MISSING SOURCE: {relative_path}")
            return

        lines = path.read_text(encoding="utf-8").splitlines()
        self.code_block(lines)
        self.source_line_count += len(lines)
        print(f"    [source] {relative_path} ({len(lines)} lines)")

    # -- figures and tables -------------------------------------------------

    def figure(self, name: str, caption: str, width_cm: float = None) -> None:
        """Insert a figure with its caption below, as the brief requires."""
        path = FIGURES_DIR / f"{name}.png"
        if not path.exists():
            path = FIGURES_DIR / "dashboard" / f"{name}.png"
        if not path.exists():
            self.missing_assets.append(f"figure: {name}")
            print(f"    MISSING FIGURE: {name}")
            return

        self.figure_count += 1
        # Widths given in the content files are capped so that no single figure
        # dominates a page, whatever the source markup asks for, and the width
        # is reduced further where the image's aspect ratio would otherwise
        # exceed the height cap.
        requested = min(width_cm or DEFAULT_FIGURE_WIDTH_CM,
                        DEFAULT_FIGURE_WIDTH_CM)
        try:
            from PIL import Image
            with Image.open(path) as image:
                aspect = image.height / image.width
            if requested * aspect > MAX_FIGURE_HEIGHT_CM:
                requested = MAX_FIGURE_HEIGHT_CM / aspect
        except Exception:                                   # noqa: BLE001
            pass  # fall back to the width cap alone
        width = Cm(requested)

        holder = self.document.add_paragraph()
        holder.alignment = WD_ALIGN_PARAGRAPH.CENTER
        holder.paragraph_format.space_before = Pt(8)
        holder.paragraph_format.space_after = Pt(0)
        keep_with_next(holder)
        holder.add_run().add_picture(str(path), width=width)

        title, detail = self.split_caption(caption)
        para = self.document.add_paragraph(style="CaptionFigure")
        set_run_font(para.add_run(title), size=CAPTION_SIZE)
        self.caption_detail(detail)

    def table(self, name: str, caption: str, max_rows: int = None,
              columns: list = None, column_widths: list = None) -> None:
        """Insert a CSV-backed table with its caption above, as required."""
        path = TABLES_DIR / f"{name}.csv"
        if not path.exists():
            self.missing_assets.append(f"table: {name}")
            print(f"    MISSING TABLE: {name}")
            return

        frame = pd.read_csv(path)
        if columns:
            available = [c for c in columns if c in frame.columns]
            if available:
                frame = frame[available]
        if max_rows:
            frame = frame.head(max_rows)

        frame = frame.fillna("")

        # Caption first: the brief specifies table captions above the table.
        # An empty caption suppresses the caption entirely, which is used for
        # the front-matter abbreviations list so it does not appear in the
        # List of Tables.
        if caption:
            title, detail = self.split_caption(caption)
            caption_para = self.document.add_paragraph(style="CaptionTable")
            caption_para.paragraph_format.space_before = Pt(12)
            caption_para.paragraph_format.space_after = Pt(4)
            keep_with_next(caption_para)
            set_run_font(caption_para.add_run(title), size=CAPTION_SIZE)
            if detail:
                detail_para = self.document.add_paragraph(style="CaptionDetail")
                detail_para.paragraph_format.space_after = Pt(6)
                keep_with_next(detail_para)
                set_run_font(detail_para.add_run(detail), size=CAPTION_SIZE)
            self.table_count += 1

        table = self.document.add_table(rows=1, cols=len(frame.columns))
        table.style = "Table Grid"
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        table.autofit = True

        header_cells = table.rows[0].cells
        for index, column in enumerate(frame.columns):
            cell = header_cells[index]
            cell.text = ""
            para = cell.paragraphs[0]
            para.alignment = WD_ALIGN_PARAGRAPH.CENTER
            para.paragraph_format.line_spacing = 1.0
            para.paragraph_format.space_after = Pt(1)
            para.paragraph_format.space_before = Pt(1)
            set_run_font(para.add_run(self._format_header(column)),
                         size=TABLE_SIZE, bold=True)
            set_cell_background(cell, "DCE6F1")

        for _, row in frame.iterrows():
            cells = table.add_row().cells
            for index, value in enumerate(row):
                cell = cells[index]
                cell.text = ""
                para = cell.paragraphs[0]
                para.paragraph_format.line_spacing = 1.0
                para.paragraph_format.space_after = Pt(1)
                para.paragraph_format.space_before = Pt(1)
                # Right-align numbers, left-align text.
                numeric = isinstance(value, (int, float)) and not isinstance(value, bool)
                para.alignment = (WD_ALIGN_PARAGRAPH.RIGHT if numeric
                                  else WD_ALIGN_PARAGRAPH.LEFT)
                set_run_font(para.add_run(self._format_cell(value)),
                             size=TABLE_SIZE)

        if column_widths:
            for row in table.rows:
                for index, width in enumerate(column_widths):
                    if index < len(row.cells):
                        row.cells[index].width = Cm(width)

        # A short spacer keeps the following body text clear of the table
        # border without adding a full empty line.
        spacer = self.document.add_paragraph()
        spacer.paragraph_format.space_before = Pt(0)
        spacer.paragraph_format.space_after = Pt(0)
        spacer.paragraph_format.line_spacing = 1.0
        for run in spacer.runs:
            run.font.size = Pt(4)
        set_run_font(spacer.add_run(""), size=Pt(4))

    @staticmethod
    def _format_cell(value) -> str:
        """Format a cell value for display, keeping numbers readable.

        Fractional values always carry two decimal places so that a column
        reads as a column: 3.40 beside 83.82 rather than 3.4 beside 83.82.
        """
        if isinstance(value, float):
            if value != value:  # NaN
                return ""
            if value.is_integer():
                return f"{int(value):,}"
            return f"{value:,.2f}"
        if isinstance(value, int):
            return f"{value:,}"
        return str(value)

    @staticmethod
    def _format_header(name: str) -> str:
        """Make a machine-readable column name presentable.

        Column names arrive from the pipeline in CamelCase or snake_case, which
        is right for code and wrong for a printed table.  Words are separated on
        a lower-to-upper transition, which leaves trailing acronyms such as the
        ID in CustomerID intact.  Headers that already contain a space are
        assumed to be deliberate and are left untouched.
        """
        text = str(name)
        if " " in text:
            return text
        text = text.replace("_", " ")
        return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", text)

    # -- field placeholders -------------------------------------------------

    def table_of_contents(self) -> None:
        para = self.document.add_paragraph()
        para.paragraph_format.line_spacing = LINE_SPACING
        # Headings 1-3 supply the numbered chapters and sections; the \t switch
        # additionally pulls the unnumbered front-matter headings in at level 1,
        # so DEDICATION, ABSTRACT and the rest appear alongside the chapters as
        # the formatting guide's sample contents pages require.
        # Depth is limited to two heading levels.  A three-level contents page
        # for a document with this many subsections runs to eight pages, which
        # is disproportionate to a thesis of this length.
        add_field(para, r' TOC \o "1-2" \h \z \u \t "FrontHeading,1" ',
                  "Right-click and select Update Field to build the contents.")

    def list_of_figures(self) -> None:
        para = self.document.add_paragraph()
        para.paragraph_format.line_spacing = 1.5
        add_field(para, r' TOC \h \z \t "CaptionFigure,1" ',
                  "Right-click and select Update Field to build the list.")

    def list_of_tables(self) -> None:
        para = self.document.add_paragraph()
        para.paragraph_format.line_spacing = 1.5
        add_field(para, r' TOC \h \z \t "CaptionTable,1" ',
                  "Right-click and select Update Field to build the list.")

    def start_front_matter_section(self) -> None:
        """Begin the roman-numbered front matter in a new section.

        The cover page occupies section 1 and carries no page number at all;
        numbering begins at ii on the declaration page, which is the usual
        convention for a title page counted but not numbered.
        """
        section = self.document.add_section(WD_SECTION.NEW_PAGE)
        configure_page(section)
        set_page_numbering(section, "lowerRoman", start=2, restart=True)
        add_footer_page_number(section)

    def start_body_section(self) -> None:
        """Begin the arabic-numbered body of the thesis in a new section."""
        section = self.document.add_section(WD_SECTION.NEW_PAGE)
        configure_page(section)
        set_page_numbering(section, "decimal", start=1, restart=True)
        add_footer_page_number(section)

    # -- the parser ---------------------------------------------------------

    def build_from_file(self, path: Path) -> None:
        print(f"  {path.name}")
        lines = path.read_text(encoding="utf-8").splitlines()

        code_buffer = []
        in_code = False

        for raw_line in lines:
            line = raw_line.rstrip()

            if in_code:
                if line.strip() == "```":
                    self.code_block(code_buffer)
                    code_buffer, in_code = [], False
                else:
                    code_buffer.append(raw_line)
                continue

            if line.strip() == "```":
                in_code = True
                continue

            if not line.strip():
                continue

            if line.startswith("%%"):          # comment
                continue

            if line.startswith("# "):
                number_text, _, title = line[2:].partition("|")
                self.chapter(number_text.strip(), title.strip())
            elif line.startswith("#### "):
                self.section_heading(line[5:].strip(), 4)
            elif line.startswith("### "):
                self.section_heading(line[4:].strip(), 3)
            elif line.startswith("## "):
                self.section_heading(line[3:].strip(), 2)
            elif line.startswith("@@ "):
                self.front_heading(line[3:].strip(), in_contents=False)
            elif line.startswith("@ "):
                self.front_heading(line[2:].strip())
            elif line.startswith("- "):
                self.bullet(line[2:].strip())
            elif re.match(r"^\d+\.\s", line):
                self.numbered(re.sub(r"^\d+\.\s+", "", line))
            elif line.startswith("["):
                self.directive(line)
            elif self.reference_mode:
                para = self.document.add_paragraph(style="ReferenceEntry")
                for segment, is_bold in self._split_inline(line):
                    set_run_font(para.add_run(segment), bold=is_bold)
            else:
                self.paragraph(line)

    def directive(self, line: str) -> None:
        """Handle a bracketed layout directive."""
        inner = line.strip()[1:-1] if line.strip().endswith("]") else line.strip()[1:]
        parts = [p.strip() for p in inner.split("|")]
        command = parts[0].upper()

        if command.startswith("FIG "):
            name = parts[0][4:].strip()
            caption = parts[1] if len(parts) > 1 else ""
            width = float(parts[2]) if len(parts) > 2 and parts[2] else None
            self.figure(name, caption, width)

        elif command.startswith("TAB "):
            name = parts[0][4:].strip()
            caption = parts[1] if len(parts) > 1 else ""
            max_rows = int(parts[2]) if len(parts) > 2 and parts[2] else None
            columns = ([c.strip() for c in parts[3].split(";")]
                       if len(parts) > 3 and parts[3] else None)
            widths = ([float(w) for w in parts[4].split(";")]
                      if len(parts) > 4 and parts[4] else None)
            self.table(name, caption, max_rows, columns, widths)

        elif command.startswith("CODE "):
            self.source_listing(parts[0][5:].strip())

        elif command == "TOC":
            self.table_of_contents()
        elif command == "LOF":
            self.list_of_figures()
        elif command == "LOT":
            self.list_of_tables()
        elif command == "PAGEBREAK":
            self.page_break()
        elif command == "REFSTYLE-ON":
            self.reference_mode = True
        elif command == "REFSTYLE-OFF":
            self.reference_mode = False
        elif command == "SECTION-FRONT":
            self.start_front_matter_section()
        elif command == "SECTION-BODY":
            self.start_body_section()
        elif command.startswith("BLANK"):
            count = int(parts[0].split()[1]) if len(parts[0].split()) > 1 else 1
            self.blank_line(count)
        elif command.startswith("CENTER "):
            self.paragraph(parts[0][7:].strip(),
                           alignment=WD_ALIGN_PARAGRAPH.CENTER)
        elif command.startswith("TITLE "):
            self.paragraph(parts[0][6:].strip(),
                           alignment=WD_ALIGN_PARAGRAPH.CENTER,
                           size=CHAPTER_SIZE, bold=True)
        else:
            print(f"    unknown directive: {line}")


# ===========================================================================
# PDF export
# ===========================================================================

def update_fields_and_export_pdf(docx_path: Path, pdf_path: Path) -> bool:
    """Open the document in Word, refresh every field, and save as PDF.

    Refreshing the fields is what populates the table of contents, the list of
    figures and the list of tables with real page numbers.  The refreshed
    document is saved back over the .docx so the Word file a reader opens is
    already complete.
    """
    try:
        import win32com.client as win32
    except ImportError:
        print("  pywin32 not installed; skipping PDF export")
        return False

    word = None
    document = None
    try:
        word = win32.DispatchEx("Word.Application")
        word.Visible = False
        word.DisplayAlerts = 0          # wdAlertsNone
        word.AutomationSecurity = 3     # msoAutomationSecurityForceDisable
        word.Options.UpdateLinksAtOpen = False
        word.Options.SaveInterval = 0   # no autosave interruptions

        # Open defensively: several of these arguments exist purely to prevent
        # Word raising a modal dialog, which would hang the automation
        # indefinitely because no user is present to dismiss it.
        document = word.Documents.Open(
            FileName=str(docx_path),
            ConfirmConversions=False,
            ReadOnly=False,
            AddToRecentFiles=False,
            Revert=True,
            Visible=False,
        )

        # Two passes: the first inserts the entries, the second corrects the
        # page numbers that shift once the entries take up space.  Only the
        # tables of contents are refreshed; a document-wide Fields.Update also
        # touches every PAGE field in the footers, which on a document of this
        # length is both unnecessary and extremely slow.
        for pass_number in range(2):
            for table_of_contents in document.TablesOfContents:
                table_of_contents.Update()
            document.Repaginate()
            print(f"    field pass {pass_number + 1} of 2 complete")

        document.Save()
        pages = document.ComputeStatistics(2)          # 2 = wdStatisticPages

        # ExportAsFixedFormat, not SaveAs(FileFormat=17).  SaveAs routes the
        # export through Word's document-conversion path, which on a document
        # of this length with 28 high-resolution images does not complete in
        # any reasonable time.  ExportAsFixedFormat is the dedicated PDF export
        # API and finishes in around twenty seconds.  Document structure tags
        # and bookmarks are disabled because both are expensive to generate and
        # neither is required for a printed submission.
        document.ExportAsFixedFormat(
            OutputFileName=str(pdf_path),
            ExportFormat=17,         # wdExportFormatPDF
            OpenAfterExport=False,
            OptimizeFor=0,           # wdExportOptimizeForPrint
            Range=0,                 # wdExportAllDocument
            Item=0,                  # wdExportDocumentContent
            IncludeDocProps=False,
            KeepIRM=False,
            CreateBookmarks=0,       # wdExportCreateNoBookmarks
            DocStructureTags=False,
            BitmapMissingFonts=False,
            UseISO19005_1=False,
        )

        document.Close(SaveChanges=0)
        document = None
        word.Quit()
        word = None

        print(f"  PDF exported: {pdf_path.name}  ({pages} pages)")
        return True

    except Exception as error:                          # noqa: BLE001
        print(f"  PDF export failed: {error}")
        try:
            if document is not None:
                document.Close(SaveChanges=0)
            if word is not None:
                word.Quit()
        except Exception:                               # noqa: BLE001
            pass
        return False


# ===========================================================================
# Entry point
# ===========================================================================

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-pdf", action="store_true",
                        help="build the .docx without exporting a PDF")
    arguments = parser.parse_args()

    print("=" * 70)
    print("BUILDING FINAL THESIS DOCUMENT")
    print("=" * 70)

    document = Document()
    build_styles(document)

    # Section 1: the cover page carries no page number.
    cover_section = document.sections[0]
    configure_page(cover_section)
    clear_footer(cover_section)

    builder = ThesisBuilder(document)

    missing_files = [name for name in CONTENT_FILES
                     if not (CONTENT_DIR / name).exists()]
    if missing_files:
        sys.exit("ERROR: missing content files: " + ", ".join(missing_files))

    print("\nAssembling content:")
    for name in CONTENT_FILES:
        builder.build_from_file(CONTENT_DIR / name)

    document.save(DOCX_PATH)
    print(f"\n  DOCX written: {DOCX_PATH.name}")
    print(f"  figures inserted: {builder.figure_count}")
    print(f"  tables inserted:  {builder.table_count}")
    if builder.missing_assets:
        print("  MISSING ASSETS:")
        for asset in builder.missing_assets:
            print(f"    - {asset}")

    if not arguments.no_pdf:
        print("\nExporting PDF (updating fields in Word) ...")
        update_fields_and_export_pdf(DOCX_PATH, PDF_PATH)

    print("\nBuild complete.")


if __name__ == "__main__":
    main()
