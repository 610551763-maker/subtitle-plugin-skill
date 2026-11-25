from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

from src.resolve_integration import (
    ResolveIntegrationError,
    find_fuscript,
    import_srt_to_resolve_media_pool,
    parse_bridge_output,
)


class ResolveIntegrationTests(unittest.TestCase):
    def test_parse_bridge_output_ignores_fuscript_banner(self) -> None:
        output = (
            "DaVinci Resolve Script Interpreter\n"
            'CODEX_RESOLVE_JSON:{"success":true,"status":"imported","project":"P"}\n'
        )
        self.assertEqual(parse_bridge_output(output), {"success": True, "status": "imported", "project": "P"})

    def test_parse_bridge_output_supports_already_imported_status(self) -> None:
        output = (
            'CODEX_RESOLVE_JSON:{"success":true,"status":"already_imported",'
            '"project":"P","timeline":"T","media_name":"final","subtitle_tracks":1}\n'
        )
        self.assertEqual(parse_bridge_output(output)["status"], "already_imported")

    def test_parse_bridge_output_supports_updated_status(self) -> None:
        output = (
            'CODEX_RESOLVE_JSON:{"success":true,"status":"updated",'
            '"project":"P","timeline":"T","media_name":"final","subtitle_tracks":1}\n'
        )
        self.assertEqual(parse_bridge_output(output)["status"], "updated")

    def test_parse_bridge_output_supports_reimported_status(self) -> None:
        output = (
            'CODEX_RESOLVE_JSON:{"success":true,"status":"reimported",'
            '"project":"P","timeline":"T","media_name":"final","subtitle_tracks":1}\n'
        )
        self.assertEqual(parse_bridge_output(output)["status"], "reimported")

    def test_import_validates_count_and_parses_success(self) -> None:
        with tempfile.TemporaryDirectory() as raw_dir:
            folder = Path(raw_dir)
            srt = folder / "final.srt"
            srt.write_text("1\n00:00:00,000 --> 00:00:01,000\n测试\n", encoding="utf-8")
            fuscript = folder / "fuscript.exe"
            fuscript.write_bytes(b"stub")

            calls: list[list[str]] = []

            def runner(args, **_kwargs):
                calls.append(args)
                return subprocess.CompletedProcess(
                    args,
                    0,
                    stdout=(
                        'CODEX_RESOLVE_JSON:{"success":true,"status":"imported",'
                        '"project":"项目","timeline":"时间线","media_name":"final",'
                        '"subtitle_tracks":1}\n'
                    ),
                    stderr="",
                )

            result = import_srt_to_resolve_media_pool(
                srt,
                expected_subtitle_count=1,
                fuscript_path=fuscript,
                runner=runner,
            )

            self.assertTrue(result.success)
            self.assertEqual(result.project_name, "项目")
            self.assertEqual(result.timeline_name, "时间线")
            self.assertEqual(result.subtitle_track_count, 1)
            self.assertFalse(result.timeline_appended)
            self.assertEqual(result.added_subtitle_items, 0)
            self.assertIsNone(result.target_track_index)
            self.assertEqual(Path(calls[0][0]), fuscript.resolve())
            self.assertEqual(Path(calls[0][2]), srt.resolve())
            self.assertEqual(calls[0][3], "0")

    def test_import_can_append_and_verify_timeline_delta(self) -> None:
        with tempfile.TemporaryDirectory() as raw_dir:
            folder = Path(raw_dir)
            srt = folder / "final.srt"
            srt.write_text("1\n00:00:00,000 --> 00:00:01,000\n测试\n", encoding="utf-8")
            fuscript = folder / "fuscript.exe"
            fuscript.write_bytes(b"stub")

            calls: list[list[str]] = []

            def runner(args, **_kwargs):
                calls.append(args)
                return subprocess.CompletedProcess(
                    args,
                    0,
                    stdout=(
                        'CODEX_RESOLVE_JSON:{"success":true,"status":"imported",'
                        '"project":"项目","timeline":"时间线","media_name":"final",'
                        '"subtitle_tracks":2,"timeline_appended":true,'
                        '"added_subtitle_items":1,"target_track_index":2}\n'
                    ),
                    stderr="",
                )

            result = import_srt_to_resolve_media_pool(
                srt,
                expected_subtitle_count=1,
                fuscript_path=fuscript,
                append_to_timeline=True,
                runner=runner,
            )

            self.assertTrue(result.timeline_appended)
            self.assertEqual(result.added_subtitle_items, 1)
            self.assertEqual(result.target_track_index, 2)
            self.assertIn("字幕轨 2", result.message)
            self.assertEqual(calls[0][3], "1")

    def test_unverified_timeline_append_has_specific_error(self) -> None:
        with tempfile.TemporaryDirectory() as raw_dir:
            folder = Path(raw_dir)
            srt = folder / "final.srt"
            srt.write_text("1\n00:00:00,000 --> 00:00:01,000\n测试\n", encoding="utf-8")
            fuscript = folder / "fuscript.exe"
            fuscript.write_bytes(b"stub")

            def runner(args, **_kwargs):
                return subprocess.CompletedProcess(
                    args,
                    0,
                    stdout='CODEX_RESOLVE_JSON:{"success":false,"error":"append_not_verified"}\n',
                    stderr="",
                )

            with self.assertRaisesRegex(ResolveIntegrationError, "避免重复导入"):
                import_srt_to_resolve_media_pool(
                    srt,
                    fuscript_path=fuscript,
                    append_to_timeline=True,
                    runner=runner,
                )

    def test_import_rejects_unexpected_subtitle_count(self) -> None:
        with tempfile.TemporaryDirectory() as raw_dir:
            folder = Path(raw_dir)
            srt = folder / "final.srt"
            srt.write_text("1\n00:00:00,000 --> 00:00:01,000\n测试\n", encoding="utf-8")
            fuscript = folder / "fuscript.exe"
            fuscript.write_bytes(b"stub")
            with self.assertRaisesRegex(ResolveIntegrationError, "条数校验失败"):
                import_srt_to_resolve_media_pool(srt, expected_subtitle_count=2, fuscript_path=fuscript)

    def test_bridge_failure_gets_friendly_message(self) -> None:
        with tempfile.TemporaryDirectory() as raw_dir:
            folder = Path(raw_dir)
            srt = folder / "final.srt"
            srt.write_text("1\n00:00:00,000 --> 00:00:01,000\n测试\n", encoding="utf-8")
            fuscript = folder / "fuscript.exe"
            fuscript.write_bytes(b"stub")

            def runner(args, **_kwargs):
                return subprocess.CompletedProcess(
                    args,
                    0,
                    stdout='CODEX_RESOLVE_JSON:{"success":false,"error":"no_project"}\n',
                    stderr="",
                )

            with self.assertRaisesRegex(ResolveIntegrationError, "没有打开项目"):
                import_srt_to_resolve_media_pool(srt, fuscript_path=fuscript, runner=runner)

    def test_find_fuscript_accepts_explicit_path(self) -> None:
        with tempfile.TemporaryDirectory() as raw_dir:
            path = Path(raw_dir) / "fuscript.exe"
            path.write_bytes(b"stub")
            self.assertEqual(find_fuscript(path), path.resolve())

    def test_partial_track_count_is_not_a_success(self) -> None:
        with tempfile.TemporaryDirectory() as raw_dir:
            srt = Path(raw_dir) / "final.srt"
            srt.write_text("1\n00:00:00,000 --> 00:00:01,000\none\n\n2\n00:00:01,000 --> 00:00:02,000\ntwo\n", encoding="utf-8")
            bridge = Path(raw_dir) / "fuscript.exe"
            bridge.touch()

            def runner(args, **kwargs):
                self.assertEqual(args[4:8], ["2", "target project", "target timeline", "0"])
                return subprocess.CompletedProcess(
                    args, 0, 'CODEX_RESOLVE_JSON:{"success":true,"timeline_appended":true,"added_subtitle_items":1}', ""
                )

            with self.assertRaisesRegex(ResolveIntegrationError, "预期 2 条，实测 1 条"):
                import_srt_to_resolve_media_pool(srt, fuscript_path=bridge, append_to_timeline=True,
                                                 expected_project="target project", expected_timeline="target timeline",
                                                 runner=runner)


if __name__ == "__main__":
    unittest.main()
