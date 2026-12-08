"""Feuilles de style Qt (theme sombre par defaut, clair disponible)."""

DARK = """
QMainWindow, QDialog {
    background: #1e1f24;
    color: #e6e6ea;
}
QWidget {
    color: #e6e6ea;
    font-size: 13px;
}
QLineEdit, QComboBox, QSpinBox {
    background: #2a2c33;
    border: 1px solid #3a3d46;
    border-radius: 6px;
    padding: 7px 10px;
    color: #e6e6ea;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {
    border: 1px solid #5b8def;
}
QComboBox QAbstractItemView {
    background: #2a2c33;
    border: 1px solid #3a3d46;
    selection-background-color: #5b8def;
}
QPushButton {
    background: #5b8def;
    color: #ffffff;
    border: none;
    border-radius: 6px;
    padding: 8px 16px;
    font-weight: 600;
}
QPushButton:hover { background: #4a7de0; }
QPushButton:pressed { background: #3d6bd0; }
QPushButton#secondary {
    background: #2a2c33;
    color: #e6e6ea;
    border: 1px solid #3a3d46;
}
QPushButton#secondary:hover { background: #34373f; }
QPushButton#danger {
    background: #b04a4a;
    color: #ffffff;
}
QPushButton#danger:hover { background: #c05555; }
QTableWidget {
    background: #24262d;
    alternate-background-color: #282a32;
    border: 1px solid #3a3d46;
    border-radius: 8px;
    gridline-color: #33353d;
    selection-background-color: #5b8def;
    selection-color: #ffffff;
}
QHeaderView::section {
    background: #2a2c33;
    color: #9aa0ae;
    border: none;
    border-bottom: 1px solid #3a3d46;
    padding: 8px 10px;
    font-weight: 600;
    text-transform: uppercase;
    font-size: 11px;
}
QTableWidget::item {
    padding: 6px;
    border: none;
}
QProgressBar {
    background: #2a2c33;
    border: 1px solid #3a3d46;
    border-radius: 6px;
    text-align: center;
    color: #e6e6ea;
    height: 14px;
}
QProgressBar::chunk {
    background: #5b8def;
    border-radius: 5px;
}
QLabel#title {
    font-size: 20px;
    font-weight: 700;
    color: #ffffff;
}
QLabel#subtitle, QLabel#status {
    color: #9aa0ae;
}
QLabel#empty {
    color: #9aa0ae;
    font-size: 14px;
    padding: 30px;
}
QStatusBar {
    background: #1a1b20;
    color: #9aa0ae;
    border-top: 1px solid #3a3d46;
}
QListWidget {
    background: #24262d;
    border: 1px solid #3a3d46;
    border-radius: 8px;
    padding: 4px;
}
QListWidget::item {
    padding: 8px;
    border-radius: 4px;
}
QListWidget::item:selected {
    background: #5b8def;
}
QListWidget#cardGrid {
    background: transparent;
    border: none;
}
QListWidget#cardGrid::item {
    background: #2a2c33;
    border: 1px solid #3a3d46;
    border-radius: 16px;
    padding: 6px;
    color: #e6e6ea;
}
QListWidget#cardGrid::item:hover {
    border: 1px solid #5b8def;
    background: #30333c;
}
QListWidget#cardGrid::item:selected {
    border: 2px solid #5b8def;
    background: #30333c;
}
QTabWidget::pane {
    border: none;
    background: transparent;
}
QTabBar::tab {
    background: transparent;
    color: #9aa0ae;
    padding: 8px 18px;
    border: none;
    border-bottom: 2px solid transparent;
    font-weight: 600;
}
QTabBar::tab:selected {
    color: #ffffff;
    border-bottom: 2px solid #5b8def;
}
QTabBar::tab:hover {
    color: #e6e6ea;
}
QCheckBox {
    spacing: 8px;
}
QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1px solid #3a3d46;
    background: #2a2c33;
}
QCheckBox::indicator:checked {
    background: #5b8def;
    border: 1px solid #5b8def;
}
QDialogButtonBox QPushButton {
    min-width: 80px;
}

QListWidget#sidebar {
    background: #17181d;
    border: none;
    border-right: 1px solid #2c2e36;
    outline: none;
}
QListWidget#sidebar::item {
    padding: 12px 14px;
    border-radius: 8px;
    border-left: 3px solid transparent;
    color: #9aa0ae;
}
QListWidget#sidebar::item:hover {
    background: #22242b;
    color: #e6e6ea;
}
QListWidget#sidebar::item:selected {
    background: #262933;
    border-left: 3px solid #5b8def;
    color: #ffffff;
    font-weight: 600;
}
QWidget#detailsPanel {
    background: #1a1b21;
    border-left: 1px solid #2c2e36;
    qproperty-style: none;
}
QLabel#placeholder {
    color: #565b66;
    font-size: 14px;
    padding: 40px 20px;
}
QTableWidget:focus, QListWidget:focus, QLineEdit:focus {
    outline: none;
}
QTableWidget::item:hover {
    background: #2e313b;
}
QPushButton:focus, QComboBox:focus, QSlider::groove:focus {
    border: 1px solid #5b8def;
}
QSlider::groove:horizontal {
    height: 5px;
    background: #2a2c33;
    border-radius: 3px;
}
QSlider::handle:horizontal {
    background: #5b8def;
    width: 13px;
    height: 13px;
    margin: -4px 0;
    border-radius: 7px;
}
QSlider::sub-page:horizontal {
    background: #5b8def;
    border-radius: 3px;
}
QWidget#miniPlayer {
    background: #17181d;
    border-top: 1px solid #2c2e36;
}

QScrollBar:vertical {
    background: #1e1f24;
    width: 10px;
    border-radius: 5px;
}
QScrollBar::handle:vertical {
    background: #3a3d46;
    border-radius: 5px;
    min-height: 24px;
}
QScrollBar::handle:vertical:hover { background: #4a4d58; }
"""

LIGHT = """
QMainWindow, QDialog {
    background: #f5f6f8;
    color: #1e1f24;
}
QWidget {
    color: #1e1f24;
    font-size: 13px;
}
QLineEdit, QComboBox, QSpinBox {
    background: #ffffff;
    border: 1px solid #d0d3da;
    border-radius: 6px;
    padding: 7px 10px;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {
    border: 1px solid #5b8def;
}
QComboBox QAbstractItemView {
    background: #ffffff;
    border: 1px solid #d0d3da;
    selection-background-color: #5b8def;
    selection-color: #ffffff;
}
QPushButton {
    background: #5b8def;
    color: #ffffff;
    border: none;
    border-radius: 6px;
    padding: 8px 16px;
    font-weight: 600;
}
QPushButton:hover { background: #4a7de0; }
QPushButton#secondary {
    background: #ffffff;
    color: #1e1f24;
    border: 1px solid #d0d3da;
}
QPushButton#danger {
    background: #b04a4a;
    color: #ffffff;
}
QTableWidget {
    background: #ffffff;
    alternate-background-color: #f0f2f6;
    border: 1px solid #d0d3da;
    border-radius: 8px;
    gridline-color: #e3e5ea;
    selection-background-color: #5b8def;
    selection-color: #ffffff;
}
QHeaderView::section {
    background: #eceef2;
    color: #5a5f6b;
    border: none;
    border-bottom: 1px solid #d0d3da;
    padding: 8px 10px;
    font-weight: 600;
    font-size: 11px;
}
QTableWidget::item {
    padding: 6px;
    border: none;
}
QProgressBar {
    background: #eceef2;
    border: 1px solid #d0d3da;
    border-radius: 6px;
    text-align: center;
    height: 14px;
}
QProgressBar::chunk {
    background: #5b8def;
    border-radius: 5px;
}
QLabel#title {
    font-size: 20px;
    font-weight: 700;
}
QLabel#subtitle, QLabel#status, QLabel#empty {
    color: #5a5f6b;
}
QLabel#empty {
    font-size: 14px;
    padding: 30px;
}
QStatusBar {
    background: #eceef2;
    color: #5a5f6b;
    border-top: 1px solid #d0d3da;
}
QListWidget {
    background: #ffffff;
    border: 1px solid #d0d3da;
    border-radius: 8px;
    padding: 4px;
}
QListWidget::item:selected {
    background: #5b8def;
    color: #ffffff;
}
QListWidget#cardGrid {
    background: transparent;
    border: none;
}
QListWidget#cardGrid::item {
    background: #ffffff;
    border: 1px solid #d0d3da;
    border-radius: 10px;
    padding: 6px;
}
QListWidget#cardGrid::item:hover {
    border: 1px solid #5b8def;
    background: #f0f4ff;
}
QListWidget#cardGrid::item:selected {
    border: 2px solid #5b8def;
    background: #f0f4ff;
}
QTabWidget::pane {
    border: none;
    background: transparent;
}
QTabBar::tab {
    background: transparent;
    color: #5a5f6b;
    padding: 8px 18px;
    border: none;
    border-bottom: 2px solid transparent;
    font-weight: 600;
}
QTabBar::tab:selected {
    color: #1e1f24;
    border-bottom: 2px solid #5b8def;
}
QTabBar::tab:hover {
    color: #1e1f24;
}
QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1px solid #d0d3da;
    background: #ffffff;
}
QCheckBox::indicator:checked {
    background: #5b8def;
    border: 1px solid #5b8def;
}
QScrollBar:vertical {
    background: #f5f6f8;
    width: 10px;
    border-radius: 5px;
}
QScrollBar::handle:vertical {
    background: #d0d3da;
    border-radius: 5px;
    min-height: 24px;
}
"""


def _accented(qss: str, accent: str) -> str:
    return qss.replace("#5b8def", accent)


def _scaled(qss: str, density: str, tv: bool) -> str:
    if tv:
        return qss.replace("font-size: 13px", "font-size: 17px").replace("font-size: 20px", "font-size: 26px")
    if density == "compact":
        return qss.replace("padding: 7px 10px", "padding: 4px 8px").replace("padding: 8px 16px", "padding: 5px 12px")
    return qss


def stylesheet(theme: str, accent: str = "#5b8def", density: str = "comfortable", tv: bool = False) -> str:
    base = DARK if theme == "dark" else LIGHT
    return _scaled(_accented(base, accent), density, tv)
