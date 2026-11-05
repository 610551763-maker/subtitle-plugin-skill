from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from src.srt_writer import UNTIMED_SUBTITLE_ERROR, write_srt


class SrtWriterRegressionTests(unittest.TestCase):
    def test_untimed_short_sentence_aborts_instead_of_being_silently_dropped(self) -> None:
        subtitles = [
            {"text": "第一句", "start": 0.0, "end": 1.0},
            {"text": "别漏掉我", "start": None, "end": None},
        ]
        with tempfile.TemporaryDirectory() as temp_dir:
            output = Path(temp_dir) / "output.srt"
            with self.assertRaisesRegex(ValueError, UNTIMED_SUBTITLE_ERROR):
                write_srt(output, subtitles)
            self.assertFalse(output.exists())

    def test_timed_short_sentences_are_written_verbatim(self) -> None:
        subtitles = [
            {"text": "好", "start": 0.0, "end": 0.5},
            {"text": "Alex and Ilya", "start": 0.52, "end": 1.5},
        ]
        with tempfile.TemporaryDirectory() as temp_dir:
            output = write_srt(Path(temp_dir) / "output.srt", subtitles)
            content = output.read_text(encoding="utf-8")
            self.assertIn("\n好\n", content)
            self.assertIn("\nAlex and Ilya\n", content)


if __name__ == "__main__":
    unittest.main()
