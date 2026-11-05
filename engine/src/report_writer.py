from __future__ import annotations

from pathlib import Path
from typing import Any

from .srt_writer import prepare_srt_subtitles
from .utils import write_json


def build_report(
    subtitles: list[dict[str, Any]],
    timeline: list[dict[str, Any]],
    audio_info: dict[str, Any],
    asr_raw: dict[str, Any] | None = None,
    alignment_debug: dict[str, Any] | None = None,
) -> dict[str, object]:
    aligned = [item for item in timeline if item.get("start") is not None and item.get("end") is not None]
    confidences = [float(item.get("confidence", 0)) for item in aligned]
    timed_subtitles = [
        item for item in subtitles if item.get("start") is not None and item.get("end") is not None
    ]
    srt_subtitles = prepare_srt_subtitles(subtitles)
    subtitle_duration = (
        round(sum(float(item["end"]) - float(item["start"]) for item in timed_subtitles), 6)
        if timed_subtitles
        else None
    )
    srt_duration = (
        round(sum(float(item["end"]) - float(item["start"]) for item in srt_subtitles), 6)
        if srt_subtitles
        else None
    )
    overlaps = _find_overlaps(srt_subtitles)
    asr_raw = asr_raw or {}
    alignment_debug = alignment_debug or {}
    alignment_score = alignment_debug.get("alignment_score", {}) if isinstance(alignment_debug, dict) else {}
    alignment_blocks = alignment_debug.get("alignment_blocks", []) if isinstance(alignment_debug, dict) else []
    drift_blocks = [
        block for block in alignment_blocks if isinstance(block, dict) and block.get("warnings")
    ]
    return {
        "summary": {
            "total_subtitles": len(subtitles),
            "timed_subtitles": len(timed_subtitles),
            "srt_subtitles": len(srt_subtitles),
            "untimed_subtitles": len(subtitles) - len(timed_subtitles),
            "total_tokens": len(timeline),
            "aligned_tokens": len(aligned),
            "interpolated_tokens": sum(1 for item in timeline if item.get("source") == "interpolated"),
            "low_confidence_tokens": sum(1 for item in timeline if float(item.get("confidence", 0)) < 0.5),
            "average_confidence": round(sum(confidences) / len(confidences), 4) if confidences else 0.0,
            "audio_duration": asr_raw.get("duration"),
            "subtitle_duration": subtitle_duration,
            "srt_duration": srt_duration,
            "overlap_count": len(overlaps),
            "overlap_fixed_subtitles": sum(
                1 for item in subtitles if "overlap_fixed" in item.get("warnings", [])
            ),
            "text_source": "source_script",
            "non_script_text_count": sum(1 for item in subtitles if item.get("text_source") != "source_script"),
            "asr_used_for_text": False,
            "asr_status": asr_raw.get("status"),
            "asr_engine": asr_raw.get("engine"),
            "asr_word_count": len(asr_raw.get("words", [])) if isinstance(asr_raw.get("words"), list) else 0,
            "segment_fallback_used": bool(asr_raw.get("segment_fallback_used")),
            "not_word_level_timing": bool(asr_raw.get("not_word_level_timing")),
            "anchor_count": alignment_score.get("anchor_count", 0),
            "manual_anchor_count": alignment_score.get("manual_anchor_count", 0),
            "anchor_gap_warning_count": alignment_score.get("anchor_gap_warning_count", 0),
            "max_anchor_gap_seconds": alignment_score.get("max_anchor_gap_seconds", 0.0),
            "drift_risk_blocks": alignment_score.get("drift_risk_blocks", []),
            "stage": "stage7_anchor_alignment_report",
            "audio": audio_info,
        },
        "overlaps": overlaps,
        "alignment_blocks": alignment_blocks,
        "drift_blocks": drift_blocks,
        "subtitles": subtitles,
    }


def write_report(path: str | Path, report: dict[str, object]) -> Path:
    output = Path(path)
    if output.suffix.lower() == ".html":
        return _write_html_report(output, report)
    return write_json(output, report)


def _write_html_report(path: Path, report: dict[str, object]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    summary_rows = "\n".join(
        f"<tr><th>{key}</th><td>{value}</td></tr>" for key, value in report["summary"].items()
    )
    subtitle_rows = "\n".join(
        "<tr>"
        f"<td>{item['index']}</td>"
        f"<td>{item['text']}</td>"
        f"<td>{item.get('text_source')}</td>"
        f"<td>{item['start']}</td>"
        f"<td>{item['end']}</td>"
        f"<td>{item.get('duration')}</td>"
        f"<td>{item.get('confidence')}</td>"
        f"<td>{item.get('source')}</td>"
        f"<td>{','.join(item.get('warnings', []))}</td>"
        "</tr>"
        for item in report["subtitles"]
    )
    overlap_rows = "\n".join(
        "<tr>"
        f"<td>{item['current_index']}</td>"
        f"<td>{item['next_index']}</td>"
        f"<td>{item['current_end']}</td>"
        f"<td>{item['next_start']}</td>"
        "</tr>"
        for item in report.get("overlaps", [])
    )
    drift_rows = "\n".join(
        "<tr>"
        f"<td>{item.get('block_index')}</td>"
        f"<td>{item.get('confidence')}</td>"
        f"<td>{item.get('script_token_count')}</td>"
        f"<td>{item.get('asr_token_count')}</td>"
        f"<td>{','.join(item.get('warnings', []))}</td>"
        "</tr>"
        for item in report.get("drift_blocks", [])
    )
    html = f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <title>script_forced_aligner report</title>
  <style>
    body {{ font-family: Arial, "Microsoft YaHei", sans-serif; margin: 32px; color: #1f2933; }}
    table {{ border-collapse: collapse; width: 100%; margin: 16px 0 28px; }}
    th, td {{ border: 1px solid #d7dde5; padding: 8px 10px; text-align: left; vertical-align: top; }}
    th {{ background: #f3f6f8; width: 220px; }}
    code {{ background: #eef2f5; padding: 2px 4px; border-radius: 4px; }}
  </style>
</head>
<body>
  <h1>script_forced_aligner report</h1>
  <p>Stage 7: output.srt is built from source-script subtitle segments timed by anchor-based local alignment and char_timeline. ASR text is never used as subtitle text.</p>
  <h2>Summary</h2>
  <table>{summary_rows}</table>
  <h2>Overlap Check</h2>
  <table>
    <tr><th>Current</th><th>Next</th><th>Current End</th><th>Next Start</th></tr>
    {overlap_rows or '<tr><td colspan="4">No overlaps detected in SRT subtitles.</td></tr>'}
  </table>
  <h2>Drift Risk Blocks</h2>
  <table>
    <tr><th>Block</th><th>Confidence</th><th>Script Tokens</th><th>ASR Tokens</th><th>Warnings</th></tr>
    {drift_rows or '<tr><td colspan="5">No drift risk blocks detected.</td></tr>'}
  </table>
  <h2>Subtitles</h2>
  <table>
    <tr><th>Index</th><th>Text</th><th>Text Source</th><th>Start</th><th>End</th><th>Duration</th><th>Confidence</th><th>Timing Source</th><th>Warnings</th></tr>
    {subtitle_rows}
  </table>
</body>
</html>
"""
    path.write_text(html, encoding="utf-8")
    return path


def _find_overlaps(subtitles: list[dict[str, Any]]) -> list[dict[str, Any]]:
    overlaps = []
    for current, next_item in zip(subtitles, subtitles[1:]):
        current_end = float(current["end"])
        next_start = float(next_item["start"])
        if current_end > next_start:
            overlaps.append(
                {
                    "current_index": current.get("index"),
                    "next_index": next_item.get("index"),
                    "current_end": round(current_end, 6),
                    "next_start": round(next_start, 6),
                }
            )
    return overlaps
