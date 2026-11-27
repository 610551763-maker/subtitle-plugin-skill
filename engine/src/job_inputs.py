from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def load_timing_cache(path: str, fingerprint: str, language: str) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if (not isinstance(data, dict) or data.get("audio_sha256") != fingerprint
            or data.get("language") != language or data.get("status") != "ok"
            or data.get("segment_fallback_used") or data.get("not_word_level_timing")):
        raise ValueError("ASR cache does not match audio/language or lacks genuine word timing.")
    words = data.get("words")
    if not isinstance(words, list) or not words:
        raise ValueError("ASR cache contains no word timings.")
    previous = 0.0
    for word in words:
        start, end = float(word["start"]), float(word["end"])
        if not (math.isfinite(start) and math.isfinite(end) and 0 <= previous <= start <= end):
            raise ValueError("Invalid cached word timing.")
        previous = start
    return data


def apply_exclusions(text: str, path: str | None) -> tuple[str, list[dict]]:
    if not path:
        return text, []
    entries = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(entries, list):
        raise ValueError("Exclusions must be a list of source/reason records.")
    audit = []
    for entry in entries:
        source, reason = entry["source"], entry["reason"]
        if not isinstance(source, str) or not source.strip() or not isinstance(reason, str) or not reason.strip() or text.count(source) != 1:
            raise ValueError("Each confirmed exclusion needs exact, unique source text and a reason.")
        start = text.index(source)
        text = text[:start] + text[start + len(source):]
        audit.append({"source": source, "reason": reason, "offset_before_removal": start})
    return text, audit


def diagnosis_allows_import(report: dict, accept_length_warning: bool = False) -> bool:
    if report.get("fail_reasons") or (report.get("summary") or {}).get("drift_risk_blocks"):
        return False
    return (report.get("status") == "PASS" and not report.get("warning_reasons")) or (
        accept_length_warning and report.get("status") == "WARNING"
        and report.get("warning_reasons") == ["semantic_over_max_chars"]
    )


def apply_enumeration_review(text: str, path: str | None) -> tuple[str, list[dict]]:
    """Apply exact, reviewed insertions of enumeration marks, never spoken edits."""
    if not path:
        return text, []
    entries = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(entries, list):
        raise ValueError("Enumeration review must be a list of source/reviewed records.")
    audit = []
    for entry in entries:
        source, reviewed = entry["source"], entry["reviewed"]
        if (not isinstance(source, str) or not isinstance(reviewed, str) or not source.strip()
                or text.count(source) != 1 or "\n" in source or "\r" in source
                or reviewed.count("、") <= source.count("、")
                or source.replace("、", "") != reviewed.replace("、", "")
                or reviewed[0] == "、" or reviewed[-1] == "、" or "、、" in reviewed):
            raise ValueError("Enumeration review requires unique source text and may only add internal 、 marks.")
        i = 0
        for char in reviewed:
            if i < len(source) and char == source[i]:
                i += 1
            elif char != "、":
                break
        if i != len(source):
            raise ValueError("Enumeration review cannot move or remove existing separators.")
        text = text.replace(source, reviewed, 1)
        audit.append({"source": source, "reviewed": reviewed})
    return text, audit
