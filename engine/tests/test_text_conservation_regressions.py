from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.script_preprocessor import preprocess_script
from src.sentence_splitter import split_subtitles
from src.term_manager import TermManager
from src.text_cleaner import clean_script
from src.tokenizer import tokenize


TERMS = TermManager.from_yaml(ROOT / "config" / "terms.yaml")


def pipeline_text(text: str) -> str:
    preprocessed = preprocess_script(text, TERMS, enabled=True, max_chars=16).preprocessed_text
    cleaned = clean_script(preprocessed, TERMS)
    output: list[str] = []
    for line in cleaned.splitlines():
        output.extend(
            str(segment["text"])
            for segment in split_subtitles(tokenize(line, TERMS), min_chars=4, max_chars=16)
        )
    return "".join(output)


class TextConservationRegressionTests(unittest.TestCase):
    def test_short_spoken_lines_preserve_all_cleaned_characters(self) -> None:
        cases = (
            "好",
            "好的",
            "没问题",
            "开始",
            "开始了",
            "结尾",
            "结尾呢",
            "下一期更精彩",
            "这一期很重要",
            "标题很重要",
            "片头很精彩",
            "我知道",
            "你知道吗",
            "所以呢",
            "再看一次",
            "100%正确",
            "GPT-4很好",
            "Alex and Ilya",
            "hello world",
            "SU7 Ultra真快",
        )
        for text in cases:
            with self.subTest(text=text):
                expected = clean_script(text, TERMS).replace("\n", "")
                self.assertEqual(pipeline_text(text), expected)


if __name__ == "__main__":
    unittest.main()
