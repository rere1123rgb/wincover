# -*- coding: utf-8 -*-
"""실험실 창(시험 중인 기능), 거리 맞추기 창, 스포이트.

메인 창과 따로 두는 창이다. 기능은 이 창이 열려 있는 동안 시험용 영역(엔진 명령 lab_panel)에서만 보이고, 켰는지는 저장하지 않는다.
조절한 값은 cfg["lab"][이름]에 담고(core.set_lab), 엔진이 그림을 그릴 때 읽는다. 그림은 labfx 가 만든다.
gui.py 를 다시 불러오지 않는다(순환 방지). core 는 덕 타이핑으로 쓴다:
core.cfg, core.engine, core.changed, core.set_lab(key, value), core.set_value(key, value),
core.region_active(우리 창을 잠깐 숨기는 신호).
"""
import ctypes
import math
from ctypes import wintypes as wt

from PIL import Image
from PySide6.QtCore import QRect, Qt, QTimer
from PySide6.QtGui import (QColor, QCursor, QFont, QFontMetrics, QGuiApplication, QImage, QPainter, QPixmap)
from PySide6.QtWidgets import (QApplication, QColorDialog, QComboBox, QDialog, QHBoxLayout, QLabel, QVBoxLayout,
                               QWidget)

from . import engine as eng
from . import labfx, theme
from .controls import OnScreen, Page, Row, button, label, repolish, run, set_checked, set_quietly
from .scale import fix_size
from .theme import px
from .widgets import SliderRow, any_hwnd

_user32 = ctypes.windll.user32
_user32.GetAsyncKeyState.restype = ctypes.c_short
_user32.GetCursorPos.argtypes = [ctypes.POINTER(wt.POINT)]
VK_LBUTTON, VK_ESCAPE = 0x01, 0x1B

STEPS = (10, 30, 50, 70, 90)       # 거리 맞추기의 번호마다 보이는 거리(cfg["lab"]["distance"])
TOP_NOTE = "아직 시험 중인 기능이에요.\n‘시험하기’를 누르면 화면에 시험용 영역이 생기고, 이 창을 닫으면 사라져요."
MOVE_NOTE = "파란 제목 줄(⠿)을 끌어서 글이나 사진 위로 옮겨 보세요."
FEATURES = (    # (이름, 제목, 설명)
    ("scale", "보이는 거리 조절", "‘가까이서만’에서 글자가 얼마나 멀리서도 읽히게 할지 정해요."),
    ("blobs", "사진·그림 지우기", "‘가까이서만’에서 글자만 남기고 사진과 그림은 지워요."),
    ("hybrid", "위장 화면에 진짜 글자 겹치기", "위장 화면 위에 진짜 글자를 옅게 겹쳐요. 멀리서는 위장 화면만 보여요."),
    ("darkband", "아주 어둡게 보이기", "화면을 아주 어둡게 해서 옆이나 뒤에서는 잘 안 보이게 해요."),
    ("recolor", "색 바꾸기", "화면 색을 바꿔서 알아보기 어렵게 해요."))
SLIDERS = {"scale": ("distance", "보이는 거리"), "hybrid": ("letters", "글자 진하기"), "darkband": ("dark", "강도")}     # 기능: (값, 이름)
RECOLORS = (("invert", "색 뒤집기", ""),
            ("swap", "색 섞기", "빨강을 파랑으로 바꾸는 식으로 색을 서로 바꿔요."),
            ("paper", "흰 종이 문서처럼", ""),
            ("tint", "주변 색에 맞추기", "창 둘레와 비슷한 색으로 맞춰서 눈에 덜 띄게 해요."))
SAMPLE_KO = ("창가리기 시험 글입니다. 가까이서는 이 글씨의 윤곽이 읽히고, 두세 걸음 떨어지면 "
             "읽히지 않고 회색 판으로 보이는 정도를 찾아 보세요.")
SAMPLE_EN = ("The quick brown fox jumps over the lazy dog. Pack my box with five dozen liquor "
             "jugs. 0123456789 Meeting notes, budget, schedule.")


def cursor_phys():
    """커서 위치(물리 픽셀)."""
    p = wt.POINT()
    _user32.GetCursorPos(ctypes.byref(p))
    return p.x, p.y


def pil_to_pixmap(im, dpr):
    im = im.convert("RGB")
    w, h = im.size
    qi = QImage(im.tobytes(), w, h, w * 3, QImage.Format_RGB888).copy()
    pm = QPixmap.fromImage(qi)
    pm.setDevicePixelRatio(dpr)
    return pm


def render_sample(width_px, dpr):
    """한글·영어 시험 문단을 사용자의 보통 글꼴 크기로 그린 PIL 이미지(물리 픽셀, 흰 바탕). 높이는 글에 맞춘다."""
    font = QFont(QApplication.font())
    ps = font.pointSizeF() / theme.scale()      # 다른 프로그램의 글자는 화면 비율을 따르지 않는다
    if ps <= 0:
        ps = 9.0
    # 글꼴 크기(pt)는 물리 픽셀 기준으로 그려야 화면에서 읽는 크기와 같다
    font.setPixelSize(max(8, int(round(ps * 96.0 / 72.0 * dpr))))
    m, text, how = font.pixelSize(), SAMPLE_KO + "\n\n" + SAMPLE_EN, Qt.TextWordWrap | Qt.AlignTop | Qt.AlignLeft
    h_px = QFontMetrics(font).boundingRect(QRect(0, 0, width_px - 2 * m, 100000), how, text).height() + 2 * m
    qi = QImage(width_px, h_px, QImage.Format_RGB32)
    qi.fill(QColor("white"))
    p = QPainter(qi)
    p.setRenderHint(QPainter.TextAntialiasing)
    p.setFont(font)
    p.setPen(QColor(20, 20, 20))
    p.drawText(QRect(m, m, width_px - 2 * m, h_px - 2 * m), how, text)
    p.end()
    ptr = qi.constBits()
    return Image.frombuffer("RGBA", (width_px, h_px), bytes(ptr), "raw", "BGRA", qi.bytesPerLine(),
                            1).convert("RGB")


# ------------------------------------------------------------------ 거리 맞추기
class CalibDialog(QDialog):
    """두 단계로 보이는 거리(distance)를 고른다. 미리보기는 시험용 영역과 똑같이 그린다."""

    def __init__(self, core, parent=None):
        super().__init__(parent)
        self.core = core
        self.setWindowTitle("거리 맞추기")
        self.setModal(True)
        self.scr = (parent.screen() if parent is not None else None) or QGuiApplication.primaryScreen()
        self.dpr = float(self.scr.devicePixelRatio())
        self.step = 1
        self.first = 2
        self.sel = 2
        self.result = None
        self._build_src()

        lay = self._lay = QVBoxLayout(self)
        lay.setContentsMargins(px(20), px(18), px(20), px(16))
        lay.setSpacing(px(10))
        self.sub = label("", "note")
        self.title = label("", "h2", wrap=True)
        lay.addWidget(self.sub)
        lay.addWidget(self.title)
        self.view = QLabel()
        self.view.setAlignment(Qt.AlignCenter)
        self.view.setFixedSize(self.logical_w, self.logical_h)
        self.view.rescaled = self._fit_view
        lay.addWidget(self.view, 0, Qt.AlignHCenter)
        row = QHBoxLayout()
        row.setSpacing(px(8))
        row.addWidget(label("흐리게", "note"))
        self.btns = []
        for i in range(len(STEPS)):
            b = button(str(i + 1), on_click=lambda k=i: self._choose(k))
            b.setCheckable(True)
            self.btns.append(b)
            row.addWidget(b, 1)
        row.addWidget(label("진하게", "note"))
        lay.addLayout(row)
        self.warn = label("", "warn", wrap=True)
        lay.addWidget(self.warn)
        bot = QHBoxLayout()
        bot.setSpacing(px(8))
        self.btn_next = button("다음", "primary", on_click=self._next)
        self.btn_cancel = button("취소", on_click=self.reject)
        bot.addStretch(1)
        bot.addWidget(self.btn_next)
        bot.addWidget(self.btn_cancel)
        lay.addLayout(bot)
        self._enter_step(1)

    def _build_src(self):
        self.logical_w = max(px(320), min(px(600), int(self.scr.availableGeometry().width() * 0.8)))
        self.src = render_sample(round(self.logical_w * self.dpr), self.dpr)
        self.logical_h = math.ceil(self.src.height / self.dpr)
        self.cache = {}

    def _preview(self, k):
        if k not in self.cache:
            m = labfx.margin(self.dpr)
            out = labfx.near(labfx.widen(self.src, m, m, m, m), (0, 0), self.dpr, labfx.gain(STEPS[k]))
            self.cache[k] = pil_to_pixmap(out, self.dpr)
        return self.cache[k]

    def _enter_step(self, step):
        self.step = step
        self.sub.setText("%d / 2" % step)
        if step == 1:
            self.title.setText("평소 앉는 자리에서 읽을 수 있는 가장 흐린 번호를 고르세요.")
            self.btn_next.setText("다음")
            self.sel = 2
        else:
            self.title.setText("두세 걸음 물러나서, 읽을 수 없는 가장 진한 번호를 고르세요.")
            self.btn_next.setText("완료")
            self.sel = self.first
        self.warn.setText("")
        self._choose(self.sel)
        self._fit()

    def _fit(self):
        m = self._lay.contentsMargins()
        w = self.logical_w + m.left() + m.right() + 4
        fix_size(self, w, self._lay.totalHeightForWidth(w) + 2)

    rescaled = _fit

    def _fit_view(self):
        self._build_src()
        self.view.setFixedSize(self.logical_w, self.logical_h)
        self._choose(self.sel)

    def _choose(self, k):
        self.sel = k
        for i, b in enumerate(self.btns):
            b.setChecked(i == k)
            b.setObjectName("primary" if i == k else "")
            repolish(b)
        self.view.setPixmap(self._preview(k))

    def _next(self):
        if self.step == 1:
            self.first = self.sel
            self._enter_step(2)
            return
        if self.sel < self.first:
            # 가까이서 읽히는 가장 흐린 것보다 멀리서 안 읽히는 가장 진한 것이 더 흐리면
            # 둘을 함께 만족하는 값이 없다. 1단계 값을 그대로 쓴다.
            self.warn.setText("두 답이 서로 맞지 않아서 1단계에서 고른 %d번으로 정했어요." % (self.first + 1))
            self.btn_next.setEnabled(False)
            self.btn_cancel.setText("닫기")
            self._save(STEPS[self.first])
            return
        self._save((STEPS[self.first] + STEPS[self.sel]) // 2)
        self.accept()

    def _save(self, distance):
        self.result = distance
        self.core.set_lab("distance", distance)


# ------------------------------------------------------------------ 스포이트
class EyedropperHint(QLabel):
    """커서 옆에 따라다니는 안내 + 지금 가리키는 색 견본."""

    def __init__(self):
        super().__init__()
        self.setWindowFlags(Qt.ToolTip | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                            | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setTextFormat(Qt.RichText)
        self.setObjectName("pickhint")
        self._last = None

    def follow(self, color):
        c = color or "#808080"
        text = ("가져올 색을 클릭하세요 (취소: Esc)<br>"
                "<span style='color:%s; font-size:%dpx'>&#9608;&#9608;&#9608;</span> %s"
                % (c, px(20), c if color else "읽을 수 없는 곳"))
        if text != self._last:
            self._last = text
            self.setText(text)
            self.adjustSize()
        pos = QCursor.pos()
        scr = QGuiApplication.screenAt(pos) or QGuiApplication.primaryScreen()
        av = scr.availableGeometry()
        x, y = pos.x() + 22, pos.y() + 26
        if x + self.width() > av.right():
            x = pos.x() - self.width() - 12
        if y + self.height() > av.bottom():
            y = pos.y() - self.height() - 12
        self.move(x, y)
        if not self.isVisible():
            self.show()


class Eyedropper:
    """우리 창을 잠깐 숨기고 화면에서 색 하나를 고른다. 끝나면 on_done(색 또는 None)."""

    def __init__(self, core, on_done):
        self.core = core
        self.on_done = on_done
        self.hint = EyedropperHint()
        self.timer = QTimer()
        self.timer.setInterval(30)
        self.timer.timeout.connect(self._tick)
        self.left = bool(_user32.GetAsyncKeyState(VK_LBUTTON) & 0x8000)
        self.esc = bool(_user32.GetAsyncKeyState(VK_ESCAPE) & 0x8000)
        self.t = 0
        self.active = True
        core.region_active.emit(True)           # 우리 창은 모두 숨긴다
        QTimer.singleShot(150, self._start)     # 창이 사라질 때까지 조금 기다린다

    def _start(self):
        if self.active:
            self.core.engine.post("shield", True, any_hwnd())   # 고르는 클릭이 아래 프로그램에 가지 않게
            self.core.shield_clicked.connect(self._on_click)
            self.timer.start()

    def _on_click(self, which):
        if not self.active:
            return
        self.hint.hide()
        self._finish(self._color() if which == "left" else None)

    def _color(self):
        x, y = cursor_phys()
        try:
            return eng.screen_pixel(x, y)
        except Exception:
            return None

    def _tick(self):
        self.t += 30
        color = self._color()
        self.hint.follow(color)
        left = bool(_user32.GetAsyncKeyState(VK_LBUTTON) & 0x8000)
        esc = bool(_user32.GetAsyncKeyState(VK_ESCAPE) & 0x8000)
        if self.t > 60000 or (esc and not self.esc):
            self._finish(None)
            return
        if left and not self.left:
            self.hint.hide()
            self._finish(self._color())
            return
        self.left, self.esc = left, esc

    def _finish(self, color):
        if not self.active:
            return
        self.active = False
        self.timer.stop()
        try:
            self.core.shield_clicked.disconnect(self._on_click)
        except (RuntimeError, TypeError):
            pass
        self.core.engine.post("shield", False)
        self.hint.hide()
        self.hint.deleteLater()
        self.core.region_active.emit(False)
        self.on_done(color)

    def cancel(self):
        self._finish(None)


# ------------------------------------------------------------------ 실험실 창
class LabWindow(QWidget, OnScreen):
    def __init__(self, core):
        super().__init__()
        self.core = core
        self.setWindowTitle("실험실")
        self.setAttribute(Qt.WA_QuitOnClose, False)
        self._dropper = None
        self._calib = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(px(16), px(16), px(6), 0)
        lay.setSpacing(px(10))
        top = label(TOP_NOTE, "note", wrap=True)
        top.setContentsMargins(px(4), 0, px(14), 0)
        lay.addWidget(top)
        page = Page()
        lay.addWidget(page, 1)
        box = page.box()
        self.try_btns, self.extras, self.sliders = {}, {}, {}
        for key, title, desc in FEATURES:
            b = button("시험하기", on_click=lambda k=key: self.toggle_feature(k))
            b.setCheckable(True)
            self.try_btns[key] = b
            row = box.add(Row(title, b, note=desc))
            w = row.add_below(QWidget())            # 시험 중일 때만 보이는 조절 칸
            xl = QVBoxLayout(w)
            xl.setContentsMargins(0, 0, 0, px(4))
            xl.setSpacing(px(8))
            self.extras[key] = w
            xl.addWidget(label(MOVE_NOTE, wrap=True))
            if key in SLIDERS:
                name, text = SLIDERS[key]
                sl = self.sliders[name] = SliderRow(text, 0, 100)
                sl.moved.connect(lambda v, n=name: self.core.set_lab(n, v))
                xl.addWidget(sl)
            if key == "scale":
                xl.addWidget(button("직접 보면서 맞추기…", on_click=self.open_calib), 0, Qt.AlignLeft)
            elif key == "recolor":
                self._recolor_controls(xl)
        self.setMinimumSize(px(400), px(320))
        core.changed.connect(self.refresh)
        self.refresh()

    # ---- 부품
    def _recolor_controls(self, xl):
        self.recolor = QComboBox()
        for key, text, _d in RECOLORS:
            self.recolor.addItem(text, key)
        self.recolor.setAccessibleName("색 바꾸기")
        self.recolor.activated.connect(self._recolor_activated)
        xl.addWidget(self.recolor, 0, Qt.AlignLeft)
        self.recolor_note = label("", "note", wrap=True)
        xl.addWidget(self.recolor_note)
        self.tint_box = QWidget()
        bl = QVBoxLayout(self.tint_box)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(px(8))
        self.swatch = QLabel()
        self.swatch.setFixedSize(px(30), px(22))
        self.tint_lbl = label("", "note")
        self.btn_tint_auto = button("자동으로 맞추기", on_click=lambda: self.core.set_lab("tint_color", ""))
        self.btn_drop = button("화면에서 가져오기", on_click=self.start_dropper)
        self.btn_tint_pick = button("색 선택…", on_click=self._tint_dialog)
        for line in ((self.swatch, self.tint_lbl, self.btn_tint_auto), (self.btn_drop, self.btn_tint_pick)):
            br = QHBoxLayout()
            br.setSpacing(px(8))
            for w in line:
                br.addWidget(w)
            br.addStretch(1)
            bl.addLayout(br)
        xl.addWidget(self.tint_box)

    # ---- 시험용 영역
    def region(self):
        """지금 화면에 있는 시험용 영역(없으면 None)."""
        return next((t for t in self.core.targets() if t.get("special") == "lab"), None)

    def toggle_feature(self, key):
        if key == (self.region() or {}).get("lab"):
            self.stop_feature()
        else:
            self.try_feature(key)

    def stop_feature(self):
        self.core.engine.post("lab_panel", None)

    def try_feature(self, key):
        """시험용 영역을 그 기능으로 만들거나 바꾼다."""
        title = next(t for k, t, _d in FEATURES if k == key)
        self.core.engine.post("lab_panel", key, title, eng.window_rect(int(self.winId())))

    # ---- 값 읽기·쓰기
    def lab(self):
        return labfx.values(self.core.cfg.get("lab"))

    def refresh(self):
        lab, now = self.lab(), self.region() or {}
        for k, b in self.try_btns.items():
            on = k == now.get("lab")
            set_checked(b, on)
            if b.objectName() != ("primary" if on else ""):
                b.setText("그만하기" if on else "시험하기")
                b.setObjectName("primary" if on else "")
                repolish(b)
            self.extras[k].setVisible(on)
        for name, sl in self.sliders.items():
            sl.set_value(lab[name])
        i = self.recolor.findData(lab["recolor"])
        if self.recolor.currentIndex() != i:
            set_quietly(self.recolor, self.recolor.setCurrentIndex, i)
        desc = RECOLORS[i][2]
        self.recolor_note.setText(desc)
        self.recolor_note.setVisible(bool(desc))
        self.tint_box.setVisible(lab["recolor"] == "tint")
        col = lab["tint_color"] or now.get("tint")
        self.swatch.setStyleSheet("background: %s; border: 1px solid %s; border-radius: 5px;"
                                  % (col or "#808080", theme.hex_("edge_hover")))
        self.tint_lbl.setText("선택한 색" if lab["tint_color"] else "자동으로 맞춘 색")
        self.btn_tint_auto.setVisible(bool(lab["tint_color"]))

    def _recolor_activated(self, i):
        self.core.set_lab("recolor", self.recolor.itemData(i))

    # ---- 색
    def _tint_dialog(self):
        cur = QColor(self.lab()["tint_color"] or "#808080")
        c = QColorDialog.getColor(cur, self, "색 선택")
        if c.isValid():
            self.core.set_lab("tint_color", c.name())

    def start_dropper(self):
        if self._dropper is not None and self._dropper.active:
            return
        self._dropper = Eyedropper(self.core, self._dropped)

    def _dropped(self, color):
        if color:
            self.core.set_lab("tint_color", color)

    # ---- 거리 맞추기
    def open_calib(self):
        d = CalibDialog(self.core, self)
        self._calib = d
        run(d)
        self._calib = None
        self.refresh()

    def closeEvent(self, ev):
        if self._dropper is not None and self._dropper.active:
            self._dropper.cancel()
        self.stop_feature()         # 숨기기만 한 때(색을 고르는 동안)에는 그대로 둔다
        super().closeEvent(ev)
