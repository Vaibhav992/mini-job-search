import io
import re

from docx import Document
from docx.enum.text import WD_TAB_ALIGNMENT
from docx.opc.constants import RELATIONSHIP_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

INK = RGBColor(0x1F, 0x29, 0x37)
TEXT_WIDTH = Cm(17.4)


def prepare(document, name: str):
    page = document.sections[0]
    page.page_width, page.page_height = Cm(21), Cm(29.7)
    page.left_margin = page.right_margin = Cm(1.8)
    page.top_margin = page.bottom_margin = Cm(1.5)
    document.core_properties.author = name
    document.core_properties.title = f"{name} CV".strip()
    document.core_properties.comments = ""
    for style_name, size, before, after in (("Normal", 10.5, 0, 2), ("Title", 20, 0, 0), ("Heading 1", 12, 10, 4), ("List Bullet", 10.5, 0, 2)):
        style = document.styles[style_name]
        style.font.name, style.font.size, style.font.color.rgb = "Calibri", Pt(size), INK
        fonts = style.element.get_or_add_rPr().get_or_add_rFonts()
        for theme in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme"):
            fonts.attrib.pop(qn(f"w:{theme}"), None)
        style.paragraph_format.space_before, style.paragraph_format.space_after = Pt(before), Pt(after)
        style.paragraph_format.line_spacing = 1.05
    document.styles["Title"].font.bold = document.styles["Heading 1"].font.bold = True
    border = document.styles["Title"].element.pPr.find(qn("w:pBdr"))
    if border is not None:
        document.styles["Title"].element.pPr.remove(border)


def heading(document, text: str):
    paragraph = document.add_heading(text, 1)
    edge = OxmlElement("w:bottom")
    for key, value in (("val", "single"), ("sz", "6"), ("space", "1"), ("color", "9CA3AF")):
        edge.set(qn(f"w:{key}"), value)
    borders = OxmlElement("w:pBdr")
    borders.append(edge)
    paragraph._p.get_or_add_pPr().insert_element_before(borders, "w:shd", "w:tabs", "w:spacing", "w:ind", "w:jc")


def link(paragraph, text: str, url: str):
    target = OxmlElement("w:hyperlink")
    target.set(qn("r:id"), paragraph.part.relate_to(url, RELATIONSHIP_TYPE.HYPERLINK, is_external=True))
    run = paragraph.add_run(text)
    target.append(run._r)
    paragraph._p.append(target)


def titled_line(document, title: str, detail: str, dates: str, links: list[dict] = ()):
    paragraph = document.add_paragraph()
    paragraph.paragraph_format.keep_with_next = True
    paragraph.paragraph_format.space_before = Pt(4)
    paragraph.paragraph_format.tab_stops.add_tab_stop(TEXT_WIDTH, WD_TAB_ALIGNMENT.RIGHT)
    paragraph.add_run(title).bold = True
    if detail:
        paragraph.add_run(f", {detail}" if title else detail)
    for item in links:
        paragraph.add_run(" | ")
        link(paragraph, item["label"], item["url"])
    if dates:
        paragraph.add_run(f"\t{dates}")


def render(cv: dict, contact: dict) -> bytes:
    document = Document()
    prepare(document, contact["name"])
    document.add_paragraph(contact["name"], style="Title")
    line = document.add_paragraph(" | ".join(filter(None, (contact["email"], contact["phone"], cv["location"]))))
    for url in contact["links"]:
        line.add_run(" | " if line.text else "")
        link(line, re.sub(r"^https?://(www\.)?|/$", "", url), url if url.startswith("http") else f"https://{url}")
    if cv["summary"]:
        heading(document, "Summary")
        document.add_paragraph(cv["summary"])
    if cv["skills"]:
        heading(document, "Skills")
        for group in cv["skills"]:
            paragraph = document.add_paragraph()
            if group["name"]:
                paragraph.add_run(f"{group['name']}: ").bold = True
            paragraph.add_run(", ".join(group["items"]))
    if cv["experience"]:
        heading(document, "Experience")
        for job in cv["experience"]:
            titled_line(document, job["title"], ", ".join(filter(None, (job["company"], job["location"]))), job["dates"])
            for bullet in job["bullets"]:
                document.add_paragraph(bullet, style="List Bullet")
    if cv["projects"]:
        heading(document, "Projects")
        for project in cv["projects"]:
            titled_line(document, project["name"], "", project["dates"], project.get("links", ()))
            if project["tech"]:
                document.add_paragraph().add_run(project["tech"]).italic = True
            for bullet in project["bullets"]:
                document.add_paragraph(bullet, style="List Bullet")
    if cv["education"]:
        heading(document, "Education")
        for degree in cv["education"]:
            titled_line(document, degree["degree"], ", ".join(filter(None, (degree["school"], degree["details"]))), degree["dates"])
    if cv["others"]:
        heading(document, "Additional")
        for item in cv["others"]:
            document.add_paragraph(item, style="List Bullet")
    output = io.BytesIO()
    document.save(output)
    return output.getvalue()


def file_name(rank: int, company: str, title: str) -> str:
    words = re.sub(r"[^A-Za-z0-9]+", "-", f"{company} {title}").strip("-")
    return f"{rank}-{words[:70].rstrip('-')}.docx"
