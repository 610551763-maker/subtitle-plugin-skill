from __future__ import annotations

import os
import subprocess
import sys
import traceback
from pathlib import Path

from PySide6.QtCore import QEasingCurve, QPointF, QPropertyAnimation, QRect, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QDragEnterEvent, QDropEvent, QLinearGradient, QPainter, QRadialGradient
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QFileDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from main import run_pipeline
from src.path_utils import get_app_dir, get_debug_dir, get_logs_dir, get_output_dir, get_resource_path
from src.resolve_integration import ResolveIntegrationError, import_srt_to_resolve_media_pool
from src.utils import ensure_dir, write_text


APP_DIR = get_app_dir()
ENABLE_MOUSE_GLOW = False
CONTENT_WIDTH = 860


def run_qt_gui() -> None:
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("字幕生成器")
    window = SubtitleGeneratorQt()
    window.show()
    app.exec()


class PipelineWorker(QThread):
    log = Signal(str)
    done = Signal(dict)
    failed = Signal(str, str)

    def __init__(self, params: dict[str, object]) -> None:
        super().__init__()
        self.params = params

    def run(self) -> None:
        try:
            self.done.emit(run_pipeline(log=self.log.emit, **self.params))
        except Exception as exc:  # pragma: no cover - real GUI error path.
            error_text = traceback.format_exc()
            ensure_dir(get_debug_dir())
            write_text(get_debug_dir() / "error.log", error_text)
            self.failed.emit(str(exc), error_text)


class GlowWindow(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setMouseTracking(ENABLE_MOUSE_GLOW)
        self._mouse_glow_enabled = ENABLE_MOUSE_GLOW
        self._glow_pos = QPointF(-1000, -1000)
        self._target_pos = QPointF(-1000, -1000)
        self._glow_opacity = 0.0
        self._target_opacity = 0.0
        self._glow_timer = QTimer(self)
        self._glow_timer.timeout.connect(self._tick_mouse_glow)
        if ENABLE_MOUSE_GLOW:
            self._glow_timer.start(33)

    def set_mouse_glow_enabled(self, enabled: bool) -> None:
        self._mouse_glow_enabled = enabled
        self.setMouseTracking(enabled)
        if enabled and not self._glow_timer.isActive():
            self._glow_timer.start(33)
        elif not enabled:
            self._glow_timer.stop()
            self._glow_opacity = 0.0
            self.update()

    def mouseMoveEvent(self, event) -> None:  # type: ignore[override]
        if self._mouse_glow_enabled:
            self._target_pos = event.position()
            self._target_opacity = 0.45
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:  # type: ignore[override]
        self._target_opacity = 0.0
        super().leaveEvent(event)

    def _tick_mouse_glow(self) -> None:
        if not self._mouse_glow_enabled:
            return
        self._glow_pos = self._glow_pos + (self._target_pos - self._glow_pos) * 0.16
        self._glow_opacity += (self._target_opacity - self._glow_opacity) * 0.12
        if self._glow_opacity > 0.01:
            self.update()

    def paintEvent(self, event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        self.paint_static_background(painter)
        if self._mouse_glow_enabled and self._glow_opacity > 0.01:
            glow = QRadialGradient(self._glow_pos, 160)
            glow.setColorAt(0, QColor(90, 160, 255, int(24 * self._glow_opacity)))
            glow.setColorAt(1, QColor(90, 160, 255, 0))
            painter.fillRect(self.rect(), glow)
        super().paintEvent(event)

    def paint_static_background(self, painter: QPainter) -> None:
        gradient = QLinearGradient(0, 0, 0, self.height())
        gradient.setColorAt(0, QColor("#F7F8F6"))
        gradient.setColorAt(0.45, QColor("#F3F5F4"))
        gradient.setColorAt(1, QColor("#EEF2F3"))
        painter.fillRect(self.rect(), gradient)

        center = QPointF(self.width() * 0.50, self.height() * 0.32)
        glow = QRadialGradient(center, 390)
        glow.setColorAt(0, QColor(115, 175, 255, 70))
        glow.setColorAt(0.48, QColor(150, 205, 255, 35))
        glow.setColorAt(1, QColor(115, 175, 255, 0))
        painter.fillRect(self.rect(), glow)


class GlassCard(QFrame):
    def __init__(self, title: str) -> None:
        super().__init__()
        self.setObjectName("glassCard")
        self.setAcceptDrops(True)
        self.setProperty("dragging", False)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)

        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(45)
        shadow.setOffset(0, 18)
        shadow.setColor(QColor(90, 100, 110, 25))
        self.setGraphicsEffect(shadow)

        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(24, 20, 24, 20)
        self.layout.setSpacing(14)

        label = QLabel(title)
        label.setObjectName("cardTitle")
        self.layout.addWidget(label)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # type: ignore[override]
        if event.mimeData().hasUrls():
            self.setProperty("dragging", True)
            self.style().unpolish(self)
            self.style().polish(self)
            event.acceptProposedAction()

    def dragLeaveEvent(self, event) -> None:  # type: ignore[override]
        self.setProperty("dragging", False)
        self.style().unpolish(self)
        self.style().polish(self)
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:  # type: ignore[override]
        self.setProperty("dragging", False)
        self.style().unpolish(self)
        self.style().polish(self)
        super().dropEvent(event)


class DropFileCard(GlassCard):
    def __init__(self, app: "SubtitleGeneratorQt") -> None:
        super().__init__("选择文件")
        self.app = app

    def dropEvent(self, event: QDropEvent) -> None:  # type: ignore[override]
        urls = event.mimeData().urls()
        if urls:
            self.app.accept_dropped_file(urls[0].toLocalFile())
        super().dropEvent(event)


class PressButton(QPushButton):
    def __init__(self, text: str, primary: bool = False) -> None:
        super().__init__(text)
        self.setCursor(Qt.PointingHandCursor)
        self.setObjectName("primaryButton" if primary else "secondaryButton")
        self.setFixedHeight(46 if primary else 40)
        if primary:
            self.setFixedWidth(160)
        self._anim = QPropertyAnimation(self, b"geometry", self)
        self._anim.setDuration(80)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        rect = self.geometry()
        shrink = QRect(rect.x() + 1, rect.y() + 1, rect.width() - 2, rect.height() - 2)
        self._anim.stop()
        self._anim.setStartValue(rect)
        self._anim.setEndValue(shrink)
        self._anim.start()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        rect = self.geometry()
        grow = QRect(rect.x() - 1, rect.y() - 1, rect.width() + 2, rect.height() + 2)
        self._anim.stop()
        self._anim.setStartValue(rect)
        self._anim.setEndValue(grow)
        self._anim.start()
        super().mouseReleaseEvent(event)


class FileRow(QWidget):
    path_changed = Signal(str)

    def __init__(self, title: str, button_text: str) -> None:
        super().__init__()
        self.path = ""
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        label = QLabel(title)
        label.setObjectName("rowTitle")
        label.setFixedWidth(82)
        layout.addWidget(label)

        self.entry = QLineEdit()
        self.entry.setReadOnly(True)
        self.entry.setObjectName("pathInput")
        self.entry.setPlaceholderText("未选择")
        self.entry.setFixedHeight(40)
        layout.addWidget(self.entry, 1)

        self.button = PressButton(button_text)
        layout.addWidget(self.button)

    def set_path(self, value: str) -> None:
        self.path = str(Path(value).expanduser().resolve())
        self.entry.setText(elide_middle(self.path, 72))
        self.entry.setToolTip(self.path)
        self.flash()
        self.path_changed.emit(self.path)

    def flash(self) -> None:
        self.entry.setProperty("flash", True)
        self.entry.style().unpolish(self.entry)
        self.entry.style().polish(self.entry)
        QTimer.singleShot(360, self._clear_flash)

    def _clear_flash(self) -> None:
        self.entry.setProperty("flash", False)
        self.entry.style().unpolish(self.entry)
        self.entry.style().polish(self.entry)


class ChipGroup(QWidget):
    changed = Signal(str)

    def __init__(self, label: str, values: list[str], default: str) -> None:
        super().__init__()
        self.value = default
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        text = QLabel(label)
        text.setObjectName("fieldLabel")
        text.setFixedWidth(82)
        layout.addWidget(text)

        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        for value in values:
            button = QPushButton(value)
            button.setObjectName("chip")
            button.setCheckable(True)
            button.setCursor(Qt.PointingHandCursor)
            button.setFixedHeight(32)
            button.setMinimumWidth(58)
            if value == default:
                button.setChecked(True)
            self.group.addButton(button)
            layout.addWidget(button)
        layout.addStretch()
        self.group.buttonClicked.connect(self._clicked)

    def _clicked(self, button: QPushButton) -> None:
        self.value = button.text()
        self.changed.emit(self.value)


class SubtitleGeneratorQt(GlowWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("字幕生成器")
        self.setMinimumSize(980, 760)
        self.resize(980, 760)

        self.mode = "debug"
        self.model_size = "small"
        self.device = "cpu"
        self.compute_type = "int8"
        self.max_chars = "15"
        self.diagnose = True
        self.allow_segment_fallback = False
        self.script_preprocess = True
        self.import_to_resolve = False
        get_logs_dir()
        self.output_path = str((get_output_dir() / "output.srt").resolve())
        self.worker: PipelineWorker | None = None

        self.build_ui()
        self.apply_styles()
        self.set_mouse_glow_enabled(False)
        self.update_status_badge("Ready", "等待开始")
        self.update_start_enabled()
        QTimer.singleShot(0, self.fix_initial_layout)

    def build_ui(self) -> None:
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addStretch()

        content = QWidget()
        content.setFixedWidth(CONTENT_WIDTH)
        content.setMinimumWidth(CONTENT_WIDTH)
        root = QVBoxLayout(content)
        self.main_layout = root
        root.setContentsMargins(0, 26, 0, 24)
        root.setSpacing(14)
        outer.addWidget(content)
        outer.addStretch()

        self.build_header(root)
        self.build_file_card(root)
        self.build_settings_card(root)
        self.build_action_row(root)
        bottom = QHBoxLayout()
        bottom.setSpacing(14)
        self.build_log_card(bottom)
        self.build_result_card(bottom)
        bottom.setStretch(0, 3)
        bottom.setStretch(1, 2)
        root.addLayout(bottom)

    def fix_initial_layout(self) -> None:
        self.updateGeometry()
        if self.layout():
            self.layout().activate()
        self.main_layout.activate()
        self.resize(980, 760)

    def build_header(self, root: QVBoxLayout) -> None:
        row = QHBoxLayout()
        row.setSpacing(12)

        titles = QVBoxLayout()
        titles.setSpacing(4)
        title = QLabel("字幕生成器")
        title.setObjectName("appTitle")
        subtitle = QLabel("原稿 + 配音 → SRT")
        subtitle.setObjectName("subtitle")
        titles.addWidget(title)
        titles.addWidget(subtitle)
        row.addLayout(titles)
        row.addStretch()

        self.status_pill = QLabel("Ready")
        self.status_pill.setObjectName("statusPill")
        self.status_pill.setAlignment(Qt.AlignCenter)
        self.status_pill.setFixedSize(88, 40)
        row.addWidget(self.status_pill)
        root.addLayout(row)

    def build_file_card(self, root: QVBoxLayout) -> None:
        self.file_card = DropFileCard(self)
        self.file_card.setMinimumHeight(210)
        self.script_row = FileRow("稿件文件", "选择")
        self.audio_row = FileRow("配音文件", "选择")
        self.output_row = FileRow("输出位置", "保存到")
        self.output_row.set_path(self.output_path)
        self.script_row.button.clicked.connect(self.choose_script)
        self.audio_row.button.clicked.connect(self.choose_audio)
        self.output_row.button.clicked.connect(self.choose_output)
        for row in (self.script_row, self.audio_row, self.output_row):
            row.path_changed.connect(lambda _value: self.update_start_enabled())
            self.file_card.layout.addWidget(row)
        hint = QLabel("支持 txt / md / docx 和 mp3 / wav / m4a")
        hint.setObjectName("cardHint")
        self.file_card.layout.addWidget(hint)
        root.addWidget(self.file_card)

    def build_settings_card(self, root: QVBoxLayout) -> None:
        self.settings_card = GlassCard("生成设置")
        self.settings_card.setMinimumHeight(170)
        self.mode_chips = ChipGroup("模式", ["normal", "debug"], "debug")
        self.model_chips = ChipGroup("ASR模型", ["small", "medium", "large-v3"], "small")
        self.max_chars_chips = ChipGroup("字幕长度", ["12", "14", "15", "16", "18", "22"], "15")
        self.mode_chips.changed.connect(lambda value: setattr(self, "mode", value))
        self.model_chips.changed.connect(lambda value: setattr(self, "model_size", value))
        self.max_chars_chips.changed.connect(lambda value: setattr(self, "max_chars", value))

        for widget in (self.mode_chips, self.model_chips, self.max_chars_chips):
            self.settings_card.layout.addWidget(widget)

        self.advanced_button = QPushButton("高级选项  ⌄")
        self.advanced_button.setObjectName("advancedButton")
        self.advanced_button.setCursor(Qt.PointingHandCursor)
        self.advanced_button.clicked.connect(self.toggle_advanced_options)
        self.settings_card.layout.addWidget(self.advanced_button)

        self.advanced_panel = QWidget()
        self.advanced_panel.setObjectName("advancedPanel")
        advanced_layout = QVBoxLayout(self.advanced_panel)
        advanced_layout.setContentsMargins(0, 0, 0, 0)
        advanced_layout.setSpacing(10)

        line = QFrame()
        line.setObjectName("divider")
        line.setFrameShape(QFrame.HLine)
        advanced_layout.addWidget(line)

        self.device_chips = ChipGroup("设备", ["cpu", "cuda"], "cpu")
        self.compute_chips = ChipGroup("精度", ["int8", "float16", "float32"], "int8")
        self.device_chips.changed.connect(lambda value: setattr(self, "device", value))
        self.compute_chips.changed.connect(lambda value: setattr(self, "compute_type", value))
        advanced_layout.addWidget(self.device_chips)
        advanced_layout.addWidget(self.compute_chips)

        switches = QHBoxLayout()
        switches.setSpacing(16)
        self.diagnose_check = self.toggle("诊断", True, lambda checked: setattr(self, "diagnose", checked))
        self.fallback_check = self.toggle("兜底", False, lambda checked: setattr(self, "allow_segment_fallback", checked))
        self.preprocess_check = self.toggle("清理标题", True, lambda checked: setattr(self, "script_preprocess", checked))
        self.resolve_check = self.toggle("导入达芬奇时间线", False, lambda checked: setattr(self, "import_to_resolve", checked))
        switches.addWidget(self.diagnose_check)
        switches.addWidget(self.fallback_check)
        switches.addWidget(self.preprocess_check)
        switches.addWidget(self.resolve_check)
        switches.addStretch()
        advanced_layout.addLayout(switches)
        self.advanced_panel.setVisible(False)
        self.settings_card.layout.addWidget(self.advanced_panel)
        root.addWidget(self.settings_card)

    def toggle_advanced_options(self) -> None:
        expanded = not self.advanced_panel.isVisible()
        self.advanced_panel.setVisible(expanded)
        self.advanced_button.setText("高级选项  ⌃" if expanded else "高级选项  ⌄")
        self.settings_card.setMinimumHeight(285 if expanded else 170)
        self.settings_card.updateGeometry()
        self.main_layout.activate()

    def build_action_row(self, root: QVBoxLayout) -> None:
        row = QHBoxLayout()
        row.setSpacing(10)
        self.start_button = PressButton("开始生成", primary=True)
        self.start_button.clicked.connect(self.start_generation)
        self.reset_button = PressButton("重置")
        self.reset_button.clicked.connect(self.reset_state)
        self.open_folder_button = PressButton("打开输出文件夹")
        self.open_folder_button.clicked.connect(self.open_output_folder)
        self.open_report_button = PressButton("打开诊断报告")
        self.open_report_button.clicked.connect(self.open_report)
        row.addWidget(self.start_button)
        row.addWidget(self.reset_button)
        row.addWidget(self.open_folder_button)
        row.addWidget(self.open_report_button)
        row.addStretch()
        root.addLayout(row)

    def build_log_card(self, root: QVBoxLayout | QHBoxLayout) -> None:
        self.log_card = GlassCard("运行状态")
        self.log_card.setMinimumHeight(210)
        self.stage_label = QLabel("等待开始")
        self.stage_label.setObjectName("stageLabel")
        self.log_card.layout.addWidget(self.stage_label)
        self.log_box = QTextEdit()
        self.log_box.setReadOnly(True)
        self.log_box.setObjectName("logBox")
        self.log_box.setFixedHeight(118)
        self.log_card.layout.addWidget(self.log_box)
        root.addWidget(self.log_card)

    def build_result_card(self, root: QVBoxLayout | QHBoxLayout) -> None:
        self.result_card = GlassCard("结果")
        self.result_card.setMinimumHeight(110)
        self.result_card.layout.setSpacing(6)
        self.result_title = QLabel("等待生成")
        self.result_title.setObjectName("resultTitle")
        self.result_text = QLabel("生成后显示字幕条数、大小和诊断状态。")
        self.result_text.setObjectName("resultText")
        self.result_text.setWordWrap(True)
        self.result_card.layout.addWidget(self.result_title)
        self.result_card.layout.addWidget(self.result_text)
        root.addWidget(self.result_card)

    def toggle(self, text: str, checked: bool, callback) -> QCheckBox:
        checkbox = QCheckBox(text)
        checkbox.setObjectName("toggle")
        checkbox.setChecked(checked)
        checkbox.stateChanged.connect(lambda state: callback(state == Qt.Checked.value))
        return checkbox

    def apply_styles(self) -> None:
        self.setStyleSheet(
            """
            QWidget {
                color: #202124;
                font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
                font-size: 13px;
            }
            QLabel#appTitle {
                font-size: 28px;
                font-weight: 760;
                letter-spacing: 0px;
            }
            QLabel#subtitle, QLabel#cardHint {
                color: #7D858A;
            }
            QLabel#statusPill {
                font-weight: 700;
            }
            QFrame#glassCard {
                background: rgba(255, 255, 255, 148);
                border: 1px solid rgba(255, 255, 255, 190);
                border-radius: 26px;
            }
            QFrame#glassCard[dragging="true"] {
                border: 1px solid rgba(125, 170, 230, 160);
                background: rgba(255, 255, 255, 168);
            }
            QLabel#cardTitle {
                font-size: 17px;
                font-weight: 720;
            }
            QLabel#rowTitle, QLabel#fieldLabel {
                color: #2D3032;
                font-weight: 650;
            }
            QLabel#fieldLabel {
                min-width: 82px;
            }
            QLineEdit#pathInput {
                background: rgba(255, 255, 255, 122);
                border: 1px solid rgba(220, 225, 228, 204);
                border-radius: 15px;
                padding: 9px 14px;
                color: #2E3336;
                placeholder-text-color: #A0A6AA;
            }
            QLineEdit#pathInput:hover {
                border: 1px solid rgba(125, 170, 230, 140);
            }
            QLineEdit#pathInput[flash="true"] {
                border: 1px solid rgba(125, 170, 230, 160);
                background: rgba(245, 250, 255, 150);
            }
            QPushButton {
                border: none;
                border-radius: 18px;
                padding: 8px 15px;
                font-weight: 650;
            }
            QPushButton#advancedButton {
                background: transparent;
                color: #7D858A;
                border: none;
                text-align: left;
                padding: 4px 0px;
                font-weight: 650;
            }
            QPushButton#advancedButton:hover {
                color: #5F666B;
            }
            QPushButton#primaryButton {
                background: #8A8F8B;
                color: white;
                border-radius: 22px;
            }
            QPushButton#primaryButton:hover {
                background: #767C78;
            }
            QPushButton#primaryButton:pressed {
                background: #686E6A;
            }
            QPushButton#primaryButton:disabled {
                background: rgba(120, 120, 120, 90);
                color: rgba(255, 255, 255, 190);
            }
            QPushButton#secondaryButton, QPushButton#chip {
                background: rgba(255, 255, 255, 140);
                color: #2E3336;
                border: 1px solid rgba(210, 215, 218, 178);
            }
            QPushButton#secondaryButton {
                border-radius: 18px;
            }
            QPushButton#chip {
                border-radius: 14px;
                padding: 6px 12px;
            }
            QPushButton#secondaryButton:hover, QPushButton#chip:hover {
                background: #E8ECEF;
                border: 1px solid rgba(125, 170, 230, 110);
            }
            QPushButton#secondaryButton:pressed, QPushButton#chip:pressed {
                background: #5F666B;
                color: #FFFFFF;
            }
            QPushButton#chip:checked {
                background: #747A7E;
                color: white;
                border: 1px solid #747A7E;
            }
            QCheckBox#toggle {
                color: #3A3F42;
                spacing: 8px;
            }
            QCheckBox#toggle::indicator {
                width: 32px;
                height: 18px;
                border-radius: 9px;
                background: rgba(210, 215, 215, 230);
            }
            QCheckBox#toggle::indicator:checked {
                background: #6F7478;
            }
            QLabel#stageLabel {
                color: #3A3F42;
                font-weight: 650;
            }
            QFrame#divider {
                color: rgba(210, 215, 218, 105);
                background: rgba(210, 215, 218, 105);
                max-height: 1px;
                border: none;
            }
            QTextEdit#logBox {
                background: rgba(255, 255, 255, 107);
                border: 1px solid rgba(226, 229, 230, 145);
                border-radius: 18px;
                padding: 10px;
                font-family: Consolas, "Microsoft YaHei UI";
                font-size: 12px;
                color: #3A3F42;
            }
            QLabel#resultTitle {
                font-size: 17px;
                font-weight: 730;
            }
            QLabel#resultText {
                color: #7D858A;
            }
            """
        )

    def update_status_badge(self, status: str, stage: str) -> None:
        colors = {
            "Ready": ("#E8EAE7", "#555A58"),
            "Running": ("#DCEEFF", "#24527A"),
            "Done": ("#DDF2E3", "#28603A"),
            "Failed": ("#F8DEDE", "#8A2D2D"),
        }
        bg, fg = colors.get(status, colors["Ready"])
        self.status_pill.setText(status)
        self.status_pill.setStyleSheet(f"background: {bg}; color: {fg}; border-radius: 20px;")
        self.stage_label.setText(stage)

    def choose_script(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "选择稿件文件", "", "Script (*.txt *.md *.docx);;All files (*.*)")
        if path:
            self.script_row.set_path(path)

    def choose_audio(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "选择配音文件", "", "Audio (*.mp3 *.wav *.m4a);;All files (*.*)")
        if path:
            self.audio_row.set_path(path)

    def choose_output(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "选择输出位置", self.output_path, "SRT (*.srt);;All files (*.*)")
        if path:
            if not path.lower().endswith(".srt"):
                path += ".srt"
            self.output_path = str(Path(path).expanduser().resolve())
            self.output_row.set_path(self.output_path)

    def accept_dropped_file(self, path: str) -> None:
        suffix = Path(path).suffix.lower()
        if suffix in {".txt", ".md", ".docx"}:
            self.script_row.set_path(path)
        elif suffix in {".mp3", ".wav", ".m4a"}:
            self.audio_row.set_path(path)
        else:
            QMessageBox.warning(self, "文件格式不支持", "请拖入 txt/md/docx 稿件，或 mp3/wav/m4a 配音。")

    def update_start_enabled(self) -> None:
        self.start_button.setEnabled(self.validate_inputs(False) and self.worker is None)

    def validate_inputs(self, show_errors: bool) -> bool:
        checks = [
            (self.script_row.path, {".txt", ".md", ".docx"}, "稿件文件"),
            (self.audio_row.path, {".mp3", ".wav", ".m4a"}, "配音文件"),
        ]
        for value, suffixes, name in checks:
            if not value:
                if show_errors:
                    QMessageBox.warning(self, "文件未选择", f"请选择{name}。")
                return False
            path = Path(value)
            if not path.exists() or not path.is_file():
                if show_errors:
                    QMessageBox.warning(self, "文件无效", f"{name}不存在。")
                return False
            if path.suffix.lower() not in suffixes:
                if show_errors:
                    QMessageBox.warning(self, "文件无效", f"{name}格式不支持。")
                return False
            if path.stat().st_size <= 0:
                if show_errors:
                    QMessageBox.warning(self, "文件无效", f"{name}是空文件。")
                return False
        output = Path(self.output_row.path or self.output_path)
        if output.suffix.lower() != ".srt" or not output.parent.exists():
            if show_errors:
                QMessageBox.warning(self, "输出路径无效", "请选择有效的 .srt 输出路径。")
            return False
        return True

    def start_generation(self) -> None:
        if not self.validate_inputs(True):
            return
        self.log_box.clear()
        self.result_title.setText("运行中")
        self.result_text.setText("正在生成字幕。")
        self.update_status_badge("Running", "正在读取稿件")
        self.append_log("[读取] 开始")

        params = {
            "script_path": self.script_row.path,
            "audio_path": self.audio_row.path,
            "output_path": self.output_row.path,
            "mode": "debug" if self.mode == "debug" else "fallback",
            "diagnose": self.diagnose,
            "asr_engine": "faster-whisper",
            "model_size": self.model_size,
            "device": self.device,
            "compute_type": self.compute_type,
            "language": "zh",
            "allow_segment_fallback": self.allow_segment_fallback,
            "script_preprocess": self.script_preprocess,
            "max_chars": int(self.max_chars),
            "terms_path": str(get_resource_path("config/terms.yaml")),
            "anchors_path": str(get_resource_path("config/anchors.yaml")),
            "report_path": str(APP_DIR / "report.html"),
            "char_json_path": str(APP_DIR / "char_timeline.json"),
            "asr_json_path": str(APP_DIR / "asr_raw.json"),
            "diagnose_json_path": str(APP_DIR / "diagnose_report.json"),
            "diagnose_html_path": str(APP_DIR / "diagnose_report.html"),
            "debug_dir": str(get_debug_dir()),
        }
        self.worker = PipelineWorker(params)
        self.worker.log.connect(self.handle_log)
        self.worker.done.connect(self.handle_done)
        self.worker.failed.connect(self.handle_failed)
        self.worker.finished.connect(self.worker_finished)
        self.start_button.setEnabled(False)
        self.worker.start()

    def worker_finished(self) -> None:
        self.worker = None
        self.update_start_enabled()

    def handle_log(self, message: str) -> None:
        text = classify_log_message(message)
        if text:
            self.append_log(text)
        stage = stage_from_log(text)
        if stage:
            self.update_status_badge("Running", stage)

    def handle_done(self, result: dict) -> None:
        try:
            output_path = Path(str(result.get("output_path") or self.output_row.path)).expanduser().resolve()
            output_exists = output_path.exists()
            output_size = int(result.get("srt_size") or result.get("output_size") or (output_path.stat().st_size if output_exists else 0))
            subtitle_count = int(result.get("subtitle_count") or result.get("srt_subtitle_count") or 0)
            status = str(result.get("diagnose_status") or diagnose_status(result.get("diagnose_report")) or "未开启")
            fail_reasons = [str(item) for item in result.get("fail_reasons", [])] if isinstance(result.get("fail_reasons"), list) else []
            warning_reasons = [str(item) for item in result.get("warning_reasons", [])] if isinstance(result.get("warning_reasons"), list) else []

            if not output_exists:
                self.handle_failed("输出文件不存在，生成失败", "")
                return
            if output_size <= 0:
                self.handle_failed("output.srt 是空文件，生成失败", "")
                return
            if subtitle_count <= 0:
                self.handle_failed("字幕条数为 0，生成失败", "")
                return

            if status == "FAIL":
                self.update_status_badge("Done", "诊断未通过")
                self.result_title.setText("SRT 已生成，但诊断未通过")
                self.result_text.setText(
                    "建议人工抽查\n"
                    f"字幕：{subtitle_count} 条    大小：{format_size(output_size)}\n"
                    f"诊断：FAIL\n"
                    f"FAIL 原因：{', '.join(fail_reasons) if fail_reasons else '未提供具体原因'}"
                )
                self.append_log("[诊断] FAIL")
                QMessageBox.warning(self, "诊断未通过", self.result_text.text())
                return

            self.update_status_badge("Done", "完成")
            title = "生成完成"
            if warning_reasons or status == "WARNING":
                title = "SRT 已生成，建议抽查"
            resolve_message = ""
            if self.import_to_resolve and status == "PASS":
                self.append_log("[达芬奇] 正在导入并追加到当前时间线")
                try:
                    imported = import_srt_to_resolve_media_pool(
                        output_path,
                        expected_subtitle_count=subtitle_count,
                        append_to_timeline=True,
                    )
                    title = "生成并导入完成"
                    resolve_message = f"\n达芬奇：{imported.message}（{imported.project_name} / {imported.timeline_name}）"
                    self.append_log(
                        f"[达芬奇] 时间线导入完成，字幕轨 {imported.target_track_index or '未知'}，"
                        f"新增 {imported.added_subtitle_items} 条"
                    )
                except ResolveIntegrationError as exc:
                    resolve_message = f"\n达芬奇：导入失败（{exc}）"
                    self.append_log("[达芬奇] 导入失败")
            elif self.import_to_resolve:
                resolve_message = f"\n达芬奇：已跳过导入（诊断必须为 PASS，当前为 {status}）"
                self.append_log("[达芬奇] 已跳过，诊断未通过")
            self.result_title.setText(title)
            self.result_text.setText(
                f"字幕：{subtitle_count} 条    大小：{format_size(output_size)}    诊断：{status}"
                f"{resolve_message}"
            )
            self.append_log(f"[诊断] {status}")
            QMessageBox.information(self, "生成完成", self.result_text.text())
        except Exception:
            error_text = traceback.format_exc()
            ensure_dir(get_debug_dir())
            write_text(get_debug_dir() / "error.log", error_text)
            self.handle_failed("结果展示失败，请查看 debug/error.log", error_text)

    def handle_failed(self, message: str, _trace: str) -> None:
        ensure_dir(get_debug_dir())
        write_text(get_debug_dir() / "error.log", _trace or message)
        self.update_status_badge("Failed", "失败")
        friendly = friendly_error(message)
        self.result_title.setText("生成失败")
        self.result_text.setText(f"失败原因：{friendly}\n详细错误：debug/error.log")
        self.append_log("[失败] 生成失败")
        QMessageBox.critical(self, "生成失败", self.result_text.text())

    def reset_state(self) -> None:
        self.log_box.clear()
        self.result_title.setText("等待生成")
        self.result_text.setText("生成后显示字幕条数、大小和诊断状态。")
        self.update_status_badge("Ready", "等待开始")
        self.update_start_enabled()

    def append_log(self, text: str) -> None:
        self.log_box.append(text)
        self.log_box.verticalScrollBar().setValue(self.log_box.verticalScrollBar().maximum())

    def open_output_folder(self) -> None:
        path = Path(self.output_row.path or self.output_path).expanduser().resolve()
        if not path.exists():
            QMessageBox.warning(self, "打开失败", "输出文件不存在，生成失败，请查看 debug/error.log")
            return
        if path.stat().st_size <= 0:
            QMessageBox.warning(self, "打开失败", "output.srt 是空文件，生成失败")
            return
        open_path(path.parent)

    def open_report(self) -> None:
        for path in (APP_DIR / "diagnose_report.html", APP_DIR / "report.html"):
            if path.exists():
                open_path(path)
                return
        QMessageBox.warning(self, "打开失败", "没有找到诊断报告。")


def classify_log_message(message: str) -> str:
    if "terms" in message:
        return "[读取] 完成"
    if "稿件" in message or "script" in message:
        return "[读取] 完成"
    if "预处理" in message or "清洗" in message:
        return "[清洗] 完成"
    if "识别" in message or "ASR" in message:
        return "[ASR] 识别中"
    if "锚点" in message or "对齐" in message or "char_timeline" in message:
        return "[对齐] 生成中"
    if "SRT" in message or "字幕" in message:
        return "[SRT] 生成中"
    if "诊断" in message or "diagnose" in message:
        return "[诊断] 输出中"
    if "完成" in message:
        return "[完成] 完成"
    return ""


def stage_from_log(message: str) -> str | None:
    if message.startswith("[读取]"):
        return "正在读取稿件"
    if message.startswith("[清洗]"):
        return "正在清理文案"
    if message.startswith("[ASR]"):
        return "正在识别配音"
    if message.startswith("[对齐]"):
        return "正在生成时间轴"
    if message.startswith("[SRT]"):
        return "正在生成 SRT"
    if message.startswith("[诊断]"):
        return "正在输出诊断"
    if message.startswith("[完成]"):
        return "完成"
    return None


def diagnose_status(report: object) -> str:
    if not isinstance(report, dict):
        return "未开启"
    return str(report.get("status") or report.get("conclusion") or "未开启")


def diagnose_reasons(report: object, key: str) -> list[str]:
    if not isinstance(report, dict):
        return []
    value = report.get(key)
    if isinstance(value, list):
        return [str(item) for item in value]
    return []


def friendly_error(message: str) -> str:
    if "word_timestamps" in message or "asr_words" in message:
        return "ASR 没有返回 word_timestamps。请尝试 medium、wav，并检查 faster-whisper。"
    return message or "未知错误"


def format_size(size: int) -> str:
    if size >= 1024 * 1024:
        return f"{size / (1024 * 1024):.2f} MB"
    return f"{size / 1024:.2f} KB"


def elide_middle(value: str, max_chars: int) -> str:
    if len(value) <= max_chars:
        return value
    keep = max(8, (max_chars - 3) // 2)
    return f"{value[:keep]}...{value[-keep:]}"


def open_path(path: Path) -> None:
    if sys.platform.startswith("win"):
        os.startfile(path)
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


if __name__ == "__main__":
    run_qt_gui()
