from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from typing import Any

from .term_manager import TermManager


PART_TITLE_RE = re.compile(
    r"^\s*(?:#{1,6}\s*)?(?:【\s*)?part\s*0*\d+(?:\s*】)?(?:\s*(?:[｜|/:：].*|开头.*|引入.*|标题.*|技术.*))?$",
    re.IGNORECASE,
)
MARKDOWN_HEADING_RE = re.compile(r"^\s*#{1,6}\s+(.+?)\s*$")
FULL_BRACKET_RE = re.compile(r"^\s*(?:[（(【\[][^\n（）()【】\[\]]+[）)】\]])+\s*$", re.IGNORECASE)
INLINE_BRACKET_RE = re.compile(r"[（(【\[][^\n（）()【】\[\]]+[）)】\]]")
NON_SPEECH_PREFIX_RE = re.compile(
    r"^\s*(?:素材参考|画面|字幕|BGM|转场|动画|备注|镜头|口播|旁白|视频|配图|参考链接|素材)\s*[:：]",
    re.IGNORECASE,
)
URL_RE = re.compile(r"^\s*(?:https?://|www\.)\S+", re.IGNORECASE)
TIME_TITLE_RE = re.compile(r"^\s*\d+\s*分\s*\d+\s*秒\s*\d+(?:\s*[:：].*)?$")
STANDALONE_STRUCTURE_MARKER_RE = re.compile(
    r"^\s*(?:开头|开场|片头|正文|转场|结尾|片尾|收尾|尾声)\s*[:：]?\s*$",
    re.IGNORECASE,
)
FULL_BOOK_TITLE_RE = re.compile(r"^\s*《[^《》\n]+》\s*$")
COVER_HEADING_RE = re.compile(r"^\s*封面标题\s*[:：]?\s*$", re.IGNORECASE)
PUBLISH_COPY_RE = re.compile(r"^\s*发布文案\s*[:：]", re.IGNORECASE)
TRAILING_NOTES_HEADING_RE = re.compile(
    r"^\s*(?:发稿前随稿核数清单|发稿前核数清单|核数清单|资料核对清单)\s*$",
    re.IGNORECASE,
)
STRONG_SPLIT_RE = re.compile(r"[，。！？；：,!?;:]")
NUMERIC_UNIT_RE = re.compile(
    r"(?<![A-Za-z0-9_])\d+(?:\.\d+)?(?:%|亿|万|米|公里|分钟|秒|个|代|年|圈|迈|TOPS|D|G|GB|TB|kW|KW|V|A|Hz|GHz|MHz)?(?![A-Za-z0-9_])",
    re.IGNORECASE,
)
ASCII_WORD_RE = re.compile(r"(?<![A-Za-z0-9])(?:[A-Za-z][A-Za-z0-9]*(?:[._+-][A-Za-z0-9]+)*)")
ASCII_ENUM_SEPARATOR_RE = re.compile(r"(?<=[A-Za-z0-9.'-])\s*、\s*(?=[A-Za-z])")
TITLE_KEYWORDS = ("期", "稿件", "标题", "Part", "技术内核", "片头", "片尾")
SPEECH_HINTS = ("你", "我", "他", "但", "不过", "所以", "因为", "其实", "嘛", "呢", "啊", "吧")
SEMANTIC_CONNECTORS = (
    "也就是说",
    "换句话说",
    "这时候",
    "所以说",
    "但是",
    "不过",
    "所以",
    "因为",
    "而且",
    "同时",
    "于是",
    "除了",
    "还有",
    "但",
)
LEADING_PHRASE_PREFIXES = (
    "如果",
    "这一步",
    "这一步让",
    "可以说",
    "他们把",
    "当",
    "当可以",
)
LEADING_PHRASE_ENDINGS = ("让", "把", "了", "到", "说")
INCOMPLETE_TOPIC_PREFIXES = ("于是", "而这份", "那一重重", "自身的")
SHORT_OBJECT_FRAGMENTS = ("这个架构", "这个模型", "一个模型")
LIST_ITEM_ENDINGS = ("长文", "翻译", "摘要", "问答", "功能")
SOFT_SEMANTIC_MAX_EXTRA = 6
INCOMPLETE_LEFT_ENDINGS = (
    "不是",
    "并不是",
    "不仅",
    "不但",
    "对于",
    "关于",
    "根据",
    "随着",
    "作为",
    "由于",
    "相比",
    "依靠",
    "借助",
    "共同",
    "一起",
    "正在",
    "已经",
    "仍然",
    "可以",
    "能够",
    "需要",
    "必须",
    "希望",
    "为了",
    "通过",
    "将会",
)
PROTECTED_TEXT_PHRASES = (
    "精准的操控赛车",
    "精准的操控车辆",
    "精准的控制赛车",
    "精准的控制车辆",
    "操控赛车",
    "操控车辆",
    "控制赛车",
    "控制车辆",
    "驾驶赛车",
    "驾驶车辆",
    "操作手术刀",
    "固定预算",
    "花预算",
    "在线求解",
    "动作分配",
    "自动驾驶",
    "智能驾驶",
    "智能驾驶能力",
    "驾控能力",
    "极端工况",
    "系统工程",
    "一整套系统工程",
    "从芯片到算法到整车",
    "从模型到芯片到算法到整车",
)
CONSEQUENCE_CLAUSE_STARTERS = (
    "制动力",
    "抓地力",
    "下坡",
    "紧跟着",
    "洞尾",
    "弯尾",
    "车头",
    "车尾",
    "前轮",
    "后轮",
)
CONSEQUENCE_LEFT_ENDINGS = (
    "过热",
    "坟墓",
    "甩出去",
    "滑出去",
    "跟不上",
    "触底",
    "回弹",
    "失控",
    "推头",
    "甩尾",
)


@dataclass
class PreprocessResult:
    raw_text: str
    preprocessed_text: str
    removed_lines: list[dict[str, str]]
    report: dict[str, Any]


def preprocess_script(text: str, terms: TermManager, enabled: bool = True, max_chars: int = 15) -> PreprocessResult:
    raw_text = text.replace("\r\n", "\n").replace("\r", "\n")
    raw_lines = raw_text.splitlines()
    if not enabled:
        preprocessed = terms.normalize_text("\n".join(line.strip() for line in raw_lines if line.strip()))
        return _build_result(raw_text, preprocessed, [], raw_lines)

    removed_lines: list[dict[str, str]] = []
    kept_segments: list[str] = []
    non_empty_seen = 0
    total_non_empty_lines = sum(1 for raw_line in raw_lines if raw_line.strip())
    skipping_cover_material = False
    trailing_notes_started = False

    for line_index, raw_line in enumerate(raw_lines):
        line = raw_line.strip()
        if not line:
            continue
        non_empty_seen += 1
        normalized_line = _strip_markdown_inline(line).strip()
        if trailing_notes_started:
            removed_lines.append({"line": raw_line, "reason": "trailing_notes"})
            continue
        if TRAILING_NOTES_HEADING_RE.match(normalized_line):
            trailing_notes_started = True
            removed_lines.append({"line": raw_line, "reason": "trailing_notes_heading"})
            continue
        if COVER_HEADING_RE.match(normalized_line):
            skipping_cover_material = True
            removed_lines.append({"line": raw_line, "reason": "cover_heading"})
            continue
        if skipping_cover_material:
            if PUBLISH_COPY_RE.match(normalized_line):
                skipping_cover_material = False
                removed_lines.append({"line": raw_line, "reason": "publish_copy"})
            else:
                removed_lines.append({"line": raw_line, "reason": "cover_material"})
            continue
        reason = _removal_reason(
            line,
            line_index,
            non_empty_seen,
            total_non_empty_lines=total_non_empty_lines,
        )
        if reason:
            removed_lines.append({"line": raw_line, "reason": reason})
            continue
        line = _strip_markdown_inline(line)
        line = terms.normalize_text(line)
        for match in INLINE_BRACKET_RE.finditer(line):
            removed_lines.append({"line": match.group(), "reason": "inline_bracket_note", "source_line": raw_line})
        line = INLINE_BRACKET_RE.sub("", line)
        segments = _split_line(line, terms, max_chars=max_chars)
        if re.search(r"[？?]$", line) and segments:
            segments[-1] += "？"
        for segment in segments:
            cleaned = _clean_output_text(segment)
            if cleaned:
                kept_segments.append(cleaned + ("？" if segment.endswith("？") else ""))

    kept_segments = _repair_protected_line_breaks(_merge_short_segments(kept_segments, max_len=max_chars), max_len=max_chars)
    # A separator is redundant only once its two items end up in distinct cues.
    preprocessed = "\n".join(segment.removesuffix("？").strip("、") for segment in kept_segments)
    return _build_result(raw_text, preprocessed, removed_lines, raw_lines)


def _removal_reason(
    line: str,
    line_index: int,
    non_empty_seen: int,
    *,
    total_non_empty_lines: int,
) -> str | None:
    normalized = _strip_markdown_inline(line).strip()
    if URL_RE.match(normalized):
        return "url"
    if TIME_TITLE_RE.match(normalized):
        return "time_title"
    if total_non_empty_lines > 1 and STANDALONE_STRUCTURE_MARKER_RE.match(normalized):
        return "structure_marker"
    if NON_SPEECH_PREFIX_RE.match(normalized):
        return "non_speech_line"
    if PART_TITLE_RE.match(normalized):
        return "part_title"
    if FULL_BRACKET_RE.match(normalized):
        return "bracket_note"
    if FULL_BOOK_TITLE_RE.match(normalized):
        return "book_title"
    heading = MARKDOWN_HEADING_RE.match(line)
    if heading and _looks_like_heading(heading.group(1)):
        return "markdown_heading"
    if _looks_like_episode_title(normalized):
        return "document_title"
    if line_index < 8 and _looks_like_document_title(normalized):
        return "document_title"
    return None


def _looks_like_document_title(line: str) -> bool:
    without_note = INLINE_BRACKET_RE.sub("", line).strip()
    compact_without_note = _clean_output_text(without_note).replace(" ", "")
    if re.search(r"(?:口播稿|逐字稿|成稿)$", compact_without_note, re.IGNORECASE):
        return True
    compact = _clean_output_text(line).replace(" ", "")
    if not compact or len(compact) > 24:
        return False
    if any(hint in compact for hint in SPEECH_HINTS):
        return False
    if re.match(r"^\s*标题\s*[:：]", line, re.IGNORECASE):
        return True
    if re.fullmatch(r"(?:第?\d+期|part\s*0*\d+)", compact, re.IGNORECASE):
        return True
    return bool(re.fullmatch(r".{1,20}(?:稿件|技术内核)", compact, re.IGNORECASE))


def _looks_like_episode_title(line: str) -> bool:
    compact = _clean_output_text(line).replace(" ", "")
    if not compact or len(compact) > 24:
        return False
    if compact.startswith(("今天我们", "我们今天", "今天继续")):
        return False
    if re.search(r"(?:今天)?继续.+\d+期$", compact):
        return True
    if re.search(r"第?\d+期$", compact) and any(word in compact for word in ("边缘动力", "互联网史诗")):
        return True
    return False


def _looks_like_heading(line: str) -> bool:
    compact = _clean_output_text(line).replace(" ", "")
    if not compact:
        return False
    if any(hint in compact for hint in SPEECH_HINTS):
        return False
    if len(compact) <= 18:
        return True
    return any(keyword.lower() in compact.lower() for keyword in TITLE_KEYWORDS)


def _strip_markdown_inline(line: str) -> str:
    line = re.sub(r"\\(?=[.!%+_()\-])", "", line)
    line = re.sub(r"^\s*#{1,6}\s*", "", line)
    line = re.sub(r"^\s*[-*+]\s+", "", line)
    line = re.sub(r"`([^`]+)`", r"\1", line)
    line = re.sub(r"\*\*([^*]+)\*\*", r"\1", line)
    line = re.sub(r"\*([^*]+)\*", r"\1", line)
    line = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", line)
    return line.strip()


def _split_line(line: str, terms: TermManager, max_chars: int) -> list[str]:
    pieces = [piece.strip() for piece in STRONG_SPLIT_RE.split(line) if piece.strip()]
    split_pieces: list[str] = []
    for piece in pieces:
        if _display_len(_clean_output_text(piece)) <= max_chars + SOFT_SEMANTIC_MAX_EXTRA:
            split_pieces.append(piece)
        else:
            split_pieces.extend(_split_by_weak_punctuation(piece))
    split_pieces = _merge_short_segments([piece for piece in split_pieces if piece], max_len=max_chars)

    final: list[str] = []
    for piece in split_pieces:
        final.extend(_split_long_piece(piece, terms, max_chars=max_chars))
    return _merge_short_segments(final, max_len=max_chars)


def _split_by_weak_punctuation(piece: str) -> list[str]:
    if piece.count("、") <= 0:
        return [piece]
    # A Chinese enumeration comma between Latin-script names or model names
    # is not a subtitle boundary, even when the enumeration is embedded in a
    # longer Chinese clause. Splitting here creates fragments such as
    # ``Dario`` / ``Daniela出走`` or ``就这样P6`` / ``P7逐渐...``.
    protected = {index for match in ASCII_ENUM_SEPARATOR_RE.finditer(piece)
                 for index in range(match.start(), match.end())}
    parts = []
    start = 0
    for index, char in enumerate(piece):
        if char == "、" and index not in protected:
            # Keep the mark until short-segment merging is done. Otherwise
            # rejoining the chunks can silently glue the list items together.
            parts.append(piece[start:index + 1].strip())
            start = index + 1
    parts.append(piece[start:].strip())
    parts = [part for part in parts if part.strip("、 ")]
    if len(parts) <= 1:
        return [piece]
    return parts


def _split_long_piece(piece: str, terms: TermManager, max_chars: int) -> list[str]:
    cleaned = _clean_output_text(piece)
    semantic_parts = _semantic_split_even_if_short(cleaned)
    if len(semantic_parts) > 1:
        result: list[str] = []
        for part in semantic_parts:
            result.extend(_split_long_piece(part, terms, max_chars))
        return _merge_short_segments(result, max_len=max_chars)
    if _display_len(cleaned) <= max_chars:
        return [piece]
    protected, placeholders = _protect_terms(piece, terms)
    parts = _split_by_connectors(protected)
    restored = [_restore_terms(part, placeholders) for part in parts]
    result: list[str] = []
    for part in restored:
        if _display_len(_clean_output_text(part)) <= max_chars:
            result.append(part)
        else:
            semantic_chunks = _semantic_long_chunks(part, terms, max_chars)
            if semantic_chunks:
                result.extend(semantic_chunks)
            else:
                # Keep an overlong clause intact when no verified semantic
                # boundary exists. The sentence splitter can still split at a
                # real connector; an arbitrary character cut cannot be
                # reconstructed later in the pipeline.
                result.append(part)
    return result


def _semantic_long_chunks(text: str, terms: TermManager, max_chars: int) -> list[str] | None:
    cleaned = _clean_output_text(text)
    introduction = re.fullmatch(r"(.+?邀请了)((?:当时)?(?:还是|担任)(?:副总统|总统|总理|首相|部长)的[一-鿿]{2,5})(来.+)", cleaned)
    if introduction:
        return list(introduction.groups())
    for boundary in ("APEC会议", "的同时"):
        end = cleaned.find(boundary) + len(boundary)
        if boundary in cleaned and 0 < end <= max_chars and len(cleaned[end:]) >= 4:
            return [cleaned[:end], cleaned[end:]]
    protected_suffixes = (
        "干了件惊天动地的事",
        "猜亚马逊评论里的下一个字",
        "他们当时训练一个模型",
        "就让它干件蠢事",
    )
    for suffix in protected_suffixes:
        index = cleaned.find(suffix)
        if index > 0:
            left = cleaned[:index].strip()
            right = cleaned[index:].strip()
            if left and _display_len(right) <= max_chars + 2:
                return [left, right]
    return None


def _split_by_connectors(text: str) -> list[str]:
    spans = []
    for connector in SEMANTIC_CONNECTORS:
        start = 0
        while True:
            index = text.find(connector, start)
            if index < 0:
                break
            if index > 0:
                left = text[:index].strip()
                if not left.endswith(INCOMPLETE_LEFT_ENDINGS):
                    spans.append(index)
            start = index + len(connector)
    split_points = sorted(set(spans))
    if not split_points:
        return [text]
    parts = []
    cursor = 0
    for point in split_points:
        part = text[cursor:point].strip()
        if part:
            parts.append(part)
        cursor = point
    tail = text[cursor:].strip()
    if tail:
        parts.append(tail)
    return _merge_short_segments(parts)


def _chunk_long_text(text: str, max_len: int, terms: TermManager) -> list[str]:
    protected, placeholders = _protect_terms(text, terms)
    units = _protected_units(protected, placeholders)
    chunks: list[str] = []
    current: list[str] = []
    current_len = 0
    for unit in units:
        restored = _restore_terms(unit, placeholders)
        unit_len = _display_len(_clean_output_text(restored))
        if current and current_len + unit_len > max_len:
            chunks.append(_restore_terms("".join(current), placeholders).strip())
            current = [unit]
            current_len = unit_len
        else:
            current.append(unit)
            current_len += unit_len
    if current:
        chunks.append(_restore_terms("".join(current), placeholders).strip())
    return [chunk for chunk in chunks if chunk]


def _protected_units(text: str, placeholders: dict[str, str]) -> list[str]:
    units: list[str] = []
    index = 0
    ordered = sorted(placeholders, key=len, reverse=True)
    while index < len(text):
        matched = None
        for placeholder in ordered:
            if text.startswith(placeholder, index):
                matched = placeholder
                break
        if matched:
            units.append(matched)
            index += len(matched)
        else:
            units.append(text[index])
            index += 1
    return units


def _clean_output_text(text: str) -> str:
    result: list[str] = []
    for index, char in enumerate(text):
        if char == "、":
            result.append(char)
            continue
        if char == "%" or char.isalnum() or _is_cjk(char):
            result.append(char)
            continue
        if char in ".-" and _between_alnum(text, index):
            result.append(char)
            continue
        if char.isspace():
            if result and result[-1] != " ":
                result.append(" ")
            continue
    return "".join(result).strip()


def _semantic_split_even_if_short(text: str) -> list[str]:
    investment = text.find("投入超过")
    if investment > 0:
        return [text[:investment].strip(), text[investment:].strip()]
    polishing = text.find("验证和打磨")
    if polishing > 0:
        return [text[:polishing].strip(), text[polishing:].strip()]
    for marker in CONSEQUENCE_CLAUSE_STARTERS:
        index = text.find(marker)
        if index > 0:
            left = text[:index].strip()
            right = text[index:].strip()
            if len(left) >= 5 and len(right) >= 4 and left.endswith(CONSEQUENCE_LEFT_ENDINGS):
                return [left, right]
    index = text.find("操控着")
    if index > 0 and text[:index].endswith("动作分配"):
        return [text[:index].strip(), text[index:].strip()]
    index = text.find("在线求解和动作分配")
    if index > 0:
        return [text[:index].strip(), text[index:].strip()]
    index = text.find("和动作分配")
    if index > 0 and _display_len(_clean_output_text(text[:index])) >= 6:
        return [text[:index].strip(), text[index:].strip()]
    for marker in ("从芯片", "从算法", "从模型"):
        index = text.find(marker)
        if index > 0 and text[:index].endswith(("系统工程", "一整套系统工程")):
            return [text[:index].strip(), text[index:].strip()]
    for marker in ("加速", "刹车", "转弯"):
        index = text.find(marker)
        if index > 0 and text[:index].endswith("固定预算"):
            return [text[:index].strip(), text[index:].strip()]
    return [text]


def _merge_short_segments(segments: list[str], min_len: int = 3, max_len: int = 16) -> list[str]:
    merged: list[str] = []
    soft_max_len = max_len + SOFT_SEMANTIC_MAX_EXTRA
    for segment in segments:
        segment = segment.strip()
        if not segment:
            continue
        cleaned_segment = _clean_output_text(segment)
        if merged and _looks_like_parallel_list_pair(_clean_output_text(merged[-1]), cleaned_segment):
            candidate = _join_parallel_items(merged[-1], segment)
            if _display_len(_clean_output_text(candidate)) <= soft_max_len:
                merged[-1] = candidate
                continue
        if merged and (merged[-1].endswith("？") or _must_keep_boundary(_clean_output_text(merged[-1]), cleaned_segment)):
            merged.append(segment)
            continue
        if merged and _is_short_object_fragment(cleaned_segment):
            candidate = f"{merged[-1]}{segment}"
            if _display_len(_clean_output_text(candidate)) <= soft_max_len:
                merged[-1] = candidate
                continue
        if merged and segment.startswith("与"):
            candidate = f"{merged[-1]}{segment}"
            if _display_len(_clean_output_text(candidate)) <= max_len:
                merged[-1] = candidate
                continue
        if merged and _display_len(cleaned_segment) < min_len:
            candidate = f"{merged[-1]}{segment}"
            if _display_len(_clean_output_text(candidate)) <= max_len:
                merged[-1] = candidate
                continue
        merged.append(segment)
    index = 0
    while index < len(merged) - 1:
        if merged[index].endswith("？") or (index > 0 and merged[index - 1].endswith("？") and _display_len(merged[index]) < min_len):
            index += 1
            continue
        current = _clean_output_text(merged[index])
        next_text = _clean_output_text(merged[index + 1])
        if _looks_like_parallel_list_pair(current, next_text):
            candidate = _join_parallel_items(merged[index], merged[index + 1])
            if _display_len(_clean_output_text(candidate)) <= soft_max_len:
                merged[index : index + 2] = [candidate]
                continue
        if _must_keep_boundary(current, next_text):
            index += 1
            continue
        if _should_merge_with_next(current) or _is_short_object_fragment(next_text):
            candidate = f"{merged[index]}{merged[index + 1]}"
            if _display_len(_clean_output_text(candidate)) <= soft_max_len:
                merged[index : index + 2] = [candidate]
                continue
        if _display_len(current) < min_len:
            candidate = f"{merged[index]}{merged[index + 1]}"
            if _display_len(_clean_output_text(candidate)) <= max_len:
                merged[index : index + 2] = [candidate]
                continue
        index += 1
    return merged


def _repair_protected_line_breaks(segments: list[str], max_len: int) -> list[str]:
    repaired = segments[:]
    soft_max_len = max_len + SOFT_SEMANTIC_MAX_EXTRA
    index = 0
    while index < len(repaired) - 1:
        current = _clean_output_text(repaired[index])
        next_text = _clean_output_text(repaired[index + 1])
        if current.endswith("的") and next_text.startswith("同时") and len(next_text) > 2:
            repaired[index : index + 2] = [current + "同时", next_text[2:]]
            index += 1
            continue
        if _breaks_protected_phrase(current, next_text):
            candidate = f"{repaired[index]}{repaired[index + 1]}"
            if _display_len(_clean_output_text(candidate)) <= soft_max_len:
                repaired[index : index + 2] = [candidate]
                index = max(0, index - 1)
                continue
        index += 1
    return repaired


def _breaks_protected_phrase(left: str, right: str) -> bool:
    if left.endswith("动作分") and right.startswith("配"):
        return True
    if left.endswith("一笔") and right.startswith("固定预算"):
        return True
    if left.startswith(("从芯片", "从算法", "从模型")) and right.startswith("到"):
        return True
    window_left = left[-12:]
    window_right = right[:12]
    boundary = len(window_left)
    merged = window_left + window_right
    for phrase in PROTECTED_TEXT_PHRASES:
        position = merged.find(phrase)
        if position >= 0 and position < boundary < position + len(phrase):
            return True
    return False


def _must_keep_boundary(left: str, right: str) -> bool:
    return left.endswith(CONSEQUENCE_LEFT_ENDINGS) and right.startswith(CONSEQUENCE_CLAUSE_STARTERS)


def _should_merge_with_next(text: str) -> bool:
    stripped = text.strip()
    return (
        _is_leading_phrase_fragment(stripped)
        or _is_incomplete_topic_fragment(stripped)
        or _is_short_object_fragment(stripped)
    )


def _is_leading_phrase_fragment(text: str) -> bool:
    stripped = text.strip()
    if len(stripped) > 8:
        return False
    if stripped in LEADING_PHRASE_PREFIXES:
        return True
    return stripped.startswith(LEADING_PHRASE_PREFIXES) and stripped.endswith(LEADING_PHRASE_ENDINGS)


def _is_short_object_fragment(text: str) -> bool:
    return text.strip() in SHORT_OBJECT_FRAGMENTS


def _is_incomplete_topic_fragment(text: str) -> bool:
    stripped = text.strip()
    return len(stripped) <= 8 and stripped.startswith(INCOMPLETE_TOPIC_PREFIXES)


def _looks_like_parallel_list_pair(left_text: str, right_text: str) -> bool:
    left = left_text.strip("、 ")
    right = right_text.strip("、 ")
    if len(left) > 12 or len(right) > 8:
        return False
    return any(left.endswith(ending) for ending in LIST_ITEM_ENDINGS) and any(
        ending in right for ending in LIST_ITEM_ENDINGS
    )


def _join_parallel_items(left: str, right: str) -> str:
    left = left.rstrip("、 ")
    right = right.lstrip("、 ")
    return f"{left}、{right}"


def _protect_terms(text: str, terms: TermManager) -> tuple[str, dict[str, str]]:
    placeholders: dict[str, str] = {}
    protected = text
    protected = ASCII_WORD_RE.sub(
        lambda match: _store_placeholder(placeholders, match.group(0)),
        protected,
    )
    protected = NUMERIC_UNIT_RE.sub(
        lambda match: _store_placeholder(placeholders, match.group(0)),
        protected,
    )
    protected_patterns = sorted(
        [*terms.protected_patterns(), *PROTECTED_TEXT_PHRASES],
        key=len,
        reverse=True,
    )
    for canonical in protected_patterns:
        placeholder = f"__TERM{len(placeholders)}__"
        protected = protected.replace(canonical, placeholder)
        placeholders[placeholder] = canonical
    return protected, placeholders


def _store_placeholder(placeholders: dict[str, str], value: str) -> str:
    placeholder = f"__TERM{len(placeholders)}__"
    placeholders[placeholder] = value
    return placeholder


def _restore_terms(text: str, placeholders: dict[str, str]) -> str:
    restored = text
    for placeholder, canonical in placeholders.items():
        restored = restored.replace(placeholder, canonical)
    return restored


def _display_len(text: str) -> int:
    return len(text.replace(" ", ""))


def _build_result(
    raw_text: str,
    preprocessed: str,
    removed_lines: list[dict[str, str]],
    raw_lines: list[str],
) -> PreprocessResult:
    removed_counts = Counter(item["reason"] for item in removed_lines)
    kept_line_count = len([line for line in preprocessed.splitlines() if line.strip()])
    report = {
        "raw_line_count": len(raw_lines),
        "removed_line_count": len(removed_lines),
        "kept_line_count": kept_line_count,
        "raw_char_count": len(raw_text),
        "preprocessed_char_count": len(preprocessed),
        "removed_reasons": dict(sorted(removed_counts.items())),
    }
    return PreprocessResult(raw_text, preprocessed, removed_lines, report)


def _between_alnum(text: str, index: int) -> bool:
    return (
        index > 0
        and index + 1 < len(text)
        and text[index - 1].isalnum()
        and text[index + 1].isalnum()
    )


def _is_cjk(char: str) -> bool:
    return "\u4e00" <= char <= "\u9fff"
