from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.io_loader import _extract_markdown_spoken_columns


class ScriptContentExtractionRegressionTest(unittest.TestCase):
    def test_storyboard_uses_only_recognized_spoken_column(self) -> None:
        source = """# 分镜稿
| 镜头 | 文案 | 素材链接 |
| --- | --- | --- |
| 航拍 | 第一句，保留停顿。 | https://example.com/a |
| 特写 | ![参考图](image.png)第二句<br>第三句 | https://example.com/b |

备注：这些内容不能进入字幕
"""
        self.assertEqual(
            _extract_markdown_spoken_columns(source),
            "第一句，保留停顿。\n第二句\n第三句",
        )

    def test_plain_markdown_without_spoken_table_is_unchanged(self) -> None:
        source = "# 标题\n这是正常口播文案"
        self.assertEqual(_extract_markdown_spoken_columns(source), source)

    def test_voiceover_column_has_priority_over_on_screen_subtitle_column(self) -> None:
        source = """| 字幕 | 口播 |
| --- | --- |
| 画面提示字 | 真正说出来的内容 |
"""
        self.assertEqual(_extract_markdown_spoken_columns(source), "真正说出来的内容")


if __name__ == "__main__":
    unittest.main()
