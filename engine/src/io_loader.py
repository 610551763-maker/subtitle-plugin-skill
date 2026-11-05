from __future__ import annotations

import re
from pathlib import Path


SPOKEN_COLUMN_PRIORITY = (
    "口播文案",
    "口播",
    "旁白文案",
    "旁白",
    "逐字稿",
    "台词",
    "文案",
    "字幕文案",
    "字幕",
)
MARKDOWN_TABLE_SEPARATOR_RE = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)+\|?\s*$")


def load_script(path: str | Path) -> str:
    script_path = Path(path)
    suffix = script_path.suffix.lower()

    if suffix in {".txt", ".md"}:
        return _read_text_file(script_path)
    if suffix == ".docx":
        return _read_docx_file(script_path)

    raise ValueError(f"Unsupported script format: {script_path.suffix}. Use .txt, .md or .docx.")


def _read_text_file(path: Path) -> str:
    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            text = path.read_text(encoding=encoding)
            return _extract_markdown_spoken_columns(text) if path.suffix.lower() == ".md" else text
        except UnicodeDecodeError:
            continue
    text = path.read_text(encoding="utf-8", errors="replace")
    return _extract_markdown_spoken_columns(text) if path.suffix.lower() == ".md" else text


def _read_docx_file(path: Path) -> str:
    try:
        from docx import Document
    except ImportError as exc:
        raise RuntimeError("Reading .docx requires python-docx. Install requirements.txt first.") from exc

    document = Document(str(path))
    table_lines = _extract_docx_spoken_columns(document)
    if table_lines:
        return "\n".join(table_lines)
    paragraphs = [paragraph.text for paragraph in document.paragraphs]
    return "\n".join(paragraphs)


def _extract_markdown_spoken_columns(text: str) -> str:
    """Use a recognized spoken-text column as authoritative in storyboard tables."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").splitlines()
    extracted: list[str] = []
    index = 0
    found_spoken_table = False
    while index + 1 < len(lines):
        if "|" not in lines[index] or not MARKDOWN_TABLE_SEPARATOR_RE.match(lines[index + 1]):
            index += 1
            continue
        headers = _split_markdown_row(lines[index])
        spoken_index = _spoken_column_index(headers)
        index += 2
        if spoken_index is None:
            while index < len(lines) and "|" in lines[index] and lines[index].strip():
                index += 1
            continue
        found_spoken_table = True
        while index < len(lines) and "|" in lines[index] and lines[index].strip():
            cells = _split_markdown_row(lines[index])
            if spoken_index < len(cells):
                extracted.extend(_clean_spoken_cell(cells[spoken_index]))
            index += 1
    return "\n".join(extracted) if found_spoken_table else text


def _extract_docx_spoken_columns(document: object) -> list[str]:
    extracted: list[str] = []
    for table in getattr(document, "tables", []):
        rows = getattr(table, "rows", [])
        if not rows:
            continue
        headers = [cell.text for cell in rows[0].cells]
        spoken_index = _spoken_column_index(headers)
        if spoken_index is None:
            continue
        for row in rows[1:]:
            if spoken_index < len(row.cells):
                extracted.extend(_clean_spoken_cell(row.cells[spoken_index].text))
    return extracted


def _spoken_column_index(headers: list[str]) -> int | None:
    normalized_headers = [re.sub(r"[\s：:（）()【】\[\]]", "", header).lower() for header in headers]
    for preferred in SPOKEN_COLUMN_PRIORITY:
        if preferred in normalized_headers:
            return normalized_headers.index(preferred)
    return None


def _split_markdown_row(line: str) -> list[str]:
    stripped = line.strip().strip("|")
    return [cell.strip() for cell in stripped.split("|")]


def _clean_spoken_cell(value: str) -> list[str]:
    value = re.sub(r"!\[[^\]]*\]\([^)]+\)", "", value)
    value = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", value)
    value = re.sub(r"<br\s*/?>", "\n", value, flags=re.IGNORECASE)
    value = re.sub(r"<[^>]+>", "", value)
    value = re.sub(r"(?:\*\*|__|`)", "", value)
    return [line.strip() for line in value.splitlines() if line.strip()]
