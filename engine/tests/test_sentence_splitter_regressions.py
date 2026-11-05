from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.sentence_splitter import split_subtitles
from src.term_manager import TermManager
from src.text_cleaner import clean_script
from src.tokenizer import tokenize


TERMS = TermManager.from_yaml(ROOT / "config" / "terms.yaml")


def split_text(text: str) -> list[str]:
    cleaned = clean_script(text, TERMS)
    return [item["text"] for item in split_subtitles(tokenize(cleaned, TERMS), max_chars=16)]


def split_text_with_min(text: str, min_chars: int) -> list[str]:
    cleaned = clean_script(text, TERMS)
    return [
        item["text"]
        for item in split_subtitles(tokenize(cleaned, TERMS), min_chars=min_chars, max_chars=16)
    ]


class SentenceSplitterRegressionTest(unittest.TestCase):
    def test_simile_and_verb_object_phrase_are_not_broken(self) -> None:
        self.assertEqual(
            split_text("而是得像医生操作手术刀般精准的操控赛车"),
            ["而是得像医生操作手术刀般", "精准的操控赛车"],
        )

    def test_following_sentence_starts_at_zheli(self) -> None:
        self.assertEqual(
            split_text("而是得像医生操作手术刀般精准的操控赛车这里有一个关键词"),
            ["而是得像医生操作手术刀般", "精准的操控赛车", "这里有一个关键词"],
        )

    def test_de_phrase_is_not_split(self) -> None:
        self.assertEqual(
            split_text("纽北的榜单上第一次写上了一个特殊的名字"),
            ["纽北的榜单上", "第一次写上了", "一个特殊的名字"],
        )

    def test_car_model_term_is_not_split(self) -> None:
        self.assertEqual(
            split_text("去年我们在这条赛道讲过SU7 Ultra"),
            ["去年我们在这条赛道", "讲过SU7 Ultra"],
        )

    def test_reason_phrase_is_not_broken(self) -> None:
        self.assertEqual(
            split_text("这背后真正的原因其实并不复杂"),
            ["这背后真正的原因", "其实并不复杂"],
        )

    def test_budget_phrase_is_not_broken(self) -> None:
        self.assertEqual(
            split_text("就是给抓地力一笔固定预算加速要花预算"),
            ["就是给抓地力一笔固定预算", "加速要花预算"],
        )

    def test_system_engineering_and_chain_phrase_are_not_broken(self) -> None:
        self.assertEqual(
            split_text("而是从物理模型出发的一整套系统工程从芯片到算法到整车"),
            ["而是从物理模型出发的", "一整套系统工程", "从芯片到算法到整车"],
        )

    def test_intelligent_driving_compound_is_not_broken(self) -> None:
        self.assertEqual(
            split_text("小米希望在极端工况里验证和打磨智能驾驶能力"),
            ["小米希望在极端工况里", "验证和打磨智能驾驶能力"],
        )

    def test_numeric_unit_is_not_broken(self) -> None:
        segments = split_text("小米在自研自动驾驶投入超过1000亿智驾两年追了三代")
        joined = "\n".join(segments)
        self.assertIn("1000亿", joined)
        self.assertNotIn("超过100\n0亿", joined)

    def test_ascii_person_name_is_not_broken(self) -> None:
        segments = split_text("AI教父杰弗里辛顿带着两位学生Alex和Ilya")
        joined = "\n".join(segments)

        self.assertIn("Alex", joined)
        self.assertNotIn("学生A\nlex", joined)
        self.assertNotIn("lex", segments)

    def test_unknown_english_spaces_are_preserved(self) -> None:
        self.assertEqual(split_text("Alex and Ilya"), ["Alex and Ilya"])
        self.assertEqual(split_text("hello world"), ["hello world"])

    def test_enumerated_ascii_names_are_not_split(self) -> None:
        segments = split_text("Dario、Daniela出走")
        self.assertEqual(segments, ["Dario、Daniela出走"])
        self.assertNotEqual(segments, ["Dario", "Daniela出走"])

    def test_embedded_ascii_model_enumeration_is_not_split(self) -> None:
        segments = split_text("就这样P6、P7逐渐打开华为手机市场")
        self.assertEqual(segments, ["就这样P6、P7逐渐打开华为手机市场"])
        self.assertNotIn("就这样P6", segments)
        self.assertNotIn("P7逐渐打开华为手机市场", segments)

    def test_complete_enumeration_is_preferred_over_short_fragments(self) -> None:
        for text in (
            "凭借大屏、长续航、按压指纹体验",
            "那几年芯片、系统、供应链",
            "弦乐、管乐逐渐加入",
            "也是许多企业、工程师、开发者一起闯过的难关",
        ):
            with self.subTest(text=text):
                self.assertEqual(split_text(text), [text])

    def test_enumeration_is_not_merged_across_semantic_boundary(self) -> None:
        self.assertEqual(
            split_text("弦乐、管乐逐渐加入这里有同一段大家都曾经听过的非常熟悉的旋律"),
            ["弦乐、管乐逐渐加入", "这里有同一段大家都曾经听过的非常熟悉的旋律"],
        )

    def test_anthropic_names_and_typo_are_normalized(self) -> None:
        self.assertEqual(split_text("anthropic训练第一版Cluade"), ["Anthropic训练第一版Claude"])

    def test_consequence_clause_should_split_even_within_max_chars(self) -> None:
        self.assertEqual(
            split_text("刹车系统很容易过热制动力一跟不上"),
            ["刹车系统很容易过热", "制动力一跟不上"],
        )
        self.assertEqual(
            split_text("车极容易甩出去洞尾还接着一个大弯"),
            ["车极容易甩出去", "洞尾还接着一个大弯"],
        )
        self.assertEqual(
            split_text("外号引力坟墓下坡全速冲进洞底"),
            ["外号引力坟墓", "下坡全速冲进洞底"],
        )
        self.assertEqual(
            split_text("避震被狠狠压到触底紧跟着上坡"),
            ["避震被狠狠压到触底", "紧跟着上坡"],
        )

    def test_unknown_phrases_are_not_cut_at_arbitrary_characters(self) -> None:
        cases = (
            "这项技术能够显著提升车辆在复杂道路环境中的稳定表现",
            "我们今天讨论一个影响整个行业发展的关键问题",
            "他们开发了一套能够实时理解道路环境并预测风险的系统",
            "GPT-4在训练过程中逐渐学会理解复杂指令",
        )
        for text in cases:
            with self.subTest(text=text):
                self.assertEqual(split_text(text), [text])

    def test_incomplete_left_phrase_is_not_detached_from_predicate(self) -> None:
        self.assertEqual(split_text("Alex和Ilya共同完成了这项研究"), ["Alex和Ilya共同完成了这项研究"])
        self.assertNotIn(
            "这并不是",
            split_text("这并不是因为技术不够成熟而是市场还没有准备好"),
        )
        self.assertEqual(
            split_text("团队需要同时解决数据质量模型稳定性以及部署效率三个问题"),
            ["团队需要同时解决数据质量模型稳定性以及部署效率三个问题"],
        )

    def test_incomplete_topic_fragment_is_not_detached_from_predicate(self) -> None:
        for text in (
            "于是华为一代一代打磨芯片",
            "那一重重山是芯片、系统、供应链上的难题",
            "而这份底气是华为近四十年的技术积累",
            "自身的突破还能为整个产业打开新的可能",
        ):
            with self.subTest(text=text):
                segments = split_text(text)
                self.assertFalse(any(_segment in {"于是华为", "那一重重山", "而这份底气", "自身的突破"} for _segment in segments))
                self.assertEqual("".join(segments), text)

    def test_min_chars_is_enforced_for_preferred_boundaries(self) -> None:
        text = "前面四字这里有完整内容"
        self.assertEqual(split_text_with_min(text, min_chars=5), [text])


if __name__ == "__main__":
    unittest.main()
