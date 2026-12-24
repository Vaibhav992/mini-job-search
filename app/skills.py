import re

from app.config import DATA

TOKEN = re.compile(r"[A-Za-z0-9+#.]+")
CASED = {"Express", "Spring", "Swift", "Rust", "Dart", "REST", "Helm", "Hive", "Lambda", "React", "Flask", "Spark", "Transformers", ".NET"}
GO = re.compile(r"(?:(?<=[,/(] )|(?<=[,/(])|(?<=\bor )|(?<=\band ))Go\b(?![-\w])|\bGo(?=\s*[,/)]|\s+(?i:developer|engineer|services|microservices)\b)")


def tokens(text: str) -> list[str]:
    return [token for token in (raw.strip(".") for raw in TOKEN.findall(text)) if token]


def load() -> dict[str, str]:
    aliases = {}
    for line in (DATA / "skills.txt").read_text(encoding="utf-8").splitlines():
        names = [name.strip() for name in line.split("|") if name.strip()]
        for name in names:
            key = " ".join(tokens(name))
            aliases[key if name in CASED else key.lower()] = names[0]
    aliases.pop("go")
    return aliases


ALIASES = load()


def find_skills(text: str) -> set[str]:
    words = tokens(text)
    found = {"Go"} if GO.search(text) else set()
    for size in (1, 2, 3):
        for start in range(len(words) - size + 1):
            phrase = " ".join(words[start : start + size])
            skill = ALIASES.get(phrase) or ALIASES.get(phrase.lower())
            if skill:
                found.add(skill)
    return found
