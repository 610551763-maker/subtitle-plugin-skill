from __future__ import annotations

import argparse
import hashlib
import traceback
from pathlib import Path
from typing import Callable

from src.asr_engine import normalize_asr_words, transcribe_audio
from src.audio_preprocess import inspect_audio
from src.char_timeline import build_char_timeline
from src.diagnose import run_diagnosis
from src.forced_aligner import align_script_to_asr_with_anchors, expand_asr_words_for_debug
from src.io_loader import load_script
from src.job_inputs import apply_enumeration_review, apply_exclusions, diagnosis_allows_import, load_timing_cache, sha256_file
from src.path_utils import get_resource_path
from src.report_writer import build_report, write_report
from src.script_preprocessor import PreprocessResult, preprocess_script
from src.sentence_splitter import split_subtitles
from src.srt_writer import EMPTY_SRT_ERROR, UNTIMED_SUBTITLE_ERROR, prepare_srt_subtitles, write_srt
from src.subtitle_builder import build_subtitles_from_timeline
from src.term_manager import TermManager
from src.text_cleaner import clean_script
from src.tokenizer import tokenize
from src.utils import ensure_dir, write_json, write_text


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Script-forced subtitle alignment pipeline."
    )
    parser.add_argument("--gui", action="store_true", help="Open the graphical file picker interface")
    parser.add_argument("--gui-qt", action="store_true", help="Open the modern PySide6 graphical interface")
    parser.add_argument("--test-asr", action="store_true", help="Run ASR only and write debug ASR files")
    parser.add_argument("--test-preprocess", action="store_true", help="Run script preprocessing only")
    parser.add_argument("--script", help="Input script file: .txt, .md or .docx")
    parser.add_argument("--audio", help="Input audio file: .mp3, .wav, .m4a")
    parser.add_argument("--output", default="output.srt", help="Output SRT path")
    parser.add_argument("--terms", default="config/terms.yaml", help="Terms YAML path")
    parser.add_argument("--anchors", default=None, help="Optional manual anchors YAML path")
    parser.add_argument("--report", help="Report output path; defaults under --debug-dir")
    parser.add_argument("--char-json", help="Character timeline output path")
    parser.add_argument("--asr-json", help="ASR JSON output path (not an input)")
    parser.add_argument("--asr-cache-in", help="Reuse verified word timings from a previous run")
    parser.add_argument("--confirmed-exclusions", help="JSON list with exact source text and reason for each reviewed removal")
    parser.add_argument("--enumeration-review", help="JSON list of exact source/reviewed fragments for punctuation-only enumeration fixes")
    parser.add_argument("--accept-length-warning", action="store_true", help="Allow explicitly reviewed length-only warnings for Resolve import")
    parser.add_argument("--expected-project", default="", help="Expected Resolve project")
    parser.add_argument("--expected-timeline", default="", help="Expected Resolve timeline")
    parser.add_argument("--mode", choices=["accurate", "fallback", "debug"], default="debug")
    parser.add_argument("--language", default="zh")
    parser.add_argument("--asr-engine", choices=["auto", "whisperx", "faster-whisper"], default="faster-whisper")
    parser.add_argument("--model-size", default="medium", help="Whisper model size/name, e.g. small, medium, large-v3")
    parser.add_argument("--device", default="cpu", help="ASR device, e.g. cpu or cuda")
    parser.add_argument("--compute-type", default="int8", help="ASR compute type, e.g. int8, float16, float32")
    parser.add_argument("--batch-size", type=int, default=8, help="WhisperX transcription batch size")
    parser.add_argument("--no-vad-filter", action="store_true", help="Disable faster-whisper VAD filter")
    parser.add_argument(
        "--allow-segment-fallback",
        action="store_true",
        help="Use segment start/end as a temporary fallback when word_timestamps are missing",
    )
    parser.add_argument("--max-chars", type=int, default=15)
    parser.add_argument("--min-chars", type=int, default=4)
    parser.add_argument("--offset", type=float, default=0.0)
    parser.add_argument("--debug-dir", default="debug")
    parser.add_argument("--diagnose", action="store_true", help="Write diagnose_report.json/html and print PASS/WARNING/FAIL")
    parser.add_argument(
        "--import-resolve",
        action="store_true",
        help="After a PASS diagnosis, import the SRT and append it to the active DaVinci Resolve timeline",
    )
    parser.add_argument("--no-script-preprocess", action="store_true", help="Disable title/Part/script document preprocessing")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.gui_qt:
        from gui_qt import run_qt_gui

        run_qt_gui()
        return
    if args.gui:
        from gui import launch_gui

        launch_gui()
        return
    if args.test_asr:
        if not args.audio:
            raise SystemExit("--audio is required with --test-asr.")
        try:
            result = run_asr_test(
                audio_path=args.audio,
                mode=args.mode,
                asr_engine=args.asr_engine,
                model_size=args.model_size,
                device=args.device,
                compute_type=args.compute_type,
                language=args.language,
                batch_size=args.batch_size,
                allow_segment_fallback=args.allow_segment_fallback,
                debug_dir=args.debug_dir,
            )
        except Exception as exc:
            ensure_dir(args.debug_dir)
            write_text(Path(args.debug_dir) / "error.log", traceback.format_exc())
            print(f"ERROR: {exc}")
            print(f"详细错误已写入 {Path(args.debug_dir) / 'error.log'}")
            raise SystemExit(1)
        _print_asr_test_result(result)
        return
    if args.test_preprocess:
        if not args.script:
            raise SystemExit("--script is required with --test-preprocess.")
        try:
            result = run_preprocess_test(
                script_path=args.script,
                terms_path=args.terms,
                enabled=not args.no_script_preprocess,
                max_chars=args.max_chars,
                debug_dir=args.debug_dir,
            )
        except Exception as exc:
            ensure_dir(args.debug_dir)
            write_text(Path(args.debug_dir) / "error.log", traceback.format_exc())
            print(f"ERROR: {exc}")
            print(f"详细错误已写入 {Path(args.debug_dir) / 'error.log'}")
            raise SystemExit(1)
        _print_preprocess_test_result(result)
        return
    if not args.script or not args.audio:
        raise SystemExit("--script and --audio are required unless --gui is used.")
    try:
        result = run_pipeline(
            script_path=args.script,
            audio_path=args.audio,
            output_path=args.output,
            mode=args.mode,
            diagnose=args.diagnose,
            asr_engine=args.asr_engine,
            model_size=args.model_size,
            device=args.device,
            compute_type=args.compute_type,
            language=args.language,
            terms_path=args.terms,
            anchors_path=args.anchors,
            report_path=args.report,
            char_json_path=args.char_json,
            asr_json_path=args.asr_json,
            asr_cache_in=args.asr_cache_in,
            exclusions_path=args.confirmed_exclusions,
            enumeration_review_path=args.enumeration_review,
            batch_size=args.batch_size,
            vad_filter=not args.no_vad_filter,
            allow_segment_fallback=args.allow_segment_fallback,
            max_chars=args.max_chars,
            min_chars=args.min_chars,
            offset=args.offset,
            debug_dir=args.debug_dir,
            script_preprocess=not args.no_script_preprocess,
        )
    except Exception as exc:
        ensure_dir(args.debug_dir)
        write_text(Path(args.debug_dir) / "error.log", traceback.format_exc())
        print(f"ERROR: {exc}")
        print(f"详细错误已写入 {Path(args.debug_dir) / 'error.log'}")
        raise SystemExit(1)
    _print_pipeline_result(result)
    if args.import_resolve:
        _import_pipeline_output_to_resolve(result, args.accept_length_warning, args.expected_project, args.expected_timeline)


def run_pipeline(
    script_path: str,
    audio_path: str,
    output_path: str,
    mode: str = "debug",
    diagnose: bool = True,
    asr_engine: str = "faster-whisper",
    model_size: str = "small",
    device: str = "cpu",
    compute_type: str = "int8",
    language: str = "zh",
    terms_path: str = "config/terms.yaml",
    anchors_path: str | None = None,
    report_path: str | None = None,
    char_json_path: str | None = None,
    asr_json_path: str | None = None,
    diagnose_json_path: str | None = None,
    diagnose_html_path: str | None = None,
    batch_size: int = 8,
    vad_filter: bool = True,
    allow_segment_fallback: bool = False,
    max_chars: int = 15,
    min_chars: int = 4,
    offset: float = 0.0,
    debug_dir: str = "debug",
    script_preprocess: bool = True,
    log: Callable[[str], None] | None = None,
    asr_cache_in: str | None = None,
    exclusions_path: str | None = None,
    enumeration_review_path: str | None = None,
) -> dict[str, object]:
    logger = log or (lambda message: None)
    base_dir = Path(__file__).resolve().parent
    resolved_terms_path = _resolve_project_path(base_dir, terms_path)
    resolved_anchors_path = _resolve_optional_project_path(base_dir, anchors_path)
    output_file = Path(output_path)
    job = Path(debug_dir)
    report_path = report_path or str(job / "report.html")
    char_json_path = char_json_path or str(job / "char_timeline.json")
    asr_json_path = asr_json_path or str(job / "asr_raw.json")
    diagnose_json_path = diagnose_json_path or str(job / "diagnose_report.json")
    diagnose_html_path = diagnose_html_path or str(job / "diagnose_report.html")
    if asr_cache_in and Path(asr_cache_in).resolve() in {Path(asr_json_path).resolve(), (job / "asr_raw.json").resolve()}:
        raise ValueError("ASR cache input and output must be different; use a fresh --debug-dir.")

    logger("正在读取 terms")
    terms = TermManager.from_yaml(resolved_terms_path)
    logger("正在读取稿件")
    source = load_script(script_path)
    raw_script, exclusions = apply_exclusions(source, exclusions_path)
    raw_script, enumeration_edits = apply_enumeration_review(raw_script, enumeration_review_path)
    write_json(job / "enumeration_review.json", {"input_sha256": sha256_file(script_path), "edits": enumeration_edits})
    write_json(job / "source_exclusions.json", {"input_sha256": sha256_file(script_path), "exclusions": exclusions})
    if not raw_script.strip():
        ensure_dir(debug_dir)
        write_text(Path(debug_dir) / "cleaned_script.txt", "")
        write_text(Path(debug_dir) / "error.log", "稿件读取为空，请检查文件内容或编码。")
        raise ValueError("稿件读取为空，请检查文件内容或编码。")
    logger("正在预处理稿件")
    terms.reset_debug_reports()
    preprocess_result = preprocess_script(raw_script, terms, enabled=script_preprocess, max_chars=max_chars)
    if not preprocess_result.preprocessed_text.strip():
        ensure_dir(debug_dir)
        _write_preprocess_debug_outputs(Path(debug_dir), preprocess_result)
        write_text(Path(debug_dir) / "cleaned_script.txt", "")
        write_text(Path(debug_dir) / "error.log", "稿件读取为空，请检查文件内容或编码。")
        raise ValueError("稿件读取为空，请检查文件内容或编码。")
    logger("正在清洗稿件")
    cleaned_script = clean_script(preprocess_result.preprocessed_text, terms)
    if not cleaned_script.strip():
        ensure_dir(debug_dir)
        _write_preprocess_debug_outputs(Path(debug_dir), preprocess_result)
        write_text(Path(debug_dir) / "cleaned_script.txt", cleaned_script)
        write_text(Path(debug_dir) / "error.log", "稿件读取为空，请检查文件内容或编码。")
        raise ValueError("稿件读取为空，请检查文件内容或编码。")
    logger("正在切分原稿 token")
    script_tokens, subtitle_segments = _tokenize_and_split_lines(
        cleaned_script,
        terms,
        min_chars=min_chars,
        max_chars=max_chars,
    )
    token_dicts = [token.to_dict() for token in script_tokens]

    logger("正在检查音频")
    audio_info = inspect_audio(audio_path)
    logger("正在识别配音")
    audio_sha256 = sha256_file(audio_path)
    asr_raw = load_timing_cache(asr_cache_in, audio_sha256, language) if asr_cache_in else transcribe_audio(
        audio_path,
        mode=mode,
        language=language,
        engine=asr_engine,
        model_size=model_size,
        device=device,
        compute_type=compute_type,
        batch_size=batch_size,
        vad_filter=vad_filter,
        allow_segment_fallback=allow_segment_fallback,
    )
    asr_raw["audio_sha256"] = audio_sha256
    asr_words_expanded = expand_asr_words_for_debug(asr_raw, terms)
    if not asr_raw.get("words"):
        logger("ASR 没有返回 word_timestamps，停止生成字幕")
        alignment_debug = {
            "anchors_auto": [],
            "anchors_manual": [],
            "alignment_blocks": [],
            "alignment_score": {},
        }
        timeline: list[dict[str, object]] = []
        subtitles: list[dict[str, object]] = []
        report = build_report(subtitles, timeline, audio_info, asr_raw, alignment_debug)
        write_json(asr_json_path, asr_raw)
        write_json(char_json_path, timeline)
        write_report(report_path, report)
        diagnose_report = None
        if diagnose:
            logger("正在输出诊断报告")
            diagnose_report = run_diagnosis(
                script_tokens=token_dicts,
                subtitle_segments=subtitle_segments,
                asr_raw=asr_raw,
                timeline=timeline,
                subtitles=subtitles,
                alignment_debug=alignment_debug,
                srt_path=output_path,
                terms=terms,
                json_path=diagnose_json_path,
                html_path=diagnose_html_path,
            )
        logger("正在输出 debug 中间文件")
        _write_debug_outputs(
            Path(debug_dir),
            preprocess_result,
            cleaned_script,
            subtitle_segments,
            asr_raw,
            asr_words_expanded,
            token_dicts,
            [],
            timeline,
            alignment_debug,
            subtitles,
            output_path,
            report_path,
            terms,
        )
        raise RuntimeError(_asr_words_missing_message(asr_raw))
    logger("正在进行锚点和局部对齐")
    aligned_tokens, alignment_debug = align_script_to_asr_with_anchors(
        script_tokens,
        asr_raw,
        terms,
        resolved_anchors_path,
    )
    logger("正在生成 char_timeline")
    timeline = build_char_timeline(aligned_tokens)
    _apply_timing_offset(timeline, offset)
    logger("正在生成字幕时间")
    subtitles = build_subtitles_from_timeline(subtitle_segments, timeline)
    pipeline_problems = _collect_pipeline_problems(
        raw_script=raw_script,
        cleaned_script=cleaned_script,
        subtitle_segments=subtitle_segments,
        script_tokens=token_dicts,
        asr_raw=asr_raw,
        asr_words_expanded=asr_words_expanded,
        timeline=timeline,
        subtitles=subtitles,
    )
    for problem in pipeline_problems:
        logger(f"检查警告：{problem}")
    logger("正在生成 report")
    report = build_report(subtitles, timeline, audio_info, asr_raw, alignment_debug)

    write_json(asr_json_path, asr_raw)
    write_json(char_json_path, timeline)
    write_report(report_path, report)
    srt_ready = not pipeline_problems
    if srt_ready:
        logger("正在生成 SRT")
        write_srt(output_path, subtitles)
    diagnose_report = None
    if diagnose:
        logger("正在输出诊断报告")
        diagnose_report = run_diagnosis(
            script_tokens=token_dicts,
            subtitle_segments=subtitle_segments,
            asr_raw=asr_raw,
            timeline=timeline,
            subtitles=subtitles,
            alignment_debug=alignment_debug,
            srt_path=output_path,
            terms=terms,
            json_path=diagnose_json_path,
            html_path=diagnose_html_path,
        )
    logger("正在输出 debug 中间文件")
    _write_debug_outputs(
        Path(debug_dir),
        preprocess_result,
        cleaned_script,
        subtitle_segments,
        asr_raw,
        asr_words_expanded,
        token_dicts,
        aligned_tokens,
        timeline,
        alignment_debug,
        subtitles,
        output_path,
        report_path,
        terms,
    )
    if pipeline_problems:
        raise ValueError("；".join(pipeline_problems))
    logger("完成")
    return _build_pipeline_result(
        cleaned_script=cleaned_script,
        script_tokens=script_tokens,
        subtitle_segments=subtitle_segments,
        asr_raw=asr_raw,
        timeline=timeline,
        subtitles=subtitles,
        diagnose_report=diagnose_report,
        output_path=output_path,
        report_path=report_path,
        diagnose_json_path=diagnose_json_path if diagnose else None,
        diagnose_html_path=diagnose_html_path if diagnose else None,
        debug_dir=debug_dir,
    )


def _build_pipeline_result(
    *,
    cleaned_script: str,
    script_tokens: list[object],
    subtitle_segments: list[dict[str, object]],
    asr_raw: dict[str, object],
    timeline: list[dict[str, object]],
    subtitles: list[dict[str, object]],
    diagnose_report: dict[str, object] | None,
    output_path: str,
    report_path: str,
    diagnose_json_path: str | None,
    diagnose_html_path: str | None,
    debug_dir: str,
) -> dict[str, object]:
    output = Path(output_path)
    output_size = output.stat().st_size if output.exists() else 0
    subtitle_count = _safe_subtitle_count(subtitles, Path(debug_dir), diagnose_report)
    diagnose_status = _safe_diagnose_status(diagnose_report)
    fail_reasons = _safe_reason_list(diagnose_report, "fail_reasons")
    warning_reasons = _safe_reason_list(diagnose_report, "warning_reasons")
    usable = output.exists() and output_size > 0 and subtitle_count > 0
    return {
        "success": True,
        "usable": usable,
        "output_path": str(output),
        "srt_size": output_size,
        "output_size": output_size,
        "subtitle_count": subtitle_count,
        "srt_subtitle_count": subtitle_count,
        "diagnose_status": diagnose_status,
        "fail_reasons": fail_reasons,
        "warning_reasons": warning_reasons,
        "report_path": str(report_path),
        "diagnose_report_path": str(diagnose_html_path or ""),
        "diagnose_json": str(diagnose_json_path or ""),
        "diagnose_html": str(diagnose_html_path or ""),
        "debug_dir": str(debug_dir),
        "error": None,
        "cleaned_script": cleaned_script,
        "script_tokens": script_tokens,
        "subtitle_segments": subtitle_segments,
        "asr_raw": asr_raw,
        "timeline": timeline,
        "subtitles": subtitles,
        "diagnose_report": diagnose_report,
    }


def _safe_subtitle_count(
    subtitles: list[dict[str, object]] | None,
    debug_dir: Path,
    diagnose_report: dict[str, object] | None,
) -> int:
    if subtitles:
        try:
            return len(prepare_srt_subtitles(subtitles))
        except Exception:
            return len(subtitles)
    subtitles_json = debug_dir / "subtitles.json"
    if subtitles_json.exists():
        try:
            import json

            data = json.loads(subtitles_json.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return len(data)
        except Exception:
            pass
    if isinstance(diagnose_report, dict):
        summary = diagnose_report.get("summary")
        if isinstance(summary, dict):
            for key in ("subtitle_count", "srt_subtitle_count"):
                value = summary.get(key)
                if isinstance(value, int):
                    return value
    return 0


def _safe_diagnose_status(diagnose_report: dict[str, object] | None) -> str:
    if not isinstance(diagnose_report, dict):
        return "未开启"
    return str(diagnose_report.get("status") or diagnose_report.get("conclusion") or "未开启")


def _safe_reason_list(diagnose_report: dict[str, object] | None, key: str) -> list[str]:
    if not isinstance(diagnose_report, dict):
        return []
    value = diagnose_report.get(key)
    if isinstance(value, list):
        return [str(item) for item in value]
    return []


def run_asr_test(
    *,
    audio_path: str,
    mode: str = "debug",
    asr_engine: str = "faster-whisper",
    model_size: str = "small",
    device: str = "cpu",
    compute_type: str = "int8",
    language: str = "zh",
    batch_size: int = 8,
    allow_segment_fallback: bool = False,
    debug_dir: str = "debug",
) -> dict[str, object]:
    asr_raw = transcribe_audio(
        audio_path,
        mode=mode,
        language=language,
        engine=asr_engine,
        model_size=model_size,
        device=device,
        compute_type=compute_type,
        batch_size=batch_size,
        vad_filter=False,
        allow_segment_fallback=allow_segment_fallback,
    )
    asr_raw["audio_sha256"] = sha256_file(audio_path)
    _write_asr_debug_outputs(Path(debug_dir), asr_raw)
    if not asr_raw.get("words") and not allow_segment_fallback:
        raise RuntimeError(str(asr_raw.get("message") or "faster-whisper 没有返回 word_timestamps，无法生成逐字时间轴"))
    return asr_raw


def run_preprocess_test(
    *,
    script_path: str,
    terms_path: str = "config/terms.yaml",
    enabled: bool = True,
    max_chars: int = 15,
    debug_dir: str = "debug",
) -> PreprocessResult:
    base_dir = Path(__file__).resolve().parent
    terms = TermManager.from_yaml(_resolve_project_path(base_dir, terms_path))
    raw_script = load_script(script_path)
    terms.reset_debug_reports()
    result = preprocess_script(raw_script, terms, enabled=enabled, max_chars=max_chars)
    _write_preprocess_debug_outputs(Path(debug_dir), result)
    _write_term_debug_outputs(Path(debug_dir), terms)
    return result


def _print_preprocess_test_result(result: PreprocessResult) -> None:
    report = result.report
    print(f"原始行数: {report.get('raw_line_count')}")
    print(f"删除行数: {report.get('removed_line_count')}")
    print(f"保留行数: {report.get('kept_line_count')}")
    print(f"删除原因统计: {report.get('removed_reasons')}")
    print(f"预处理后字数: {report.get('preprocessed_char_count')}")
    print("前 20 行预处理结果:")
    for line in result.preprocessed_text.splitlines()[:20]:
        print(line)


def _print_asr_test_result(asr_raw: dict[str, object]) -> None:
    segments = asr_raw.get("segments", [])
    words = asr_raw.get("words", [])
    segment_count = len(segments) if isinstance(segments, list) else 0
    word_count = len(words) if isinstance(words, list) else 0
    print(f"ASR status: {asr_raw.get('status')} ({asr_raw.get('engine')})")
    print(f"ASR segments 数量: {segment_count}")
    print(f"ASR words 数量: {word_count}")
    print(f"是否拿到 word_timestamps: {'是' if word_count > 0 and not asr_raw.get('not_word_level_timing') else '否'}")
    if asr_raw.get("segment_fallback_used"):
        print("当前使用 segment 兜底时间，不是精准 word_timestamps。")
    print("Debug files: debug/asr_raw.json, debug/asr_segments.json, debug/asr_words.json, debug/asr_info.json")


def _print_pipeline_result(result: dict[str, object]) -> None:
    cleaned_script = str(result["cleaned_script"])
    script_tokens = result["script_tokens"]
    subtitle_segments = result["subtitle_segments"]
    asr_raw = result["asr_raw"]
    timeline = result["timeline"]
    subtitles = result["subtitles"]
    diagnose_report = result.get("diagnose_report")
    print("Stage 8 completed.")
    print(f"Cleaned script chars: {len(cleaned_script)}")
    print(f"Tokens: {len(script_tokens)}")
    print(f"Subtitle segments: {len(subtitle_segments)}")
    print(f"ASR status: {asr_raw.get('status')} ({asr_raw.get('engine')})")
    print(f"ASR words with timestamps: {len(asr_raw.get('words', []))}")
    timed_tokens = sum(1 for item in timeline if item.get("alignable") and item.get("start") is not None)
    timed_subtitles = sum(1 for item in subtitles if item.get("start") is not None)
    print(f"Timed script tokens: {timed_tokens}/{sum(1 for item in timeline if item.get('alignable'))}")
    print(f"Timed subtitles: {timed_subtitles}/{len(subtitles)}")
    print("Subtitle text comes from the source script; ASR is timing input only.")
    if diagnose_report:
        _print_diagnose_result(diagnose_report)


def _import_pipeline_output_to_resolve(result: dict[str, object], accept_length_warning: bool = False,
                                       expected_project: str = "", expected_timeline: str = "") -> None:
    status = str(result.get("diagnose_status") or "未开启")
    if not result.get("usable") or not diagnosis_allows_import(result.get("diagnose_report") or {}, accept_length_warning):
        print(f"Resolve import skipped: unresolved diagnosis (current: {status}).")
        return
    from src.resolve_integration import ResolveIntegrationError, import_srt_to_resolve_media_pool

    try:
        imported = import_srt_to_resolve_media_pool(
            str(result.get("output_path") or ""),
            expected_subtitle_count=int(result.get("subtitle_count") or 0),
            append_to_timeline=True,
            expected_project=expected_project,
            expected_timeline=expected_timeline,
        )
    except ResolveIntegrationError as exc:
        print(f"Resolve import failed: {exc}")
        return
    print(
        "Resolve import completed: "
        f"project={imported.project_name}, timeline={imported.timeline_name}, "
        f"media={imported.media_name}, status={imported.status}, "
        f"track={imported.target_track_index}, added={imported.added_subtitle_items}"
    )


def _resolve_project_path(base_dir: Path, value: str) -> Path:
    path = Path(value)
    if path.is_absolute() or path.exists():
        return path
    resource_path = get_resource_path(path)
    if resource_path.exists():
        return resource_path
    project_relative = base_dir / path
    if project_relative.exists():
        return project_relative
    return path


def _resolve_optional_project_path(base_dir: Path, value: str | None) -> Path | None:
    if not value:
        return None
    return _resolve_project_path(base_dir, value)


def _tokenize_and_split_lines(
    cleaned_script: str,
    terms: TermManager,
    min_chars: int,
    max_chars: int,
) -> tuple[list[object], list[dict[str, object]]]:
    all_tokens = []
    all_segments: list[dict[str, object]] = []
    token_offset = 0

    for line in cleaned_script.splitlines():
        line_tokens = tokenize(line, terms)
        line_segments = split_subtitles(line_tokens, min_chars=min_chars, max_chars=max_chars)
        for segment in line_segments:
            token_range = segment["token_range"]
            segment["index"] = len(all_segments) + 1
            segment["token_range"] = [token_range[0] + token_offset, token_range[1] + token_offset]
            all_segments.append(segment)
        all_tokens.extend(line_tokens)
        token_offset += len(line_tokens)

    return all_tokens, all_segments


def _apply_timing_offset(timeline: list[dict[str, object]], offset: float) -> None:
    if not offset:
        return
    for item in timeline:
        if item.get("start") is not None:
            item["start"] = round(max(0.0, float(item["start"]) + offset), 6)
        if item.get("end") is not None:
            item["end"] = round(max(0.0, float(item["end"]) + offset), 6)


def _collect_pipeline_problems(
    *,
    raw_script: str,
    cleaned_script: str,
    subtitle_segments: list[dict[str, object]],
    script_tokens: list[dict[str, object]],
    asr_raw: dict[str, object],
    asr_words_expanded: list[dict[str, object]],
    timeline: list[dict[str, object]],
    subtitles: list[dict[str, object]],
) -> list[str]:
    problems = []
    if not raw_script.strip():
        problems.append("script 读取结果为空")
    if not cleaned_script.strip():
        problems.append("cleaned_script 为空")
    if not subtitle_segments:
        problems.append("subtitle_segments 为空")
    if not script_tokens:
        problems.append("script_tokens 为空")
    if not asr_raw.get("words"):
        problems.append("asr_words 为空，ASR 没有返回 word_timestamps")
    if not asr_words_expanded:
        problems.append("asr_words_expanded 为空")
    if not timeline:
        problems.append("char_timeline 为空")
    if not subtitles:
        problems.append("subtitles 为空")
    untimed_texts = [
        subtitle
        for subtitle in subtitles
        if str(subtitle.get("text") or "").strip()
        and (subtitle.get("start") is None or subtitle.get("end") is None)
    ]
    if untimed_texts:
        problems.append(f"{UNTIMED_SUBTITLE_ERROR} 数量：{len(untimed_texts)}")
    if subtitles and not prepare_srt_subtitles(subtitles):
        problems.append(EMPTY_SRT_ERROR)
    return problems


def _asr_words_missing_message(asr_raw: dict[str, object]) -> str:
    errors = asr_raw.get("errors")
    error_text = ""
    if isinstance(errors, list):
        error_text = "\n".join(str(item.get("error", "")) for item in errors if isinstance(item, dict))
    message = str(asr_raw.get("message") or error_text or "").strip()
    if "word_timestamps" in message:
        return "ASR 没有返回 word_timestamps。\n请尝试：\n1. 模型改成 medium\n2. 确认音频能正常播放\n3. 尝试 wav 格式\n4. 检查 faster-whisper 是否安装正确"
    return message or "ASR 没有返回 word_timestamps。\n请尝试：\n1. 模型改成 medium\n2. 确认音频能正常播放\n3. 尝试 wav 格式\n4. 检查 faster-whisper 是否安装正确"


def _write_debug_outputs(
    debug_dir: Path,
    preprocess_result: PreprocessResult,
    cleaned_script: str,
    subtitle_segments: list[dict[str, object]],
    asr_raw: dict[str, object],
    asr_words_expanded: list[dict[str, object]],
    script_tokens: list[dict[str, object]],
    aligned_tokens: list[dict[str, object]],
    timeline: list[dict[str, object]],
    alignment_debug: dict[str, object],
    subtitles: list[dict[str, object]],
    output_srt: str,
    report_path: str,
    terms: TermManager,
) -> None:
    ensure_dir(debug_dir)
    _write_preprocess_debug_outputs(debug_dir, preprocess_result)
    _write_term_debug_outputs(debug_dir, terms)
    write_text(debug_dir / "cleaned_script.txt", cleaned_script)
    write_json(debug_dir / "subtitle_segments.json", subtitle_segments)
    write_json(debug_dir / "asr_raw.json", asr_raw)
    write_json(debug_dir / "asr_segments.json", asr_raw.get("segments", []))
    write_json(debug_dir / "asr_info.json", asr_raw.get("info", {}))
    write_json(debug_dir / "asr_words_raw.json", asr_raw.get("words", []))
    write_json(debug_dir / "asr_words.json", asr_raw.get("words", []))
    write_json(debug_dir / "asr_words_expanded.json", asr_words_expanded)
    write_text(debug_dir / "asr_normalized.txt", normalize_asr_words(asr_raw))
    write_json(debug_dir / "script_tokens.json", script_tokens)
    write_json(debug_dir / "aligned_tokens.json", aligned_tokens)
    write_json(debug_dir / "char_timeline.json", timeline)
    write_json(debug_dir / "subtitles.json", subtitles)
    write_json(debug_dir / "anchors_auto.json", alignment_debug.get("anchors_auto", []))
    write_json(debug_dir / "anchors_manual.json", alignment_debug.get("anchors_manual", []))
    write_json(debug_dir / "alignment_blocks.json", alignment_debug.get("alignment_blocks", []))
    write_json(debug_dir / "alignment_score.json", alignment_debug.get("alignment_score", {}))
    write_json(debug_dir / "terms_loaded.json", terms.as_debug_dict())

    output_path = Path(output_srt)
    report_output = Path(report_path)
    if output_path.exists():
        write_text(debug_dir / "output.srt", output_path.read_text(encoding="utf-8"))
    elif (debug_dir / "output.srt").exists():
        (debug_dir / "output.srt").unlink()
    if report_output.exists():
        write_text(debug_dir / "report.html", report_output.read_text(encoding="utf-8"))


def _write_preprocess_debug_outputs(debug_dir: Path, result: PreprocessResult) -> None:
    ensure_dir(debug_dir)
    write_text(debug_dir / "script_raw.txt", result.raw_text)
    write_text(debug_dir / "script_preprocessed.txt", result.preprocessed_text)
    write_text(debug_dir / "effective_spoken_script.txt", result.preprocessed_text)
    write_json(debug_dir / "script_removed_lines.json", result.removed_lines)
    write_json(debug_dir / "script_preprocess_report.json", result.report)
    effective_compact = "".join(result.preprocessed_text.split())
    write_json(
        debug_dir / "effective_script_report.json",
        {
            "effective_script_source": "preprocessed_source_script",
            "asr_text_used_for_subtitles": False,
            "automatic_unspoken_deletion": False,
            "effective_char_count_no_whitespace": len(effective_compact),
            "effective_script_sha256": hashlib.sha256(result.preprocessed_text.encode("utf-8")).hexdigest(),
            "structural_removal_count": len(result.removed_lines),
            "structural_removals": result.removed_lines,
        },
    )


def _write_term_debug_outputs(debug_dir: Path, terms: TermManager) -> None:
    ensure_dir(debug_dir)
    reports = terms.debug_reports()
    write_json(debug_dir / "term_normalization_report.json", reports["term_normalization_report"])
    write_json(debug_dir / "candidate_terms.json", reports["candidate_terms"])
    write_json(debug_dir / "protected_terms.json", reports["protected_terms"])


def _write_asr_debug_outputs(debug_dir: Path, asr_raw: dict[str, object]) -> None:
    ensure_dir(debug_dir)
    write_json(debug_dir / "asr_raw.json", asr_raw)
    write_json(debug_dir / "asr_segments.json", asr_raw.get("segments", []))
    write_json(debug_dir / "asr_words.json", asr_raw.get("words", []))
    write_json(debug_dir / "asr_info.json", asr_raw.get("info", {}))
    write_text(debug_dir / "asr_normalized.txt", normalize_asr_words(asr_raw))


def _print_diagnose_result(report: dict[str, object]) -> None:
    conclusion = report.get("conclusion")
    if conclusion == "PASS":
        print("PASS: 可以进入人工抽查")
    elif conclusion == "WARNING":
        print("WARNING: 有部分低置信度，需要检查 report")
    else:
        print("FAIL: 不建议直接导入达芬奇，需要加手动锚点或检查稿件/配音是否一致")
    flags = report.get("flags", [])
    if flags:
        print(f"Diagnose flags: {', '.join(str(flag) for flag in flags)}")
    print("Diagnose reports: diagnose_report.json, diagnose_report.html")


if __name__ == "__main__":
    main()
