from __future__ import annotations

from typing import Any


def build_char_timeline(aligned_tokens: list[dict[str, Any]]) -> list[dict[str, Any]]:
    timeline = [dict(item) for item in aligned_tokens]
    _interpolate_missing_tokens(timeline)
    _assign_punctuation_times(timeline)
    _fix_monotonic_times(timeline)
    return [
        {
            "index": item["index"],
            "token": item["token"],
            "token_type": item.get("token_type"),
            "alignable": item.get("alignable", True),
            "start": item.get("start"),
            "end": item.get("end"),
            "confidence": item.get("confidence", 0.0),
            "source": item.get("source"),
            "text_source": "source_script",
            "duration_weight": item.get("duration_weight", 1.0),
            "asr_token": item.get("asr_token"),
            "asr_word_indices": item.get("asr_word_indices", []),
        }
        for item in timeline
    ]


def _interpolate_missing_tokens(timeline: list[dict[str, Any]]) -> None:
    anchors = [
        index
        for index, item in enumerate(timeline)
        if item.get("alignable") and item.get("start") is not None and item.get("end") is not None
    ]
    if not anchors:
        return

    first_anchor = anchors[0]
    _interpolate_before_first_anchor(timeline, first_anchor)

    for left_anchor, right_anchor in zip(anchors, anchors[1:]):
        missing = [
            index
            for index in range(left_anchor + 1, right_anchor)
            if timeline[index].get("alignable")
            and (timeline[index].get("start") is None or timeline[index].get("end") is None)
        ]
        if missing:
            left_end = float(timeline[left_anchor]["end"])
            right_start = float(timeline[right_anchor]["start"])
            _spread_tokens_in_window(timeline, missing, left_end, right_start)

    last_anchor = anchors[-1]
    _interpolate_after_last_anchor(timeline, last_anchor)


def _interpolate_before_first_anchor(timeline: list[dict[str, Any]], first_anchor: int) -> None:
    missing = [
        index
        for index in range(0, first_anchor)
        if timeline[index].get("alignable")
        and (timeline[index].get("start") is None or timeline[index].get("end") is None)
    ]
    if not missing:
        return
    anchor_start = float(timeline[first_anchor]["start"])
    total_weight = _total_weight(timeline, missing)
    duration = min(max(total_weight * 0.12, 0.08), max(anchor_start, 0.0))
    _spread_tokens_in_window(timeline, missing, max(0.0, anchor_start - duration), anchor_start)


def _interpolate_after_last_anchor(timeline: list[dict[str, Any]], last_anchor: int) -> None:
    missing = [
        index
        for index in range(last_anchor + 1, len(timeline))
        if timeline[index].get("alignable")
        and (timeline[index].get("start") is None or timeline[index].get("end") is None)
    ]
    if not missing:
        return
    anchor_end = float(timeline[last_anchor]["end"])
    total_weight = _total_weight(timeline, missing)
    duration = max(total_weight * 0.12, 0.08)
    _spread_tokens_in_window(timeline, missing, anchor_end, anchor_end + duration)


def _spread_tokens_in_window(
    timeline: list[dict[str, Any]],
    token_indices: list[int],
    window_start: float,
    window_end: float,
) -> None:
    if window_end < window_start:
        window_start, window_end = window_end, window_start
    duration = max(window_end - window_start, 0.001)
    weights = [max(float(timeline[index].get("duration_weight") or 1.0), 0.1) for index in token_indices]
    total_weight = sum(weights)
    cursor = window_start
    for token_index, weight in zip(token_indices, weights):
        token_duration = duration * (weight / total_weight)
        start = cursor
        end = cursor + token_duration
        timeline[token_index]["start"] = round(start, 6)
        timeline[token_index]["end"] = round(end, 6)
        timeline[token_index]["confidence"] = min(float(timeline[token_index].get("confidence") or 0.0), 0.45)
        timeline[token_index]["source"] = "interpolated"
        cursor = end


def _assign_punctuation_times(timeline: list[dict[str, Any]]) -> None:
    for index, item in enumerate(timeline):
        if item.get("alignable"):
            continue
        previous_time = _nearest_previous_end(timeline, index)
        next_time = _nearest_next_start(timeline, index)
        if previous_time is not None and next_time is not None:
            start = previous_time
            end = max(previous_time, next_time)
        elif previous_time is not None:
            start = previous_time
            end = previous_time
        elif next_time is not None:
            start = next_time
            end = next_time
        else:
            start = None
            end = None
        item["start"] = start
        item["end"] = end
        item["confidence"] = 1.0 if start is not None else 0.0
        item["source"] = "punctuation"


def _fix_monotonic_times(timeline: list[dict[str, Any]]) -> None:
    previous_end: float | None = None
    for item in timeline:
        start = item.get("start")
        end = item.get("end")
        if start is None or end is None:
            continue
        start = float(start)
        end = float(end)
        if previous_end is not None and start < previous_end:
            start = previous_end
            if item.get("source") != "punctuation":
                item["source"] = f"{item.get('source')}_monotonic_fixed"
        if end < start:
            end = start
        item["start"] = round(start, 6)
        item["end"] = round(end, 6)
        previous_end = end


def _nearest_previous_end(timeline: list[dict[str, Any]], index: int) -> float | None:
    for item in reversed(timeline[:index]):
        if item.get("alignable") and item.get("end") is not None:
            return float(item["end"])
    return None


def _nearest_next_start(timeline: list[dict[str, Any]], index: int) -> float | None:
    for item in timeline[index + 1 :]:
        if item.get("alignable") and item.get("start") is not None:
            return float(item["start"])
    return None


def _total_weight(timeline: list[dict[str, Any]], indices: list[int]) -> float:
    return sum(max(float(timeline[index].get("duration_weight") or 1.0), 0.1) for index in indices)
