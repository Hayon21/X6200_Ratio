"""接收控制台的公共配色与仪表标志。"""
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QColor, QPainter, QPen, QPalette, QPixmap, QIcon
from PyQt5.QtWidgets import QApplication
from pathlib import Path


def apply_theme(window):
    """用统一调色板覆盖系统明色控件，同时保留系统键盘焦点行为。"""
    app = QApplication.instance()
    app.setStyle("Fusion")
    palette = QPalette()
    for role, color in {
        QPalette.Window: "#0b121e", QPalette.WindowText: "#dbe6f5",
        QPalette.Text: "#dce8f6", QPalette.ButtonText: "#dce8f6",
        QPalette.Base: "#0c1522", QPalette.AlternateBase: "#142133",
        QPalette.Button: "#1b2a40", QPalette.Highlight: "#205459",
        QPalette.HighlightedText: "#efffff", QPalette.ToolTipBase: "#152638",
        QPalette.ToolTipText: "#ffffff", QPalette.Link: "#45dfca"
    }.items():
        palette.setColor(role, QColor(color))
    for role in (QPalette.Text, QPalette.ButtonText, QPalette.WindowText):
        palette.setColor(QPalette.Disabled, role, QColor("#8192aa"))
    app.setPalette(palette)
    window.setStyleSheet(STYLE.replace("@assets", Path(__file__).parent.as_posix()))
    # 使用矢量绘制波形，避免依赖图标字体。
    mark = QPixmap(72, 72)
    mark.fill(Qt.transparent)
    p = QPainter(mark)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor("#45dfca"), 6, Qt.SolidLine, Qt.RoundCap))
    for i, radius in enumerate((4, 12, 23, 10, 17, 6)):
        p.drawLine(6 + 12*i, 36-radius, 6 + 12*i, 36+radius)
    p.end()
    window.setWindowIcon(QIcon(mark))
    return mark.scaled(34, 34, Qt.KeepAspectRatio, Qt.SmoothTransformation)


def style_axes(ax):
    """局部设置分析图，不影响导出日报的浅色打印配色。"""
    ax.figure.set_facecolor("#111b29")
    ax.set_facecolor("#111b29")
    ax.tick_params(colors="#a0b5cf")
    ax.title.set_color("#dbe6f5")
    for axis in (ax.xaxis, ax.yaxis):
        axis.label.set_color("#b9cce2")
        axis.get_offset_text().set_color("#b9cce2")
    for spine in ax.spines.values():
        spine.set_color("#30435b")


# 避免给所有 QWidget 设背景，保留绘图画布及子控件透明区域。
STYLE = """
QWidget {font: 13px "Microsoft YaHei UI"; }
QLabel#brand {font: bold 24px "Segoe UI"; color:#f0f6ff; letter-spacing:1px}
QLabel#subtitle {color:#8ba0b9; font-weight:bold}
QLabel#status {color:#a4b6cb; background:#172538; padding:6px 12px; border-radius:13px}
QLabel#status[online="true"] {color:#59ead1; background:#103432}
QGroupBox, QFrame#review, QWidget#toolbar {
    background:#111b29; border:1px solid #243449; border-radius:10px;
}
QGroupBox {padding:28px 5px 4px; font-weight:bold; color:#e3eefb}
QGroupBox::title {subcontrol-origin:margin; subcontrol-position:top left; left:15px; top:10px}
QPushButton, QComboBox, QLineEdit, QAbstractSpinBox {
    border:1px solid #30435b; border-radius:6px; padding:5px 9px; min-height:18px;
}
QPushButton {background:#1c2c40; color:#dbe7f6}
QPushButton:hover {background:#253c54; border-color:#49718a}
QPushButton:pressed {background:#112335}
QPushButton:checked {color:#62f3db; background:#123936; border-color:#2d9789}
QPushButton#primary:enabled {background:#45dfca; color:#072527; border-color:#45dfca; font-weight:bold}
QPushButton#primary:hover:enabled {background:#77f0dc}
QPushButton#stop:enabled {color:#ffae95; border-color:#ab574a; background:#3d2428}
QPushButton:disabled, QComboBox:disabled, QAbstractSpinBox:disabled, QLineEdit:disabled {
    color:#788da6; background:#152132; border-color:#223348;
}
QComboBox, QLineEdit, QAbstractSpinBox {background:#0c1522; padding:5px 6px}
QAbstractSpinBox {font:14px "Consolas"}
QPushButton:focus, QComboBox:focus, QLineEdit:focus, QAbstractSpinBox:focus {border-color:#45dfca}
QTabWidget::pane {border:1px solid #26374a; background:#111b29; border-radius:8px}
QTabBar::tab {padding:9px 15px; color:#97abc3; border-bottom:2px solid transparent; font-weight:bold}
QTabBar::tab:selected {color:#45dfca; border-bottom-color:#45dfca}
QTabBar::tab:hover {color:#eeffff}
QScrollArea {border:none}
QScrollBar:vertical {background:transparent; width:9px}
QScrollBar::handle:vertical {background:#34485f; border-radius:4px; min-height:24px}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0}
QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical {background:transparent}
QTableWidget, QListWidget, QPlainTextEdit {border:1px solid #223248; border-radius:6px; background:#0d1725}
QTableWidget {font:15px "Consolas"; gridline-color:#203045}
QHeaderView::section {background:#1b2a3d; color:#a8bcd2; border:none; padding:6px}
QPlainTextEdit {color:#a5bbd3; padding:5px}
QLabel#count {font-weight:bold; color:#ffba62}
QLabel#metric {font:bold 16px "Consolas";color:#60e3ce}
QCheckBox {spacing:6px}
QCheckBox::indicator {width:13px; height:13px; background:#0b1421; border:1px solid #59708d; border-radius:4px}
QCheckBox::indicator:checked {background:#45dfca; border-color:#45dfca; image:url("@assets/check.svg")}
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {width:16px; border:none; background:#1d2e44}
QAbstractSpinBox::up-arrow {image:url("@assets/up.svg"); width:9px; height:6px}
QAbstractSpinBox::down-arrow, QComboBox::down-arrow {image:url("@assets/down.svg"); width:9px; height:6px}
QComboBox::drop-down {width:19px; border:none}
QTableWidget::item:selected {background:#194143; color:#8af9e6}
"""
