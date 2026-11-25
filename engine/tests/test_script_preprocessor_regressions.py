from __future__ import annotations

import sys
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.script_preprocessor import preprocess_script
from main import _write_preprocess_debug_outputs
from src.term_manager import TermManager


TERMS = TermManager.from_yaml(ROOT / "config" / "terms.yaml")


class ScriptPreprocessorRegressionTest(unittest.TestCase):
    def preprocess_lines(self, text: str) -> list[str]:
        return preprocess_script(text, TERMS, enabled=True, max_chars=16).preprocessed_text.splitlines()

    def test_protected_phrase_line_breaks_are_repaired(self) -> None:
        lines = self.preprocess_lines("而是得像医生操作手术刀般精准的操控赛车")
        self.assertEqual(lines, ["而是得像医生操作手术刀般精准的操控赛车"])
        self.assertNotIn("而是得像医生操作手术刀般精准的操", lines)
        self.assertNotIn("控赛车", lines)

    def test_budget_phrase_line_break_is_repaired(self) -> None:
        lines = self.preprocess_lines("摩擦圆说人话就是给抓地力一笔固定预算加速要花预算")
        self.assertIn("摩擦圆说人话就是给抓地力一笔固定预算", lines)
        self.assertIn("加速要花预算", lines)

    def test_chain_phrase_line_breaks_are_repaired(self) -> None:
        lines = self.preprocess_lines("而是从物理模型出发的一整套系统工程从芯片到算法到整车")
        self.assertIn("而是从物理模型出发的一整套系统工程", lines)
        self.assertIn("从芯片到算法到整车", lines)
        self.assertNotIn("从芯片", lines)
        self.assertNotIn("到算法", lines)
        self.assertNotIn("到整车", lines)

    def test_preprocessor_does_not_hard_cut_unknown_phrases(self) -> None:
        cases = (
            "这项技术能够显著提升车辆在复杂道路环境中的稳定表现",
            "我们今天讨论一个影响整个行业发展的关键问题",
            "他们开发了一套能够实时理解道路环境并预测风险的系统",
            "Alex和Ilya共同完成了这项研究",
            "GPT-4在训练过程中逐渐学会理解复杂指令",
        )
        for text in cases:
            with self.subTest(text=text):
                self.assertEqual(self.preprocess_lines(text), [text])

    def test_connector_does_not_split_after_incomplete_predicate(self) -> None:
        text = "团队需要同时解决数据质量模型稳定性以及部署效率三个问题"
        self.assertEqual(self.preprocess_lines(text), [text])

    def test_action_allocation_phrase_is_not_broken(self) -> None:
        lines = self.preprocess_lines("然后再进行毫秒级在线求解和动作分配操控着汽车跑完赛道")
        self.assertEqual(
            lines,
            ["然后再进行毫秒级", "在线求解和动作分配", "操控着汽车跑完赛道"],
        )
        self.assertNotIn("然后再进行毫秒级在线求解和动作分", lines)
        self.assertNotIn("配操控着汽车跑完赛道", lines)

    def test_intelligent_driving_compound_is_not_broken(self) -> None:
        lines = self.preprocess_lines("小米希望在极端工况里验证和打磨智能驾驶能力")
        self.assertEqual(lines, ["小米希望在极端工况里", "验证和打磨智能驾驶能力"])
        self.assertNotIn("小米希望在极端工况里验证和打磨智", lines)
        self.assertNotIn("能驾驶能力", lines)

    def test_numeric_unit_is_not_broken(self) -> None:
        lines = self.preprocess_lines("小米在自研自动驾驶投入超过1000亿智驾两年追了三代")
        joined = "\n".join(lines)
        self.assertIn("1000亿", joined)
        self.assertNotIn("超过100\n0亿", joined)

    def test_ascii_person_name_is_not_broken(self) -> None:
        lines = self.preprocess_lines("AI教父杰弗里辛顿带着两位学生Alex和Ilya")
        joined = "\n".join(lines)

        self.assertIn("Alex", joined)
        self.assertNotIn("学生A\nlex", joined)
        self.assertNotIn("lex", lines)

    def test_enumerated_ascii_names_stay_with_their_predicate(self) -> None:
        lines = self.preprocess_lines("Dario、Daniela出走")
        self.assertEqual(lines, ["Dario、Daniela出走"])
        self.assertNotIn("Dario", lines)
        self.assertNotIn("Daniela出走", lines)

    def test_embedded_ascii_model_enumeration_is_not_split(self) -> None:
        lines = self.preprocess_lines("就这样P6、P7逐渐打开华为手机市场")
        self.assertEqual(lines, ["就这样P6、P7逐渐打开华为手机市场"])
        self.assertNotIn("就这样P6", lines)
        self.assertNotIn("P7逐渐打开华为手机市场", lines)

    def test_short_enumerations_remain_complete(self) -> None:
        for text in (
            "凭借大屏、长续航、按压指纹体验",
            "那几年芯片、系统、供应链",
            "弦乐、管乐逐渐加入",
            "也是许多企业、工程师、开发者一起闯过的难关",
        ):
            with self.subTest(text=text):
                self.assertEqual(self.preprocess_lines(text), [text])

    def test_enumeration_does_not_absorb_next_clause(self) -> None:
        lines = self.preprocess_lines("从钢琴起步，弦乐、管乐逐渐加入，同一段旋律，先后进入不同声部")
        self.assertEqual(
            lines,
            ["从钢琴起步", "弦乐、管乐逐渐加入", "同一段旋律", "先后进入不同声部"],
        )
        self.assertNotIn("弦乐、管乐逐渐加入、同一段旋律", lines)

    def test_consequence_clause_splits_even_when_short_enough(self) -> None:
        self.assertEqual(
            self.preprocess_lines("刹车系统很容易过热制动力一跟不上"),
            ["刹车系统很容易过热", "制动力一跟不上"],
        )
        self.assertEqual(
            self.preprocess_lines("车极容易甩出去洞尾还接着一个大弯"),
            ["车极容易甩出去", "洞尾还接着一个大弯"],
        )
        self.assertEqual(
            self.preprocess_lines("外号引力坟墓下坡全速冲进洞底"),
            ["外号引力坟墓", "下坡全速冲进洞底"],
        )
        self.assertEqual(
            self.preprocess_lines("避震被狠狠压到触底紧跟着上坡"),
            ["避震被狠狠压到触底", "紧跟着上坡"],
        )
        self.assertEqual(
            self.preprocess_lines("外号「引力坟墓」\u00a0下坡全速冲进洞底，避震被狠狠压到触底\u00a0紧跟着上坡"),
            ["外号引力坟墓", "下坡全速冲进洞底", "避震被狠狠压到触底", "紧跟着上坡"],
        )

    def test_standalone_structure_marker_is_removed_before_short_line_merge(self) -> None:
        result = preprocess_script(
            "他们怎么可以骂人呢\n结尾\n但马化腾不知道的\n真正的结尾还没有到",
            TERMS,
            enabled=True,
            max_chars=16,
        )
        lines = result.preprocessed_text.splitlines()
        joined = "\n".join(lines)

        self.assertIn("他们怎么可以骂人呢", lines)
        self.assertIn("但马化腾不知道的", lines)
        self.assertIn("真正的结尾还没有到", lines)
        self.assertNotIn("结尾", lines)
        self.assertNotIn("他们怎么可以骂人呢结尾", joined)
        self.assertIn({"line": "结尾", "reason": "structure_marker"}, result.removed_lines)

    def test_single_short_structure_word_is_preserved_as_speech(self) -> None:
        result = preprocess_script("结尾", TERMS, enabled=True, max_chars=16)
        self.assertEqual(result.preprocessed_text, "结尾")
        self.assertEqual(result.removed_lines, [])

    def test_title_like_spoken_short_lines_are_not_removed(self) -> None:
        for text in (
            "下一期更精彩",
            "这一期很重要",
            "标题很重要",
            "片头很精彩",
            "今天继续互联网史诗第37期",
        ):
            with self.subTest(text=text):
                result = preprocess_script(text, TERMS, enabled=True, max_chars=16)
                self.assertEqual(result.preprocessed_text, text)
                self.assertEqual(result.removed_lines, [])

    def test_annotated_script_keeps_body_and_removes_cover_and_trailing_notes(self) -> None:
        text = """# 项目逐字稿
**封面标题：**
1、质保一过就报废
2、电池包里挖出水泥
**发布文案：**过保的电车不该报废
对车主来说最怕电池过保
今天我们开始边缘动力第51期
《谁把电动车开成了一次性用品》
**Part 1**
这是正文
**发稿前随稿核数清单**
1. 数据发布日期再核对
2. 公开口径再确认
"""
        result = preprocess_script(text, TERMS, enabled=True, max_chars=16)
        joined = result.preprocessed_text.replace("\n", "")
        self.assertIn("对车主来说最怕电池过保", joined)
        self.assertIn("今天我们开始边缘动力第51期", joined)
        self.assertIn("这是正文", joined)
        self.assertNotIn("质保一过就报废", joined)
        self.assertNotIn("过保的电车不该报废", joined)
        self.assertNotIn("谁把电动车开成了一次性用品", joined)
        self.assertNotIn("数据发布日期再核对", joined)
        self.assertNotIn("公开口径再确认", joined)

    def test_spoken_line_with_inline_annotation_keeps_spoken_text(self) -> None:
        text = "那么多维修标准的起草名单里，都有它(70多项，还在增加)"
        result = preprocess_script(text, TERMS, enabled=True, max_chars=16)
        self.assertEqual(result.preprocessed_text.replace("\n", ""), "那么多维修标准的起草名单里都有它")
        self.assertEqual(result.removed_lines[0]["line"], "(70多项，还在增加)")

    def test_punctuation_guides_boundaries_before_display_cleanup(self) -> None:
        text = "这是第一段已经表达完整的内容，接下来是第二段同样完整的内容。"
        result = preprocess_script(text, TERMS, enabled=True, max_chars=15)
        lines = result.preprocessed_text.splitlines()
        self.assertEqual("".join(lines), "这是第一段已经表达完整的内容接下来是第二段同样完整的内容")
        self.assertGreaterEqual(len(lines), 2)
        self.assertFalse(any("，" in line or "。" in line for line in lines))

    def test_effective_script_and_removal_audit_are_written(self) -> None:
        result = preprocess_script("画面：城市航拍\n这是实际口播", TERMS, enabled=True, max_chars=15)
        with tempfile.TemporaryDirectory() as directory:
            debug_dir = Path(directory)
            _write_preprocess_debug_outputs(debug_dir, result)
            self.assertEqual(
                (debug_dir / "effective_spoken_script.txt").read_text(encoding="utf-8"),
                "这是实际口播",
            )
            report = json.loads((debug_dir / "effective_script_report.json").read_text(encoding="utf-8"))
            self.assertFalse(report["asr_text_used_for_subtitles"])
            self.assertFalse(report["automatic_unspoken_deletion"])
            self.assertEqual(report["structural_removal_count"], 1)

    def test_incomplete_topic_line_is_merged_with_its_predicate(self) -> None:
        cases = (
            ("于是华为\n一代一代打磨芯片", "于是华为一代一代打磨芯片"),
            ("那一重重山\n是芯片、系统、供应链上的难题", "那一重重山是芯片、系统、供应链上的难题"),
            ("而这份底气\n是华为近四十年的技术积累", "而这份底气是华为近四十年的技术积累"),
            ("自身的突破\n还能为整个产业打开新的可能", "自身的突破还能为整个产业打开新的可能"),
        )
        for source, expected in cases:
            with self.subTest(source=source):
                result = preprocess_script(source, TERMS, enabled=True, max_chars=22)
                self.assertEqual(result.preprocessed_text.replace("\n", ""), expected)


if __name__ == "__main__":
    unittest.main()
