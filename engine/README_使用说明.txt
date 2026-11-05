字幕生成器 使用说明

一、如何启动

双击：

字幕生成器.exe

打开后会进入图形界面，不需要手动输入命令。


二、基本使用步骤

1. 选择稿件文件，支持 txt / md / docx
2. 选择配音文件，支持 mp3 / wav / m4a
3. 选择输出位置，默认是 output/output.srt
4. 保持默认设置
5. 点击「开始生成」
6. 生成完成后，把 output.srt 拖入 DaVinci Resolve


三、推荐默认设置

模式：debug
ASR模型：small
设备：cpu
精度：int8
最大字幕长度：16
诊断：开启
清理标题：开启
segment 兜底：关闭


四、如果速度慢

- CPU 跑 ASR 会比较慢，这是正常现象。
- 可以先使用 small 模型测试流程。
- 如果有 NVIDIA 显卡，可以在高级选项里选择 cuda + float16。
- 第一次运行 ASR 时，faster-whisper 可能会下载模型，时间会比较久。


五、如果音频无法识别

请检查 FFmpeg 是否安装。

推荐在命令行运行：

ffmpeg -version

如果提示找不到 ffmpeg，请安装 FFmpeg，并把 FFmpeg 的 bin 目录加入系统 PATH。


六、如果生成失败

请查看这些文件或目录：

debug/
logs/
diagnose_report.html
report.html

常见原因：

- ASR 没有返回 word_timestamps
- 稿件和配音内容不一致
- 音频文件无法正常播放
- FFmpeg 没有安装
- 配音太长但缺少锚点


七、如果字幕不准

- 检查稿件和配音是否一致。
- 检查稿件里是否有 Part 标题、栏目说明、画面说明。
- 检查专业名词是否需要加入 config/terms.yaml。
- 长音频如果出现后段漂移，可以在 config/anchors.yaml 添加手动锚点。


八、DaVinci Resolve 导入方法

自动导入：

1. 先打开 DaVinci Resolve、目标项目和目标时间线
2. 展开字幕生成器的「高级选项」
3. 开启「导入达芬奇」
4. 生成结果只有诊断为 PASS 时才会导入
5. 字幕会进入当前媒体池并被选中，再拖到字幕轨即可

说明：Resolve 官方脚本接口目前不能把外部 SRT 自动追加到字幕轨，
因此插件不会修改或覆盖现有字幕轨。

方法一：
直接把 output.srt 拖入媒体池。

方法二：
使用「文件 / 导入 / 字幕」导入 SRT。


九、重要原则

字幕正文来自原稿。
ASR 只负责提供时间轴。
最终字幕时间来自 char_timeline。
