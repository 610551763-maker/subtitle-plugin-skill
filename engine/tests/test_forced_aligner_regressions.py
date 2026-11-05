from __future__ import annotations

import unittest

from src.forced_aligner import (
    Anchor,
    AsrToken,
    _block_debug,
    _find_chinese_sequence_anchors,
    _select_monotonic_anchors,
)
from src.tokenizer import ScriptToken


def make_anchor(script_index: int, asr_index: int, source: str = "auto") -> Anchor:
    return Anchor(
        script_token_index=script_index,
        asr_token_index=asr_index,
        start=float(asr_index),
        end=float(asr_index),
        confidence=1.0,
        score=100.0 if source == "manual" else 8.0,
        anchor_type=source,
        text=source,
        source=source,
    )


class ManualAnchorRegressionTests(unittest.TestCase):
    def test_longer_early_sequence_beats_shorter_late_duplicate(self) -> None:
        script_text = "年迪士尼成立"
        script_tokens = [
            (index, ScriptToken(char, "zh_char"), char)
            for index, char in enumerate(script_text)
        ]
        asr_text = "年迪士尼成立无关无关年迪士尼"
        asr_tokens = [
            AsrToken(
                text=char,
                normalized=char,
                start=float(index),
                end=float(index + 1),
                confidence=1.0,
                source="asr_word_timestamp",
                word_indices=[index],
            )
            for index, char in enumerate(asr_text)
        ]

        candidates = _find_chinese_sequence_anchors(script_tokens, asr_tokens)
        selected = _select_monotonic_anchors(candidates)

        self.assertTrue(selected)
        self.assertEqual(selected[0].asr_token_index, 0)
        self.assertGreaterEqual(len(selected[0].text), 6)

    def test_manual_anchor_excludes_crossing_auto_anchor(self) -> None:
        anchors = [
            make_anchor(10, 10),
            make_anchor(20, 100),
            make_anchor(30, 30, "manual"),
            make_anchor(40, 40),
        ]

        selected = _select_monotonic_anchors(anchors)

        self.assertIn((30, 30, "manual"), [
            (item.script_token_index, item.asr_token_index, item.source)
            for item in selected
        ])
        self.assertNotIn((20, 100), [
            (item.script_token_index, item.asr_token_index)
            for item in selected
        ])

    def test_manually_bounded_mismatch_is_not_reported_as_drift(self) -> None:
        block = _block_debug(
            block_index=0,
            script_start_pos=10,
            script_end_pos=20,
            asr_start_index=10,
            asr_end_index=12,
            matches=[],
            left_anchor=make_anchor(9, 9, "manual"),
            right_anchor=make_anchor(20, 12, "manual"),
        )

        self.assertTrue(block["manually_bounded"])
        self.assertNotIn("possible_drift", block["warnings"])

    def test_two_token_number_variant_is_not_reported_as_drift(self) -> None:
        block = _block_debug(
            block_index=0,
            script_start_pos=10,
            script_end_pos=12,
            asr_start_index=10,
            asr_end_index=10,
            matches=[],
            left_anchor=make_anchor(9, 9),
            right_anchor=make_anchor(12, 10, "manual"),
        )

        self.assertNotIn("possible_drift", block["warnings"])


if __name__ == "__main__":
    unittest.main()
