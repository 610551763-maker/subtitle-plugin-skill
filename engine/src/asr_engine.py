from __future__ import annotations

import platform
from pathlib import Path
from typing import Any


WORD_TIMESTAMP_MISSING_ERROR = "faster-whisper 没有返回 word_timestamps，无法生成逐字时间轴"


def transcribe_audio(
    path: str | Path,
    language: str = "zh",
    model_size: str = "medium",
    device: str = "cpu",
    compute_type: str = "int8",
    mode: str = "debug",
    engine: str = "faster-whisper",
    batch_size: int = 8,
    vad_filter: bool = False,
    allow_segment_fallback: bool = False,
) -> dict[str, object]:
    audio_path = Path(path)
    base_result: dict[str, Any] = {
        "audio": str(audio_path),
        "mode": mode,
        "language": language,
        "requested_engine": engine,
        "model_size": model_size,
        "device": device,
        "compute_type": compute_type,
        "system": {
            "platform": platform.platform(),
            "python": platform.python_version(),
        },
        "segments": [],
        "words": [],
        "text": "",
        "stage": "asr_word_timestamps",
        "used_for_subtitle_text": False,
        "subtitle_text_policy": "ASR text is for timing only; subtitle text must come from the source script.",
        "segment_fallback_used": False,
        "not_word_level_timing": False,
    }

    if not audio_path.exists():
        return {
            **base_result,
            "status": "error",
            "engine": None,
            "message": f"Audio file not found: {audio_path}",
        }

    engines = _choose_engines(mode, engine)
    errors: list[dict[str, str]] = []
    for selected_engine in engines:
        try:
            if selected_engine == "whisperx":
                return _transcribe_with_whisperx(
                    audio_path,
                    base_result,
                    language=language,
                    model_size=model_size,
                    device=device,
                    compute_type=compute_type,
                    batch_size=batch_size,
                )
            if selected_engine == "faster-whisper":
                return _transcribe_with_faster_whisper(
                    audio_path,
                    base_result,
                    language=language,
                    model_size=model_size,
                    device=device,
                    compute_type=compute_type,
                    allow_segment_fallback=allow_segment_fallback,
                )
        except Exception as exc:
            errors.append({"engine": selected_engine, "error": f"{type(exc).__name__}: {exc}"})

    return {
        **base_result,
        "status": "error",
        "engine": None,
        "errors": errors,
        "message": "No ASR engine completed successfully. Install faster-whisper or check the audio path.",
    }


def normalize_asr_words(asr_raw: dict[str, Any]) -> str:
    words = asr_raw.get("words", [])
    if not isinstance(words, list):
        return ""
    lines = []
    for item in words:
        if not isinstance(item, dict):
            continue
        word = str(item.get("word", "")).strip()
        start = item.get("start")
        end = item.get("end")
        probability = item.get("probability")
        if start is None or end is None:
            lines.append(word)
        else:
            lines.append(f"{_format_float(start)}\t{_format_float(end)}\t{_format_float(probability)}\t{word}")
    return "\n".join(lines)


def _choose_engines(mode: str, engine: str) -> list[str]:
    if engine in {"whisperx", "faster-whisper"}:
        return [engine]
    if mode == "accurate":
        return ["whisperx", "faster-whisper"]
    return ["faster-whisper"]


def _transcribe_with_faster_whisper(
    audio_path: Path,
    base_result: dict[str, Any],
    language: str,
    model_size: str,
    device: str,
    compute_type: str,
    allow_segment_fallback: bool,
) -> dict[str, Any]:
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise RuntimeError("faster-whisper is not installed") from exc

    model = WhisperModel(model_size, device=device, compute_type=compute_type)
    segments_iter, info = model.transcribe(
        str(audio_path),
        language=language,
        word_timestamps=True,
        vad_filter=False,
        beam_size=5,
    )

    segments: list[dict[str, Any]] = []
    words: list[dict[str, Any]] = []
    full_text_parts: list[str] = []
    fallback_used = False

    for segment in segments_iter:
        text = str(get_attr(segment, "text", "") or "").strip()
        segment_start = _safe_float(get_attr(segment, "start"))
        segment_end = _safe_float(get_attr(segment, "end"))
        raw_words = get_attr(segment, "words")
        raw_words_list = list(raw_words or [])
        segment_words: list[dict[str, Any]] = []

        for word in raw_words_list:
            word_item = _word_to_dict(word)
            if not word_item["word"] or word_item["start"] is None or word_item["end"] is None:
                continue
            segment_words.append(word_item)
            words.append(word_item)

        if (
            not segment_words
            and allow_segment_fallback
            and text
            and segment_start is not None
            and segment_end is not None
        ):
            segment_words = _segment_text_to_fallback_words(text, segment_start, segment_end)
            words.extend(segment_words)
            fallback_used = bool(segment_words) or fallback_used

        full_text_parts.append(text)
        segments.append(
            {
                "text": text,
                "start": segment_start,
                "end": segment_end,
                "has_words": bool(segment_words),
                "words_count": len(segment_words),
                "word_count": len(segment_words),
                "raw_words_count": len(raw_words_list),
                "words": segment_words,
            }
        )

    info_dict = {
        "language": get_attr(info, "language"),
        "language_probability": _safe_float(get_attr(info, "language_probability")),
        "duration": _safe_float(get_attr(info, "duration")),
    }
    result: dict[str, Any] = {
        **base_result,
        "status": "ok",
        "engine": "faster-whisper",
        "detected_language": info_dict["language"],
        "language_probability": info_dict["language_probability"],
        "duration": info_dict["duration"],
        "info": info_dict,
        "segment_count": len(segments),
        "segment_fallback_used": fallback_used,
        "not_word_level_timing": fallback_used,
        "text": "".join(full_text_parts),
        "segments": segments,
        "words": words,
    }
    if not words:
        result["status"] = "error"
        result["message"] = WORD_TIMESTAMP_MISSING_ERROR
    return result


def _transcribe_with_whisperx(
    audio_path: Path,
    base_result: dict[str, Any],
    language: str,
    model_size: str,
    device: str,
    compute_type: str,
    batch_size: int,
) -> dict[str, Any]:
    try:
        import whisperx
    except ImportError as exc:
        raise RuntimeError("whisperx is not installed") from exc

    audio = whisperx.load_audio(str(audio_path))
    model_language = None if language == "auto" else language
    try:
        model = whisperx.load_model(model_size, device, compute_type=compute_type, language=model_language)
    except TypeError:
        model = whisperx.load_model(model_size, device, compute_type=compute_type)
    result = model.transcribe(audio, batch_size=batch_size)
    detected_language = result.get("language") or language
    model_a, metadata = whisperx.load_align_model(language_code=detected_language, device=device)
    aligned = whisperx.align(
        result.get("segments", []),
        model_a,
        metadata,
        audio,
        device,
        return_char_alignments=False,
    )

    segments: list[dict[str, Any]] = []
    words: list[dict[str, Any]] = []
    full_text_parts: list[str] = []
    for segment in aligned.get("segments", []):
        if segment.get("words") is None:
            raise RuntimeError("当前 ASR 没有返回 word_timestamps，无法进行逐字/逐词对齐。")
        segment_words: list[dict[str, Any]] = []
        for word in segment.get("words", []) or []:
            word_item = {
                "word": str(word.get("word", "")).strip(),
                "start": _safe_float(word.get("start")),
                "end": _safe_float(word.get("end")),
                "probability": _safe_float(word.get("score")),
            }
            if not word_item["word"] or word_item["start"] is None or word_item["end"] is None:
                continue
            segment_words.append(word_item)
            words.append(word_item)
        text = str(segment.get("text", "")).strip()
        full_text_parts.append(text)
        segments.append(
            {
                "text": text,
                "start": _safe_float(segment.get("start")),
                "end": _safe_float(segment.get("end")),
                "has_words": bool(segment_words),
                "words_count": len(segment_words),
                "word_count": len(segment_words),
                "words": segment_words,
            }
        )

    if not words:
        raise RuntimeError("当前 ASR 没有返回 word_timestamps，无法进行逐字/逐词对齐。")

    return {
        **base_result,
        "status": "ok",
        "engine": "whisperx",
        "detected_language": detected_language,
        "segment_count": len(segments),
        "text": "".join(full_text_parts),
        "segments": segments,
        "words": words,
    }


def _word_to_dict(word: Any) -> dict[str, Any]:
    return {
        "word": str(get_attr(word, "word", "") or "").strip(),
        "start": _safe_float(get_attr(word, "start")),
        "end": _safe_float(get_attr(word, "end")),
        "probability": _safe_float(get_attr(word, "probability")),
    }


def _segment_text_to_fallback_words(text: str, start: float, end: float) -> list[dict[str, Any]]:
    chars = [char for char in text.strip() if not char.isspace()]
    if not chars:
        return []
    duration = max(end - start, 0.001)
    step = duration / len(chars)
    cursor = start
    words = []
    for char in chars:
        word_end = cursor + step
        words.append(
            {
                "word": char,
                "start": round(cursor, 6),
                "end": round(word_end, 6),
                "probability": 0.3,
                "source": "segment_fallback",
            }
        )
        cursor = word_end
    return words


def get_attr(obj: Any, name: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _safe_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return round(float(value), 6)
    except (TypeError, ValueError):
        return None


def _format_float(value: Any) -> str:
    number = _safe_float(value)
    return "" if number is None else f"{number:.3f}"
