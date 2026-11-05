from __future__ import annotations

import re

from .tokenizer import ScriptToken


CONNECTORS = ("但是", "所以", "因为", "而且", "不过", "于是", "同时", "这时候", "最终", "直到", "如果", "只不过")
LOCATION_PHRASE_SUFFIXES = ("榜单上", "工况里", "环境下", "路上", "尽头", "赛道")
VERB_BOUNDARIES = ("写上了", "完成了", "进入了", "看到了", "讲过", "轮到了", "开始进入了", "终于完成了")
BAD_DE_SUFFIXES = (
    "的名字",
    "的原因",
    "的结果",
    "的时候",
    "的地方",
    "的技术",
    "的能力",
    "的系统",
    "的路况",
    "的天气",
    "的区别",
    "的关键",
    "的核心",
    "的一步",
    "的一次",
    "的一种",
)
ENGLISH_SUFFIXES = {"Ultra", "GT", "Max", "Pro", "Plus", "Air", "L", "Performance", "Long Range"}
DE_NOUNS = ("名字", "原因", "结果", "情况", "区别", "技术", "路况", "天气", "马路", "弯道", "阶段", "问题", "转折", "核心", "关键")
LEADING_PHRASE_PREFIXES = (
    "如果",
    "这一步",
    "这一步让",
    "可以说",
    "他们把",
    "当",
    "当可以",
    "一整套",
)
LEADING_PHRASE_ENDINGS = ("让", "把", "了", "到", "说")
INCOMPLETE_TOPIC_PREFIXES = ("于是", "而这份", "那一重重", "自身的")
SHORT_OBJECT_FRAGMENTS = ("这个架构", "这个模型", "一个模型")
BAD_SHORT_TAILS = (
    "资对象",
    "投资对象",
    "可投资对象",
    "了可投资对象",
    "两个问题",
    "手的两个问题",
    "棘手的两个问题",
    "固定预算",
    "了出去",
    "扔了出去",
    "手扔了出去",
    "随手扔了出去",
)
LIST_ITEM_ENDINGS = ("长文", "翻译", "摘要", "问答", "功能")
SOFT_SEMANTIC_MAX_EXTRA = 6
PROTECTED_VERB_OBJECT_PHRASES = (
    "操控赛车",
    "操控车辆",
    "控制赛车",
    "控制车辆",
    "驾驶赛车",
    "驾驶车辆",
    "操作手术刀",
)
PROTECTED_MODIFIER_OBJECT_PHRASES = (
    "精准的操控赛车",
    "精准的操控车辆",
    "精准的控制赛车",
    "精准的控制车辆",
)
PROTECTED_COMPOUND_NOUNS = (
    "固定预算",
    "一笔固定预算",
    "系统工程",
    "关键词",
    "小字眼",
    "在线求解",
    "动作分配",
    "自动驾驶",
    "智能驾驶",
    "智能驾驶能力",
    "驾控能力",
    "极端工况",
)
STRONG_BOUNDARY_SUFFIXES = ("固定预算", "系统工程")
ACTION_OR_CHAIN_PREFIXES = ("加速", "制动", "转向", "从芯片", "从算法", "从模型")
CHAIN_STARTERS = ("从芯片", "从算法", "从模型")
SIMILE_BOUNDARY_SUFFIXES = ("般", "一样", "似的")
MODIFIER_OBJECT_PREFIXES = ("精准的", "稳定的", "极限的", "细腻的")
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
NUMBER_UNIT_PREFIXES = ("亿", "万", "米", "公里", "分钟", "秒", "个", "代", "年", "圈", "迈")
PREFERRED_CLAUSE_STARTERS = (
    "其实",
    "就是",
    "这里",
    "一整套",
    "投入超过",
    "验证和打磨",
    "一个特殊",
    "一个关键",
    "一个全新",
    "一个复杂",
)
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


def split_subtitles(
    tokens: list[ScriptToken],
    min_chars: int = 4,
    max_chars: int = 15,
    hard_max_chars: int | None = None,
) -> list[dict[str, object]]:
    hard_max_chars = hard_max_chars or max_chars + 2
    ranges = _split_range(
        tokens,
        0,
        len(tokens),
        min_chars=min_chars,
        max_chars=max_chars,
        hard_max_chars=hard_max_chars,
    )
    ranges = _repair_bad_fragments(
        tokens,
        ranges,
        min_chars=min_chars,
        max_chars=max_chars,
        hard_max_chars=hard_max_chars,
    )
    ranges = _repair_semantic_fragments(
        tokens,
        ranges,
        min_chars=min_chars,
        max_chars=max_chars,
        hard_max_chars=hard_max_chars,
    )

    segments: list[dict[str, object]] = []
    for start, end, reason in ranges:
        if start >= end:
            continue
        _append_segment(segments, tokens[start:end], start, reason, max_chars)
    return segments


def _split_range(
    tokens: list[ScriptToken],
    start: int,
    end: int,
    *,
    min_chars: int,
    max_chars: int,
    hard_max_chars: int,
) -> list[tuple[int, int, str]]:
    length = _segment_length(tokens[start:end])
    if length <= max_chars:
        preferred = _preferred_split_within_max(tokens, start, end, min_chars=min_chars)
        if preferred is not None:
            reason = _split_reason(tokens, start, preferred, end)
            return [
                *_split_range(tokens, start, preferred, min_chars=min_chars, max_chars=max_chars, hard_max_chars=hard_max_chars),
                *_split_range(tokens, preferred, end, min_chars=min_chars, max_chars=max_chars, hard_max_chars=hard_max_chars),
            ]
        return [(start, end, "within_max_chars")]
    semantic_soft_limit = max(hard_max_chars, max_chars + SOFT_SEMANTIC_MAX_EXTRA)
    if length <= semantic_soft_limit and _should_keep_semantic_phrase(tokens[start:end]):
        return [(start, end, "semantic_over_max_chars")]

    split = _best_split(tokens, start, end, min_chars=min_chars, max_chars=max_chars)
    if split is None or split <= start or split >= end:
        return [(start, end, "no_safe_semantic_boundary")]
    reason = _split_reason(tokens, start, split, end)

    left = _split_range(tokens, start, split, min_chars=min_chars, max_chars=max_chars, hard_max_chars=hard_max_chars)
    right = _split_range(tokens, split, end, min_chars=min_chars, max_chars=max_chars, hard_max_chars=hard_max_chars)
    if left:
        left[-1] = (left[-1][0], left[-1][1], reason)
    return [*left, *right]


def _best_split(tokens: list[ScriptToken], start: int, end: int, min_chars: int, max_chars: int) -> int | None:
    candidates: list[tuple[int, int]] = []
    for split in range(start + 1, end):
        if _breaks_protected_token(tokens, split):
            continue
        left = tokens[start:split]
        right = tokens[split:end]
        left_text = _tokens_text(left)
        right_text = _tokens_text(right)
        if _segment_length(left) < min_chars or _segment_length(right) < min_chars:
            continue
        if _bad_fragment(right_text) or _bad_fragment(left_text):
            continue
        if _breaks_de_phrase(tokens, split):
            continue
        if _breaks_protected_semantic_phrase(tokens, split):
            continue
        if _breaks_number_unit(tokens, split):
            continue
        if _breaks_ascii_enumeration(tokens, split):
            continue
        score = _boundary_score(tokens, start, split, end, max_chars)
        if score > 0:
            candidates.append((score, split))
    if candidates:
        return max(candidates, key=lambda item: item[0])[1]
    return None


def _boundary_score(tokens: list[ScriptToken], start: int, split: int, end: int, max_chars: int) -> int:
    left = tokens[start:split]
    right = tokens[split:end]
    left_text = _tokens_text(left)
    right_text = _tokens_text(right)
    left_len = _segment_length(left)
    right_len = _segment_length(right)
    if left_text.endswith(INCOMPLETE_LEFT_ENDINGS):
        return 0
    score = 0
    has_semantic_signal = False
    if left and not left[-1].alignable:
        score += 100
        has_semantic_signal = True
    if right_text.startswith(CONNECTORS):
        score += 150
        has_semantic_signal = True
    if right_text.startswith("如果"):
        score += 180
        has_semantic_signal = True
    if right_text.startswith("就是"):
        score += 155
        has_semantic_signal = True
    if _is_leading_phrase_fragment(left_text):
        score -= 180
    if _is_short_object_fragment(right_text):
        score -= 160
    if _looks_like_parallel_list_pair(left_text, right_text):
        score -= 120
    if right_text.startswith(("第一次", "第一个", "最后一次")):
        score += 130
        has_semantic_signal = True
    if right_text.startswith(VERB_BOUNDARIES):
        score += 128
        has_semantic_signal = True
    if _ends_semantic_location_phrase(left_text):
        score += 110
        has_semantic_signal = True
    if left_text.endswith(CONSEQUENCE_LEFT_ENDINGS) and right_text.startswith(CONSEQUENCE_CLAUSE_STARTERS):
        score += 165
        has_semantic_signal = True
    if left_text.endswith(STRONG_BOUNDARY_SUFFIXES) and right_text.startswith(ACTION_OR_CHAIN_PREFIXES):
        score += 150
        has_semantic_signal = True
    if right_text.startswith(CHAIN_STARTERS):
        score += 135
        has_semantic_signal = True
    if left_text.endswith(SIMILE_BOUNDARY_SUFFIXES) and right_text.startswith(MODIFIER_OBJECT_PREFIXES):
        score += 145
        has_semantic_signal = True
    if right_text.startswith(PREFERRED_CLAUSE_STARTERS):
        score += 120
        has_semantic_signal = True
    if not has_semantic_signal:
        return 0
    if left_len <= max_chars:
        score += 25
    if right_len <= max_chars:
        score += 20
    score -= abs(left_len - max_chars) * 2
    if left_len < 3 or right_len < 3:
        score -= 50
    return score


def _preferred_split_within_max(tokens: list[ScriptToken], start: int, end: int, min_chars: int) -> int | None:
    text = _tokens_text(tokens[start:end])
    preferred_markers = (
        "其实",
        "就是",
        "这里",
        "这里有",
        "一整套",
        "从芯片",
        "从算法",
        "投入超过",
        "验证和打磨",
        "一个特殊",
        "一个关键",
        "一个全新",
        "一个复杂",
    )
    for marker in CONSEQUENCE_CLAUSE_STARTERS:
        offset = text.find(marker)
        if offset <= 0:
            continue
        left_text = text[:offset]
        right_text = text[offset:]
        if (
                len(left_text) >= max(5, min_chars)
                and len(right_text) >= min_chars
            and left_text.endswith(CONSEQUENCE_LEFT_ENDINGS)
        ):
            split = _token_index_at_text_offset(tokens, start, end, offset)
            if split and split > start and split < end:
                return split
    for marker in preferred_markers:
        offset = text.find(marker)
        if offset <= 0:
            continue
        split = _token_index_at_text_offset(tokens, start, end, offset)
        if split and split > start and split < end:
            left_text = _tokens_text(tokens[start:split])
            right_text = _tokens_text(tokens[split:end])
            if marker.startswith("一个") and left_text.endswith(("有", "是", "叫")):
                continue
            if len(left_text) >= min_chars and len(right_text) >= min_chars and not _bad_fragment(right_text) and not _breaks_de_phrase(tokens, split):
                return split
    return None


def _token_index_at_text_offset(tokens: list[ScriptToken], start: int, end: int, offset: int) -> int | None:
    cursor = 0
    for index in range(start, end):
        if cursor == offset:
            return index
        cursor += len(tokens[index].text)
        if cursor == offset:
            return index + 1
    return None


def _split_reason(tokens: list[ScriptToken], start: int, split: int, end: int) -> str:
    left_text = _tokens_text(tokens[start:split])
    right_text = _tokens_text(tokens[split:end])
    if tokens[split - 1 : split] and not tokens[split - 1].alignable:
        return "punctuation_boundary"
    if right_text.startswith(CONNECTORS):
        return "connector_boundary"
    if _ends_semantic_location_phrase(left_text):
        return "semantic_location_boundary"
    if left_text.endswith(SIMILE_BOUNDARY_SUFFIXES):
        return "semantic_simile_boundary"
    if left_text.endswith(VERB_BOUNDARIES):
        return "verb_object_boundary"
    if _starts_protected_de_phrase(right_text):
        return "protected_de_phrase"
    if tokens[split].token_type in {"term", "candidate_term"}:
        return "protected_term_boundary"
    return "semantic_boundary"


def _repair_bad_fragments(
    tokens: list[ScriptToken],
    ranges: list[tuple[int, int, str]],
    *,
    min_chars: int,
    max_chars: int,
    hard_max_chars: int,
) -> list[tuple[int, int, str]]:
    repaired = ranges[:]
    index = 0
    soft_limit = max(hard_max_chars, max_chars + SOFT_SEMANTIC_MAX_EXTRA)
    while index < len(repaired):
        start, end, reason = repaired[index]
        text = _tokens_text(tokens[start:end])
        if not _bad_fragment(text):
            index += 1
            continue
        if index > 0:
            prev_start, _prev_end, prev_reason = repaired[index - 1]
            merged_len = _segment_length(tokens[prev_start:end])
            if merged_len <= soft_limit:
                repaired[index - 1 : index + 1] = [(prev_start, end, f"{prev_reason}+repair_bad_fragment")]
                index = max(0, index - 1)
                continue
            new_split = _best_split(tokens, prev_start, end, min_chars=min_chars, max_chars=max_chars)
            if new_split and new_split not in {start, end}:
                repaired[index - 1 : index + 1] = [
                    (prev_start, new_split, _split_reason(tokens, prev_start, new_split, end)),
                    (new_split, end, "repair_bad_fragment"),
                ]
                index = max(0, index - 1)
                continue
        if index + 1 < len(repaired):
            _next_start, next_end, next_reason = repaired[index + 1]
            if _segment_length(tokens[start:next_end]) <= soft_limit:
                repaired[index : index + 2] = [(start, next_end, f"repair_bad_fragment+{next_reason}")]
                continue
        index += 1
    return repaired


def _repair_semantic_fragments(
    tokens: list[ScriptToken],
    ranges: list[tuple[int, int, str]],
    *,
    min_chars: int,
    max_chars: int,
    hard_max_chars: int,
) -> list[tuple[int, int, str]]:
    repaired = ranges[:]
    index = 0
    soft_limit = max(hard_max_chars, max_chars + SOFT_SEMANTIC_MAX_EXTRA)
    while index < len(repaired):
        start, end, reason = repaired[index]
        text = _tokens_text(tokens[start:end])

        if index + 1 < len(repaired) and _should_merge_with_next(text):
            _next_start, next_end, next_reason = repaired[index + 1]
            merged_len = _segment_length(tokens[start:next_end])
            if merged_len <= soft_limit:
                repaired[index : index + 2] = [(start, next_end, f"{reason}+semantic_prefix_repair")]
                continue
            split = _best_split(tokens, start, next_end, min_chars=min_chars, max_chars=max_chars)
            if split and split not in {start, end, next_end}:
                repaired[index : index + 2] = [
                    (start, split, _split_reason(tokens, start, split, next_end)),
                    (split, next_end, f"semantic_prefix_repair+{next_reason}"),
                ]
                continue

        if index + 1 < len(repaired):
            next_start, next_end, next_reason = repaired[index + 1]
            next_text = _tokens_text(tokens[next_start:next_end])
            if _looks_like_parallel_list_pair(text, next_text):
                merged_len = _segment_length(tokens[start:next_end])
                if merged_len <= soft_limit:
                    repaired[index : index + 2] = [(start, next_end, f"{reason}+parallel_list_repair")]
                    continue

        index += 1
    return repaired


def _append_segment(
    segments: list[dict[str, object]],
    tokens: list[ScriptToken],
    start_index: int,
    split_reason: str,
    max_chars: int,
) -> None:
    text = _tokens_text(tokens)
    if split_reason == "within_max_chars" and _starts_protected_de_phrase(text):
        split_reason = "protected_de_phrase"
    elif split_reason == "within_max_chars":
        split_reason = _infer_segment_reason(text, tokens)
    warnings = []
    if _segment_length(tokens) > max_chars:
        warnings.append("semantic_over_max_chars")
    segments.append(
        {
            "index": len(segments) + 1,
            "text": text,
            "char_count": _segment_length(tokens),
            "token_range": [start_index, start_index + len(tokens) - 1],
            "token_count": sum(1 for token in tokens if token.alignable),
            "split_reason": split_reason,
            "protected_terms": [
                token.text
                for token in tokens
                if token.token_type in {"term", "candidate_term", "percentage", "number"}
            ],
            "warnings": warnings,
        }
    )


def _bad_fragment(text: str) -> bool:
    stripped = text.strip()
    return (
        stripped in ENGLISH_SUFFIXES
        or (stripped.startswith("的") and len(stripped) < 8)
        or _starts_with_number_unit(stripped)
        or stripped in BAD_DE_SUFFIXES
        or _is_short_object_fragment(stripped)
        or stripped in BAD_SHORT_TAILS
        or _is_broken_semantic_tail(stripped)
    )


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
    stripped = text.strip()
    return stripped in SHORT_OBJECT_FRAGMENTS


def _is_incomplete_topic_fragment(text: str) -> bool:
    stripped = text.strip()
    return len(stripped) <= 8 and stripped.startswith(INCOMPLETE_TOPIC_PREFIXES)


def _looks_like_parallel_list_pair(left_text: str, right_text: str) -> bool:
    left = left_text.strip("、 ")
    right = right_text.strip("、 ")
    if len(left) > 12 or len(right) > 8:
        return False
    if any(left.endswith(ending) for ending in LIST_ITEM_ENDINGS) and any(ending in right for ending in LIST_ITEM_ENDINGS):
        return True
    return False


def _infer_segment_reason(text: str, tokens: list[ScriptToken]) -> str:
    if _ends_semantic_location_phrase(text):
        return "semantic_location_boundary"
    if text.endswith(SIMILE_BOUNDARY_SUFFIXES):
        return "semantic_simile_boundary"
    if text.endswith(VERB_BOUNDARIES):
        return "verb_object_boundary"
    if _starts_protected_modifier_object_phrase(text):
        return "protected_modifier_object_phrase"
    if any(token.token_type in {"term", "candidate_term"} for token in tokens):
        if text.startswith(VERB_BOUNDARIES):
            return "term_protected_repair"
        return "protected_term_boundary"
    return "within_max_chars"


def _starts_protected_de_phrase(text: str) -> bool:
    if text.startswith("一个"):
        return any(f"的{noun}" in text[:10] for noun in DE_NOUNS)
    return any(text.startswith(prefix + "的" + noun) for prefix in ("特殊", "真正", "最终", "当时", "核心", "关键", "复杂", "极端", "普通", "死亡") for noun in DE_NOUNS)


def _starts_protected_modifier_object_phrase(text: str) -> bool:
    return text.startswith(PROTECTED_MODIFIER_OBJECT_PHRASES)


def _starts_chain_phrase(text: str) -> bool:
    return text.startswith(CHAIN_STARTERS) and text.count("到") >= 2 and len(text) <= 16


def _ends_semantic_location_phrase(text: str) -> bool:
    return text.endswith(LOCATION_PHRASE_SUFFIXES)


def _breaks_de_phrase(tokens: list[ScriptToken], split: int) -> bool:
    left = _tokens_text(tokens[max(0, split - 6) : split])
    right = _tokens_text(tokens[split : min(len(tokens), split + 6)])
    if right.startswith("的") and len(right) < 8:
        return True
    return any(left.endswith(prefix) and right.startswith("的" + noun) for prefix in ("特殊", "真正", "最终", "当时", "核心", "关键", "复杂", "极端", "普通", "死亡") for noun in DE_NOUNS)


def _breaks_protected_semantic_phrase(tokens: list[ScriptToken], split: int) -> bool:
    left = _tokens_text(tokens[max(0, split - 12) : split])
    right = _tokens_text(tokens[split : min(len(tokens), split + 12)])
    boundary = len(left)
    merged = left + right
    for phrase in (*PROTECTED_VERB_OBJECT_PHRASES, *PROTECTED_MODIFIER_OBJECT_PHRASES, *PROTECTED_COMPOUND_NOUNS):
        position = merged.find(phrase)
        if position >= 0 and position < boundary < position + len(phrase):
            return True
    return False


def _breaks_number_unit(tokens: list[ScriptToken], split: int) -> bool:
    if split <= 0 or split >= len(tokens):
        return False
    left = tokens[split - 1].text
    right = _tokens_text(tokens[split : min(len(tokens), split + 2)])
    return bool(left and left[-1].isdigit() and _starts_with_number_unit(right))


def _breaks_ascii_enumeration(tokens: list[ScriptToken], split: int) -> bool:
    if split <= 0 or split >= len(tokens):
        return False
    left = _tokens_text(tokens[max(0, split - 3) : split])
    right = _tokens_text(tokens[split : min(len(tokens), split + 3)])
    return bool(re.search(r"[A-Za-z0-9.'-]+、$", left) and re.match(r"[A-Za-z]", right))


def _should_keep_semantic_phrase(tokens: list[ScriptToken]) -> bool:
    text = _tokens_text(tokens)
    return (
        "、" in text
        or _starts_protected_de_phrase(text)
        or _starts_protected_modifier_object_phrase(text)
        or _starts_chain_phrase(text)
        or text.startswith(("这一步让", "他们把"))
        or any(tail in text for tail in ("可投资对象", "随手扔了出去"))
    )


def _breaks_protected_token(tokens: list[ScriptToken], split: int) -> bool:
    return False


def _is_broken_semantic_tail(text: str) -> bool:
    if len(text) >= 8:
        return False
    return any(
        phrase.endswith(text) and text != phrase
        for phrase in (*PROTECTED_VERB_OBJECT_PHRASES, *PROTECTED_COMPOUND_NOUNS)
    )


def _starts_with_number_unit(text: str) -> bool:
    return text.startswith(NUMBER_UNIT_PREFIXES)


def _tokens_text(tokens: list[ScriptToken]) -> str:
    return "".join(token.text for token in tokens)


def _segment_length(tokens: list[ScriptToken]) -> int:
    return sum(len(token.text) for token in tokens)
