字幕生成器 试用说明

请先解压整个压缩包，不要直接在压缩包里运行 exe。

启动方式：
1. 打开「字幕生成器」文件夹
2. 双击「字幕生成器.exe」

基本流程：
1. 选择稿件文件，支持 txt / md / docx
2. 选择配音文件，支持 mp3 / wav / m4a
3. 输出位置默认是 output/output.srt，也可以自己选择
4. 保持默认设置
5. 点击「开始生成」
6. 完成后把 output.srt 导入 DaVinci Resolve

默认推荐设置：
- 模式：debug
- ASR模型：small
- 字幕长度：16
- 高级选项保持默认即可

首次运行提示：
- 第一次使用 ASR 模型时可能会自动下载模型，时间会比较久。
- CPU 识别会慢，长音频请耐心等待。
- 如果有 NVIDIA 显卡，可以在高级选项里选择 cuda + float16。

如果识别音频失败：
请安装 FFmpeg，并确认命令行里可以运行：
ffmpeg -version

如果生成失败：
请把这些内容发回给开发者：
- debug/error.log
- diagnose_report.html
- report.html
- 你使用的稿件格式和音频格式

注意：
字幕正文来自稿件，ASR 只提供时间轴。
