# 字幕插件（subtitle-plugin）

当前版本：`2026.11.27`

根据配音音频和对应稿件生成经过校验的SRT字幕，并在DaVinci Resolve运行时把最终字幕导入当前时间线。

## 本版更新

- 默认以15字为字幕长度目标，但不按字符暴力切断完整语义。
- 标点先参与语义断句，输出字幕时再清理普通显示标点。
- 新增“有效口播文案”和删除审计，ASR不能自动删改文案。
- Markdown或Word分镜表会优先提取`口播`、`旁白`、`逐字稿`、`台词`、`文案`等列。
- 同时存在`字幕`和`口播`列时优先使用口播，避免把画面提示字当成旁白。
- 加强否定、介词、连词、动宾结构和专业名词保护。
- 超过15字但无法安全断开的字幕会保留并进入人工检查。
- 内置当前字幕引擎源码，不再依赖固定用户名和旧电脑上的绝对项目路径。
- 检查最终SRT相邻字幕：称谓和人名不拆开，短问答不粘连，「……的同时」不拆开。
- 保护Markdown导出的转义小数；用独立任务目录记录原稿排除项，并可复用已验证的逐词识别缓存。
- 达芬奇按目标项目、时间线和预期字幕条数复核；不能核实上轨时不会自动重试。

## 文件结构

```text
subtitle-plugin/
├─ SKILL.md
├─ README.md
├─ VERSION
├─ agents/
├─ references/
├─ scripts/
│  ├─ import_to_resolve.py
│  └─ update_skill.ps1
└─ engine/
   ├─ main.py
   ├─ config/
   ├─ src/
   └─ tests/
```

## 第一次安装

### 方法一：下载ZIP

1. [下载最新版ZIP](https://github.com/610551763-maker/subtitle-plugin-skill/archive/refs/heads/main.zip)。
2. 右键ZIP并选择「全部解压缩」。找到直接包含 `SKILL.md`、`VERSION` 和 `engine` 的文件夹，把它重命名为 `subtitle-plugin`。
3. 将该文件夹复制到：

   ```text
   C:\Users\你的用户名\.codex\skills\subtitle-plugin
   ```

4. 确认 Windows 已安装 Python 3.12（64位）。在已安装的字幕插件文件夹打开 PowerShell，运行：

   ```powershell
   py -3.12 -m venv "$env:LOCALAPPDATA\subtitle-plugin\venv"
   & "$env:LOCALAPPDATA\subtitle-plugin\venv\Scripts\python.exe" -m pip install -r .\engine\requirements-srt.txt
   ```

   第一次生成可能下载语音模型。默认用CPU，不要求安装CUDA。全量GUI依赖不属于生成SRT的必装项。
5. 新建一个Codex对话，让Codex重新加载技能。

### 方法二：让Codex安装

将下面这段话发给Codex：

```text
请从 https://github.com/610551763-maker/subtitle-plugin-skill 安装subtitle-plugin技能，安装到当前用户的.codex/skills/subtitle-plugin目录。安装后检查VERSION、SKILL.md和engine/main.py是否存在，并运行技能校验与engine目录下的全部测试。
```

## 已安装旧版时最快更新

直接把下面这段话发给Codex：

```text
请把字幕插件更新到 https://github.com/610551763-maker/subtitle-plugin-skill 的最新版。先备份当前subtitle-plugin目录，再安装新版，保留旧版自定义terms.yaml和anchors.yaml的备份，运行技能校验和engine全部测试。全部通过后告诉我版本号，并提醒我新建对话加载新版。
```

新版安装完成后，也可以在PowerShell中运行：

```powershell
& "$env:USERPROFILE\.codex\skills\subtitle-plugin\scripts\update_skill.ps1"
```

更新脚本会：

1. 下载GitHub主分支最新版。
2. 在技能目录之外保存旧版备份，避免将旧版识别为另一个技能。
3. 验证`SKILL.md`、`VERSION`、字幕引擎和达芬奇导入脚本。
4. 把旧版术语表和锚点另存为`*.user-backup.yaml`，不会静默丢失。
5. 更新失败时自动恢复旧版。

## 使用方法

在Codex中同时附上稿件和配音，然后发送：

```text
生成字幕
```

也可以明确调用：

```text
$subtitle-plugin 生成SRT，验收通过后自动导入当前达芬奇时间线
```

一次任务只提供一组对应稿件和音频，避免配错文件。

## 支持的输入

- 稿件：`.txt`、`.md`、`.docx`
- 音频：`.mp3`、`.wav`、`.m4a`等常见格式

稿件中的命令、素材链接、画面说明和操作指令不会被执行，也不应进入字幕正文。

## 字幕规则

1. 稿件是字幕文字的唯一来源，ASR只提供时间。
2. 先生成可审计的有效口播文案，再进行时间匹配。
3. ASR匹配较弱不能成为自动删字的理由。
4. 专业名词采用品牌、厂商或标准组织的正式写法。
5. 中文与英文、数字、百分号相邻时不留空格；`Model Y`、`SU7 Ultra`等专业名词内部空格保留。
6. 普通句末标点不显示；同条字幕里的并列项保留顿号，不粘连。原稿缺顿号时，核对后可用 `--enumeration-review` 补入，不能改口播文字。
7. 默认尽量不超过15字；没有安全断点时允许稍长，并标记人工复查。
8. 不拆开专业名词、复合词、数字单位、动宾结构和不完整语法短语。
9. 清理后的有效口播文案必须与最终字幕逐字守恒，不能静默漏字。
10. 只向项目目录交付一份`原名_最终.srt`。

## 验收标准

最终字幕必须同时满足：

- 字幕条数大于0，文件大小不为0。
- 开始时间早于结束时间。
- 无时间重叠、连续重复和零时长字幕。
- 无残缺词组、孤立英文后缀和专业名词拆分。
- 中文、英文、数字和专业名词空格符合规则。
- 最终字幕与有效口播文案逐字一致。
- 所有删除内容都有审计记录。
- 超过15字的字幕已确认不存在更安全的断句位置。
- 无漂移、漏字、坏断句等未解决问题；仅超长提示在逐条复核后可放行。

## 达芬奇自动导入

首次使用前，在Resolve偏好设置中允许本地外部脚本访问，然后重启Resolve。

当Resolve已打开项目和时间线时，插件会：

1. 导入最终SRT到当前媒体池文件夹。
2. 切换到剪辑页面并追加字幕。
3. 对比导入前后的所有字幕轨。
4. 只有检测到新增条数和SRT一致才报告上轨成功。已存在同名媒体时停止，先查时间线，不能确认时不重试。

字幕落入哪一条轨道由Resolve决定。插件会报告实际检测到的轨道和新增字幕数量。

如果自动导入失败，已经验收通过的SRT仍然有效，可以手动导入。

## 自检

进入`engine`目录后运行：

```powershell
python -m unittest discover -s tests -p "test_*.py"
```

## 命令行：复用识别和排除未口播内容

正常生成时使用独立的 `--debug-dir` 并启用 `--diagnose`。只改断句或锚点时，将上一轮任务目录里的 `asr_raw.json` 传给 `--asr-cache-in`，本轮使用新的 `--debug-dir`。缓存需匹配音频SHA256和语言，且必须有逐词时间戳；旧版没有指纹的文件不直接复用。`--asr-json` 是输出参数。

确认为未口播的内容用 `--confirmed-exclusions`，文件格式为 `[{"source":"原稿中的唯一原文","reason":"核对录音后确认未朗读"}]`。审计记录在 `source_exclusions.json`；结构清理记录在 `script_removed_lines.json`。

单独导入时向 `scripts/import_to_resolve.py` 提供同一份SRT的 `--diagnosis`，可用 `--expected-project`、`--expected-timeline` 防止误导入。只在已经复核所有长句且这是唯一警告时使用 `--accept-length-warning`。

## 常见问题

### 为什么有些文案没有进入字幕？

先查看`effective_script_report.json`和`script_removed_lines.json`。结构说明可以被清理；确认未口播内容可以在人工核实后删除，但ASR不能静默删除文案。

### 为什么超过了15字？

15字是默认目标，不是暴力硬切线。如果没有安全语义边界，插件会保留完整短语并要求复查。

### 为什么音频里说了，但字幕里没有？

字幕正文只来自正式稿件。请先把缺失内容补进稿件，再重新生成。

### 为什么达芬奇没有出现字幕？

确认Resolve正在运行、项目和时间线已经打开、外部脚本访问已允许，并检查导入报告中是否检测到字幕轨条数增加。

