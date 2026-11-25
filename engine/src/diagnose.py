from __future__ import annotations

import re

from pathlib import Path
from typing import Any

from .forced_aligner import expand_asr_words_for_debug
from .job_inputs import sha256_file
from .term_manager import TermManager
from .utils import write_json


def run_diagnosis(
    *,
    script_tokens: list[dict[str, Any]],
    subtitle_segments: list[dict[str, Any]],
    asr_raw: dict[str, Any],
    timeline: list[dict[str, Any]],
    subtitles: list[dict[str, Any]],
    alignment_debug: dict[str, Any],
    srt_path: str | Path,
    terms: TermManager,
    json_path: str | Path = "diagnose_report.json",
    html_path: str | Path = "diagnose_report.html",
) -> dict[str, Any]:
    expanded_asr_tokens = expand_asr_words_for_debug(asr_raw, terms)
    srt_entries = parse_srt(srt_path)
    summary = _build_summary(
        script_tokens,
        subtitle_segments,
        asr_raw,
        expanded_asr_tokens,
        timeline,
        subtitles,
        srt_entries,
        alignment_debug,
        terms,
        srt_path,
    )
    flags = _diagnose_flags(summary, script_tokens, subtitle_segments, timeline, subtitles, srt_entries, alignment_debug, terms)
    conclusion = _conclusion(flags)
    fail_reasons = _fail_reasons(flags)
    warning_reasons = _warning_reasons(flags)
    report = {
        "status": conclusion,
        "srt_sha256": sha256_file(srt_path) if Path(srt_path).is_file() else None,
        "conclusion": conclusion,
        "fail_reasons": fail_reasons,
        "warning_reasons": warning_reasons,
        "summary": summary,
        "flags": flags,
        "checks": _build_checks(flags),
        "recommendations": _recommendations(flags),
    }
    write_json(json_path, report)
    write_diagnose_html(html_path, report)
    return report


def parse_srt(path: str | Path) -> list[dict[str, Any]]:
    srt_path = Path(path)
    if not srt_path.exists():
        return []
    text = srt_path.read_text(encoding="utf-8-sig")
    entries = []
    for block in text.replace("\r\n", "\n").strip().split("\n\n"):
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        if len(lines) < 3:
            continue
        try:
            index = int(lines[0])
        except ValueError:
            continue
        if "-->" not in lines[1]:
            continue
        start_text, end_text = [part.strip() for part in lines[1].split("-->", 1)]
        entries.append(
            {
                "index": index,
                "start": _parse_srt_time(start_text),
                "end": _parse_srt_time(end_text),
                "text": "".join(lines[2:]),
            }
        )
    return entries


def write_diagnose_html(path: str | Path, report: dict[str, Any]) -> Path:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    summary_rows = "\n".join(
        f"<tr><th>{key}</th><td>{value}</td></tr>" for key, value in report["summary"].items()
    )
    flag_rows = "\n".join(f"<tr><td>{flag}</td></tr>" for flag in report["flags"])
    fail_rows = "\n".join(f"<tr><td>{flag}</td></tr>" for flag in report.get("fail_reasons", []))
    warning_rows = "\n".join(f"<tr><td>{flag}</td></tr>" for flag in report.get("warning_reasons", []))
    check_rows = "\n".join(
        f"<tr><th>{key}</th><td>{value}</td></tr>" for key, value in report["checks"].items()
    )
    recommendation_rows = "\n".join(f"<li>{item}</li>" for item in report["recommendations"])
    html = f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <title>script_forced_aligner diagnose report</title>
  <style>
    body {{ font-family: Arial, "Microsoft YaHei", sans-serif; margin: 32px; color: #1f2933; }}
    table {{ border-collapse: collapse; width: 100%; margin: 16px 0 28px; }}
    th, td {{ border: 1px solid #d7dde5; padding: 8px 10px; text-align: left; vertical-align: top; }}
    th {{ background: #f3f6f8; width: 260px; }}
    .status {{ font-size: 28px; font-weight: 700; }}
  </style>
</head>
<body>
  <h1>Diagnose Report</h1>
  <p class="status">{report['conclusion']}</p>
  <h2>Summary</h2>
  <table>{summary_rows}</table>
  <h2>Fail Reasons</h2>
  <table>{fail_rows or '<tr><td>No fail reasons.</td></tr>'}</table>
  <h2>Warning Reasons</h2>
  <table>{warning_rows or '<tr><td>No warning reasons.</td></tr>'}</table>
  <h2>Flags</h2>
  <table>{flag_rows or '<tr><td>No flags.</td></tr>'}</table>
  <h2>Checks</h2>
  <table>{check_rows}</table>
  <h2>Recommendations</h2>
  <ul>{recommendation_rows or '<li>可以进入人工抽查。</li>'}</ul>
</body>
</html>
"""
    output.write_text(html, encoding="utf-8")
    return output


def _build_summary(
    script_tokens: list[dict[str, Any]],
    subtitle_segments: list[dict[str, Any]],
    asr_raw: dict[str, Any],
    expanded_asr_tokens: list[dict[str, Any]],
    timeline: list[dict[str, Any]],
    subtitles: list[dict[str, Any]],
    srt_entries: list[dict[str, Any]],
    alignment_debug: dict[str, Any],
    terms: TermManager,
    srt_path: str | Path,
) -> dict[str, Any]:
    alignable = [item for item in timeline if item.get("alignable")]
    aligned = [item for item in alignable if item.get("start") is not None and item.get("end") is not None]
    interpolated = [item for item in alignable if item.get("source") == "interpolated"]
    low_confidence = [item for item in alignable if float(item.get("confidence") or 0) < 0.5]
    overlaps = _subtitle_overlaps(srt_entries)
    alignment_score = alignment_debug.get("alignment_score", {}) if isinstance(alignment_debug, dict) else {}
    term_result = _term_preserve_result(timeline, expanded_asr_tokens, terms)
    srt_file_size = Path(srt_path).stat().st_size if Path(srt_path).exists() else 0
    bad_split_counts = _bad_split_counts(srt_entries or subtitle_segments)
    over_target_segment_count = sum(
        1
        for item in subtitle_segments
        if "semantic_over_max_chars" in {str(value) for value in (item.get("warnings") or [])}
    )
    return {
        "script_token_count": len([item for item in script_tokens if item.get("alignable")]),
        "asr_word_count": len(asr_raw.get("words", [])) if isinstance(asr_raw.get("words"), list) else 0,
        "expanded_asr_token_count": len(expanded_asr_tokens),
        "char_timeline_token_count": len(timeline),
        "subtitle_count": len(subtitles),
        "srt_subtitle_count": len(srt_entries),
        "srt_file_size": srt_file_size,
        "aligned_ratio": _ratio(len(aligned), len(alignable)),
        "interpolated_ratio": _ratio(len(interpolated), len(alignable)),
        "low_confidence_ratio": _ratio(len(low_confidence), len(alignable)),
        "overlap_count": len(overlaps),
        "max_drift_risk": alignment_score.get("max_anchor_gap_seconds", 0.0),
        "term_preserve_result": term_result,
        "anchor_count": alignment_score.get("anchor_count", 0),
        "anchor_gap_warning_count": alignment_score.get("anchor_gap_warning_count", 0),
        "drift_risk_blocks": alignment_score.get("drift_risk_blocks", []),
        "asr_status": asr_raw.get("status"),
        "asr_engine": asr_raw.get("engine"),
        "segment_fallback_used": bool(asr_raw.get("segment_fallback_used")),
        "not_word_level_timing": bool(asr_raw.get("not_word_level_timing")),
        "bad_split_counts": bad_split_counts,
        "bad_split_total": sum(bad_split_counts.values()),
        "over_target_segment_count": over_target_segment_count,
    }


def _diagnose_flags(
    summary: dict[str, Any],
    script_tokens: list[dict[str, Any]],
    subtitle_segments: list[dict[str, Any]],
    timeline: list[dict[str, Any]],
    subtitles: list[dict[str, Any]],
    srt_entries: list[dict[str, Any]],
    alignment_debug: dict[str, Any],
    terms: TermManager,
) -> list[str]:
    flags = []
    if summary["asr_word_count"] <= 0 or summary.get("asr_status") != "ok":
        flags.append("asr_word_timestamps_missing")
    if summary.get("segment_fallback_used"):
        flags.append("segment_fallback_used")
    if summary.get("not_word_level_timing"):
        flags.append("not_word_level_timing")
    if summary["aligned_ratio"] < 0.85:
        flags.append("timeline_coverage_low")
    if summary["interpolated_ratio"] > 0.2:
        flags.append("too_many_interpolated_tokens")
    if summary["overlap_count"] > 0:
        flags.append("subtitle_overlap_detected")
    if summary["srt_file_size"] == 0:
        flags.append("empty_srt")
    if summary["srt_subtitle_count"] == 0:
        flags.append("no_subtitle_generated")
    if _subtitle_time_not_from_timeline(subtitles, timeline):
        flags.append("subtitle_time_not_from_timeline")
    if _srt_text_not_from_script(srt_entries, subtitle_segments):
        flags.append("srt_text_not_from_script")
    if _term_broken(timeline, terms):
        flags.append("term_broken")
    if _has_drift_risk(alignment_debug):
        flags.append("possible_drift")
    if summary["anchor_gap_warning_count"] > 0:
        flags.append("anchor_gap_warning")
    if int(summary.get("over_target_segment_count") or 0) > 0:
        flags.append("semantic_over_max_chars")
    bad_split_counts = summary.get("bad_split_counts", {})
    if isinstance(bad_split_counts, dict):
        for key, count in bad_split_counts.items():
            if int(count) > 0:
                flags.append(key)
        if int(summary.get("bad_split_total") or 0) >= 3:
            flags.append("bad_split_many")
    return flags


def _build_checks(flags: list[str]) -> dict[str, str]:
    expected = [
        "asr_word_timestamps_missing",
        "timeline_coverage_low",
        "too_many_interpolated_tokens",
        "subtitle_overlap_detected",
        "subtitle_time_not_from_timeline",
        "srt_text_not_from_script",
        "empty_srt",
        "no_subtitle_generated",
        "term_broken",
        "possible_drift",
        "anchor_gap_warning",
        "segment_fallback_used",
        "not_word_level_timing",
        "subtitle_starts_with_de",
        "isolated_english_suffix",
        "broken_term",
        "too_short_fragment",
        "semantic_phrase_broken",
        "semantic_over_max_chars",
        "bad_split_many",
    ]
    return {flag: "FAIL" if flag in flags else "PASS" for flag in expected}


def _conclusion(flags: list[str]) -> str:
    if _fail_reasons(flags):
        return "FAIL"
    if flags:
        return "WARNING"
    return "PASS"


def _fail_reasons(flags: list[str]) -> list[str]:
    fail_flags = {
        "asr_word_timestamps_missing",
        "timeline_coverage_low",
        "subtitle_overlap_detected",
        "subtitle_time_not_from_timeline",
        "srt_text_not_from_script",
        "empty_srt",
        "no_subtitle_generated",
        "term_broken",
        "bad_split_many",
    }
    return [flag for flag in flags if flag in fail_flags]


def _warning_reasons(flags: list[str]) -> list[str]:
    return [flag for flag in flags if flag not in set(_fail_reasons(flags))]


def _recommendations(flags: list[str]) -> list[str]:
    recommendations = []
    if "asr_word_timestamps_missing" in flags:
        recommendations.append("检查 faster-whisper、FFmpeg 和音频路径，确保 ASR 返回 word_timestamps。")
    if "timeline_coverage_low" in flags:
        recommendations.append("检查稿件和配音是否一致，必要时添加手动 anchors.yaml。")
    if "anchor_gap_warning" in flags or "possible_drift" in flags:
        recommendations.append("打开 config/anchors.yaml，在漂移位置附近添加手动锚点后重新运行。")
    if "term_broken" in flags:
        recommendations.append("检查 terms.yaml，补充专业词 canonical 或 aliases。")
    if "too_many_interpolated_tokens" in flags:
        recommendations.append("插值 token 过多，建议检查 ASR 质量或添加更多锚点。")
    if "empty_srt" in flags or "no_subtitle_generated" in flags:
        recommendations.append("没有生成任何有效字幕，请检查稿件读取、ASR word_timestamps 和 char_timeline。")
    if "segment_fallback_used" in flags:
        recommendations.append("当前使用的是 segment 兜底时间，不是精准 word_timestamps；建议换 medium 模型或 wav 音频重新识别。")
    if "not_word_level_timing" in flags:
        recommendations.append("当前不是词级时间轴，只能临时检查流程，不建议直接用于精剪。")
    if any(flag in flags for flag in ("subtitle_starts_with_de", "isolated_english_suffix", "broken_term", "too_short_fragment", "semantic_phrase_broken")):
        recommendations.append("发现断句质量问题，请检查 subtitle_segments.json 中的 split_reason、protected_terms 和 warnings。")
    if "semantic_over_max_chars" in flags:
        recommendations.append("发现超过15字目标的完整语义字幕；请人工确认没有更安全的断句位置，禁止按字符强切。")
    return recommendations


def _term_preserve_result(
    timeline: list[dict[str, Any]],
    expanded_asr_tokens: list[dict[str, Any]],
    terms: TermManager,
) -> dict[str, str]:
    result = {}
    timeline_tokens = [str(item.get("token", "")) for item in timeline]
    expanded_tokens = [str(item.get("token", "")) for item in expanded_asr_tokens]
    for term in terms.canonicals:
        if term in timeline_tokens or term in expanded_tokens:
            result[term] = "preserved"
        elif _letters_split(term, timeline_tokens) or _letters_split(term, expanded_tokens):
            result[term] = "broken"
        else:
            result[term] = "not_seen"
    return result


def _term_broken(timeline: list[dict[str, Any]], terms: TermManager) -> bool:
    tokens = [str(item.get("token", "")) for item in timeline]
    return any(_letters_split(term, tokens) for term in terms.canonicals)


def _letters_split(term: str, tokens: list[str]) -> bool:
    if len(term) < 2 or not term.isascii() or term in tokens:
        return False
    letters = [char for char in term if char.isalnum()]
    if len(letters) < 2:
        return False
    joined = " ".join(tokens)
    return " ".join(letters) in joined


def _subtitle_time_not_from_timeline(subtitles: list[dict[str, Any]], timeline: list[dict[str, Any]]) -> bool:
    for subtitle in subtitles:
        if subtitle.get("start") is None or subtitle.get("end") is None:
            return True
        token_range = subtitle.get("token_range")
        if not token_range:
            return True
        token_items = timeline[int(token_range[0]) : int(token_range[1]) + 1]
        pronounceable = [
            item for item in token_items if item.get("alignable") and item.get("start") is not None and item.get("end") is not None
        ]
        if not pronounceable:
            return True
        if abs(float(subtitle["start"]) - float(pronounceable[0]["start"])) > 0.001:
            return True
        end_delta = abs(float(subtitle["end"]) - float(pronounceable[-1]["end"]))
        timing_warnings = set(str(item) for item in subtitle.get("warnings", []) if item)
        allowed_timeline_adjustment = bool(
            timing_warnings.intersection({"overlap_fixed", "small_gap_smoothed"})
        )
        if end_delta > 0.001 and not allowed_timeline_adjustment:
            return True
    return False


def _srt_text_not_from_script(
    srt_entries: list[dict[str, Any]],
    subtitle_segments: list[dict[str, Any]],
) -> bool:
    # SRT serialization intentionally removes display-irrelevant whitespace at
    # each subtitle boundary. Preserve whitespace inside the subtitle (notably
    # spaces in English phrases), but do not report a source-text violation
    # merely because a segment ended with a separator space.
    script_texts = [str(item.get("text", "")).strip() for item in subtitle_segments]
    for index, entry in enumerate(srt_entries):
        text = str(entry.get("text", "")).strip()
        if index < len(script_texts) and text == script_texts[index]:
            continue
        if index >= len(script_texts) or text != script_texts[index]:
            return True
    return False


def _subtitle_overlaps(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    overlaps = []
    for current, next_item in zip(entries, entries[1:]):
        if float(current["end"]) > float(next_item["start"]):
            overlaps.append({"current": current["index"], "next": next_item["index"]})
    return overlaps


def _has_drift_risk(alignment_debug: dict[str, Any]) -> bool:
    blocks = alignment_debug.get("alignment_blocks", []) if isinstance(alignment_debug, dict) else []
    return any(isinstance(block, dict) and block.get("warnings") for block in blocks)


def _bad_split_counts(subtitle_segments: list[dict[str, Any]]) -> dict[str, int]:
    texts = [str(item.get("text", "")) for item in subtitle_segments]
    return {
        "subtitle_starts_with_de": sum(1 for text in texts if _starts_with_bad_de_suffix(text)),
        "isolated_english_suffix": sum(1 for text in texts if text.strip() in _ENGLISH_SUFFIXES),
        "broken_term": _broken_term_segment_count(texts),
        "too_short_fragment": sum(1 for text in texts if _too_short_fragment(text)),
        "semantic_phrase_broken": _semantic_phrase_broken_count(texts),
    }


_ENGLISH_SUFFIXES = {"Ultra", "GT", "Max", "Pro", "Plus", "Air", "L", "Performance", "Long Range"}
_BAD_DE_SUFFIXES = (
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
)


def _starts_with_bad_de_suffix(text: str) -> bool:
    stripped = text.strip()
    return stripped.startswith("的") and len(stripped) < 8


def _too_short_fragment(text: str) -> bool:
    stripped = text.strip()
    return stripped in {"一个特殊"} or _starts_with_bad_de_suffix(stripped) or stripped in _ENGLISH_SUFFIXES


def _broken_term_segment_count(texts: list[str]) -> int:
    count = 0
    for left, right in zip(texts, texts[1:]):
        if left.endswith(("SU7", "YU7", "ES9", "P7", "G6", "M9", "S800", "Open", "GPT", "Web")) and right in _ENGLISH_SUFFIXES | {"AI", "4", "2.0"}:
            count += 1
    return count


def _semantic_phrase_broken_count(texts: list[str]) -> int:
    count = 0
    for left, right in zip(texts, texts[1:]):
        if (left.endswith("的") and right.startswith("同时")) or (
            left.endswith(("副总统", "总统", "总理", "首相", "部长"))
            and ("邀请" in left or "当时" in left)
            and re.match(r"(?:的)?[一-鿿]{2,5}来", right)
        ):
            count += 1
        if any(left.endswith(prefix) and right.startswith("的" + noun) for prefix in ("特殊", "真正", "最终", "关键", "复杂", "极端", "普通", "死亡", "完整") for noun in ("名字", "原因", "结果", "技术", "路况", "天气", "马路", "弯道", "车型名", "意义")):
            count += 1
        if right in _BAD_DE_SUFFIXES:
            count += 1
    return count


def _ratio(numerator: int, denominator: int) -> float:
    return round(numerator / denominator, 6) if denominator else 0.0


def _parse_srt_time(value: str) -> float:
    main, millis = value.split(",", 1)
    hours, minutes, seconds = [int(part) for part in main.split(":")]
    return hours * 3600 + minutes * 60 + seconds + int(millis) / 1000
