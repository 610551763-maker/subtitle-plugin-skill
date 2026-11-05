from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.term_manager import TermManager
from src.text_cleaner import clean_script, clean_subtitle_text


TERMS = TermManager.from_yaml(ROOT / "config" / "terms.yaml")


class TextCleanerRegressionTest(unittest.TestCase):
    def test_professional_term_uses_canonical_spelling(self) -> None:
        for alias in ("cybercab", "CyberCab", "CYBERCAB", "Cyber Cab"):
            with self.subTest(alias=alias):
                self.assertEqual(
                    clean_subtitle_text(f"这辆 {alias} 正在测试", TERMS),
                    "这辆Cybercab正在测试",
                )

    def test_spaces_between_chinese_and_latin_or_numbers_are_removed(self) -> None:
        self.assertEqual(
            clean_script("我们体验了 Cybercab 的首批开放日\n一天可以跑 30 单\n增长了 17% 左右", TERMS),
            "我们体验了Cybercab的首批开放日\n一天可以跑30单\n增长了17%左右",
        )

    def test_internal_professional_term_spaces_are_preserved(self) -> None:
        self.assertEqual(
            clean_subtitle_text("这辆 Model Y 使用 SU7 Ultra 作为对比", TERMS),
            "这辆Model Y使用SU7 Ultra作为对比",
        )

    def test_meaningful_latin_phrase_spaces_are_not_collapsed(self) -> None:
        self.assertEqual(
            clean_subtitle_text("Alex and Ilya 共同完成了研究", TERMS),
            "Alex and Ilya共同完成了研究",
        )


if __name__ == "__main__":
    unittest.main()
