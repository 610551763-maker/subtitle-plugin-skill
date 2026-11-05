from __future__ import annotations

import os
import subprocess
import sys
import threading
import traceback
from pathlib import Path
from tkinter import BooleanVar, StringVar, Text, Tk, filedialog, messagebox, ttk
import tkinter as tk

try:
    from tkinterdnd2 import DND_FILES, TkinterDnD

    DND_AVAILABLE = True
except ImportError:
    DND_FILES = None
    TkinterDnD = None
    DND_AVAILABLE = False

from main import run_pipeline
from src.utils import ensure_dir, write_text


PROJECT_DIR = Path(__file__).resolve().parent
BG = "#F6F6F2"
CARD = "#FFFFFF"
CARD_ALT = "#F9F9F7"
TEXT = "#222222"
MUTED = "#6F6F68"
BORDER = "#E7E7DF"
PRIMARY = "#222222"
SECONDARY = "#ECECE6"


def launch_gui() -> None:
    app = SubtitleGeneratorApp()
    app.run()


class SubtitleGeneratorApp:
    def __init__(self) -> None:
        root_class = TkinterDnD.Tk if DND_AVAILABLE else Tk
        self.root = root_class()
        self.root.title("文案匹配字幕生成器")
        self.root.geometry("960x720")
        self.root.minsize(900, 680)
        self.root.configure(bg=BG)

        self.script_path = StringVar()
        self.audio_path = StringVar()
        self.output_path = StringVar(value=str((PROJECT_DIR / "output.srt").resolve()))
        self.mode = StringVar(value="debug")
        self.model_size = StringVar(value="small")
        self.device = StringVar(value="cpu")
        self.compute_type = StringVar(value="int8")
        self.max_chars = StringVar(value="15")
        self.diagnose = BooleanVar(value=True)
        self.allow_segment_fallback = BooleanVar(value=False)
        self.script_preprocess = BooleanVar(value=True)

        self.is_running = False
        self.file_buttons: list[tk.Widget] = []
        self.result_widgets: list[tk.Widget] = []
        self.last_result: dict[str, object] | None = None
        self.last_error: str | None = None

        self.configure_styles()
        self.build_ui()
        self.bind_path_watchers()
        self.update_file_infos()
        self.refresh_start_state()

    def run(self) -> None:
        self.root.mainloop()

    def configure_styles(self) -> None:
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure("TCombobox", fieldbackground=CARD_ALT, background=CARD_ALT, padding=5)
        style.configure("Clean.TCheckbutton", background=CARD, foreground=TEXT, font=("Microsoft YaHei UI", 9))

    def build_ui(self) -> None:
        shell = tk.Frame(self.root, bg=BG)
        shell.pack(fill="both", expand=True, padx=28, pady=22)
        shell.columnconfigure(0, weight=1)
        shell.rowconfigure(4, weight=1)

        self.build_header(shell)
        self.build_file_card(shell)
        self.build_settings_card(shell)
        self.build_action_buttons(shell)
        self.build_log_card(shell)
        self.build_result_card(shell)

    def build_header(self, parent: tk.Frame) -> None:
        header = tk.Frame(parent, bg=BG)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 16))
        header.columnconfigure(0, weight=1)

        title_box = tk.Frame(header, bg=BG)
        title_box.grid(row=0, column=0, sticky="w")
        tk.Label(
            title_box,
            text="文案匹配字幕生成器",
            bg=BG,
            fg=TEXT,
            font=("Microsoft YaHei UI", 22, "bold"),
        ).pack(anchor="w")
        tk.Label(
            title_box,
            text="原稿文案 + 配音音频 → DaVinci 可用 SRT",
            bg=BG,
            fg=MUTED,
            font=("Microsoft YaHei UI", 10),
        ).pack(anchor="w", pady=(4, 0))

        self.status_label = tk.Label(
            header,
            text="Ready",
            bg="#E7E7E0",
            fg="#555550",
            font=("Microsoft YaHei UI", 10, "bold"),
            padx=16,
            pady=6,
        )
        self.status_label.grid(row=0, column=1, sticky="e")

    def build_file_card(self, parent: tk.Frame) -> None:
        card = self.card(parent, "1. 选择文件")
        card.grid(row=1, column=0, sticky="ew", pady=(0, 12))
        card.columnconfigure(1, weight=1)

        self.script_info = StringVar(value="未选择")
        self.audio_info = StringVar(value="未选择")
        self.output_info = StringVar(value="默认 output.srt")

        self.file_row(
            card,
            row=1,
            label="稿件文件",
            hint="支持 txt / md / docx",
            variable=self.script_path,
            info_var=self.script_info,
            button_text="选择",
            command=lambda: self.choose_file(self.script_path, [("Script", "*.txt *.md *.docx"), ("All files", "*.*")]),
        )
        self.file_row(
            card,
            row=2,
            label="配音文件",
            hint="支持 mp3 / wav / m4a",
            variable=self.audio_path,
            info_var=self.audio_info,
            button_text="选择",
            command=lambda: self.choose_file(self.audio_path, [("Audio", "*.mp3 *.wav *.m4a"), ("All files", "*.*")]),
        )
        self.file_row(
            card,
            row=3,
            label="输出位置",
            hint="默认 output.srt",
            variable=self.output_path,
            info_var=self.output_info,
            button_text="保存到",
            command=self.choose_output,
            enable_drop=False,
        )

        tip = "支持拖拽文件到输入框" if DND_AVAILABLE else "拖拽不可用，可点击选择文件"
        tk.Label(card, text=tip, bg=CARD, fg=MUTED, font=("Microsoft YaHei UI", 9)).grid(
            row=4, column=0, columnspan=3, sticky="w", pady=(8, 0)
        )

    def file_row(
        self,
        parent: tk.Frame,
        *,
        row: int,
        label: str,
        hint: str,
        variable: StringVar,
        info_var: StringVar,
        button_text: str,
        command,
        enable_drop: bool = True,
    ) -> None:
        text_box = tk.Frame(parent, bg=CARD)
        text_box.grid(row=row, column=0, sticky="w", pady=8, padx=(0, 14))
        tk.Label(text_box, text=label, bg=CARD, fg=TEXT, font=("Microsoft YaHei UI", 10, "bold")).pack(anchor="w")
        tk.Label(text_box, text=hint, bg=CARD, fg=MUTED, font=("Microsoft YaHei UI", 8)).pack(anchor="w", pady=(2, 0))

        entry = tk.Entry(
            parent,
            textvariable=variable,
            bg=CARD_ALT,
            fg=TEXT,
            relief="flat",
            insertbackground=TEXT,
            font=("Microsoft YaHei UI", 9),
        )
        entry.grid(row=row, column=1, sticky="ew", ipady=9, pady=8)
        if enable_drop:
            self.enable_drop(entry, variable)

        right = tk.Frame(parent, bg=CARD)
        right.grid(row=row, column=2, sticky="e", padx=(12, 0), pady=8)
        button = tk.Button(
            right,
            text=button_text,
            command=command,
            bg=SECONDARY,
            fg=TEXT,
            relief="flat",
            activebackground="#DFDFD8",
            padx=14,
            pady=7,
            font=("Microsoft YaHei UI", 9, "bold"),
            cursor="hand2",
        )
        button.pack(side="top", anchor="e")
        self.file_buttons.append(button)
        tk.Label(right, textvariable=info_var, bg=CARD, fg=MUTED, font=("Microsoft YaHei UI", 8)).pack(
            side="top", anchor="e", pady=(4, 0)
        )

    def build_settings_card(self, parent: tk.Frame) -> None:
        card = self.card(parent, "2. 生成设置")
        card.grid(row=2, column=0, sticky="ew", pady=(0, 12))
        for column in range(4):
            card.columnconfigure(column, weight=1)

        self.setting_combo(card, "模式", self.mode, ["debug", "normal"], 1, 0)
        self.setting_combo(card, "ASR 模型", self.model_size, ["small", "medium", "large-v3"], 1, 1)
        self.setting_combo(card, "设备", self.device, ["cpu", "cuda"], 1, 2)
        self.setting_combo(card, "精度", self.compute_type, ["int8", "float16", "float32"], 1, 3)
        self.setting_combo(card, "最大字幕长度", self.max_chars, ["12", "14", "15", "16", "18", "22"], 2, 0)

        self.check(card, "开启 diagnose", self.diagnose, 2, 1)
        self.check(card, "允许 segment 兜底", self.allow_segment_fallback, 2, 2)
        self.check(card, "自动清理标题和 Part", self.script_preprocess, 2, 3)

    def setting_combo(self, parent: tk.Frame, label: str, variable: StringVar, values: list[str], row: int, column: int) -> None:
        box = tk.Frame(parent, bg=CARD)
        box.grid(row=row, column=column, sticky="ew", padx=(0 if column == 0 else 10, 0), pady=8)
        tk.Label(box, text=label, bg=CARD, fg=MUTED, font=("Microsoft YaHei UI", 9)).pack(anchor="w")
        combo = ttk.Combobox(box, textvariable=variable, values=values, state="readonly", width=14)
        combo.pack(fill="x", pady=(5, 0), ipady=2)

    def check(self, parent: tk.Frame, text: str, variable: BooleanVar, row: int, column: int) -> None:
        box = tk.Frame(parent, bg=CARD)
        box.grid(row=row, column=column, sticky="w", padx=(0 if column == 0 else 10, 0), pady=8)
        ttk.Checkbutton(box, text=text, variable=variable, style="Clean.TCheckbutton").pack(anchor="w", pady=(21, 0))

    def build_action_buttons(self, parent: tk.Frame) -> None:
        actions = tk.Frame(parent, bg=BG)
        actions.grid(row=3, column=0, sticky="ew", pady=(0, 12))
        actions.columnconfigure(3, weight=1)

        self.start_button = tk.Button(
            actions,
            text="开始生成",
            command=self.start_generation,
            bg=PRIMARY,
            fg="#FFFFFF",
            relief="flat",
            activebackground="#3A3A3A",
            activeforeground="#FFFFFF",
            padx=32,
            pady=12,
            font=("Microsoft YaHei UI", 11, "bold"),
            cursor="hand2",
        )
        self.start_button.grid(row=0, column=0, sticky="w")
        self.reset_button = tk.Button(
            actions,
            text="重置",
            command=self.reset_state,
            bg=SECONDARY,
            fg=TEXT,
            relief="flat",
            padx=24,
            pady=12,
            font=("Microsoft YaHei UI", 10, "bold"),
            cursor="hand2",
        )
        self.reset_button.grid(row=0, column=1, padx=(10, 0))
        self.open_folder_button = tk.Button(
            actions,
            text="打开输出文件夹",
            command=self.open_output_folder,
            bg=SECONDARY,
            fg=TEXT,
            relief="flat",
            padx=20,
            pady=12,
            font=("Microsoft YaHei UI", 10, "bold"),
            cursor="hand2",
        )
        self.open_folder_button.grid(row=0, column=2, padx=(10, 0))

    def build_log_card(self, parent: tk.Frame) -> None:
        card = self.card(parent, "3. 运行状态")
        card.grid(row=4, column=0, sticky="nsew", pady=(0, 12))
        card.columnconfigure(0, weight=1)
        card.rowconfigure(2, weight=1)

        self.status_text = StringVar(value="当前状态：等待开始")
        tk.Label(card, textvariable=self.status_text, bg=CARD, fg=MUTED, font=("Microsoft YaHei UI", 10)).grid(
            row=1, column=0, sticky="w", pady=(0, 8)
        )

        log_frame = tk.Frame(card, bg=CARD_ALT, highlightbackground=BORDER, highlightthickness=1)
        log_frame.grid(row=2, column=0, sticky="nsew")
        log_frame.columnconfigure(0, weight=1)
        log_frame.rowconfigure(0, weight=1)
        self.log_box = Text(
            log_frame,
            height=11,
            wrap="word",
            bg=CARD_ALT,
            fg=TEXT,
            relief="flat",
            font=("Consolas", 9),
            padx=12,
            pady=10,
        )
        self.log_box.grid(row=0, column=0, sticky="nsew")
        scrollbar = ttk.Scrollbar(log_frame, command=self.log_box.yview)
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.log_box.configure(yscrollcommand=scrollbar.set)

    def build_result_card(self, parent: tk.Frame) -> None:
        self.result_card = tk.Frame(parent, bg=CARD, padx=18, pady=14, highlightbackground=BORDER, highlightthickness=1)
        self.result_card.grid(row=5, column=0, sticky="ew")
        self.result_card.columnconfigure(0, weight=1)
        self.show_result_placeholder()

    def card(self, parent: tk.Frame, title: str) -> tk.Frame:
        frame = tk.Frame(parent, bg=CARD, padx=18, pady=14, highlightbackground=BORDER, highlightthickness=1)
        tk.Label(frame, text=title, bg=CARD, fg=TEXT, font=("Microsoft YaHei UI", 12, "bold")).grid(
            row=0, column=0, columnspan=4, sticky="w", pady=(0, 10)
        )
        return frame

    def enable_drop(self, widget: tk.Entry, variable: StringVar) -> None:
        if not DND_AVAILABLE:
            return
        widget.drop_target_register(DND_FILES)
        widget.dnd_bind("<<Drop>>", lambda event: self.set_file_path(variable, clean_drop_path(event.data)))

    def choose_file(self, variable: StringVar, filetypes: list[tuple[str, str]]) -> None:
        path = filedialog.askopenfilename(filetypes=filetypes)
        if path:
            self.set_file_path(variable, path)

    def choose_output(self) -> None:
        path = filedialog.asksaveasfilename(
            defaultextension=".srt",
            filetypes=[("SRT", "*.srt"), ("All files", "*.*")],
            initialfile="output.srt",
        )
        if path:
            self.output_path.set(resolve_path(path))
            self.update_file_infos()
            self.refresh_start_state()

    def bind_path_watchers(self) -> None:
        for variable in (self.script_path, self.audio_path, self.output_path):
            variable.trace_add("write", lambda *_args: (self.update_file_infos(), self.refresh_start_state()))

    def set_file_path(self, variable: StringVar, value: str) -> None:
        variable.set(resolve_path(value))
        self.validate_selected_file(variable, show_errors=True)
        self.update_file_infos()
        self.refresh_start_state()

    def start_generation(self) -> None:
        if not self.validate_inputs(show_errors=True):
            return
        self.clear_result_card()
        self.show_result_placeholder("运行中，结果会显示在这里。")
        self.log_box.delete("1.0", "end")
        self.log_file_summary()
        self.set_running(True)
        self.set_status("Running", "正在读取稿件")
        self.append_log("[开始] 已提交生成任务")
        threading.Thread(target=self.run_pipeline_thread, daemon=True).start()

    def run_pipeline_thread(self) -> None:
        try:
            script_path = resolve_path(self.script_path.get())
            audio_path = resolve_path(self.audio_path.get())
            output_path = resolve_path(self.output_path.get())
            result = run_pipeline(
                script_path=script_path,
                audio_path=audio_path,
                output_path=output_path,
                mode="debug" if self.mode.get() == "debug" else "fallback",
                diagnose=self.diagnose.get(),
                asr_engine="faster-whisper",
                model_size=self.model_size.get(),
                device=self.device.get(),
                compute_type=self.compute_type.get(),
                language="zh",
                allow_segment_fallback=self.allow_segment_fallback.get(),
                script_preprocess=self.script_preprocess.get(),
                max_chars=int(self.max_chars.get()),
                log=self.thread_log,
            )
            self.root.after(0, lambda: self.generation_done(result))
        except Exception as exc:
            error_text = traceback.format_exc()
            ensure_dir(PROJECT_DIR / "debug")
            write_text(PROJECT_DIR / "debug" / "error.log", error_text)
            self.root.after(0, lambda: self.generation_failed(exc))

    def generation_done(self, result: dict[str, object]) -> None:
        self.last_result = result
        self.set_running(False)

        output_path = Path(str(result.get("output_path", ""))).expanduser().resolve()
        output_exists = output_path.exists()
        output_size = int(result.get("output_size") or (output_path.stat().st_size if output_exists else 0))
        subtitle_count = int(result.get("srt_subtitle_count") or 0)
        diagnose_report = result.get("diagnose_report") or {}
        diagnose_status = diagnose_status_from_report(diagnose_report)
        fail_reasons = diagnose_reasons(diagnose_report, "fail_reasons")
        warning_reasons = diagnose_reasons(diagnose_report, "warning_reasons")
        asr_raw = result.get("asr_raw") or {}
        fallback_used = isinstance(asr_raw, dict) and bool(asr_raw.get("segment_fallback_used"))

        if isinstance(diagnose_report, dict):
            self.log_diagnose_summary(diagnose_report, output_size, subtitle_count, diagnose_status, fail_reasons, warning_reasons)

        if not output_exists:
            self.generation_failed(RuntimeError("输出文件不存在，生成失败，请查看 debug/error.log"))
            return
        if output_size == 0:
            self.generation_failed(RuntimeError("output.srt 是空文件，生成失败"))
            return
        if subtitle_count <= 0:
            self.generation_failed(RuntimeError("没有生成任何字幕，请检查 ASR word_timestamps 和 char_timeline"))
            return

        if diagnose_status == "FAIL":
            self.set_status("Failed", "诊断未通过")
            self.show_result(
                success=False,
                title="生成结果不可用",
                lines=[
                    f"SRT：{output_path}",
                    f"字幕条数：{subtitle_count}",
                    f"文件大小：{format_size(output_size)}",
                    f"诊断状态：{diagnose_status}",
                    f"失败原因：{', '.join(fail_reasons) if fail_reasons else '未提供具体原因'}",
                ],
            )
            self.append_log("[诊断] FAIL：SRT 已生成，但不建议直接使用")
            messagebox.showwarning(
                "诊断未通过",
                "SRT 已生成，但诊断未通过，不建议直接使用。\n\n"
                f"SRT：{output_path}\n"
                f"文件大小：{format_size(output_size)}\n"
                f"字幕条数：{subtitle_count}\n"
                f"FAIL 原因：{', '.join(fail_reasons) if fail_reasons else '未提供具体原因'}",
            )
            return

        self.set_status("Done", "完成")
        lines = [
            f"SRT：{output_path}",
            f"字幕条数：{subtitle_count}",
            f"文件大小：{format_size(output_size)}",
            f"诊断状态：{diagnose_status}",
        ]
        if warning_reasons:
            lines.append(f"WARNING：{', '.join(warning_reasons)}")
        if fallback_used:
            lines.append("当前使用 segment 兜底时间，不是精准 word_timestamps")
            self.append_log("[提示] 当前使用 segment 兜底时间，不是精准 word_timestamps")
        self.show_result(True, "生成完成", lines)
        self.append_log(f"[诊断] {diagnose_status}")
        messagebox.showinfo(
            "生成完成",
            f"生成完成：\n{output_path}\n\n"
            f"字幕条数：{subtitle_count}\n"
            f"文件大小：{format_size(output_size)}\n"
            f"诊断状态：{diagnose_status}",
        )

    def generation_failed(self, exc: Exception) -> None:
        self.set_running(False)
        self.last_error = str(exc)
        self.set_status("Failed", "失败")
        message = self.friendly_error(str(exc))
        self.append_log(f"[失败] {message}")
        self.show_result(False, "生成失败", [f"失败原因：{message}", "详细错误：debug/error.log"])
        messagebox.showerror("生成失败", f"{message}\n\n详细错误已写入 debug/error.log")

    def reset_state(self) -> None:
        self.log_box.delete("1.0", "end")
        self.last_error = None
        self.last_result = None
        self.set_status("Ready", "等待开始")
        self.set_running(False)
        self.show_result_placeholder()
        self.update_file_infos()
        self.refresh_start_state()

    def set_running(self, running: bool) -> None:
        self.is_running = running
        state = "disabled" if running else "normal"
        for button in self.file_buttons:
            button.configure(state=state)
        self.reset_button.configure(state=state)
        self.open_folder_button.configure(state="normal")
        self.refresh_start_state()

    def set_status(self, status: str, detail: str) -> None:
        colors = {
            "Ready": ("#E7E7E0", "#555550"),
            "Running": ("#DDEEFF", "#24527A"),
            "Done": ("#DDF2E3", "#28603A"),
            "Failed": ("#F8DEDE", "#8A2D2D"),
        }
        bg, fg = colors.get(status, colors["Ready"])
        self.status_label.configure(text=status, bg=bg, fg=fg)
        self.status_text.set(f"当前状态：{detail}")

    def refresh_start_state(self) -> None:
        if not hasattr(self, "start_button"):
            return
        if self.is_running:
            self.start_button.configure(state="disabled", bg="#888888")
            return
        valid = self.validate_inputs(show_errors=False)
        self.start_button.configure(state="normal" if valid else "disabled", bg=PRIMARY if valid else "#A9A9A2")

    def validate_inputs(self, show_errors: bool = False) -> bool:
        return (
            self.validate_selected_file(self.script_path, show_errors)
            and self.validate_selected_file(self.audio_path, show_errors)
            and self.validate_output_path(show_errors)
        )

    def validate_selected_file(self, variable: StringVar, show_errors: bool) -> bool:
        if variable is self.script_path:
            return self.validate_existing_file(
                self.script_path.get(),
                allowed_suffixes={".txt", ".md", ".docx"},
                missing_message="稿件文件不存在，请重新选择。",
                empty_message="稿件文件是空文件，请重新选择有内容的稿件。",
                suffix_message="稿件文件格式不支持，请选择 .txt / .md / .docx。",
                show_errors=show_errors,
            )
        if variable is self.audio_path:
            return self.validate_existing_file(
                self.audio_path.get(),
                allowed_suffixes={".mp3", ".wav", ".m4a"},
                missing_message="配音文件不存在，请重新选择。",
                empty_message="配音文件是空文件，请重新选择有效音频。",
                suffix_message="配音文件格式不支持，请选择 .mp3 / .wav / .m4a。",
                show_errors=show_errors,
            )
        return True

    def validate_existing_file(
        self,
        value: str,
        *,
        allowed_suffixes: set[str],
        missing_message: str,
        empty_message: str,
        suffix_message: str,
        show_errors: bool,
    ) -> bool:
        if not value:
            return False
        path = Path(value).expanduser()
        if not path.exists() or not path.is_file():
            if show_errors:
                messagebox.showerror("文件无效", missing_message)
            return False
        if path.suffix.lower() not in allowed_suffixes:
            if show_errors:
                messagebox.showerror("文件无效", suffix_message)
            return False
        if path.stat().st_size <= 0:
            if show_errors:
                messagebox.showerror("文件无效", empty_message)
            return False
        return True

    def validate_output_path(self, show_errors: bool) -> bool:
        value = self.output_path.get()
        if not value:
            if show_errors:
                messagebox.showerror("输出路径无效", "请选择输出位置。")
            return False
        output_path = Path(value).expanduser()
        if output_path.suffix.lower() != ".srt":
            if show_errors:
                messagebox.showerror("输出路径无效", "输出文件必须是 .srt。")
            return False
        if not output_path.parent.exists():
            if show_errors:
                messagebox.showerror("输出路径无效", "输出文件夹不存在，请重新选择保存路径。")
            return False
        return True

    def update_file_infos(self) -> None:
        self.script_info.set(self.file_info(self.script_path.get()))
        self.audio_info.set(self.file_info(self.audio_path.get()))
        output = Path(self.output_path.get()).expanduser() if self.output_path.get() else None
        if output and output.exists():
            self.output_info.set(format_size(output.stat().st_size))
        elif output:
            self.output_info.set(str(output.name))
        else:
            self.output_info.set("未选择")

    def file_info(self, value: str) -> str:
        if not value:
            return "未选择"
        path = Path(value).expanduser()
        if path.exists() and path.is_file():
            return format_size(path.stat().st_size)
        return "不存在"

    def log_file_summary(self) -> None:
        script = Path(self.script_path.get()).expanduser()
        audio = Path(self.audio_path.get()).expanduser()
        output = Path(self.output_path.get()).expanduser()
        self.append_log(f"[文件] 稿件路径：{script}")
        self.append_log(f"[文件] 稿件是否存在：{script.exists()}")
        self.append_log(f"[文件] 稿件大小：{format_size(script.stat().st_size) if script.exists() else '0 KB'}")
        self.append_log(f"[文件] 配音路径：{audio}")
        self.append_log(f"[文件] 配音是否存在：{audio.exists()}")
        self.append_log(f"[文件] 配音大小：{format_size(audio.stat().st_size) if audio.exists() else '0 MB'}")
        self.append_log(f"[文件] 输出路径：{output}")

    def log_diagnose_summary(
        self,
        report: dict[str, object],
        output_size: int,
        subtitle_count: int,
        diagnose_status: str,
        fail_reasons: list[str],
        warning_reasons: list[str],
    ) -> None:
        summary = report.get("summary", {})
        if not isinstance(summary, dict):
            summary = {}
        self.append_log(f"[统计] subtitle_count: {subtitle_count}")
        self.append_log(f"[统计] output_srt_size: {format_size(output_size)}")
        self.append_log(f"[统计] script_token_count: {summary.get('script_token_count', 0)}")
        self.append_log(f"[统计] asr_word_count: {summary.get('asr_word_count', 0)}")
        self.append_log(f"[统计] expanded_asr_token_count: {summary.get('expanded_asr_token_count', 0)}")
        self.append_log(f"[统计] char_timeline_token_count: {summary.get('char_timeline_token_count', 0)}")
        self.append_log(f"[统计] aligned_ratio: {summary.get('aligned_ratio', 0)}")
        self.append_log(f"[统计] interpolated_ratio: {summary.get('interpolated_ratio', 0)}")
        self.append_log(f"[统计] overlap_count: {summary.get('overlap_count', 0)}")
        self.append_log(f"[诊断] diagnose_status: {diagnose_status}")
        self.append_log(f"[诊断] fail_reasons: {', '.join(fail_reasons) if fail_reasons else '无'}")
        self.append_log(f"[诊断] warning_reasons: {', '.join(warning_reasons) if warning_reasons else '无'}")

    def thread_log(self, message: str) -> None:
        def update() -> None:
            friendly = classify_log_message(message)
            self.append_log(friendly)
            detail = status_detail_from_message(friendly)
            if detail:
                self.set_status("Running", detail)

        self.root.after(0, update)

    def append_log(self, message: str) -> None:
        self.log_box.insert("end", f"{message}\n")
        self.log_box.see("end")

    def show_result_placeholder(self, message: str = "生成完成后会显示 SRT、字幕条数和诊断状态。") -> None:
        self.clear_result_card()
        tk.Label(self.result_card, text="结果", bg=CARD, fg=TEXT, font=("Microsoft YaHei UI", 12, "bold")).grid(
            row=0, column=0, sticky="w"
        )
        tk.Label(self.result_card, text=message, bg=CARD, fg=MUTED, font=("Microsoft YaHei UI", 9)).grid(
            row=1, column=0, sticky="w", pady=(6, 0)
        )

    def show_result(self, success: bool, title: str, lines: list[str]) -> None:
        self.clear_result_card()
        color = "#28603A" if success else "#8A2D2D"
        tk.Label(self.result_card, text=title, bg=CARD, fg=color, font=("Microsoft YaHei UI", 12, "bold")).grid(
            row=0, column=0, sticky="w"
        )
        for idx, line in enumerate(lines, start=1):
            tk.Label(self.result_card, text=line, bg=CARD, fg=TEXT, font=("Microsoft YaHei UI", 9), anchor="w").grid(
                row=idx, column=0, sticky="w", pady=(4 if idx == 1 else 2, 0)
            )
        buttons = tk.Frame(self.result_card, bg=CARD)
        buttons.grid(row=1, column=1, rowspan=max(2, len(lines)), sticky="e", padx=(16, 0))
        tk.Button(
            buttons,
            text="打开输出文件夹",
            command=self.open_output_folder,
            bg=SECONDARY,
            fg=TEXT,
            relief="flat",
            padx=12,
            pady=7,
            cursor="hand2",
        ).pack(side="top", fill="x", pady=(0, 6))
        tk.Button(
            buttons,
            text="打开诊断报告",
            command=self.open_report,
            bg=SECONDARY,
            fg=TEXT,
            relief="flat",
            padx=12,
            pady=7,
            cursor="hand2",
        ).pack(side="top", fill="x")
        if not success:
            tk.Button(
                buttons,
                text="打开 error.log",
                command=self.open_error_log,
                bg=SECONDARY,
                fg=TEXT,
                relief="flat",
                padx=12,
                pady=7,
                cursor="hand2",
            ).pack(side="top", fill="x", pady=(6, 0))

    def clear_result_card(self) -> None:
        for child in self.result_card.winfo_children():
            child.destroy()

    def open_output_folder(self) -> None:
        output_path = Path(self.output_path.get()).expanduser().resolve()
        if not output_path.exists():
            messagebox.showerror("打开失败", "输出文件不存在，生成失败，请查看 debug/error.log")
            return
        if output_path.stat().st_size == 0:
            messagebox.showerror("打开失败", "output.srt 是空文件，生成失败")
            return
        open_path(output_path.parent)

    def open_report(self) -> None:
        for candidate in (PROJECT_DIR / "diagnose_report.html", PROJECT_DIR / "report.html"):
            if candidate.exists():
                open_path(candidate)
                return
        messagebox.showerror("打开失败", "没有找到诊断报告。")

    def open_error_log(self) -> None:
        path = PROJECT_DIR / "debug" / "error.log"
        if not path.exists():
            messagebox.showerror("打开失败", "没有找到 debug/error.log。")
            return
        open_path(path)

    def friendly_error(self, message: str) -> str:
        if "word_timestamps" in message or "asr_words" in message:
            return (
                "ASR 没有返回 word_timestamps。请尝试：模型改成 medium、确认音频能正常播放、"
                "尝试 wav 格式，并检查 faster-whisper 是否安装正确。"
            )
        return message or "未知错误"


# Backward-compatible name for any direct imports.
SubtitleGeneratorGUI = SubtitleGeneratorApp


def clean_drop_path(value: str) -> str:
    value = value.strip()
    if value.startswith("{") and value.endswith("}"):
        value = value[1:-1]
    return value


def resolve_path(value: str) -> str:
    return str(Path(value).expanduser().resolve())


def format_size(size: int) -> str:
    if size >= 1024 * 1024:
        return f"{size / (1024 * 1024):.2f} MB"
    return f"{size / 1024:.2f} KB"


def diagnose_status_from_report(report: object) -> str:
    if not isinstance(report, dict):
        return "未开启"
    return str(report.get("status") or report.get("conclusion") or "未开启")


def diagnose_reasons(report: object, key: str) -> list[str]:
    if not isinstance(report, dict):
        return []
    value = report.get(key)
    if isinstance(value, list):
        return [str(item) for item in value]
    if key == "fail_reasons":
        checks = report.get("checks")
        if isinstance(checks, dict):
            return [str(name) for name, status in checks.items() if status == "FAIL"]
    return []


def classify_log_message(message: str) -> str:
    if "terms" in message:
        return "[读取] 正在读取 terms"
    if "稿件" in message or "script" in message:
        return f"[读取] {message}"
    if "预处理" in message or "清洗" in message:
        return f"[清洗] {message}"
    if "识别" in message or "ASR" in message:
        return f"[ASR] {message}"
    if "锚点" in message or "对齐" in message or "char_timeline" in message:
        return f"[对齐] {message}"
    if "SRT" in message or "字幕" in message:
        return f"[SRT] {message}"
    if "诊断" in message or "diagnose" in message:
        return f"[诊断] {message}"
    if "完成" in message:
        return f"[完成] {message}"
    return message


def status_detail_from_message(message: str) -> str | None:
    if message.startswith("[读取]"):
        return "正在读取稿件"
    if message.startswith("[清洗]"):
        return "正在清理文案"
    if message.startswith("[ASR]"):
        return "正在识别配音"
    if message.startswith("[对齐]"):
        return "正在生成 char_timeline"
    if message.startswith("[SRT]"):
        return "正在生成字幕"
    if message.startswith("[诊断]"):
        return "正在输出诊断报告"
    if message.startswith("[完成]"):
        return "完成"
    return None


def open_path(path: Path) -> None:
    if sys.platform.startswith("win"):
        os.startfile(path)
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


if __name__ == "__main__":
    launch_gui()
