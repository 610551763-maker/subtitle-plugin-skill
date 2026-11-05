# script_forced_aligner

本项目是“稿件强制对齐字幕工具”的 Python 项目骨架。当前已经实现到第八阶段。

第一阶段已经实现：

- 项目结构
- `main.py` 命令行参数
- `txt` / `docx` 稿件读取
- `terms.yaml` 读取
- 文案清洗，自动删除 `【Part】` 等板子行
- 术语保护，避免拆坏 `DJI`、`HarmonyOS`、`OpenAI`、`GPT-4`、`Web2.0`
- tokenizer
- 基础字幕拆句
- debug 中间文件输出

第二阶段新增：

- 接入 `faster-whisper`，生成带 `word_timestamps` 的 ASR 结果
- 接入 `whisperx`，`accurate` 模式优先尝试 WhisperX 转写和 word alignment
- 输出顶层 `asr_raw.json`
- debug 目录同步输出 `asr_raw.json` 和 `asr_normalized.txt`
- 明确保证 ASR 文本只作为时间轴输入，不作为字幕正文

第三阶段新增：

- `forced_aligner.py` 实现原稿 tokens 与 ASR timing tokens 的动态规划单调对齐
- ASR 中文多字 word 会拆成逐字 token，并按 word 时间均分
- 术语 alias 会合并归一化，例如 `D J I` / `open ai` 对齐到 `DJI` / `OpenAI`
- `char_timeline.py` 生成逐字/逐词时间轴 `char_timeline.json`
- 未匹配 token 会在前后锚点间按 `duration_weight` 插值，并标记 `source=interpolated`
- 字幕 `start/end` 从 `char_timeline` 的首尾可发音 token 派生

第四阶段新增：

- 根据 `char_timeline` 和原稿拆句结果生成 `output.srt`
- SRT 写入前会过滤无时间字幕，并重新生成连续编号
- SRT 写入前会再次检查和裁剪时间重叠
- `report.html` 输出总览、字幕表、重叠检查、文本来源声明
- 每条字幕都标记 `text_source=source_script`

第五阶段新增：

- 优先接入真实 `faster-whisper` ASR
- `faster-whisper` 强制开启 `word_timestamps=True`
- 统一输出 `segments` 和 `words` 两层 word timestamps
- 如果 ASR 没有返回 word timestamps，会报错：`当前 ASR 没有返回 word_timestamps，无法进行逐字/逐词对齐。`
- debug 模式新增 `debug/asr_words.json`

第六阶段新增：

- 优化中文逐字时间轴
- `faster-whisper` 返回连续中文 word 时，会按单字拆分并均分该 word 的时间
- 例如 `腾讯真正的转折` 会扩展为 `腾/讯/真/正/的/转/折`，每个字都有自己的 `start/end`
- 中文拆字 token 标记为 `source=asr_char_split`
- `DJI`、`HarmonyOS`、`OpenAI`、`GPT-4`、`Web2.0` 等术语在中英混合 ASR word 中会尽量保持完整
- `char_timeline.json` 中每个原稿 token 都标记 `text_source=source_script`
- debug 模式新增 `debug/asr_words_raw.json` 和 `debug/asr_words_expanded.json`

第七阶段新增：

- 长音频防漂移：不再只做整段全局对齐
- 自动寻找锚点，并以锚点为边界做局部 Needleman-Wunsch 对齐
- 锚点优先使用术语、连续中文匹配、年份数字、英文品牌词和高置信 ASR word
- 支持手动锚点文件 `anchors.yaml`
- debug 模式新增 `anchors_auto.json`、`anchors_manual.json`、`alignment_blocks.json`、`alignment_score.json`
- report 增加锚点数量、手动锚点数量、锚点间隔警告和漂移风险块

第八阶段新增：

- 新增 `--diagnose` 一键诊断模式
- 输出 `diagnose_report.json` 和 `diagnose_report.html`
- 自动检查 ASR word timestamps、timeline 覆盖率、插值比例、字幕重叠、SRT 正文来源、术语保护和漂移风险
- 控制台输出 `PASS` / `WARNING` / `FAIL`

GUI 新增：

- `python main.py --gui` 打开图形界面
- 可以拖入稿件和配音文件，也可以点击按钮选择文件
- 拖拽功能依赖 `tkinterdnd2`；如果拖拽不可用，可以直接点击按钮选择文件
- GUI 调用同一套 `run_pipeline` 主流程，不改变字幕逻辑

## 安装

```bash
pip install -r requirements.txt
```

安装真实 ASR 依赖：

```bash
pip install faster-whisper
```

如果需要拖拽文件到 GUI：

```bash
pip install tkinterdnd2
```

`faster-whisper` 读取 `mp3/wav/m4a` 需要 FFmpeg。安装方式：

- Windows：下载 FFmpeg build，并把 `ffmpeg.exe` 所在目录加入 `PATH`
- macOS：`brew install ffmpeg`
- Ubuntu/Debian：`sudo apt-get install ffmpeg`

推荐参数：

```bash
# CPU，兼容性优先
python main.py --script examples/script.txt --audio examples/voice.mp3 --output output.srt --mode debug --asr-engine faster-whisper --model-size medium --language zh --device cpu --compute-type int8

# NVIDIA 显卡
python main.py --script examples/script.txt --audio examples/voice.mp3 --output output.srt --mode debug --asr-engine faster-whisper --model-size large-v3 --language zh --device cuda --compute-type float16
```

`whisperx` 在不同系统上安装比较复杂，后续仍保留接口；当前优先保证 `faster-whisper` 跑通。

如果 ASR 成功返回 word timestamps，第三阶段会生成带真实时间的 `char_timeline.json`。如果 ASR 失败或没有 word timestamps，`char_timeline.json` 会保留未对齐状态，不会使用“音频总时长 + 字数比例”伪造时间。

注意：`faster-whisper` 的中文 `word_timestamps` 不一定是逐字级，它可能把一整段连续中文作为一个 word 返回。本工具会把连续中文 word 拆成单字时间，先按该 word 的总时长均分，用于更接近剪映“文案匹配字幕”的效果。

## 使用

```bash
python main.py --script examples/script.txt --audio voice.mp3 --output output.srt
```

GUI 使用：

```bash
python main.py --gui
```

打开弹窗后：

1. 拖入稿件 `txt/docx`，或点击按钮选择文件
2. 拖入配音 `mp3/wav/m4a`，或点击按钮选择文件
3. 选择输出位置
4. 点击开始生成
5. 生成 `output.srt` 后拖入 DaVinci Resolve

如果拖拽功能不可用，说明 `tkinterdnd2` 未安装或当前系统不支持拖拽；直接点击按钮选择文件即可。

完整参数示例：

```bash
python main.py \
  --script script.txt \
  --audio voice.mp3 \
  --output output.srt \
  --terms config/terms.yaml \
  --anchors config/anchors.yaml \
  --report report.html \
  --char-json char_timeline.json \
  --asr-json asr_raw.json \
  --mode debug \
  --language zh \
  --asr-engine faster-whisper \
  --model-size medium \
  --device cpu \
  --compute-type int8 \
  --max-chars 22 \
  --min-chars 4 \
  --offset 0
```

ASR 引擎可以手动指定：

```bash
python main.py --script script.txt --audio voice.mp3 --output output.srt --asr-engine faster-whisper
python main.py --script script.txt --audio voice.mp3 --output output.srt --mode accurate --asr-engine whisperx
```

真实运行命令：

```bash
python main.py --script examples/script.txt --audio examples/voice.mp3 --output output.srt --mode debug --asr-engine faster-whisper --model-size medium --language zh
```

诊断运行命令：

```bash
python main.py --script examples/script.txt --audio examples/voice.mp3 --output output.srt --mode debug --diagnose --asr-engine faster-whisper --model-size medium --language zh
```

真实测试流程：

1. 先运行诊断：

```bash
python main.py --script xxx.txt --audio xxx.mp3 --output output.srt --mode debug --diagnose
```

2. 先看 `diagnose_report.html`，确认结论是 `PASS` 或只有可接受的 `WARNING`。

3. 如果出现 `anchor_gap_warning` 或 `possible_drift`，打开 `config/anchors.yaml` 添加手动锚点。

4. 重新运行同一条命令，并再次查看 `diagnose_report.html`。

长视频如果出现 3 分钟后逐渐漂移，可以在 `config/anchors.yaml` 里添加手动锚点：

```yaml
anchors:
  - text: "腾讯真正的转折开始了"
    time: "00:01:23,000"
  - text: "移动互联网的入口被重新定义"
    time: "00:03:45,000"
```

然后运行：

```bash
python main.py --script examples/script.txt --audio examples/voice.mp3 --output output.srt --mode debug --asr-engine faster-whisper --model-size medium --language zh --anchors config/anchors.yaml
```

`asr_raw.json` 的核心结构：

```json
{
  "status": "ok",
  "engine": "faster-whisper",
  "used_for_subtitle_text": false,
  "segments": [],
  "words": [
    {
      "word": "示例",
      "start": 0.52,
      "end": 0.82,
      "probability": 0.91
    }
  ]
}
```

## Debug 输出

运行后会生成：

```text
debug/
  cleaned_script.txt
  subtitle_segments.json
  asr_raw.json
  asr_words.json
  asr_words_raw.json
  asr_words_expanded.json
  asr_normalized.txt
  anchors_auto.json
  anchors_manual.json
  alignment_blocks.json
  alignment_score.json
  script_tokens.json
  aligned_tokens.json
  char_timeline.json
  output.srt
  report.html
  terms_loaded.json
```

当前 `char_timeline.json` 会包含所有原稿 token。ASR 成功时，可发音 token 会带有 `start` / `end`；ASR 未匹配但处在锚点之间的 token 会标记为 `interpolated`。`output.srt` 的字幕正文来自清洗后的原稿拆句结果，ASR 文本只负责提供时间轴。

## ASR word_timestamps 排查

如果出现 `asr_words 为空` 或 `ASR 没有返回 word_timestamps`，建议按下面顺序排查：

1. 把模型从 `small` 改成 `medium`
2. 确认音频文件能正常播放
3. 尝试把 `mp3` 转成 `wav`
4. 检查 `faster-whisper` 和 FFmpeg 是否安装正确

推荐排查命令：

```bash
python main.py --script script.txt --audio voice.wav --output output.srt --mode debug --diagnose --asr-engine faster-whisper --model-size medium --device cpu --compute-type int8 --language zh
```

临时兜底命令：

```bash
python main.py --script script.txt --audio voice.wav --output output.srt --mode debug --diagnose --asr-engine faster-whisper --model-size medium --device cpu --compute-type int8 --language zh --allow-segment-fallback
```

`--allow-segment-fallback` 只在 `word_timestamps` 为空时用 segment 的 start/end 临时拆字生成时间轴，report/diagnose 会标记 `segment_fallback_used`。这不是精准 word_timestamps，只适合临时检查流程，不等于剪映级精准匹配。

## GUI 使用说明

```bash
python main.py --gui
```

打开弹窗后：

1. 选择稿件文件，支持 `txt` / `md` / `docx`
2. 选择配音文件，支持 `mp3` / `wav` / `m4a`
3. 选择输出位置，默认是项目目录下的 `output.srt`
4. 保持默认设置：`debug`、`small`、`cpu`、`int8`、最大字幕长度 `16`
5. 点击「开始生成」
6. 生成完成后点击「打开输出文件夹」，把 SRT 拖入 DaVinci Resolve

如果拖拽功能不可用，可以直接点击「选择」按钮选择文件。

高级界面启动方式：

```bash
python main.py --gui-qt
```

Qt 高级界面依赖 `PySide6`，提供更现代的浅色玻璃拟态界面、鼠标跟随光晕、chip 参数选择和更清晰的运行状态面板。旧版 tkinter 界面仍可通过 `python main.py --gui` 打开。
