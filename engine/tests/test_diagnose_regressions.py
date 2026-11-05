from __future__ import annotations

import unittest

from src.diagnose import _srt_text_not_from_script


class DiagnoseTextSourceRegressionTests(unittest.TestCase):
    def test_boundary_spaces_removed_by_srt_writer_do_not_fail_source_check(self) -> None:
        entries = [{"text": "我们参加了"}, {"text": "cybercab"}]
        segments = [{"text": "我们参加了 "}, {"text": "cybercab "}]

        self.assertFalse(_srt_text_not_from_script(entries, segments))

    def test_internal_english_space_remains_significant(self) -> None:
        entries = [{"text": "Model3"}]
        segments = [{"text": "Model 3"}]

        self.assertTrue(_srt_text_not_from_script(entries, segments))


if __name__ == "__main__":
    unittest.main()
