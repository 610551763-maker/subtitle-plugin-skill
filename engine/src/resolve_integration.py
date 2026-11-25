from __future__ import annotations

import json
import os
import subprocess
import tempfile
import winreg
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable


BRIDGE_PREFIX = "CODEX_RESOLVE_JSON:"
DEFAULT_TIMEOUT_SECONDS = 20


class ResolveIntegrationError(RuntimeError):
    """Raised when a verified SRT cannot be handed to DaVinci Resolve."""


@dataclass(frozen=True)
class ResolveImportResult:
    success: bool
    status: str
    project_name: str
    timeline_name: str
    media_name: str
    subtitle_track_count: int
    timeline_appended: bool
    added_subtitle_items: int
    target_track_index: int | None
    message: str

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def import_srt_to_resolve_media_pool(
    srt_path: str | Path,
    *,
    expected_subtitle_count: int | None = None,
    timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
    fuscript_path: str | Path | None = None,
    append_to_timeline: bool = False,
    expected_project: str = "",
    expected_timeline: str = "",
    retry_existing_media: bool = False,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
) -> ResolveImportResult:
    """Import a verified SRT and optionally append it to the active timeline.

    Timeline placement is considered successful only when a before/after
    subtitle-track snapshot contains the expected number of new subtitle items.
    """

    srt = Path(srt_path).expanduser().resolve()
    subtitle_count = _validate_srt(srt)
    if expected_subtitle_count is not None and subtitle_count != expected_subtitle_count:
        raise ResolveIntegrationError(
            f"SRT 条数校验失败：文件为 {subtitle_count} 条，预期 {expected_subtitle_count} 条。"
        )

    fuscript = find_fuscript(fuscript_path)
    bridge_file = _write_bridge_script()
    try:
        completed = runner(
            [str(fuscript), str(bridge_file), str(srt), "1" if append_to_timeline else "0",
             str(subtitle_count), expected_project, expected_timeline, "1" if retry_existing_media else "0"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_seconds,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired as exc:
        raise ResolveIntegrationError("连接达芬奇超时，请确认 Resolve 正在运行。") from exc
    except OSError as exc:
        raise ResolveIntegrationError(f"无法启动达芬奇脚本接口：{exc}") from exc
    finally:
        bridge_file.unlink(missing_ok=True)

    payload = parse_bridge_output(completed.stdout, completed.stderr)
    if completed.returncode != 0 and payload is None:
        detail = (completed.stderr or completed.stdout or "未知错误").strip()
        raise ResolveIntegrationError(f"达芬奇脚本执行失败：{detail}")
    if payload is None:
        raise ResolveIntegrationError("达芬奇没有返回导入结果，请检查外部脚本权限。")
    if not bool(payload.get("success")):
        raise ResolveIntegrationError(_bridge_error_message(str(payload.get("error") or "unknown")))

    status = str(payload.get("status") or "imported")
    timeline_appended = bool(payload.get("timeline_appended"))
    added_subtitle_items = int(payload.get("added_subtitle_items") or 0)
    raw_target_track = payload.get("target_track_index")
    target_track_index = int(raw_target_track) if raw_target_track not in (None, "") else None
    if append_to_timeline and (not timeline_appended or added_subtitle_items != subtitle_count):
        raise ResolveIntegrationError(
            f"SRT 已进入媒体池，但上轨未获核实（预期 {subtitle_count} 条，实测 {added_subtitle_items} 条）。"
            "请检查时间线，避免重复导入。"
        )
    if timeline_appended:
        track_label = f"字幕轨 {target_track_index}" if target_track_index else "字幕轨"
        message = f"字幕已导入达芬奇并追加到当前时间线（{track_label}，新增 {added_subtitle_items} 条）。"
    else:
        message = "字幕已导入达芬奇媒体池并选中，请拖到字幕轨。"
        if status == "updated":
            message = "字幕已在达芬奇媒体池中刷新并选中，请重新拖到字幕轨。"
        elif status == "reimported":
            message = "字幕已在达芬奇媒体池中重新导入并选中，请重新拖到字幕轨。"
        elif status == "already_imported":
            message = "字幕已存在于达芬奇媒体池并被选中，请拖到字幕轨。"
    return ResolveImportResult(
        success=True,
        status=status,
        project_name=str(payload.get("project") or ""),
        timeline_name=str(payload.get("timeline") or ""),
        media_name=str(payload.get("media_name") or srt.stem),
        subtitle_track_count=int(payload.get("subtitle_tracks") or 0),
        timeline_appended=timeline_appended,
        added_subtitle_items=added_subtitle_items,
        target_track_index=target_track_index,
        message=message,
    )


def find_fuscript(explicit_path: str | Path | None = None) -> Path:
    candidates: list[Path] = []
    if explicit_path:
        candidates.append(Path(explicit_path))
    env_path = os.environ.get("RESOLVE_FUSCRIPT")
    if env_path:
        candidates.append(Path(env_path))
    candidates.extend(_registry_fuscript_candidates())
    candidates.extend(
        [
            Path(r"C:\Program Files\Blackmagic Design\DaVinci Resolve\fuscript.exe"),
            Path(r"D:\DaVinci Resolve\fuscript.exe"),
        ]
    )
    for candidate in candidates:
        resolved = candidate.expanduser()
        if resolved.is_file():
            return resolved.resolve()
    raise ResolveIntegrationError(
        "未找到 fuscript.exe。请确认已安装 DaVinci Resolve，或设置 RESOLVE_FUSCRIPT。"
    )


def parse_bridge_output(stdout: str, stderr: str = "") -> dict[str, object] | None:
    for line in reversed((stdout + "\n" + stderr).splitlines()):
        if line.startswith(BRIDGE_PREFIX):
            try:
                value = json.loads(line[len(BRIDGE_PREFIX) :])
            except json.JSONDecodeError as exc:
                raise ResolveIntegrationError("达芬奇返回了无法解析的结果。") from exc
            return value if isinstance(value, dict) else None
    return None


def _validate_srt(path: Path) -> int:
    if not path.is_file():
        raise ResolveIntegrationError(f"SRT 文件不存在：{path}")
    if path.stat().st_size <= 0:
        raise ResolveIntegrationError("SRT 文件为空，已阻止导入达芬奇。")
    text = path.read_text(encoding="utf-8-sig")
    count = sum(1 for line in text.splitlines() if " --> " in line)
    if count <= 0:
        raise ResolveIntegrationError("SRT 中没有有效时间码，已阻止导入达芬奇。")
    return count


def _registry_fuscript_candidates() -> list[Path]:
    results: list[Path] = []
    uninstall_roots = (
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
    )
    for hive, root_name in uninstall_roots:
        try:
            with winreg.OpenKey(hive, root_name) as root:
                for index in range(winreg.QueryInfoKey(root)[0]):
                    try:
                        child_name = winreg.EnumKey(root, index)
                        with winreg.OpenKey(root, child_name) as child:
                            display_name = str(winreg.QueryValueEx(child, "DisplayName")[0])
                            if "DaVinci Resolve" not in display_name:
                                continue
                            location = str(winreg.QueryValueEx(child, "InstallLocation")[0])
                            if location:
                                results.append(Path(location) / "fuscript.exe")
                    except (FileNotFoundError, OSError):
                        continue
        except OSError:
            continue
    return results


def _write_bridge_script() -> Path:
    handle, raw_path = tempfile.mkstemp(prefix="subtitle_resolve_", suffix=".lua", text=True)
    path = Path(raw_path)
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(_LUA_BRIDGE)
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return path


def _bridge_error_message(code: str) -> str:
    messages = {
        "missing_path": "未向达芬奇提供 SRT 路径。",
        "no_resolve": "无法连接达芬奇，请确认 Resolve 正在运行。",
        "no_project": "达芬奇当前没有打开项目。",
        "no_timeline": "当前项目没有选中的时间线。",
        "no_media_pool": "无法访问当前项目的媒体池。",
        "wrong_target": "达芬奇当前项目或时间线与预期不符，未导入。",
        "existing_media": "媒体池已有同名或同路径字幕。请先核对时间线，避免重复导入。",
        "import_failed": "达芬奇未能导入 SRT，请检查文件路径和项目状态。",
        "append_failed": "SRT 已进入媒体池，但达芬奇未能把字幕追加到当前时间线。",
        "append_not_verified": "达芬奇执行了追加操作，但字幕轨前后没有检测到新增字幕。请先检查时间线，避免重复导入。",
    }
    return messages.get(code, f"达芬奇导入失败：{code}")


_LUA_BRIDGE = r'''
local function escape_json(value)
  value = tostring(value or "")
  value = string.gsub(value, "\\", "\\\\")
  value = string.gsub(value, '"', '\\"')
  value = string.gsub(value, "\r", "\\r")
  value = string.gsub(value, "\n", "\\n")
  return value
end

local function emit_failure(code)
  print('CODEX_RESOLVE_JSON:{"success":false,"error":"' .. escape_json(code) .. '"}')
end

local srtPath = arg and arg[1] or nil
local appendToTimeline = arg and arg[2] == "1"
if srtPath == nil or srtPath == "" then
  emit_failure("missing_path")
  return
end

local resolve = Resolve()
if resolve == nil then
  emit_failure("no_resolve")
  return
end
local manager = resolve:GetProjectManager()
local project = manager and manager:GetCurrentProject() or nil
if project == nil then
  emit_failure("no_project")
  return
end
local timeline = project:GetCurrentTimeline()
if timeline == nil then
  emit_failure("no_timeline")
  return
end
if (arg[4] and arg[4] ~= "" and project:GetName() ~= arg[4])
    or (arg[5] and arg[5] ~= "" and timeline:GetName() ~= arg[5]) then
  emit_failure("wrong_target")
  return
end
local mediaPool = project:GetMediaPool()
if mediaPool == nil then
  emit_failure("no_media_pool")
  return
end

local function snapshot_subtitle_tracks()
  local trackCount = timeline:GetTrackCount("subtitle") or 0
  local counts = {}
  local total = 0
  for trackIndex = 1, trackCount do
    local items = timeline:GetItemListInTrack("subtitle", trackIndex) or {}
    counts[trackIndex] = #items
    total = total + #items
  end
  return {track_count = trackCount, counts = counts, total = total}
end

local beforeSnapshot = snapshot_subtitle_tracks()

local currentFolder = mediaPool:GetCurrentFolder()
local existing = currentFolder and currentFolder:GetClipList() or {}
local target = nil
local targetName = string.match(srtPath, "([^\\/]+)%.srt$") or srtPath
for _, item in ipairs(existing) do
  local properties = item:GetClipProperty() or {}
  local filePath = properties["File Path"] or properties["FilePath"] or ""
  local itemName = tostring(item:GetName() or "")
  if string.lower(tostring(filePath)) == string.lower(srtPath)
      or string.lower(itemName) == string.lower(targetName) then
    target = item
    break
  end
end

local status = "already_imported"
if target == nil then
  local imported = mediaPool:ImportMedia({srtPath}) or {}
  if #imported == 0 then
    emit_failure("import_failed")
    return
  end
  target = imported[1]
  status = "imported"
else
  if appendToTimeline and arg[6] ~= "1" then
    emit_failure("existing_media")
    return
  end
  if not target:ReplaceClip(srtPath) and appendToTimeline then
    emit_failure("existing_media")
    return
  end
end

mediaPool:SetSelectedClip(target)
resolve:OpenPage("edit")
local timelineAppended = false
local addedSubtitleItems = 0
local targetTrackIndex = nil
if appendToTimeline then
  local appendResult = mediaPool:AppendToTimeline({target})
  if appendResult == nil or appendResult == false then
    emit_failure("append_failed")
    return
  end
  local afterSnapshot = snapshot_subtitle_tracks()
  addedSubtitleItems = afterSnapshot.total - beforeSnapshot.total
  for trackIndex = 1, afterSnapshot.track_count do
    local beforeCount = beforeSnapshot.counts[trackIndex] or 0
    local afterCount = afterSnapshot.counts[trackIndex] or 0
    if afterCount > beforeCount then
      targetTrackIndex = trackIndex
      break
    end
  end
  timelineAppended = addedSubtitleItems == tonumber(arg[3])
end
local mediaName = target:GetName() or ""
local trackCount = timeline:GetTrackCount("subtitle") or 0
print(
  'CODEX_RESOLVE_JSON:{"success":true,"status":"' .. escape_json(status) ..
  '","project":"' .. escape_json(project:GetName()) ..
  '","timeline":"' .. escape_json(timeline:GetName()) ..
  '","media_name":"' .. escape_json(mediaName) ..
  '","subtitle_tracks":' .. tostring(trackCount) ..
  ',"timeline_appended":' .. tostring(timelineAppended) ..
  ',"added_subtitle_items":' .. tostring(addedSubtitleItems) ..
  ',"target_track_index":' .. (targetTrackIndex and tostring(targetTrackIndex) or 'null') .. '}'
)
'''
