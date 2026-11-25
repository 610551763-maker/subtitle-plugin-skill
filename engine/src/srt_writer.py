from __future__ import annotations

from pathlib import Path
import math
from tempfile import NamedTemporaryFile
from typing import Any

EMPTY_SRT_ERROR = "没有生成任何字幕，请检查稿件读取、ASR word_timestamps、char_timeline 和 subtitle_builder。"
UNTIMED_SUBTITLE_ERROR = "有字幕文字缺少有效时间，已停止写入，避免生成漏字的 SRT。"


def write_srt(path: str | Path, subtitles: list[dict[str, object]], min_gap: float = 0.02) -> Path:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    untimed = [
        subtitle
        for subtitle in subtitles
        if str(subtitle.get("text") or "").strip()
        and not _valid_bounds(subtitle)
    ]
    if untimed:
        samples = " / ".join(str(item.get("text") or "") for item in untimed[:3])
        raise ValueError(f"{UNTIMED_SUBTITLE_ERROR} 未定时字幕：{samples}")
    srt_subtitles = prepare_srt_subtitles(subtitles, min_gap=min_gap)
    if not srt_subtitles:
        raise ValueError(EMPTY_SRT_ERROR)
    if any(not _valid_bounds(subtitle) for subtitle in srt_subtitles):
        raise ValueError(UNTIMED_SUBTITLE_ERROR)
    blocks = []
    for index, subtitle in enumerate(srt_subtitles, start=1):
        blocks.append(
            "\n".join(
                [
                    str(index),
                    f"{format_srt_time(float(subtitle['start']))} --> {format_srt_time(float(subtitle['end']))}",
                    str(subtitle["text"]),
                ]
            )
        )
    temporary = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=output.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write("\n\n".join(blocks) + "\n")
        temporary.replace(output)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return output


def _valid_bounds(subtitle: dict[str, object]) -> bool:
    if subtitle.get("start") is None or subtitle.get("end") is None:
        return False
    start, end = float(subtitle["start"]), float(subtitle["end"])
    return math.isfinite(start) and math.isfinite(end) and 0 <= start and round(end * 1000) > round(start * 1000)


def prepare_srt_subtitles(subtitles: list[dict[str, object]], min_gap: float = 0.02) -> list[dict[str, Any]]:
    prepared = [
        dict(subtitle)
        for subtitle in subtitles
        if subtitle.get("start") is not None
        and subtitle.get("end") is not None
        and float(subtitle["end"]) >= float(subtitle["start"])
    ]
    for current, next_item in zip(prepared, prepared[1:]):
        current_end = float(current["end"])
        next_start = float(next_item["start"])
        if current_end >= next_start:
            clipped_end = max(float(current["start"]), next_start - min_gap)
            current["end"] = round(clipped_end, 6)
            current["duration"] = round(clipped_end - float(current["start"]), 6)
            current.setdefault("warnings", []).append("overlap_fixed")
    return [
        subtitle
        for subtitle in prepared
        if float(subtitle["end"]) >= float(subtitle["start"])
    ]


def format_srt_time(seconds: float) -> str:
    milliseconds = max(0, round(seconds * 1000))
    hours, remainder = divmod(milliseconds, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    secs, millis = divmod(remainder, 1000)
    return f"{hours:02}:{minutes:02}:{secs:02},{millis:03}"
