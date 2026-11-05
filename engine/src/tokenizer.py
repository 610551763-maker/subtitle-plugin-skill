from __future__ import annotations

from dataclasses import dataclass

from .term_manager import TermManager


@dataclass
class ScriptToken:
    text: str
    token_type: str
    alignable: bool = True
    duration_weight: float = 1.0

    def to_dict(self) -> dict[str, object]:
        return {
            "text": self.text,
            "token_type": self.token_type,
            "alignable": self.alignable,
            "duration_weight": self.duration_weight,
        }


def tokenize(text: str, terms: TermManager) -> list[ScriptToken]:
    tokens: list[ScriptToken] = []
    canonicals = terms.protected_patterns()
    index = 0

    while index < len(text):
        char = text[index]
        if char.isspace():
            if tokens and index + 1 < len(text) and not tokens[-1].text.isspace():
                tokens.append(ScriptToken(" ", "space", alignable=False, duration_weight=0.0))
            index += 1
            continue
        percentage = _read_percentage(text, index)
        if percentage:
            value, index = percentage
            tokens.append(ScriptToken(value, "percentage", duration_weight=max(len(value) / 3, 1.0)))
            continue
        if char == "、":
            tokens.append(ScriptToken(char, "pause_punctuation", alignable=False, duration_weight=0.0))
            index += 1
            continue

        matched_term = _match_term(text, index, canonicals)
        if matched_term:
            tokens.append(
                ScriptToken(
                    matched_term,
                    terms.token_type(matched_term),
                    alignable=True,
                    duration_weight=terms.duration_weight(matched_term),
                )
            )
            index += len(matched_term)
            continue

        if _is_cjk(char):
            tokens.append(ScriptToken(char, "zh_char"))
            index += 1
            continue

        if _is_ascii_alnum(char):
            value, index = _read_ascii_token(text, index)
            tokens.append(ScriptToken(value, "ascii_word" if any(c.isalpha() for c in value) else "number"))
            continue

        index += 1

    return tokens


def normalize_token(token_text: str, terms: TermManager) -> str:
    canonical = terms.normalize_alias(token_text)
    if canonical != token_text:
        return canonical.lower()
    return terms.normalize_key(token_text)


def _match_term(text: str, index: int, canonicals: list[str]) -> str | None:
    for canonical in canonicals:
        if text.startswith(canonical, index):
            return canonical
    return None


def _is_cjk(char: str) -> bool:
    return "\u4e00" <= char <= "\u9fff"


def _read_ascii_token(text: str, index: int) -> tuple[str, int]:
    start = index
    while index < len(text):
        char = text[index]
        if _is_ascii_alnum(char):
            index += 1
            continue
        if char in ".-" and index + 1 < len(text) and _is_ascii_alnum(text[index + 1]):
            index += 1
            continue
        break
    return text[start:index], index


def _read_percentage(text: str, index: int) -> tuple[str, int] | None:
    start = index
    saw_digit = False
    while index < len(text):
        char = text[index]
        if char.isdigit():
            saw_digit = True
            index += 1
            continue
        if char == "." and index + 1 < len(text) and text[index + 1].isdigit():
            index += 1
            continue
        break
    if saw_digit and index < len(text) and text[index] == "%":
        return text[start : index + 1], index + 1
    return None


def _is_ascii_alnum(char: str) -> bool:
    return char.isascii() and char.isalnum()
