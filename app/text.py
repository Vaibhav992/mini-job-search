import hashlib
import html
import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

DROP = re.compile(r"<(script|style)\b.*?</\1>", re.I | re.S)
ITEM = re.compile(r"<li\b[^>]*>", re.I)
BLOCK = re.compile(r"</?(?:p|div|br|ul|ol|h[1-6]|tr|table|section)\b[^>]*>", re.I)
TAG = re.compile(r"<[^>]+>")


def html_to_text(value: str | None) -> str:
    if not value:
        return ""
    value = DROP.sub(" ", value)
    value = ITEM.sub("\n- ", value)
    value = BLOCK.sub("\n", value)
    value = html.unescape(TAG.sub("", value)).replace("\xa0", " ")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in value.splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def normalize(value: str) -> str:
    return re.sub(r"[^a-z0-9+#]+", " ", value.lower()).strip()


def compact(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.lower())


def digest(*parts) -> str:
    return hashlib.sha256("\x1f".join(str(part) for part in parts).encode()).hexdigest()


def parse_date(value) -> datetime | None:
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        seconds = value / 1000 if value > 1e11 else value
        return datetime.fromtimestamp(seconds, timezone.utc)
    text = str(value).strip().replace(" UTC", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        try:
            parsed = parsedate_to_datetime(text)
        except ValueError:
            return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
