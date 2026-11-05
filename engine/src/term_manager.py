from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

try:
    import yaml
except ImportError:  # pragma: no cover - exercised when PyYAML is not installed.
    yaml = None


@dataclass(frozen=True)
class Term:
    canonical: str
    aliases: tuple[str, ...]
    duration_weight: float = 1.0
    token_type: str = "term"


class TermManager:
    def __init__(self, terms: list[Term] | None = None) -> None:
        self.terms = terms or []
        self._alias_lookup: dict[str, str] = {}
        self._weight_lookup: dict[str, float] = {}
        self._alias_replacements: list[tuple[str, str, str]] = []
        self.term_normalization_report: list[dict[str, str]] = []
        self.candidate_terms: list[dict[str, str]] = []
        self.protected_terms: list[dict[str, str]] = []
        for term in self.terms:
            self._weight_lookup[term.canonical] = term.duration_weight
            for value in (term.canonical, *term.aliases):
                replacement = self._replacement_for_alias(value, term.canonical)
                self._alias_lookup[self.normalize_key(value)] = term.canonical
                self._alias_replacements.append((value, replacement, term.canonical))
        self._alias_replacements.sort(key=lambda item: len(item[0]), reverse=True)

    @classmethod
    def from_yaml(cls, path: str | Path) -> "TermManager":
        yaml_path = Path(path)
        if not yaml_path.exists():
            raise FileNotFoundError(f"Terms file not found: {yaml_path}")

        raw_text = yaml_path.read_text(encoding="utf-8")
        data = yaml.safe_load(raw_text) if yaml else _parse_terms_yaml_fallback(raw_text)
        data = data or {}
        terms = []
        for item in data.get("terms", []):
            terms.append(
                Term(
                    canonical=str(item["canonical"]),
                    aliases=tuple(str(alias) for alias in item.get("aliases", [])),
                    duration_weight=float(item.get("duration_weight", 1)),
                    token_type=str(item.get("token_type", "term")),
                )
            )
        return cls(terms)

    @staticmethod
    def normalize_key(value: str) -> str:
        kept = []
        for char in value:
            if char.isalnum() or "\u4e00" <= char <= "\u9fff":
                kept.append(char.lower())
        return "".join(kept)

    @property
    def canonicals(self) -> list[str]:
        return [term.canonical for term in self.terms]

    def canonical_patterns(self) -> list[str]:
        return sorted(self.canonicals, key=len, reverse=True)

    def protected_patterns(self) -> list[str]:
        candidates = [item["term"] for item in self.candidate_terms]
        return sorted([*self.canonicals, *candidates], key=len, reverse=True)

    def normalize_alias(self, value: str) -> str:
        return self._alias_lookup.get(self.normalize_key(value), value)

    def reset_debug_reports(self) -> None:
        self.term_normalization_report = []
        self.candidate_terms = []
        self.protected_terms = []

    def normalize_text(self, text: str) -> str:
        normalized = text
        for alias, replacement, canonical in self._alias_replacements:
            if not alias:
                continue
            pattern = re.compile(re.escape(alias), re.IGNORECASE if alias.isascii() else 0)
            normalized = pattern.sub(lambda match: self._record_normalization(match.group(0), replacement, canonical), normalized)
        self.detect_candidate_terms(normalized)
        return normalized

    def detect_candidate_terms(self, text: str) -> list[dict[str, str]]:
        patterns = [
            ("percentage", r"\b\d+(?:\.\d+)?%"),
            ("model_with_suffix", r"(?<![A-Za-z0-9])[A-Za-z]{1,8}\d+\s+(?:Ultra|GT|Max|Pro|Plus|Air|Performance|Long\s+Range)(?![A-Za-z0-9])"),
            ("model_compact_suffix", r"(?<![A-Za-z0-9])[A-Za-z]{1,8}\d+(?:Ultra|GT|Max|Pro|Plus|Air)(?![A-Za-z0-9])"),
            ("model_family", r"(?<![A-Za-z0-9])Model\s+(?:[3SXY]|Y|X|S)(?![A-Za-z0-9])"),
            ("version_or_decimal", r"\b[A-Za-z]+(?:\s*\d+(?:\.\d+)*)+\b"),
            ("hyphenated_term", r"\b[A-Za-z0-9]+(?:-[A-Za-z0-9]+)+\b"),
            ("uppercase_abbreviation", r"\b[A-Z]{2,}\b"),
            ("english_number_model", r"\b[A-Za-z]{1,8}\d+[A-Za-z0-9]*\b"),
            ("zh_model_with_suffix", r"[\u4e00-\u9fff]{1,4}[A-Za-z]{1,8}\d+\s*(?:Ultra|GT|Max|Pro|Plus|Air|Performance|Long\s+Range)"),
            ("zh_model", r"[\u4e00-\u9fff]{1,4}[A-Za-z]{1,8}\d+[A-Za-z0-9]*"),
        ]
        seen = {(item["term"], item["type"]) for item in self.candidate_terms}
        for term_type, pattern in patterns:
            for match in re.finditer(pattern, text):
                term = re.sub(r"\s+", " ", match.group(0)).strip()
                if not term or self.normalize_alias(term) in self.canonicals:
                    continue
                if term_type in {"zh_model", "zh_model_with_suffix"} and not _valid_zh_model_candidate(term):
                    continue
                key = (term, term_type)
                if key in seen:
                    continue
                seen.add(key)
                self.candidate_terms.append({"term": term, "type": term_type, "action": "protect_only"})
        return self.candidate_terms

    def debug_reports(self) -> dict[str, list[dict[str, str]]]:
        protected = [{"term": term.canonical, "source": "terms_yaml"} for term in self.terms]
        protected.extend({"term": item["term"], "source": "candidate"} for item in self.candidate_terms)
        self.protected_terms = protected
        return {
            "term_normalization_report": self.term_normalization_report,
            "candidate_terms": self.candidate_terms,
            "protected_terms": self.protected_terms,
        }

    def duration_weight(self, token_text: str) -> float:
        return self._weight_lookup.get(token_text, 1.0)

    def token_type(self, token_text: str) -> str:
        if token_text in self.canonicals:
            return "term"
        if any(item["term"] == token_text for item in self.candidate_terms):
            return "candidate_term"
        return "term"

    def as_debug_dict(self) -> dict[str, Any]:
        return {
            "terms": [
                {
                    "canonical": term.canonical,
                    "aliases": list(term.aliases),
                    "duration_weight": term.duration_weight,
                    "token_type": term.token_type,
                }
                for term in self.terms
            ]
        }

    def _record_normalization(self, original: str, replacement: str, canonical: str) -> str:
        if original != replacement:
            item = {
                "original": original,
                "normalized": replacement,
                "source": "terms_yaml",
                "reason": "alias_match",
            }
            if item not in self.term_normalization_report:
                self.term_normalization_report.append(item)
        return replacement

    def _replacement_for_alias(self, alias: str, canonical: str) -> str:
        alias_compact = re.sub(r"\s+", "", alias)
        canonical_key = self.normalize_key(canonical)
        for index in range(len(alias_compact)):
            suffix = alias_compact[index:]
            prefix = alias_compact[:index]
            if prefix and any("\u4e00" <= char <= "\u9fff" for char in prefix) and self.normalize_key(suffix) == canonical_key:
                return prefix + canonical
        return canonical


def _parse_terms_yaml_fallback(text: str) -> dict[str, Any]:
    terms: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    reading_aliases = False

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or line == "terms:":
            continue

        if line.startswith("- canonical:"):
            if current:
                terms.append(current)
            current = {"aliases": []}
            current["canonical"] = _strip_yaml_value(line.split(":", 1)[1])
            reading_aliases = False
            continue

        if current is None:
            continue

        if line.startswith("aliases:"):
            reading_aliases = True
            inline = line.split(":", 1)[1].strip()
            if inline.startswith("[") and inline.endswith("]"):
                current["aliases"] = [
                    _strip_yaml_value(item)
                    for item in inline[1:-1].split(",")
                    if item.strip()
                ]
            continue

        if reading_aliases and line.startswith("- "):
            current.setdefault("aliases", []).append(_strip_yaml_value(line[2:]))
            continue

        if ":" in line:
            key, value = line.split(":", 1)
            reading_aliases = False
            current[key.strip()] = _strip_yaml_value(value)

    if current:
        terms.append(current)
    return {"terms": terms}


def _strip_yaml_value(value: str) -> str:
    value = value.strip()
    if (value.startswith('"') and value.endswith('"')) or (value.startswith("'") and value.endswith("'")):
        return value[1:-1]
    return value


def _valid_zh_model_candidate(term: str) -> bool:
    match = re.match(r"([\u4e00-\u9fff]+)([A-Za-z]+\d+[A-Za-z0-9]*)", term)
    if not match:
        return False
    brand = match.group(1)
    known_brands = {
        "小米",
        "蔚来",
        "小鹏",
        "问界",
        "尊界",
        "尚界",
        "理想",
        "比亚迪",
        "特斯拉",
        "极氪",
        "智界",
        "享界",
        "腾势",
        "方程豹",
    }
    return brand in known_brands
