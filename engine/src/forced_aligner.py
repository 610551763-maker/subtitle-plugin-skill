from __future__ import annotations

from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

from .term_manager import TermManager
from .text_cleaner import clean_script
from .tokenizer import ScriptToken, normalize_token, tokenize


@dataclass
class AsrToken:
    text: str
    normalized: str
    start: float | None
    end: float | None
    confidence: float
    source: str
    word_indices: list[int]

    def to_debug_dict(self) -> dict[str, Any]:
        return {
            "token": self.text,
            "normalized": self.normalized,
            "start": self.start,
            "end": self.end,
            "probability": self.confidence,
            "source": self.source,
            "asr_word_indices": self.word_indices,
        }


@dataclass
class Anchor:
    script_token_index: int
    asr_token_index: int
    start: float | None
    end: float | None
    confidence: float
    score: float
    anchor_type: str
    text: str
    source: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "script_token_index": self.script_token_index,
            "asr_token_index": self.asr_token_index,
            "start": self.start,
            "end": self.end,
            "confidence": self.confidence,
            "score": self.score,
            "anchor_type": self.anchor_type,
            "text": self.text,
            "source": self.source,
        }


def align_script_to_asr(
    script_tokens: list[ScriptToken],
    asr_raw: dict[str, Any],
    terms: TermManager,
) -> list[dict[str, Any]]:
    aligned, _debug = align_script_to_asr_with_anchors(script_tokens, asr_raw, terms)
    return aligned


def align_script_to_asr_with_anchors(
    script_tokens: list[ScriptToken],
    asr_raw: dict[str, Any],
    terms: TermManager,
    anchors_path: str | Path | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    asr_tokens = build_asr_timing_tokens(asr_raw, terms)
    script_alignable = [
        (index, token, normalize_token(token.text, terms))
        for index, token in enumerate(script_tokens)
        if token.alignable
    ]

    auto_anchors = _find_auto_anchors(script_alignable, asr_tokens, terms)
    manual_anchors = _load_manual_anchors(anchors_path, script_tokens, asr_tokens, terms)
    anchors = _select_monotonic_anchors([*manual_anchors, *auto_anchors])
    matched, alignment_blocks = _align_by_anchor_blocks(script_alignable, asr_tokens, anchors)
    by_script_index = {script_index: asr_index for script_index, asr_index in matched}

    aligned: list[dict[str, Any]] = []
    for index, token in enumerate(script_tokens):
        item = _base_alignment_item(index, token)
        if not token.alignable:
            item["source"] = "punctuation"
            item["confidence"] = 1.0
            aligned.append(item)
            continue

        asr_index = by_script_index.get(index)
        if asr_index is None:
            aligned.append(item)
            continue

        asr_token = asr_tokens[asr_index]
        item.update(
            {
                "start": asr_token.start,
                "end": asr_token.end,
                "confidence": asr_token.confidence,
                "source": _source_for_match(token, asr_token),
                "asr_token": asr_token.text,
                "asr_normalized": asr_token.normalized,
                "asr_word_indices": asr_token.word_indices,
            }
        )
        aligned.append(item)

    alignment_score = _build_alignment_score(script_alignable, asr_tokens, anchors, alignment_blocks, matched)
    debug = {
        "anchors_auto": [anchor.to_dict() for anchor in auto_anchors],
        "anchors_manual": [anchor.to_dict() for anchor in manual_anchors],
        "anchors_selected": [anchor.to_dict() for anchor in anchors],
        "alignment_blocks": alignment_blocks,
        "alignment_score": alignment_score,
    }
    return aligned, debug


def build_asr_timing_tokens(asr_raw: dict[str, Any], terms: TermManager) -> list[AsrToken]:
    words = asr_raw.get("words", [])
    if not isinstance(words, list):
        return []

    raw_tokens: list[AsrToken] = []
    for word_index, word_item in enumerate(words):
        if not isinstance(word_item, dict):
            continue
        word_text = str(word_item.get("word", "")).strip()
        start = _safe_float(word_item.get("start"))
        end = _safe_float(word_item.get("end"))
        confidence = _safe_confidence(word_item.get("probability", word_item.get("confidence")))
        source = str(word_item.get("source") or "asr_word_timestamp")
        raw_tokens.extend(_split_asr_word(word_text, start, end, confidence, source, word_index, terms))

    return _merge_term_alias_tokens(raw_tokens, terms)


def expand_asr_words_for_debug(asr_raw: dict[str, Any], terms: TermManager) -> list[dict[str, Any]]:
    return [token.to_debug_dict() for token in build_asr_timing_tokens(asr_raw, terms)]


def _split_asr_word(
    word_text: str,
    start: float | None,
    end: float | None,
    confidence: float,
    source: str,
    word_index: int,
    terms: TermManager,
) -> list[AsrToken]:
    cleaned = word_text.strip()
    if not cleaned:
        return []

    canonical = terms.normalize_alias(cleaned)
    if canonical in terms.canonicals:
        return [
            AsrToken(
                text=canonical,
                normalized=normalize_token(canonical, terms),
                start=start,
                end=end,
                confidence=confidence,
                source="term_alias_match" if canonical != cleaned else source,
                word_indices=[word_index],
            )
        ]

    parts = _split_mixed_text(cleaned, terms)
    if not parts:
        return []

    weights = [max(_duration_weight_for_text(part, terms), 0.1) for part in parts]
    total_weight = sum(weights)
    cursor = start
    tokens = []
    for part, weight in zip(parts, weights):
        part_start = cursor
        part_end = None
        if start is not None and end is not None and total_weight > 0:
            duration = (end - start) * (weight / total_weight)
            part_end = round((cursor if cursor is not None else start) + duration, 6)
            cursor = part_end
        tokens.append(
            AsrToken(
                text=part,
                normalized=normalize_token(part, terms),
                start=part_start,
                end=part_end,
                confidence=confidence,
                source=_source_for_expanded_part(part, source, len(parts), terms),
                word_indices=[word_index],
            )
        )
    return tokens


def _split_mixed_text(text: str, terms: TermManager) -> list[str]:
    parts: list[str] = []
    canonicals = terms.canonical_patterns()
    index = 0
    while index < len(text):
        char = text[index]
        if char.isspace() or char == "、" or _is_punctuation(char):
            index += 1
            continue
        matched_term = _match_canonical_term(text, index, canonicals)
        if matched_term:
            parts.append(matched_term)
            index += len(matched_term)
            continue
        if _is_cjk(char):
            parts.append(char)
            index += 1
            continue
        if _is_ascii_alnum(char):
            start = index
            while index < len(text):
                current = text[index]
                if _is_ascii_alnum(current):
                    index += 1
                    continue
                if current in ".-" and index + 1 < len(text) and _is_ascii_alnum(text[index + 1]):
                    index += 1
                    continue
                break
            parts.append(text[start:index])
            continue
        index += 1
    return parts


def _merge_term_alias_tokens(tokens: list[AsrToken], terms: TermManager) -> list[AsrToken]:
    merged: list[AsrToken] = []
    index = 0
    max_window = 8
    canonicals = set(terms.canonicals)

    while index < len(tokens):
        best: tuple[int, str] | None = None
        for end in range(min(len(tokens), index + max_window), index, -1):
            window = tokens[index:end]
            joined_with_spaces = " ".join(token.text for token in window)
            joined_without_spaces = "".join(token.text for token in window)
            for value in (joined_with_spaces, joined_without_spaces):
                canonical = terms.normalize_alias(value)
                if canonical in canonicals:
                    best = (end, canonical)
                    break
            if best:
                break

        if best and best[0] > index + 1:
            end, canonical = best
            window = tokens[index:end]
            merged.append(
                AsrToken(
                    text=canonical,
                    normalized=normalize_token(canonical, terms),
                    start=window[0].start,
                    end=window[-1].end,
                    confidence=round(sum(token.confidence for token in window) / len(window), 6),
                    source="term_alias_match",
                    word_indices=[word_index for token in window for word_index in token.word_indices],
                )
            )
            index = end
        else:
            merged.append(tokens[index])
            index += 1

    return _collapse_duplicate_terms(merged, terms)


def _needleman_wunsch(
    script_tokens: list[tuple[int, ScriptToken, str]],
    asr_tokens: list[AsrToken],
) -> list[tuple[int, int]]:
    rows = len(script_tokens)
    cols = len(asr_tokens)
    if rows == 0 or cols == 0:
        return []

    gap_script = -1.15
    gap_asr = -0.85
    scores = [[0.0] * (cols + 1) for _ in range(rows + 1)]
    trace = [[""] * (cols + 1) for _ in range(rows + 1)]

    for row in range(1, rows + 1):
        scores[row][0] = scores[row - 1][0] + gap_script
        trace[row][0] = "up"
    for col in range(1, cols + 1):
        scores[0][col] = scores[0][col - 1] + gap_asr
        trace[0][col] = "left"

    for row in range(1, rows + 1):
        script_norm = script_tokens[row - 1][2]
        for col in range(1, cols + 1):
            asr_norm = asr_tokens[col - 1].normalized
            match = _match_score(script_norm, asr_norm)
            diag = scores[row - 1][col - 1] + match
            up = scores[row - 1][col] + gap_script
            left = scores[row][col - 1] + gap_asr
            best = max(diag, up, left)
            scores[row][col] = best
            trace[row][col] = "diag" if best == diag else "up" if best == up else "left"

    row = rows
    col = cols
    matches: list[tuple[int, int]] = []
    while row > 0 or col > 0:
        direction = trace[row][col]
        if direction == "diag":
            script_index, _token, script_norm = script_tokens[row - 1]
            asr_norm = asr_tokens[col - 1].normalized
            if _is_acceptable_match(script_norm, asr_norm):
                matches.append((script_index, col - 1))
            row -= 1
            col -= 1
        elif direction == "up":
            row -= 1
        else:
            col -= 1

    matches.reverse()
    return matches


def _align_by_anchor_blocks(
    script_tokens: list[tuple[int, ScriptToken, str]],
    asr_tokens: list[AsrToken],
    anchors: list[Anchor],
) -> tuple[list[tuple[int, int]], list[dict[str, Any]]]:
    matches: list[tuple[int, int]] = []
    blocks: list[dict[str, Any]] = []
    script_pos = 0
    asr_pos = 0
    left_anchor: Anchor | None = None

    for anchor_index, anchor in enumerate(anchors):
        script_end = _script_alignable_pos(script_tokens, anchor.script_token_index)
        if script_end is None:
            continue
        asr_end = anchor.asr_token_index
        if script_end < script_pos or asr_end < asr_pos:
            continue
        block_matches = _shift_asr_matches(
            _needleman_wunsch(script_tokens[script_pos:script_end], asr_tokens[asr_pos:asr_end]),
            asr_pos,
        )
        matches.extend(block_matches)
        matches.append((anchor.script_token_index, anchor.asr_token_index))
        blocks.append(
            _block_debug(
                block_index=len(blocks),
                script_start_pos=script_pos,
                script_end_pos=script_end,
                asr_start_index=asr_pos,
                asr_end_index=asr_end,
                matches=block_matches,
                left_anchor=left_anchor,
                right_anchor=anchor,
            )
        )
        script_pos = script_end + 1
        asr_pos = asr_end + 1
        left_anchor = anchor

    tail_matches = _shift_asr_matches(_needleman_wunsch(script_tokens[script_pos:], asr_tokens[asr_pos:]), asr_pos)
    matches.extend(tail_matches)
    blocks.append(
        _block_debug(
            block_index=len(blocks),
            script_start_pos=script_pos,
            script_end_pos=len(script_tokens),
            asr_start_index=asr_pos,
            asr_end_index=len(asr_tokens),
            matches=tail_matches,
            left_anchor=left_anchor,
            right_anchor=None,
        )
    )

    deduped = sorted(set(matches), key=lambda item: (item[0], item[1]))
    return deduped, blocks


def _find_auto_anchors(
    script_tokens: list[tuple[int, ScriptToken, str]],
    asr_tokens: list[AsrToken],
    terms: TermManager,
) -> list[Anchor]:
    anchors: list[Anchor] = []
    asr_by_norm: dict[str, list[int]] = {}
    for asr_index, asr_token in enumerate(asr_tokens):
        asr_by_norm.setdefault(asr_token.normalized, []).append(asr_index)

    for script_index, token, norm in script_tokens:
        for asr_index in asr_by_norm.get(norm, []):
            asr_token = asr_tokens[asr_index]
            anchor_type, score = _anchor_type_and_score(token, norm, asr_token, terms)
            if score <= 0:
                continue
            anchors.append(_make_anchor(script_index, asr_index, asr_token, score, anchor_type, token.text, "auto"))

    anchors.extend(_find_chinese_sequence_anchors(script_tokens, asr_tokens))
    anchors = _dedupe_anchor_candidates(anchors)
    return _select_monotonic_anchors(anchors)


def _shift_asr_matches(matches: list[tuple[int, int]], asr_offset: int) -> list[tuple[int, int]]:
    return [(script_index, asr_index + asr_offset) for script_index, asr_index in matches]


def _find_chinese_sequence_anchors(
    script_tokens: list[tuple[int, ScriptToken, str]],
    asr_tokens: list[AsrToken],
) -> list[Anchor]:
    anchors: list[Anchor] = []
    asr_norms = [token.normalized for token in asr_tokens]
    script_norms = [item[2] for item in script_tokens]
    script_indices = [item[0] for item in script_tokens]

    for script_pos in range(len(script_norms)):
        if not _is_single_cjk_norm(script_norms[script_pos]):
            continue
        for asr_pos in range(len(asr_norms)):
            run = 0
            while (
                script_pos + run < len(script_norms)
                and asr_pos + run < len(asr_norms)
                and run < 8
                and script_norms[script_pos + run] == asr_norms[asr_pos + run]
                and _is_single_cjk_norm(script_norms[script_pos + run])
            ):
                run += 1
            if run >= 4:
                # Anchor at the start of the matching run. Using the midpoint
                # lets a shorter repeated phrase receive an earlier script
                # index than the longer, correct occurrence and hijack the
                # greedy monotonic selection.
                anchor_pos = script_pos
                asr_anchor_pos = asr_pos
                asr_token = asr_tokens[asr_anchor_pos]
                text = "".join(script_norms[script_pos : script_pos + run])
                anchors.append(
                    _make_anchor(
                        script_indices[anchor_pos],
                        asr_anchor_pos,
                        asr_token,
                        6.5 + min(run, 8) * 0.2,
                        "zh_sequence",
                        text,
                        "auto",
                    )
                )
    return anchors


def _load_manual_anchors(
    anchors_path: str | Path | None,
    script_tokens: list[ScriptToken],
    asr_tokens: list[AsrToken],
    terms: TermManager,
) -> list[Anchor]:
    if not anchors_path:
        return []
    path = Path(anchors_path)
    if not path.exists():
        return []
    data = _load_yaml_like(path)
    manual_items = data.get("anchors", []) if isinstance(data, dict) else []
    anchors: list[Anchor] = []
    for item in manual_items:
        if not isinstance(item, dict):
            continue
        text = str(item.get("text", "")).strip()
        time_value = item.get("time")
        if not text or time_value is None:
            continue
        script_index = _find_script_anchor_index(script_tokens, text, terms)
        if script_index is None:
            continue
        seconds = _parse_srt_time(str(time_value))
        asr_index = _nearest_asr_index_by_time(asr_tokens, seconds)
        if asr_index is None:
            continue
        asr_token = asr_tokens[asr_index]
        anchors.append(
            Anchor(
                script_token_index=script_index,
                asr_token_index=asr_index,
                start=seconds,
                end=seconds,
                confidence=1.0,
                score=100.0,
                anchor_type="manual",
                text=text,
                source="manual",
            )
        )
        asr_token.start = seconds
        asr_token.end = seconds if asr_token.end is None else max(seconds, asr_token.end)
    return anchors


def _select_monotonic_anchors(anchors: list[Anchor]) -> list[Anchor]:
    manual_anchors = sorted(
        (anchor for anchor in anchors if anchor.source == "manual"),
        key=lambda item: (item.script_token_index, item.asr_token_index),
    )
    if manual_anchors:
        monotonic_manual: list[Anchor] = []
        for anchor in manual_anchors:
            if monotonic_manual and (
                anchor.script_token_index <= monotonic_manual[-1].script_token_index
                or anchor.asr_token_index <= monotonic_manual[-1].asr_token_index
            ):
                continue
            monotonic_manual.append(anchor)
        anchors = [
            anchor
            for anchor in anchors
            if anchor.source == "manual"
            or _is_compatible_with_manual_anchors(anchor, monotonic_manual)
        ]

    selected: list[Anchor] = []
    by_script_index: dict[int, list[Anchor]] = {}
    for anchor in anchors:
        by_script_index.setdefault(anchor.script_token_index, []).append(anchor)

    for script_index in sorted(by_script_index):
        candidates = [
            anchor
            for anchor in by_script_index[script_index]
            if not selected or anchor.asr_token_index > selected[-1].asr_token_index
        ]
        if not candidates:
            continue
        scored_candidates = [
            (_continuity_adjusted_anchor_score(selected[-1] if selected else None, item), item)
            for item in candidates
        ]
        adjusted_score, anchor = max(
            scored_candidates,
            key=lambda item: (item[0], -item[1].asr_token_index),
        )
        if selected and adjusted_score < 1.0:
            continue
        if selected and anchor.asr_token_index <= selected[-1].asr_token_index:
            continue
        selected.append(anchor)
    return sorted(selected, key=lambda item: (item.script_token_index, item.asr_token_index))


def _is_compatible_with_manual_anchors(anchor: Anchor, manual_anchors: list[Anchor]) -> bool:
    for manual in manual_anchors:
        if anchor.script_token_index < manual.script_token_index:
            if anchor.asr_token_index >= manual.asr_token_index:
                return False
        elif anchor.script_token_index > manual.script_token_index:
            if anchor.asr_token_index <= manual.asr_token_index:
                return False
        elif anchor.asr_token_index != manual.asr_token_index:
            return False
    return True


def _continuity_adjusted_anchor_score(previous: Anchor | None, anchor: Anchor) -> float:
    if previous is None or anchor.source == "manual":
        return anchor.score

    script_gap = max(1, anchor.script_token_index - previous.script_token_index)
    asr_gap = max(0, anchor.asr_token_index - previous.asr_token_index)
    expected_limit = script_gap * 2 + 8
    if asr_gap <= expected_limit:
        return anchor.score
    return anchor.score - (asr_gap - expected_limit) * 0.15


def _dedupe_anchor_candidates(anchors: list[Anchor]) -> list[Anchor]:
    best: dict[tuple[int, int], Anchor] = {}
    for anchor in anchors:
        key = (anchor.script_token_index, anchor.asr_token_index)
        if key not in best or anchor.score > best[key].score:
            best[key] = anchor
    return list(best.values())


def _anchor_type_and_score(
    script_token: ScriptToken,
    norm: str,
    asr_token: AsrToken,
    terms: TermManager,
) -> tuple[str, float]:
    if script_token.text in terms.canonicals or asr_token.source == "term_alias_match":
        return "term", 10.0 + asr_token.confidence
    if _is_year(norm):
        return "year", 8.5 + asr_token.confidence
    if script_token.token_type == "ascii_word" and len(script_token.text) >= 4:
        return "english_brand", 7.5 + asr_token.confidence
    if asr_token.confidence >= 0.88 and len(norm) >= 4:
        return "high_confidence_word", 5.5 + asr_token.confidence
    return "exact", 0.0


def _make_anchor(
    script_index: int,
    asr_index: int,
    asr_token: AsrToken,
    score: float,
    anchor_type: str,
    text: str,
    source: str,
) -> Anchor:
    return Anchor(
        script_token_index=script_index,
        asr_token_index=asr_index,
        start=asr_token.start,
        end=asr_token.end,
        confidence=asr_token.confidence,
        score=round(score, 6),
        anchor_type=anchor_type,
        text=text,
        source=source,
    )


def _block_debug(
    block_index: int,
    script_start_pos: int,
    script_end_pos: int,
    asr_start_index: int,
    asr_end_index: int,
    matches: list[tuple[int, int]],
    left_anchor: Anchor | None,
    right_anchor: Anchor | None,
) -> dict[str, Any]:
    script_count = max(0, script_end_pos - script_start_pos)
    asr_count = max(0, asr_end_index - asr_start_index)
    confidence = round(len(matches) / max(script_count, 1), 6) if script_count else 1.0
    warnings = []
    manually_bounded = bool(
        left_anchor
        and right_anchor
        and left_anchor.source == "manual"
        and right_anchor.source == "manual"
    )
    if confidence < 0.45 and script_count >= 4 and not manually_bounded:
        warnings.extend(["low_confidence_block", "possible_drift", "needs_manual_anchor"])
    return {
        "block_index": block_index,
        "script_start_pos": script_start_pos,
        "script_end_pos": script_end_pos,
        "asr_start_index": asr_start_index,
        "asr_end_index": asr_end_index,
        "script_token_count": script_count,
        "asr_token_count": asr_count,
        "matched_token_count": len(matches),
        "confidence": confidence,
        "manually_bounded": manually_bounded,
        "left_anchor": left_anchor.to_dict() if left_anchor else None,
        "right_anchor": right_anchor.to_dict() if right_anchor else None,
        "warnings": warnings,
    }


def _build_alignment_score(
    script_tokens: list[tuple[int, ScriptToken, str]],
    asr_tokens: list[AsrToken],
    anchors: list[Anchor],
    blocks: list[dict[str, Any]],
    matches: list[tuple[int, int]],
) -> dict[str, Any]:
    gaps = _anchor_time_gaps(anchors, asr_tokens)
    drift_blocks = [block for block in blocks if block.get("warnings")]
    return {
        "script_alignable_tokens": len(script_tokens),
        "asr_expanded_tokens": len(asr_tokens),
        "matched_tokens": len(matches),
        "match_ratio": round(len(matches) / max(len(script_tokens), 1), 6),
        "anchor_count": len(anchors),
        "manual_anchor_count": sum(1 for anchor in anchors if anchor.source == "manual"),
        "anchor_gap_warning_count": sum(1 for gap in gaps if gap > 60),
        "max_anchor_gap_seconds": round(max(gaps), 6) if gaps else 0.0,
        "drift_risk_blocks": [block["block_index"] for block in drift_blocks],
    }


def _anchor_time_gaps(anchors: list[Anchor], asr_tokens: list[AsrToken]) -> list[float]:
    asr_start, asr_end = _asr_time_bounds(asr_tokens)
    timed = sorted(
        [anchor for anchor in anchors if anchor.start is not None],
        key=lambda item: float(item.start),
    )
    if not timed:
        return [asr_end - asr_start] if asr_start is not None and asr_end is not None else []
    gaps = []
    if asr_start is not None:
        gaps.append(max(0.0, float(timed[0].start) - asr_start))
    gaps.extend(
        max(0.0, float(right.start) - float(left.end if left.end is not None else left.start))
        for left, right in zip(timed, timed[1:])
    )
    if asr_end is not None:
        last = timed[-1]
        last_end = float(last.end if last.end is not None else last.start)
        gaps.append(max(0.0, asr_end - last_end))
    return gaps


def _asr_time_bounds(asr_tokens: list[AsrToken]) -> tuple[float | None, float | None]:
    starts = [float(token.start) for token in asr_tokens if token.start is not None]
    ends = [float(token.end) for token in asr_tokens if token.end is not None]
    if not starts or not ends:
        return None, None
    return min(starts), max(ends)


def _script_alignable_pos(script_tokens: list[tuple[int, ScriptToken, str]], script_index: int) -> int | None:
    for pos, (actual_index, _token, _norm) in enumerate(script_tokens):
        if actual_index == script_index:
            return pos
    return None


def _find_script_anchor_index(script_tokens: list[ScriptToken], text: str, terms: TermManager) -> int | None:
    anchor_tokens = tokenize(clean_script(text, terms), terms)
    anchor_norms = [normalize_token(token.text, terms) for token in anchor_tokens if token.alignable]
    script_norms = [normalize_token(token.text, terms) for token in script_tokens if token.alignable]
    script_indices = [index for index, token in enumerate(script_tokens) if token.alignable]
    if not anchor_norms:
        return None
    for pos in range(0, len(script_norms) - len(anchor_norms) + 1):
        if script_norms[pos : pos + len(anchor_norms)] == anchor_norms:
            return script_indices[pos + len(anchor_norms) // 2]
    return None


def _nearest_asr_index_by_time(asr_tokens: list[AsrToken], seconds: float) -> int | None:
    candidates = [
        (index, token)
        for index, token in enumerate(asr_tokens)
        if token.start is not None or token.end is not None
    ]
    if not candidates:
        return None
    return min(
        candidates,
        key=lambda item: abs(_token_midpoint_seconds(item[1]) - seconds),
    )[0]


def _token_midpoint_seconds(token: AsrToken) -> float:
    if token.start is not None and token.end is not None:
        return (float(token.start) + float(token.end)) / 2
    if token.start is not None:
        return float(token.start)
    if token.end is not None:
        return float(token.end)
    return 0.0


def _parse_srt_time(value: str) -> float:
    value = value.strip()
    if "," in value:
        main, millis = value.split(",", 1)
        millisecond_value = int((millis + "000")[:3])
    elif "." in value:
        main, millis = value.split(".", 1)
        millisecond_value = int((millis + "000")[:3])
    else:
        main = value
        millisecond_value = 0
    parts = [int(part) for part in main.split(":")]
    if len(parts) == 3:
        hours, minutes, seconds = parts
    elif len(parts) == 2:
        hours = 0
        minutes, seconds = parts
    else:
        hours = 0
        minutes = 0
        seconds = parts[0]
    return hours * 3600 + minutes * 60 + seconds + millisecond_value / 1000


def _load_yaml_like(path: Path) -> dict[str, Any]:
    try:
        import yaml

        return yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except ImportError:
        return _parse_anchors_yaml_fallback(path.read_text(encoding="utf-8"))


def _parse_anchors_yaml_fallback(text: str) -> dict[str, Any]:
    anchors: list[dict[str, str]] = []
    current: dict[str, str] | None = None
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or line == "anchors:":
            continue
        if line.startswith("- "):
            if current:
                anchors.append(current)
            current = {}
            line = line[2:].strip()
            if line and ":" in line:
                key, value = line.split(":", 1)
                current[key.strip()] = _strip_yaml_scalar(value)
            continue
        if current is not None and ":" in line:
            key, value = line.split(":", 1)
            current[key.strip()] = _strip_yaml_scalar(value)
    if current:
        anchors.append(current)
    return {"anchors": anchors}


def _strip_yaml_scalar(value: str) -> str:
    value = value.strip()
    if (value.startswith('"') and value.endswith('"')) or (value.startswith("'") and value.endswith("'")):
        return value[1:-1]
    return value


def _is_single_cjk_norm(value: str) -> bool:
    return len(value) == 1 and _is_cjk(value)


def _is_year(value: str) -> bool:
    return len(value) == 4 and value.isdigit() and 1900 <= int(value) <= 2099


def _match_score(script_norm: str, asr_norm: str) -> float:
    if not script_norm or not asr_norm:
        return -1.0
    if script_norm == asr_norm:
        return 3.0
    ratio = SequenceMatcher(None, script_norm, asr_norm).ratio()
    if ratio >= 0.86:
        return 1.2
    if ratio >= 0.72 and (len(script_norm) > 1 or len(asr_norm) > 1):
        return 0.25
    return -1.25


def _is_acceptable_match(script_norm: str, asr_norm: str) -> bool:
    if script_norm == asr_norm:
        return True
    ratio = SequenceMatcher(None, script_norm, asr_norm).ratio()
    return ratio >= 0.86


def _source_for_match(token: ScriptToken, asr_token: AsrToken) -> str:
    if asr_token.source == "term_alias_match":
        return "term_alias_match"
    if token.token_type == "term":
        return "term_match"
    return asr_token.source


def _base_alignment_item(index: int, token: ScriptToken) -> dict[str, Any]:
    return {
        "index": index,
        "token": token.text,
        "token_type": token.token_type,
        "alignable": token.alignable,
        "start": None,
        "end": None,
        "confidence": 0.0,
        "source": "unaligned",
        "duration_weight": token.duration_weight,
    }


def _duration_weight_for_text(text: str, terms: TermManager) -> float:
    canonical = terms.normalize_alias(text)
    if canonical in terms.canonicals:
        return terms.duration_weight(canonical)
    if _is_ascii_text(text):
        return max(len(text) / 3, 1.0)
    return 1.0


def _source_for_expanded_part(part: str, original_source: str, part_count: int, terms: TermManager) -> str:
    if part in terms.canonicals:
        return "term_alias_match"
    if part_count == 1:
        return original_source
    if len(part) == 1 and _is_cjk(part):
        return "asr_char_split"
    return "asr_word_split"


def _match_canonical_term(text: str, index: int, canonicals: list[str]) -> str | None:
    for canonical in canonicals:
        if text.startswith(canonical, index):
            return canonical
    return None


def _collapse_duplicate_terms(tokens: list[AsrToken], terms: TermManager) -> list[AsrToken]:
    collapsed: list[AsrToken] = []
    canonicals = set(terms.canonicals)
    index = 0
    while index < len(tokens):
        current = tokens[index]
        if current.text not in canonicals:
            collapsed.append(current)
            index += 1
            continue

        window = [current]
        index += 1
        while index < len(tokens) and tokens[index].text == current.text:
            window.append(tokens[index])
            index += 1

        if len(window) == 1:
            collapsed.append(current)
            continue

        collapsed.append(
            AsrToken(
                text=current.text,
                normalized=current.normalized,
                start=window[0].start,
                end=window[-1].end,
                confidence=round(sum(token.confidence for token in window) / len(window), 6),
                source="term_alias_match",
                word_indices=[word_index for token in window for word_index in token.word_indices],
            )
        )

    return collapsed


def _safe_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return round(float(value), 6)
    except (TypeError, ValueError):
        return None


def _safe_confidence(value: Any) -> float:
    number = _safe_float(value)
    if number is None:
        return 0.8
    return max(0.0, min(1.0, number))


def _is_cjk(char: str) -> bool:
    return "\u4e00" <= char <= "\u9fff"


def _is_ascii_alnum(char: str) -> bool:
    return char.isascii() and char.isalnum()


def _is_ascii_text(text: str) -> bool:
    return bool(text) and all(char.isascii() for char in text)


def _is_punctuation(char: str) -> bool:
    return not char.isalnum() and not _is_cjk(char)
