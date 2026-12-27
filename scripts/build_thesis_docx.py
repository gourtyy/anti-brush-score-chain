"""按学校手册通用格式，把 docs 下的 Markdown 章节排版成 Word。

用法：python scripts/build_thesis_docx.py
输出：docs/毕业论文_向广杉.docx
"""

from __future__ import annotations

import re
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
FIGS = DOCS / "figures"
OUT = DOCS / "毕业论文_向广杉.docx"

TITLE = "区块链技术在网络小说平台反刷分机制中的应用"
STUDENT = "向广杉"
STUDENT_NO = "202341503"
MAJOR = "区块链工程"
CLASS_NAME = "23 区块链"
TEACHER = "李登治"

BODY_FILES = [
    "第1章_绪论.md",
    "第2章_相关技术基础.md",
    "第3章_需求分析.md",
    "第4章_系统设计与实现.md",
    "第5章_实验与结果分析.md",
    "第6章_总结与展望.md",
]

FIG_LINE = re.compile(r"^（图\s*(\d+)-(\d+)\s*(.*?)）$")
TABLE_CAP = re.compile(r"^表\s*\d+-\d+")
HEADING = re.compile(r"^(#{1,3})\s+(.*)$")
LIST_ITEM = re.compile(r"^[-*]\s+(.*)$")
ORDER_ITEM = re.compile(r"^(\d+)[.、]\s+(.*)$")
INLINE = re.compile(r"(\*\*.+?\*\*|`[^`]+`)")


# ---------- 基础样式 ----------


def set_cn_font(font_holder, name: str, size: Pt | None = None, bold: bool | None = None) -> None:
    font = font_holder.font
    font.name = "Times New Roman"
    rpr = font_holder.element.get_or_add_rPr() if hasattr(font_holder, "element") else None
    if rpr is not None:
        rfonts = rpr.find(qn("w:rFonts"))
        if rfonts is None:
            rfonts = OxmlElement("w:rFonts")
            rpr.append(rfonts)
        rfonts.set(qn("w:eastAsia"), name)
        rfonts.set(qn("w:ascii"), "Times New Roman")
        rfonts.set(qn("w:hAnsi"), "Times New Roman")
    if size:
        font.size = size
    if bold is not None:
        font.bold = bold
    font.color.rgb = RGBColor(0, 0, 0)


def style_document(doc: Document) -> None:
    normal = doc.styles["Normal"]
    set_cn_font(normal, "宋体", Pt(12))
    normal.paragraph_format.line_spacing_rule = WD_LINE_SPACING.ONE_POINT_FIVE
    normal.paragraph_format.space_before = Pt(0)
    normal.paragraph_format.space_after = Pt(0)

    h1 = doc.styles["Heading 1"]
    set_cn_font(h1, "黑体", Pt(16), True)
    h1.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
    h1.paragraph_format.space_before = Pt(12)
    h1.paragraph_format.space_after = Pt(18)
    h1.paragraph_format.page_break_before = True
    h1.paragraph_format.line_spacing_rule = WD_LINE_SPACING.ONE_POINT_FIVE

    h2 = doc.styles["Heading 2"]
    set_cn_font(h2, "黑体", Pt(14), True)
    h2.paragraph_format.space_before = Pt(12)
    h2.paragraph_format.space_after = Pt(6)

    h3 = doc.styles["Heading 3"]
    set_cn_font(h3, "黑体", Pt(12), True)
    h3.paragraph_format.space_before = Pt(6)
    h3.paragraph_format.space_after = Pt(3)


def page_setup(section) -> None:
    section.page_width = Cm(21)
    section.page_height = Cm(29.7)
    section.top_margin = Cm(2.5)
    section.bottom_margin = Cm(2.5)
    section.left_margin = Cm(3.0)
    section.right_margin = Cm(2.5)
    section.header_distance = Cm(1.5)
    section.footer_distance = Cm(1.5)


def set_header(section, text: str = "河北外国语学院学士学位论文") -> None:
    section.header.is_linked_to_previous = False
    para = section.header.paragraphs[0]
    para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    para.text = ""
    run = para.add_run(text)
    set_cn_font(run._element.get_or_add_rPr().getparent() if False else run, "宋体", Pt(10.5))


def add_page_field(paragraph) -> None:
    run = paragraph.add_run()
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = " PAGE "
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.append(begin)
    run._r.append(instr)
    run._r.append(end)


def set_footer(section, fmt: str = "decimal", start: int | None = None) -> None:
    section.footer.is_linked_to_previous = False
    para = section.footer.paragraphs[0]
    para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    add_page_field(para)

    sect_pr = section._sectPr
    old = sect_pr.find(qn("w:pgNumType"))
    if old is not None:
        sect_pr.remove(old)
    pgnum = OxmlElement("w:pgNumType")
    pgnum.set(qn("w:fmt"), fmt)
    if start is not None:
        pgnum.set(qn("w:start"), str(start))
    sect_pr.append(pgnum)


# ---------- 内容渲染 ----------


def add_rich(paragraph, text: str) -> None:
    for piece in INLINE.split(text):
        if not piece:
            continue
        if piece.startswith("**") and piece.endswith("**"):
            run = paragraph.add_run(piece[2:-2])
            run.bold = True
        elif piece.startswith("`") and piece.endswith("`"):
            run = paragraph.add_run(piece[1:-1])
            run.font.name = "Consolas"
            run.font.size = Pt(10.5)
        else:
            paragraph.add_run(piece)


def add_body(doc: Document, text: str) -> None:
    para = doc.add_paragraph()
    para.paragraph_format.first_line_indent = Cm(0.74)
    add_rich(para, text)


def add_bullet(doc: Document, text: str) -> None:
    para = doc.add_paragraph(style="List Bullet")
    add_rich(para, text)
    for run in para.runs:
        run.font.size = Pt(12)


def add_code(doc: Document, lines: list[str]) -> None:
    for line in lines:
        para = doc.add_paragraph()
        para.paragraph_format.line_spacing_rule = WD_LINE_SPACING.SINGLE
        para.paragraph_format.space_after = Pt(0)
        para.paragraph_format.left_indent = Cm(0.6)
        run = para.add_run(line if line else " ")
        run.font.name = "Consolas"
        run.font.size = Pt(9)


def add_table(doc: Document, rows: list[list[str]], caption: str | None) -> None:
    if caption:
        cap = doc.add_paragraph()
        cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
        cap.paragraph_format.space_before = Pt(6)
        run = cap.add_run(caption)
        set_cn_font(run, "黑体", Pt(10.5), False)

    table = doc.add_table(rows=len(rows), cols=len(rows[0]))
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = True
    for r, row in enumerate(rows):
        for c, cell_text in enumerate(row):
            cell = table.cell(r, c)
            cell.text = ""
            para = cell.paragraphs[0]
            para.paragraph_format.line_spacing_rule = WD_LINE_SPACING.SINGLE
            para.alignment = WD_ALIGN_PARAGRAPH.CENTER if r == 0 or len(cell_text) < 12 else WD_ALIGN_PARAGRAPH.LEFT
            run = para.add_run(cell_text)
            set_cn_font(run, "宋体", Pt(10), r == 0)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)


def add_figure(doc: Document, chapter: str, index: str, caption: str) -> None:
    matches = sorted(FIGS.glob(f"fig{chapter}-{index}*"))
    rasters = [p for p in matches if p.suffix.lower() in {".png", ".jpg", ".jpeg"}]
    if not rasters:
        para = doc.add_paragraph(f"[缺图 fig{chapter}-{index}]")
        para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        return
    path = rasters[0]
    width = Cm(13.5) if path.suffix.lower() in {".jpg", ".jpeg"} else Cm(14.5)
    doc.add_picture(str(path), width=width)
    doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
    doc.paragraphs[-1].paragraph_format.space_before = Pt(6)

    cap = doc.add_paragraph()
    cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    cap.paragraph_format.space_after = Pt(6)
    run = cap.add_run(f"图 {chapter}-{index} {caption}")
    set_cn_font(run, "宋体", Pt(10.5), False)


def render_markdown(doc: Document, path: Path) -> None:
    lines = path.read_text(encoding="utf-8").splitlines()
    i = 0
    pending_caption: str | None = None
    while i < len(lines):
        line = lines[i].rstrip()
        stripped = line.strip()

        if not stripped:
            i += 1
            continue

        heading = HEADING.match(stripped)
        if heading:
            level = len(heading.group(1))
            text = heading.group(2).strip()
            doc.add_heading(text, level=level)
            i += 1
            continue

        if stripped.startswith("```"):
            i += 1
            block: list[str] = []
            while i < len(lines) and not lines[i].strip().startswith("```"):
                block.append(lines[i].rstrip())
                i += 1
            i += 1
            add_code(doc, block)
            continue

        if stripped.startswith("|"):
            rows: list[list[str]] = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                raw = lines[i].strip().strip("|")
                cells = [c.strip() for c in raw.split("|")]
                if not all(re.fullmatch(r":?-{2,}:?", c) for c in cells):
                    rows.append(cells)
                i += 1
            add_table(doc, rows, pending_caption)
            pending_caption = None
            continue

        if TABLE_CAP.match(stripped):
            pending_caption = stripped
            i += 1
            continue

        fig = FIG_LINE.match(stripped)
        if fig:
            add_figure(doc, fig.group(1), fig.group(2), fig.group(3))
            i += 1
            continue

        item = LIST_ITEM.match(stripped)
        if item:
            add_bullet(doc, item.group(1))
            i += 1
            continue

        add_body(doc, stripped)
        i += 1


# ---------- 前置部分 ----------


def info_row(table, label: str, value: str, underline: bool = True) -> None:
    row = table.add_row()
    left = row.cells[0].paragraphs[0]
    left.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    run = left.add_run(label)
    set_cn_font(run, "宋体", Pt(14))
    right = row.cells[1].paragraphs[0]
    right.alignment = WD_ALIGN_PARAGRAPH.LEFT
    run = right.add_run(value if value else " " * 12)
    set_cn_font(run, "宋体", Pt(14))
    if underline:
        run.underline = True


def build_cover(doc: Document) -> None:
    for _ in range(2):
        doc.add_paragraph()
    para = doc.add_paragraph()
    para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = para.add_run("河北外国语学院")
    set_cn_font(run, "黑体", Pt(26), True)

    para = doc.add_paragraph()
    para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = para.add_run("本科毕业论文")
    set_cn_font(run, "黑体", Pt(22), True)

    for _ in range(3):
        doc.add_paragraph()

    para = doc.add_paragraph()
    para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = para.add_run(TITLE)
    set_cn_font(run, "黑体", Pt(18), True)

    for _ in range(3):
        doc.add_paragraph()

    table = doc.add_table(rows=0, cols=2)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    info_row(table, "学　　院：", "")
    info_row(table, "专　　业：", MAJOR)
    info_row(table, "班　　级：", CLASS_NAME)
    info_row(table, "学生姓名：", STUDENT)
    info_row(table, "学　　号：", STUDENT_NO)
    info_row(table, "指导教师：", TEACHER)

    for _ in range(3):
        doc.add_paragraph()
    para = doc.add_paragraph()
    para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = para.add_run("2026 年 5 月")
    set_cn_font(run, "宋体", Pt(14))


def build_statement(doc: Document) -> None:
    doc.add_page_break()
    para = doc.add_paragraph()
    para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = para.add_run("原创性声明与使用授权说明")
    set_cn_font(run, "黑体", Pt(16), True)

    doc.add_paragraph()
    text = (
        "本人郑重声明：所呈交的毕业论文是本人在指导教师指导下独立完成的研究成果。"
        "除文中已经标明引用的内容外，本文不包含任何其他个人或集体已经发表或撰写过的作品成果，"
        "对本文研究做出贡献的个人和集体，均已在文中以明确方式标明。"
        "本人完全了解学校有关保留、使用毕业论文的规定，同意学校保留并向有关部门送交论文的复印件和电子版，"
        "允许论文被查阅和借阅。"
    )
    para = doc.add_paragraph()
    para.paragraph_format.first_line_indent = Cm(0.74)
    para.paragraph_format.line_spacing_rule = WD_LINE_SPACING.ONE_POINT_FIVE
    run = para.add_run(text)
    set_cn_font(run, "宋体", Pt(12))

    for _ in range(4):
        doc.add_paragraph()

    for item in ("作者签名：　　　　　　　　日期：　　年　　月　　日", "指导教师签名：　　　　　　　日期：　　年　　月　　日"):
        para = doc.add_paragraph()
        para.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        run = para.add_run(item)
        set_cn_font(run, "宋体", Pt(12))


def build_front_matter(doc: Document) -> None:
    blocks = (DOCS / "摘要与参考文献.md").read_text(encoding="utf-8").split("\n# ")
    for block in blocks:
        block = block.strip()
        if not block:
            continue
        if block.startswith("摘要"):
            body = block[len("摘要"):]
            para = doc.add_paragraph()
            para.alignment = WD_ALIGN_PARAGRAPH.CENTER
            run = para.add_run("摘　要")
            set_cn_font(run, "黑体", Pt(16), True)
            for line in body.strip().splitlines():
                if line.strip():
                    add_body(doc, line.strip())
        elif block.startswith("Abstract"):
            doc.add_page_break()
            para = doc.add_paragraph()
            para.alignment = WD_ALIGN_PARAGRAPH.CENTER
            run = para.add_run("Abstract")
            set_cn_font(run, "Times New Roman", Pt(16), True)
            for line in block[len("Abstract"):].strip().splitlines():
                if line.strip():
                    add_body(doc, line.strip())


def build_toc(doc: Document) -> None:
    doc.add_page_break()
    para = doc.add_paragraph()
    para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = para.add_run("目　录")
    set_cn_font(run, "黑体", Pt(16), True)

    para = doc.add_paragraph()
    fld = OxmlElement("w:fldSimple")
    fld.set(qn("w:instr"), r'TOC \o "1-3" \h \z \u')
    inner = OxmlElement("w:r")
    text = OxmlElement("w:t")
    text.text = "右键此处选择“更新域”即可生成目录与页码。"
    inner.append(text)
    fld.append(inner)
    para._p.append(fld)


def build_back_matter(doc: Document) -> None:
    blocks = (DOCS / "摘要与参考文献.md").read_text(encoding="utf-8").split("\n# ")
    for block in blocks:
        if block.strip().startswith("参考文献"):
            doc.add_page_break()
            para = doc.add_paragraph()
            para.alignment = WD_ALIGN_PARAGRAPH.CENTER
            run = para.add_run("参考文献")
            set_cn_font(run, "黑体", Pt(16), True)
            for line in block.strip().splitlines()[1:]:
                if line.strip():
                    para = doc.add_paragraph()
                    para.paragraph_format.line_spacing_rule = WD_LINE_SPACING.ONE_POINT_FIVE
                    run = para.add_run(line.strip())
                    set_cn_font(run, "宋体", Pt(10.5))

    render_markdown(doc, DOCS / "致谢与附录.md")


# ---------- 主流程 ----------


def main() -> None:
    doc = Document()
    style_document(doc)

    first = doc.sections[0]
    page_setup(first)
    first.header.is_linked_to_previous = False
    first.footer.is_linked_to_previous = False

    build_cover(doc)
    build_statement(doc)

    front = doc.add_section(WD_SECTION.NEW_PAGE)
    page_setup(front)
    set_header(front)
    set_footer(front, "upperRoman", 1)

    build_front_matter(doc)
    build_toc(doc)

    body = doc.add_section(WD_SECTION.NEW_PAGE)
    page_setup(body)
    set_footer(body, "decimal", 1)

    for name in BODY_FILES:
        render_markdown(doc, DOCS / name)

    build_back_matter(doc)

    doc.save(OUT)
    print("saved", OUT, round(OUT.stat().st_size / 1024), "KB")


if __name__ == "__main__":
    main()
