import json
import tempfile
import unittest
from pathlib import Path

from src.diagnose import _semantic_phrase_broken_count
from src.job_inputs import apply_exclusions, diagnosis_allows_import, load_timing_cache, sha256_file
from src.script_preprocessor import preprocess_script
from src.term_manager import TermManager
from src.text_cleaner import clean_script


class ReleaseRegressions(unittest.TestCase):
    def test_only_reviewed_length_warning_can_bypass_pass_requirement(self):
        report = {"status": "WARNING", "warning_reasons": ["semantic_over_max_chars"]}
        self.assertFalse(diagnosis_allows_import(report))
        self.assertTrue(diagnosis_allows_import(report, True))
        report["summary"] = {"drift_risk_blocks": [1]}
        self.assertFalse(diagnosis_allows_import(report, True))

    def lines(self, original):
        terms = TermManager.from_yaml(Path(__file__).resolve().parents[1] / "config/terms.yaml")
        return clean_script(preprocess_script(original, terms).preprocessed_text, terms).splitlines()

    def test_title_and_person_stay_together(self):
        original = "霍姆斯邀请了当时还是副总统的拜登来参观公司"
        self.assertEqual(self.lines(original), ["霍姆斯邀请了", "当时还是副总统的拜登", "来参观公司"])
        self.assertEqual(_semantic_phrase_broken_count(["霍姆斯邀请了当时还是副总统", "拜登来参观公司"]), 1)

    def test_question_retains_short_answer(self):
        self.assertEqual(self.lines("这四个字到底是谁先说出来的？\n\n红旗\n从68年前说起"),
                         ["这四个字到底是谁先说出来的", "红旗", "从68年前说起"])

    def test_conjunction_cannot_be_severed(self):
        lines = self.lines("车门自动关上的\n同时车窗会缓缓降下一半")
        self.assertEqual(lines, ["车门自动关上的同时", "车窗会缓缓降下一半"])
        self.assertEqual(_semantic_phrase_broken_count(["车门自动关上的", "同时车窗会缓缓降下一半"]), 1)

    def test_escaped_decimals_survive_without_glossary(self):
        for text in (r"车位只有2\.4米宽", r"采用纵置2\.0T混动", r"换上ADS 5\.0"):
            self.assertEqual("".join(self.lines(text)), text.replace("\\", ""))

    def test_reviewed_exclusions_match_uniquely_and_audit_what_was_removed(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "excluded.json"
            path.write_text(json.dumps([{"source": "占位", "reason": "录音核对"}]), encoding="utf-8")
            result, audit = apply_exclusions("开头占位结尾", str(path))
            self.assertEqual(result, "开头结尾")
            self.assertEqual(audit[0]["source"], "占位")
            with self.assertRaises(ValueError):
                apply_exclusions("占位占位", str(path))

    def test_cache_is_bound_to_the_recording_and_has_monotonic_timings(self):
        with tempfile.TemporaryDirectory() as folder:
            audio = Path(folder) / "audio"
            audio.write_bytes(b"voice")
            fingerprint = sha256_file(audio)
            cache = Path(folder) / "cache.json"
            data = {"audio_sha256": fingerprint, "status": "ok", "language": "zh",
                    "words": [{"text": "测试", "start": 0.2, "end": 0.8}]}
            cache.write_text(json.dumps(data), encoding="utf-8")
            self.assertEqual(load_timing_cache(str(cache), fingerprint, "zh"), data)
            with self.assertRaises(ValueError):
                load_timing_cache(str(cache), "wrong", "zh")
            data["words"].append({"text": "错序", "start": 0.1, "end": 0.6})
            cache.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaises(ValueError):
                load_timing_cache(str(cache), fingerprint, "zh")
