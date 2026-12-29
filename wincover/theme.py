# -*- coding: utf-8 -*-
"""창가리기 디자인: 색·글자 크기·단추 모양·아이콘을 한곳에서 정한다. 밝게/어둡게는 Windows 설정을 따른다.

화면을 만드는 파일은 색을 직접 쓰지 않고 c("accent")처럼 이름으로 쓴다. 크기는 px(n): 보통 글자 크기일 때의
값이며, Windows 글자 크기나 화면 비율(set_scale)을 키우면 같이 커진다.
"""
import ctypes
import re

from PySide6.QtCore import QDir, QEvent, QObject, QPointF, QRectF, QSize, Qt
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QFontInfo, QGuiApplication, QIcon, QPainter, QPainterPath,
                           QPainterPathStroker, QPalette, QPen, QPixmap)
from PySide6.QtWidgets import QApplication, QMessageBox, QWidget

LIGHT = {
    "bg": "#F3F5F9", "surface": "#FFFFFF", "sunken": "#F5F7FA", "hover": "#EDF0F5", "press": "#E3E8EF",
    "line": "#E4E8EF", "edge": "#D2D8E2", "edge_hover": "#AEB8C7",
    "text": "#1A2030", "muted": "#626D80", "faint": "#A3ACBA",
    "accent": "#2468E5", "accent_hover": "#1D5BD0", "accent_press": "#194FB6", "accent_text": "#1A5DC8",
    "soft": "#E9F0FE", "soft_edge": "#B9D0FA", "on_accent": "#FFFFFF",
    "hero1": "#2C6FEA", "hero2": "#1A4FBE",
    "warn": "#A84A06", "warn_bg": "#FFF4E8", "warn_edge": "#F6CFA3", "danger": "#D02F22", "danger_hover": "#B5261B",
    "off": "#B4BCC9", "tip": "#262B36", "tip_text": "#F4F6FA", "scroll": "#C6CDD8", "scroll_hover": "#9DA7B6",
}
DARK = {
    "bg": "#181A1F", "surface": "#21242B", "sunken": "#1C1F25", "hover": "#2B2F38", "press": "#343944",
    "line": "#2E323B", "edge": "#3F4551", "edge_hover": "#5C6474",
    "text": "#E9ECF2", "muted": "#9BA4B5", "faint": "#626A79",
    "accent": "#3D7DEB", "accent_hover": "#4F8CF5", "accent_press": "#326ED6", "accent_text": "#8AB6FF",
    "soft": "#25344F", "soft_edge": "#3A5C94", "on_accent": "#FFFFFF",
    "hero1": "#2B66D6", "hero2": "#1A4497",
    "warn": "#F2B06A", "warn_bg": "#3A2C1C", "warn_edge": "#6B4C27", "danger": "#D8443A", "danger_hover": "#E4564C",
    "off": "#5A6272", "tip": "#30353F", "tip_text": "#F1F3F7", "scroll": "#434957", "scroll_hover": "#5D6576",
}

QSS = """
QToolTip { background: @tip; color: @tip_text; border: 1px solid @tip; padding: 6px 9px; font-size: 12px; }

QPushButton, QToolButton#sec { min-height: 20px; padding: 5px 14px; border: 1px solid @edge; border-radius: 7px;
    background: @surface; color: @text; }
QPushButton:hover, QToolButton#sec:hover { background: @hover; border-color: @edge_hover; }
QPushButton:pressed, QToolButton#sec:pressed { background: @press; }
QPushButton:focus, QToolButton#sec:focus { border-color: @accent; }
QPushButton:disabled { color: @faint; background: @sunken; border-color: @line; }
QPushButton[short="true"] { padding: 5px 7px; }
QToolButton#sec { padding-right: 30px; }
QToolButton#sec::menu-indicator { image: url(wcui:down.svg); subcontrol-origin: padding; subcontrol-position: center right;
    right: 11px; width: 11px; height: 11px; }
QToolButton { border: none; background: transparent; }

QPushButton#primary { background: @accent; border-color: @accent; color: @on_accent; font-weight: 600; }
QPushButton#primary:hover { background: @accent_hover; border-color: @accent_hover; }
QPushButton#primary:pressed { background: @accent_press; }
QPushButton#primary:focus { border-color: @accent_press; }
QPushButton#primary:disabled { background: @press; border-color: @press; color: @faint; }
QPushButton#danger { background: @danger; border-color: @danger; color: @on_accent; font-weight: 600; }
QPushButton#danger:hover { background: @danger_hover; border-color: @danger_hover; }
QPushButton#upd { background: #F4B827; border-color: #E0A512; color: #2A2004; font-weight: 600; }
QPushButton#upd:hover { background: #FFC93F; }
QPushButton#flat { border-color: transparent; background: transparent; color: @muted; padding: 4px 9px; }
QPushButton#flat:hover { background: @hover; color: @text; }
QPushButton#flat:pressed { background: @press; }
QPushButton#flat:focus { border-color: @soft_edge; }
QPushButton#flat:disabled { color: @faint; background: transparent; }
QPushButton#flat[ov="true"] { color: @accent_text; font-weight: 600; }
QPushButton#icon { min-height: 0; padding: 0; border-color: transparent; background: transparent; border-radius: 7px; }
QPushButton#icon:hover { background: @hover; }
QPushButton#icon:pressed { background: @press; }
QPushButton#icon:focus { border-color: @soft_edge; }
QPushButton#icon[ov="true"] { background: @soft; }
QPushButton#link { border: none; background: transparent; color: @accent_text; padding: 4px 2px; }
QPushButton#link::menu-indicator { image: none; width: 0; }
QPushButton#link:hover { text-decoration: underline; }
QPushButton#chip { min-height: 16px; padding: 3px 10px; border-radius: @half(16,3,3,1,1)px; background: @soft; border: 1px solid @soft;
    color: @accent_text; font-size: 12px; }
QPushButton#chip:hover { background: @warn_bg; border-color: @warn_edge; color: @warn; }
QPushButton#choice { min-height: 0; padding: 0; border: 1px solid @line; border-radius: 11px; }
QPushButton#tab { min-height: 18px; padding: 4px 11px; border-radius: @half(18,4,4,1,1)px; border: 1px solid transparent;
    background: transparent; color: @muted; }
QPushButton#tab:hover { background: @hover; color: @text; }
QPushButton#tab:checked { background: @soft; color: @accent_text; font-weight: 600; }
QPushButton#tab:focus { border-color: @accent; }
QPushButton#pill { min-height: 15px; padding: 2px 9px; border-radius: @half(15,2,2,1,1)px; border: 1px solid @line; background: @sunken;
    color: @faint; font-size: 12px; }
QPushButton#pill:hover { border-color: @edge_hover; color: @muted; }
QPushButton#pill:checked { background: @soft; border-color: @soft_edge; color: @accent_text; }
QPushButton#pill:checked:hover { border-color: @accent; }
QPushButton#pill:focus { border-color: @accent; }
QPushButton#swatch { min-width: 34px; min-height: 34px; padding: 0; border: 2px solid transparent; border-radius: 8px;
    background: transparent; }
QPushButton#swatch:hover { background: @hover; }
QPushButton#swatch:focus { border-color: @soft_edge; }
QPushButton#swatch:checked { background: @soft; border-color: @accent; }

QLineEdit, QComboBox, QAbstractSpinBox { min-height: 20px; max-height: 20px; padding: 5px 10px; border: 1px solid @edge;
    border-radius: 7px; background: @surface; color: @text; selection-background-color: @accent; selection-color: @on_accent; }
QLineEdit:hover, QComboBox:hover, QAbstractSpinBox:hover { border-color: @edge_hover; }
QLineEdit:focus, QComboBox:focus, QAbstractSpinBox:focus, QComboBox:on { border-color: @accent; }
QLineEdit:disabled, QComboBox:disabled, QAbstractSpinBox:disabled { color: @faint; background: @sunken; border-color: @line; }
QAbstractSpinBox { max-height: 23px; }
QComboBox { padding-right: 26px; }
QComboBox::drop-down { border: none; width: 26px; }
QComboBox::down-arrow { image: url(wcui:down.svg); width: 11px; height: 11px; }
QComboBox QAbstractItemView { background: @surface; color: @text; border: 1px solid @edge; padding: 4px; outline: 0;
    font-size: 12px; }
QComboBox QAbstractItemView::item { min-height: 28px; padding: 0 8px; border-radius: 5px; color: @text; }
QComboBox QAbstractItemView::item:selected { background: @soft; color: @accent_text; }
QComboBox QAbstractItemView::item:disabled { color: @faint; }
QAbstractSpinBox { padding-right: 22px; }
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button { subcontrol-origin: border; width: 22px; border: none;
    background: transparent; }
QAbstractSpinBox::up-button { subcontrol-position: top right; }
QAbstractSpinBox::down-button { subcontrol-position: bottom right; }
QAbstractSpinBox::up-arrow { image: url(wcui:up.svg); width: 10px; height: 10px; }
QAbstractSpinBox::down-arrow { image: url(wcui:down.svg); width: 10px; height: 10px; }

QCheckBox, QRadioButton { spacing: 8px; color: @text; }
QCheckBox::indicator, QRadioButton::indicator { width: 16px; height: 16px; border: 1px solid @edge_hover;
    background: @surface; }
QCheckBox::indicator { border-radius: 5px; }
QRadioButton::indicator { border-radius: @half(16,1,1)px; }
QCheckBox::indicator:hover, QRadioButton::indicator:hover { border-color: @accent; }
QCheckBox::indicator:focus, QRadioButton::indicator:focus { border-color: @accent; }
QCheckBox::indicator:checked { background: @accent; border-color: @accent; image: url(wcui:check.svg); }
QRadioButton::indicator:checked { width: 8px; height: 8px; border: 5px solid @accent; border-radius: @half(8,5,5)px;
    background: @on_accent; }
QCheckBox::indicator:disabled, QRadioButton::indicator:disabled { border-color: @line; background: @sunken; }
QCheckBox::indicator:checked:disabled { background: @off; border-color: @off; }
QCheckBox:disabled, QRadioButton:disabled, QLabel:disabled { color: @faint; }
QListView::indicator { width: 16px; height: 16px; border: 1px solid @edge_hover; border-radius: 5px; background: @surface; }
QListView::indicator:checked { background: @accent; border-color: @accent; image: url(wcui:check.svg); }

QSlider:horizontal { min-height: 24px; }
QSlider::groove:horizontal { height: 4px; border-radius: @half(4)px; background: @edge; }
QSlider::sub-page:horizontal { background: @accent; border-radius: @half(4)px; }
QSlider::handle:horizontal { width: 8px; height: 8px; margin: @half(4,-8,-5,-5)px 0; border-radius: @half(8,5,5)px;
    background: @on_accent; border: 5px solid @accent; }
QSlider::handle:horizontal:hover { border-color: @accent_hover; }
QSlider::sub-page:horizontal:disabled { background: @off; }
QSlider::handle:horizontal:disabled { border-color: @off; background: @surface; }

QScrollArea { border: none; background: transparent; }
QAbstractScrollArea::corner { background: transparent; border: none; }
QScrollBar:vertical { width: 12px; background: transparent; margin: 0; }
QScrollBar::handle:vertical { min-height: 30px; margin: 2px 3px; border-radius: @half(12,-3,-3)px; background: @scroll; }
QScrollBar:horizontal { height: 12px; background: transparent; margin: 0; }
QScrollBar::handle:horizontal { min-width: 30px; margin: 3px 2px; border-radius: @half(12,-3,-3)px; background: @scroll; }
QScrollBar::handle:hover { background: @scroll_hover; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }

QMenu { background: @surface; color: @text; border: 1px solid @edge; padding: 5px; icon-size: 16px; font-size: 12px; }
QMenu::item { padding: 7px 28px 7px 12px; border-radius: 5px; }
QMenu::icon { padding-left: 10px; }
QMenu::item:selected { background: @hover; }
QMenu::item:disabled { color: @faint; }
QMenu::separator { height: 1px; background: @line; margin: 5px 8px; }
QMenu::right-arrow { image: url(wcui:right.svg); width: 11px; height: 11px; right: 8px; }

QListWidget, QTreeWidget { background: @surface; color: @text; border: 1px solid @line; border-radius: 9px; padding: 4px;
    outline: 0; font-size: 12px; }
QListWidget::item, QTreeWidget::item { min-height: 28px; padding: 1px 4px; border-radius: 5px; }
QListWidget::text, QTreeWidget::text { position: absolute; left: @extra(3)px; }
QTreeWidget::branch:hover { background: @hover; }
QTreeWidget::branch:selected { background: @soft; }
QTreeWidget::branch:has-children:closed { image: url(wcui:right.svg); padding: 0 5px; }
QTreeWidget::branch:has-children:open { image: url(wcui:down.svg); padding: 0 5px; }
QListWidget::item:hover, QTreeWidget::item:hover { background: @hover; }
QListWidget::item:selected, QTreeWidget::item:selected { background: @soft; color: @accent_text; }
QProgressBar { min-height: 6px; max-height: 6px; border: none; border-radius: @half(6)px; background: @edge; }
QProgressBar::chunk { border-radius: @half(6)px; background: @accent; }

QFrame#box { background: @surface; border: 1px solid @line; border-radius: 11px; }
QFrame#row { background: @surface; border: 1px solid @line; border-radius: 10px; }
QFrame#row:hover { border-color: @soft_edge; }
QFrame#card { background: @surface; border: 2px solid @line; border-radius: 11px; }
QFrame#card:hover, QFrame#card:focus { border-color: @soft_edge; }
QFrame#card[sel="true"] { border-color: @accent; background: @soft; }
QFrame#notice { background: @warn_bg; border: 1px solid @warn_edge; border-radius: 9px; }
QFrame#notice QLabel { color: @warn; }
QFrame#toast { background: @tip; border-radius: 9px; }
QFrame#toast QLabel { color: @tip_text; }
QPushButton#toastUndo { background: transparent; border: none; color: #8FB8FF; font-weight: 600; padding: 4px 8px; min-height: 0; }
QPushButton#toastUndo:hover { text-decoration: underline; }
QFrame#helpPop { background: @tip; border: 1px solid @tip; }
QFrame#helpPop QLabel { color: @tip_text; font-size: 12px; }
QTabBar#lists { background: transparent; font-size: 13px; }
QTabBar#lists::tab { min-width: 34px; min-height: 18px; padding: 5px 13px; margin-right: 3px; border: 1px solid transparent;
    border-radius: 7px; background: transparent; color: @muted; }
QTabBar#lists::tab:hover { background: @hover; color: @text; }
QTabBar#lists::tab:selected { background: @surface; border-color: @edge; color: @text; font-weight: 600; }
QTabBar#lists:focus::tab:selected { border-color: @accent; }
QTabBar#lists QToolButton { background: @bg; border: 1px solid @line; border-radius: 6px; }
QLabel#herotitle { font-size: 18px; font-weight: 700; }
QLabel#herotitle[two="true"] { font-size: 15px; }
QPushButton#herosub { border: none; background: transparent; padding: 1px 0; min-height: 0; font-size: 12px;
    color: @muted; text-align: left; }
QPushButton#herosub:hover, QPushButton#herosub:focus { text-decoration: underline; }
QFrame#hero[on="true"] QLabel#herotitle { color: @on_accent; }
QFrame#hero[on="true"] QPushButton#herosub { color: #E8F0FF; }
QFrame#hero[on="true"] QLabel#keycap { background: rgba(255, 255, 255, 38); border-color: rgba(255, 255, 255, 80); color: white; }
QLineEdit#num { min-height: 16px; padding: 3px 4px; border-color: transparent; background: transparent; color: @text; }
QLineEdit#num:hover { border-color: @edge; background: @surface; }
QLineEdit#num:focus { border-color: @accent; background: @surface; }
QLineEdit#num:disabled { color: @faint; border-color: transparent; background: transparent; }
QLabel#name[off="true"] { color: @faint; }
QLabel#pickhint { background: @tip; color: @tip_text; border-radius: 7px; padding: 7px 11px; }
QLabel#check { background: rgba(20, 26, 38, 90); border: 2px solid white; border-radius: @half(24)px; }
QLabel#check[on="true"] { background: @accent; }
QLabel#thumb { background: @hover; border-radius: 7px; color: @muted; }
QLabel#title { font-size: 20px; font-weight: 700; }
QLabel#h1 { font-size: 18px; font-weight: 700; }
QLabel#h2 { font-weight: 700; }
QLabel#group { font-size: 12px; font-weight: 700; color: @muted; }
QLabel#note { font-size: 12px; color: @muted; }
QLabel#warn { font-size: 12px; color: @warn; }
QLabel#tag { background: @hover; color: @muted; border-radius: 5px; padding: 1px 6px; font-size: 11px; }
QLabel#tag[kind="on"] { background: @soft; color: @accent_text; }
QLabel#tag[kind="own"] { background: @warn_bg; color: @warn; border: 1px solid @warn_edge; font-weight: 600; }
QLabel#tag[kind="own"]:hover { border-color: @warn; text-decoration: underline; }
QLabel#badge { background: #E8833A; color: white; border-radius: 6px; padding: 2px 8px; font-size: 12px; font-weight: 600; }
QLabel#keycap { background: @sunken; color: @muted; border: 1px solid @edge; border-radius: 5px; padding: 1px 7px; font-size: 11px; }
QMessageBox QLabel#qt_msgbox_label { font-size: 14px; font-weight: 700; }
QMessageBox QLabel#qt_msgbox_informativelabel { color: @muted; font-size: 12px; }
"""

GLYPHS = {     # Windows 에 들어 있는 아이콘 글꼴의 글자(윈도우 10·11 공통)
    "settings": 0xE713, "add": 0xE710, "close": 0xE711, "delete": 0xE74D, "undo": 0xE7A7, "search": 0xE721,
    "refresh": 0xE72C, "monitor": 0xE7F4, "picture": 0xEB9F, "color": 0xE790, "bolt": 0xE945, "watch": 0xE916,
    "keyboard": 0xE765, "sliders": 0xE9E9, "wrench": 0xE90F, "pin": 0xE718, "check": 0xE73E, "accept": 0xE8FB,
    "question": 0xE9CE, "info": 0xE946, "warn": 0xE7BA, "power": 0xE7E8, "star": 0xE734, "people": 0xE716,
    "cast": 0xEC15, "crop": 0xE7A8, "window": 0xE737, "click": 0xE8B0, "eye": 0xE890, "update": 0xE895,
    "save": 0xE74E, "edit": 0xE70F, "right": 0xE76C, "home": 0xE80F, "lab": 0xEC7A, "video": 0xE714,
    "monitors": 0xEBC6, "bell": 0xEA8F, "bell_off": 0xE7ED, "work": 0xE821, "none": 0xE733, "remove": 0xE738,
}

_t = LIGHT
_k = 1.0
_scale = 1.0                # 화면 비율(1.0 = 100%)
_base, _pt = 1.0, 9.75      # 화면 비율 100% 일 때의 _k 와 글자 크기(pt)
_icon_font = None
_pix = {}
_filter = None


def c(name):
    return QColor(_t[name])


def hex_(name):
    return _t[name]


def is_dark():
    return _t is DARK


def px(n):
    return max(1, int(round(n * _k)))


def factor():
    """px() 가 곱하는 값."""
    return _k


def scale():
    """화면 비율(1.0 = 100%)."""
    return _scale


def _qpx(n):
    return n if abs(n) < 2 else round(n * _k)       # 1px 테두리는 그대로 둔다


def style_sheet():
    """QSS 를 지금 색과 크기로. @half(8,5,5) = 그 크기들을 더한 것의 절반(원·알약의 반지름: 반보다 1px 이라도 크면
    Qt 가 모서리를 각지게 그리므로 반올림한 크기로 셈한다). @extra(3) = Qt 가 3px 로 못박은 틈에 더할 크기."""
    s = re.sub(r"(-?\d+)px", lambda m: "%dpx" % _qpx(int(m.group(1))), QSS)
    s = re.sub(r"@half\(([-\d,]+)\)", lambda m: str(sum(_qpx(int(n)) for n in m.group(1).split(",")) // 2), s)
    s = re.sub(r"@extra\((\d+)\)", lambda m: str(max(0, _qpx(int(m.group(1))) - int(m.group(1)))), s)
    return re.sub(r"@([a-z_0-9]+)", lambda m: _t[m.group(1)], s)


def palette():
    p = QPalette()
    for role, name in ((QPalette.Window, "bg"), (QPalette.WindowText, "text"), (QPalette.Base, "surface"),
                       (QPalette.AlternateBase, "sunken"), (QPalette.Text, "text"), (QPalette.Button, "surface"),
                       (QPalette.ButtonText, "text"), (QPalette.BrightText, "on_accent"), (QPalette.Highlight, "accent"),
                       (QPalette.HighlightedText, "on_accent"), (QPalette.Link, "accent_text"),
                       (QPalette.PlaceholderText, "muted"), (QPalette.ToolTipBase, "tip"), (QPalette.ToolTipText, "tip_text"),
                       (QPalette.Midlight, "line"), (QPalette.Mid, "edge"), (QPalette.Dark, "edge_hover"),
                       (QPalette.Accent, "accent")):
        p.setColor(role, c(name))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        p.setColor(QPalette.Disabled, role, c("faint"))
    return p


# ------------------------------------------------------------------ 아이콘
def _paint_closed_eye(p, r, pen):
    """앱 아이콘과 같은 감은 눈."""
    w, h = r.width(), r.height()
    path = QPainterPath(QPointF(r.left() + w * 0.05, r.top() + h * 0.36))
    path.quadTo(QPointF(r.center().x(), r.top() + h * 0.86), QPointF(r.right() - w * 0.05, r.top() + h * 0.36))
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    p.drawPath(path)
    for x0, y0, x1, y1 in ((0.20, 0.515, 0.09, 0.68), (0.40, 0.60, 0.355, 0.80), (0.60, 0.60, 0.645, 0.80),
                           (0.80, 0.515, 0.91, 0.68)):
        p.drawLine(QPointF(r.left() + w * x0, r.top() + h * y0), QPointF(r.left() + w * x1, r.top() + h * y1))


def _paint_preview(p, r, color):
    """상대방에게 보이는 화면: 모니터 안의 눈과 그 앞의 사람. 20칸 눈금에 그린다(배율 100%에서 한 칸이 한 화소)."""
    u = r.width() / 20
    t = max(1.0, u)

    def at(x, y):
        return QPointF(r.left() + x * u, r.top() + y * u)

    def edge(v):                        # 선이 두 화소에 걸치지 않게
        return round(v * u - t / 2) + t / 2
    person = QPainterPath(at(11.5, 19.6))
    person.lineTo(at(11.5, 18.2))
    person.cubicTo(at(11.5, 13.8), at(19.3, 13.8), at(19.3, 18.2))
    person.lineTo(at(19.3, 19.6))
    person.addEllipse(at(15.4, 11.4), 2.1 * u, 2.1 * u)
    pupil = QPainterPath()
    pupil.addEllipse(at(8, 7.8), 1.8 * u, 1.8 * u)
    eye = QPainterPath(at(3.2, 7.8))
    eye.quadTo(at(8, 1.4), at(12.8, 7.8))
    eye.quadTo(at(8, 14.2), at(3.2, 7.8))
    for shape in (person, pupil):
        p.fillPath(shape, color)
    pen = QPen(color, t)
    pen.setJoinStyle(Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    p.drawPath(eye)
    around, rest = QPainterPathStroker(QPen(color, 3 * u)).createStroke(person), QPainterPath()
    around.setFillRule(Qt.WindingFill)
    rest.addRect(r.adjusted(-2, -2, 2, 2))
    p.setClipPath(rest.subtracted(around))      # 모니터 테두리는 사람 둘레에서 끊는다
    p.drawRoundedRect(QRectF(r.left() + edge(.5), r.top() + edge(1.5), r.width() - 2 * edge(.5), edge(14.5) - edge(1.5)),
                      2 * u, 2 * u)


def paint_icon(p, name, rect, color):
    """rect(QRectF) 안에 아이콘을 그린다. 어떤 배율에서도 또렷하다."""
    p.save()
    p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
    if name == "hidden":
        pen = QPen(color, max(1.0, rect.width() * 0.085))
        pen.setCapStyle(Qt.RoundCap)
        _paint_closed_eye(p, rect, pen)
    elif name == "preview":
        _paint_preview(p, rect, color)
    else:
        f = QFont(_icon_family())
        f.setPixelSize(max(1, int(round(rect.height()))))
        p.setFont(f)
        p.setPen(color)
        p.drawText(rect.adjusted(-4, -4, 4, 4), Qt.AlignCenter, chr(GLYPHS[name]))
    p.restore()


def _icon_family():
    global _icon_font
    if _icon_font is None:
        have = set(QFontDatabase.families())
        _icon_font = next((f for f in ("Segoe Fluent Icons", "Segoe MDL2 Assets") if f in have), "Segoe MDL2 Assets")
    return _icon_font


def pixmap(name, size, color="text", dpr=1.0):
    col = _t.get(color, color)
    key = (name, size, col, dpr)
    pm = _pix.get(key)
    if pm is None:
        n = max(1, int(round(size * dpr)))
        pm = QPixmap(n, n)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        paint_icon(p, name, QRectF(0, 0, n, n), QColor(col))
        p.end()
        pm.setDevicePixelRatio(dpr)
        _pix[key] = pm
    return pm


def _padded(pm, gap, dpr):
    """오른쪽에 빈칸을 붙인다(단추 글자와 아이콘 사이를 벌리려고)."""
    if not gap:
        return pm
    out = QPixmap(pm.width() + int(round(gap * dpr)), pm.height())
    out.fill(Qt.transparent)
    p = QPainter(out)
    p.drawPixmap(QRectF(0, 0, pm.width(), pm.height()), pm, QRectF(0, 0, pm.width(), pm.height()))
    p.end()
    out.setDevicePixelRatio(dpr)
    return out


def icon(name, color="text", size=16, gap=0):
    ic = QIcon()
    for r in sorted({1.0, 2.0} | {s.devicePixelRatio() for s in QGuiApplication.screens()}):
        ic.addPixmap(_padded(pixmap(name, px(size), color, r), gap, r), QIcon.Normal)
        ic.addPixmap(_padded(pixmap(name, px(size), "faint", r), gap, r), QIcon.Disabled)
    return ic


def set_icon(button, name, color="text", size=16, gap=0):
    """단추에 아이콘을 단다. 밝게/어둡게나 화면 비율이 바뀌면 같이 바뀐다. gap = 글자와의 사이."""
    button.setProperty("wcIcon", [name, color, size, gap])
    gap = px(gap) if gap else 0
    button.setIcon(icon(name, color, size, gap))
    button.setIconSize(QSize(px(size) + gap, px(size)))


def animations_on():
    """Windows 의 '애니메이션 효과'를 켜 두었는가."""
    v = ctypes.c_int(1)
    try:
        ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(v), 0)
    except (OSError, AttributeError):
        pass
    return bool(v.value)


# ------------------------------------------------------------------ 창 겉모습(제목 줄 색·둥근 모서리)
def _dwm(hwnd, attr, value):
    v = ctypes.c_int(value)
    try:
        ctypes.windll.dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(hwnd), attr, ctypes.byref(v), 4)
    except (OSError, AttributeError):
        pass


def polish_window(w):
    """제목 줄을 창 배경과 같은 색으로(윈도우 11), 메뉴·도움말은 모서리를 둥글게. 윈도우 10 에서는 아무 일도 없다."""
    hwnd = int(w.winId())
    if w.windowType() in (Qt.Popup, Qt.ToolTip):
        _dwm(hwnd, 33, 3)                                       # 모서리: 작게 둥글게
    elif w.windowType() in (Qt.Window, Qt.Dialog):
        col = c("bg")
        _dwm(hwnd, 20, int(is_dark()))
        _dwm(hwnd, 35, col.red() | col.green() << 8 | col.blue() << 16)


_BOX_ICONS = {QMessageBox.Question: ("question", "accent"), QMessageBox.Information: ("info", "accent"),
              QMessageBox.Warning: ("warn", "warn"), QMessageBox.Critical: ("warn", "danger")}


def box_icon(box, spec):
    """확인·알림 창의 아이콘."""
    box.setProperty("wcBox", list(spec))
    box.setIconPixmap(pixmap(spec[0], px(30), spec[1], box.devicePixelRatioF()))


class _Windows(QObject):
    def eventFilter(self, o, ev):
        t = ev.type()
        if t == QEvent.Show and isinstance(o, QWidget) and o.isWindow():
            polish_window(o)
        elif t == QEvent.Polish and isinstance(o, QMessageBox) and o.icon() in _BOX_ICONS:
            box_icon(o, _BOX_ICONS[o.icon()])
        return False


# ------------------------------------------------------------------ 켜기
def _system_dark():
    return QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark


def apply(dark=None):
    """지금 테마로 앱 전체를 칠한다. dark=None 이면 Windows 설정을 따른다."""
    global _t
    app = QApplication.instance()
    _t = DARK if (_system_dark() if dark is None else dark) else LIGHT
    app.setPalette(palette())
    app.setStyleSheet(style_sheet())
    for w in app.allWidgets():
        spec = w.property("wcIcon")
        if spec:
            set_icon(w, *spec)
        if hasattr(w, "recolored"):         # 색이 든 그림을 만들어 둔 위젯
            w.recolored()
        if w.isWindow() and w.isVisible():
            polish_window(w)
        w.update()


def set_scale(percent):
    """글자와 크기를 이 비율로(100 = 보통). 이미 만들어 둔 창은 scale.Scaler 가 고친다."""
    global _k, _scale
    app = QApplication.instance()
    _scale = percent / 100.0
    _k = _base * _scale
    f = QFont(app.font())
    f.setPointSizeF(_pt * _scale)
    app.setFont(f)
    _pix.clear()
    app.setStyleSheet(style_sheet())


def setup(app, dark=None):
    global _base, _pt, _filter
    from .config import asset_path
    QDir.setSearchPaths("wcui", [asset_path("assets/ui")])
    f = QFont("Malgun Gothic")
    f.setPointSizeF(max(9.0, app.font().pointSizeF()) * 13 / 12)
    app.setFont(f)
    _base, _pt = max(0, QFontInfo(f).pixelSize()) / 13.0 or 1.0, f.pointSizeF()
    set_scale(100)
    if _filter is None:
        _filter = _Windows()
        app.installEventFilter(_filter)
        QGuiApplication.styleHints().colorSchemeChanged.connect(lambda _s: apply())
    apply(dark)
