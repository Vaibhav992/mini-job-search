import io
import re
import sys
from pathlib import Path
from zipfile import BadZipFile

from docx import Document
from docx.table import Table
from psycopg.types.json import Jsonb
from pypdf import PdfReader
from pypdf.errors import PyPdfError

from app import db
from app.experience import worked_years
from app.skills import find_skills
from app.text import normalize

HEADINGS = {
    "summary": ("summary", "professional summary", "profile", "about me", "objective", "career objective"),
    "experience": ("experience", "work experience", "professional experience", "employment", "employment history", "work history", "internships"),
    "projects": ("projects", "personal projects", "key projects", "academic projects"),
    "skills": ("skills", "technical skills", "key skills", "core skills", "tech stack", "technologies"),
    "education": ("education", "academic background", "qualifications"),
    "other": ("certifications", "achievements", "awards", "languages", "interests", "hobbies", "publications", "certifications and achievements"),
}
SECTION_OF = {name: section for section, names in HEADINGS.items() for name in names}
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+\w")
MAX_FILE_BYTES = 5 * 1024 * 1024
PHONE = re.compile(r"\+?\d[\d\s().-]{8,16}\d")
OWN_YEARS = re.compile(r"(\d{1,2}(?:\.\d)?)\s*(?:\+|plus)?\s*(?:years?|yrs?)\b", re.I)
NOT_PROFILE = re.compile(r"github\.com/[^/]+/[^/]|lnkd\.in|linkedin\.com/(?!in/)", re.I)
LINK = re.compile(r"(?:https?://)?(?:www\.)?(?:linkedin\.com/in|github\.com)/[\w./-]+", re.I)


def read_pdf(content: bytes) -> tuple[str, list[str]]:
    reader = PdfReader(io.BytesIO(content))
    text = "\n".join(page.extract_text() or "" for page in reader.pages)
    links = []
    for number, page in enumerate(reader.pages):
        for item in page.annotations or []:
            annotation = item.get_object()
            uri = (annotation.get("/A") or {}).get("/URI")
            if uri:
                left, _, _, top = map(float, annotation["/Rect"])
                links.append((number, -round(top / 6), left, str(uri)))
    return text, [link[-1] for link in sorted(links)]


def read_docx(content: bytes) -> tuple[str, list[str]]:
    document = Document(io.BytesIO(content))
    paragraphs = [paragraph for section in document.sections for paragraph in section.header.paragraphs]
    lines = [paragraph.text for paragraph in paragraphs]
    for block in document.iter_inner_content():
        if isinstance(block, Table):
            lines.extend("  ".join(dict.fromkeys(cell.text for cell in row.cells)) for row in block.rows)
            paragraphs.extend(paragraph for row in block.rows for cell in row.cells for paragraph in cell.paragraphs)
        else:
            lines.append(block.text)
            paragraphs.append(block)
    return "\n".join(lines), [link.url for paragraph in paragraphs for link in paragraph.hyperlinks if link.url]


def read_file(filename: str, content: bytes) -> tuple[str, list[str]]:
    kind = Path(filename).suffix.lower()
    try:
        if kind == ".pdf":
            text, links = read_pdf(content)
        elif kind == ".docx":
            text, links = read_docx(content)
        else:
            raise ValueError("Upload the resume as PDF or DOCX.")
    except (PyPdfError, BadZipFile, KeyError, OSError) as error:
        raise ValueError(f"Could not open {filename}. The file may be damaged or password protected.") from error
    lines = [re.sub(r"[ \t\xa0]+", " ", line).strip() for line in text.replace("\x00", "").splitlines()]
    text = "\n".join(line for line in lines if line)
    if len(text) < 200:
        raise ValueError("Almost no text found. If this is a scanned resume, export it as a normal PDF or DOCX.")
    return text, links


def split_sections(text: str) -> dict[str, str]:
    sections, current = {}, "header"
    for line in text.splitlines():
        heading = SECTION_OF.get(normalize(line))
        if heading:
            current = heading
        else:
            sections[current] = f"{sections.get(current, '')}{line}\n"
    return sections


def bare(link: str) -> str:
    return re.sub(r"^https?://(www\.)?|/$", "", link)


def read_contact(text: str, links: list[str]) -> dict:
    top = text[:1500]
    email = EMAIL.search(text)
    phone = next((found for found in PHONE.finditer(top) if len(re.sub(r"\D", "", found.group())) >= 10), None)
    name = next((line for line in text.splitlines()[:5] if not re.search(r"[@\d:/|]", line) and 1 < len(line.split()) <= 5), "")
    found = LINK.findall(top) + [link for link in links if link.startswith("http")]
    unique = list({bare(link).lower(): link for link in found}.values())
    return {
        "name": name,
        "email": email.group() if email else "",
        "phone": phone.group().strip() if phone else "",
        "links": [link for link in unique if not NOT_PROFILE.search(link)][:5],
        "project_links": [link for link in unique if NOT_PROFILE.search(link)],
    }


def read_profile(text: str) -> dict:
    sections = split_sections(text)
    stated = OWN_YEARS.search(sections.get("summary", "") + sections.get("header", ""))
    years = float(stated.group(1)) if stated else worked_years(sections.get("experience", ""))
    return {"skills": sorted(find_skills(text)), "years": years, "sections": sections}


def save_resume(filename: str, content: bytes) -> dict:
    if len(content) > MAX_FILE_BYTES:
        raise ValueError("The resume is larger than 5 MB.")
    text, links = read_file(filename, content)
    current = active_resume()
    if current and current["raw_text"] == text:
        return current
    with db.connection() as conn:
        conn.execute("update resumes set active = false where active")
        return conn.execute(
            "insert into resumes (filename, file, raw_text, contact, profile) values (%s, %s, %s, %s, %s) returning *",
            (Path(filename).name, content, text, Jsonb(read_contact(text, links)), Jsonb(read_profile(text))),
        ).fetchone()


def active_resume() -> dict | None:
    return db.row("select * from resumes where active")


if __name__ == "__main__":
    db.open_pool()
    path = Path(sys.argv[1])
    saved = save_resume(path.name, path.read_bytes())
    print("Name:      ", saved["contact"]["name"])
    print("Experience:", saved["profile"]["years"], "years")
    print("Sections:  ", ", ".join(saved["profile"]["sections"]))
    print("Skills:    ", ", ".join(saved["profile"]["skills"]))
    db.close_pool()
