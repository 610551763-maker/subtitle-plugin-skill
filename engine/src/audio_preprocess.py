from __future__ import annotations

from pathlib import Path


def inspect_audio(path: str | Path) -> dict[str, object]:
    audio_path = Path(path)
    return {
        "path": str(audio_path),
        "exists": audio_path.exists(),
        "stage": "placeholder",
        "message": "Audio preprocessing is reserved for a later stage.",
    }
