from __future__ import annotations

import re

from .term_manager import TermManager


BOARD_LINE_RE = re.compile(
    r"^\s*【\s*(?:part\s*\d*|第[一二三四五六七八九十百千万\d]+部分|开头|结尾|正文|片头|片尾)\s*】",
    re.IGNORECASE,
)

PROTECT_PREFIX = "__TERM_"


def remove_board_lines(text: str) -> str:
    lines = []
    for line in text.splitlines():
        if BOARD_LINE_RE.match(line):
            continue
        lines.append(line)
    return "\n".join(lines)


def clean_script(text: str, terms: TermManager) -> str:
    text = remove_board_lines(text)
    text = terms.normalize_text(text)
    text, placeholders = _protect_terms(text, terms)
    text = _remove_punctuation(text)
    for placeholder, canonical in placeholders.items():
        text = text.replace(placeholder, canonical)
    return _normalize_spacing(text)


def clean_subtitle_text(text: str, terms: TermManager) -> str:
    text = terms.normalize_text(text)
    text, placeholders = _protect_terms(text, terms)
    text = _remove_punctuation(text)
    for placeholder, canonical in placeholders.items():
        text = text.replace(placeholder, canonical)
    return _normalize_spacing(text).replace("\n", "")


def _protect_terms(text: str, terms: TermManager) -> tuple[str, dict[str, str]]:
    placeholders: dict[str, str] = {}
    protected = text
    for index, canonical in enumerate(terms.protected_patterns()):
        placeholder = f"{PROTECT_PREFIX}{index}__"
        protected = re.sub(re.escape(canonical), placeholder, protected)
        placeholders[placeholder] = canonical
    return protected, placeholders


def _remove_punctuation(text: str) -> str:
    result = []
    for index, char in enumerate(text):
        if char == "、" or char == "\n":
            result.append(char)
            continue
        if char == "%" or _is_placeholder_char(char) or char.isalnum() or "\u4e00" <= char <= "\u9fff":
            result.append(char)
            continue
        if char in ".-" and _between_alnum(text, index):
            result.append(char)
            continue
        if char.isspace():
            result.append(" ")
    return "".join(result)


def _is_placeholder_char(char: str) -> bool:
    return char == "_" or ("A" <= char <= "Z")


def _between_alnum(text: str, index: int) -> bool:
    return (
        index > 0
        and index + 1 < len(text)
        and text[index - 1].isalnum()
        and text[index + 1].isalnum()
    )


def _normalize_spacing(text: str) -> str:
    lines = []
    for line in text.splitlines():
        line = re.sub(r"[ \t]+", " ", line).strip()
        # Chinese subtitle typography does not use separator spaces where a
        # Chinese character touches Latin text, a number, or a percentage.
        # This deliberately leaves Latin-to-Latin and number-to-Latin spaces
        # intact so canonical terms such as ``Model Y`` and ``SU7 Ultra`` are
        # not damaged.
        line = re.sub(r"(?<=[\u4e00-\u9fff]) (?=[A-Za-z0-9%])", "", line)
        line = re.sub(r"(?<=[A-Za-z0-9%]) (?=[\u4e00-\u9fff])", "", line)
        if line:
            lines.append(line)
    return "\n".join(lines)
