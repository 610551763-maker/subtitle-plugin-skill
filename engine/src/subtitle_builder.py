from __future__ import annotations

from typing import Any


def build_subtitles_from_timeline(
    segments: list[dict[str, Any]],
    timeline: list[dict[str, Any]],
    min_duration_warning: float = 0.35,
    gap: float = 0.02,
    smooth_gap_threshold: float = 0.7,
) -> list[dict[str, Any]]:
    subtitles = []
    for segment in segments:
        token_start, token_end = segment["token_range"]
        token_items = timeline[int(token_start) : int(token_end) + 1]
        pronounceable = [
            item
            for item in token_items
            if item.get("alignable") and item.get("start") is not None and item.get("end") is not None
        ]
        warnings: list[str] = []
        warnings.extend(str(item) for item in segment.get("warnings", []) if item)
        if not pronounceable:
            warnings.append("unaligned")
            subtitles.append(_empty_subtitle(segment, warnings))
            continue

        start = float(pronounceable[0]["start"])
        end = float(pronounceable[-1]["end"])
        confidence_values = [float(item.get("confidence") or 0.0) for item in pronounceable]
        source_values = {str(item.get("source")) for item in pronounceable}
        if any("interpolated" in source for source in source_values):
            warnings.append("interpolated")
        if any("term_alias_match" in source for source in source_values):
            warnings.append("term_alias_match")
        if confidence_values and min(confidence_values) < 0.5:
            warnings.append("low_confidence")
        duration = max(0.0, end - start)
        if duration and len(str(segment["text"])) / duration > 18:
            warnings.append("fast_speech")
        if duration < min_duration_warning:
            warnings.append("too_dense")

        subtitles.append(
            {
                "index": segment["index"],
                "text": segment["text"],
                "text_source": "source_script",
                "token_range": segment["token_range"],
                "start": round(start, 6),
                "end": round(end, 6),
                "duration": round(duration, 6),
                "token_count": segment["token_count"],
                "confidence": round(sum(confidence_values) / len(confidence_values), 6)
                if confidence_values
                else 0.0,
                "source": _summarize_sources(source_values),
                "split_reason": segment.get("split_reason"),
                "warnings": warnings,
            }
        )

    _fix_subtitle_overlaps(subtitles, gap)
    _smooth_small_gaps(subtitles, display_gap=gap, max_gap=smooth_gap_threshold)
    return subtitles


def _empty_subtitle(segment: dict[str, Any], warnings: list[str]) -> dict[str, Any]:
    return {
        "index": segment["index"],
        "text": segment["text"],
        "text_source": "source_script",
        "token_range": segment["token_range"],
        "start": None,
        "end": None,
        "duration": None,
        "token_count": segment["token_count"],
        "confidence": 0.0,
        "source": "unaligned",
        "split_reason": segment.get("split_reason"),
        "warnings": warnings,
    }


def _fix_subtitle_overlaps(subtitles: list[dict[str, Any]], gap: float) -> None:
    timed = [item for item in subtitles if item.get("start") is not None and item.get("end") is not None]
    for current, next_item in zip(timed, timed[1:]):
        current_end = float(current["end"])
        next_start = float(next_item["start"])
        if current_end >= next_start:
            current["end"] = round(max(float(current["start"]), next_start - gap), 6)
            current["duration"] = round(float(current["end"]) - float(current["start"]), 6)
            current.setdefault("warnings", []).append("overlap_fixed")


def _smooth_small_gaps(
    subtitles: list[dict[str, Any]],
    display_gap: float,
    max_gap: float,
) -> None:
    timed = [item for item in subtitles if item.get("start") is not None and item.get("end") is not None]
    for current, next_item in zip(timed, timed[1:]):
        current_start = float(current["start"])
        current_end = float(current["end"])
        next_start = float(next_item["start"])
        gap = next_start - current_end
        if display_gap < gap <= max_gap:
            new_end = max(current_start, next_start - display_gap)
            if new_end > current_end:
                current["end"] = round(new_end, 6)
                current["duration"] = round(new_end - current_start, 6)
                current.setdefault("warnings", []).append("small_gap_smoothed")


def _summarize_sources(source_values: set[str]) -> str:
    if not source_values:
        return "unknown"
    if len(source_values) == 1:
        return next(iter(source_values))
    if "interpolated" in source_values:
        return "mixed_with_interpolation"
    return "mixed"
