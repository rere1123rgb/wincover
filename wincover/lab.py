# -*- coding: utf-8 -*-
"""실험실 창(시험 중인 기능), 거리 맞추기 창, 스포이트.

메인 창과 따로 두는 창이다. 값은 cfg["lab"][이름]에 담고(core.set_lab), 엔진이 그림을 그릴 때 읽는다.
gui.py 를 다시 불러오지 않는다(순환 방지). core 는 덕 타이핑으로 쓴다:
core.cfg, core.engine, core.changed, core.set_lab(key, value), core.set_value(key, value),
core.region_active(우리 창을 잠깐 숨기는 신호).
"""
import ctypes
from ctypes import wintypes as wt

from PIL import Image
from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import (QColor, QCursor, QFont, QGuiApplication, QImage, QPainter, QPixmap)
from PySide6.QtWidgets import (QApplication, QColorDialog, QComboBox, QDialog, QHBoxLayout, QLabel, QSlider,
                               QVBoxLayout, QWidget)

from . import engine as eng
from . import theme
from .controls import OnScreen, Page, Row, button, label, repolish, set_checked, set_quietly
from .theme import px
from .widgets import SliderValue, any_hwnd, default_decoy

_user32 = ctypes.windll.user32
_user32.GetAsyncKeyState.restype = ctypes.c_short
_user32.GetCursorPos.argtypes = [ctypes.POINTER(wt.POINT)]
VK_LBUTTON, VK_ESCAPE = 0x01, 0x1B

SCALES = (0.6, 0.8, 1.0, 1.4, 1.9)
TOP_NOTE = "아직 시험 중인 기능이에요. 시험용 영역이 생기면 끌어서 시험할 화면 위에 올려 보세요."
FEATURES = (    # (이름, 제목, 설명)
    ("hybrid", "위장 화면에 진짜 글자 겹치기", "위장 화면 위에 진짜 글자를 옅게 겹쳐요. 멀리서는 위장 화면만 보여요."),
    ("autosize", "글자 크기에 자동으로 맞추기", "창 속 글자 크기를 재서 ‘가까이서만 보이기’를 알맞게 맞춰요."),
    ("scale", "보이는 거리 조절", "‘가까이서만 보이기’에서 얼마나 멀리까지 읽히게 할지 정해요."),
    ("blobs", "사진·큰 그림 더 가리기", "‘가까이서만 보이기’에서 사진이나 큰 아이콘을 알아보기 어렵게 해요."),
    ("darkband", "아주 어둡게 보이기", "옆에서 보면 화면이 어두워 잘 안 보여요. IPS·OLED 모니터에서는 거의 차이가 없어요."),
    ("recolor", "색 바꾸기", "화면 색을 바꿔서 알아보기 어렵게 해요."))


def _test_styles():
    """기능별로 시험용 가림판에 줄 기본 가림 효과."""
    near = {"cover_mode": "near", "gray": True}
    return {"hybrid": {"cover_mode": "decoy", "decoy_image": default_decoy()},
            "autosize": dict(near, strength=60), "scale": dict(near, strength=60),
            "blobs": dict(near), "darkband": dict(near, strength=30),
            "recolor": {"cover_mode": "blur", "strength": 20}}


RECOLORS = (("off", "끔", ""),
            ("invert", "색 뒤집기", ""),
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


def render_sample(width_px, h_px, dpr):
    """한글·영어 시험 문단을 사용자의 보통 글꼴 크기로 그린 PIL 이미지(물리 픽셀, 흰 바탕)."""
    font = QFont(QApplication.font())
    ps = font.pointSizeF()
    if ps <= 0:
        ps = 9.0
    font.setPointSizeF(ps)
    qi = QImage(width_px, h_px, QImage.Format_RGB32)
    qi.fill(QColor("white"))
    p = QPainter(qi)
    p.setRenderHint(QPainter.TextAntialiasing)
    # 글꼴 크기(pt)는 물리 픽셀 기준으로 그려야 화면에서 읽는 크기와 같다
    font.setPixelSize(max(8, int(round(ps * 96.0 / 72.0 * dpr))))
    p.setFont(font)
    p.setPen(QColor(20, 20, 20))
    m = int(font.pixelSize() * 0.8)
    r = QRectF(m, m, width_px - 2 * m, h_px - 2 * m)
    p.drawText(r, Qt.TextWordWrap | Qt.AlignTop | Qt.AlignLeft, SAMPLE_KO + "\n\n" + SAMPLE_EN)
    p.end()
    ptr = qi.constBits()
    return Image.frombuffer("RGBA", (width_px, h_px), bytes(ptr), "raw", "BGRA", qi.bytesPerLine(),
                            1).convert("RGB")


# ------------------------------------------------------------------ 거리 맞추기
class CalibDialog(QDialog):
    """두 단계로 '가까이서만 보이기'의 글자 크기 배율(near_scale)을 고른다."""

    def __init__(self, core, parent=None):
        super().__init__(parent)
        self.core = core
        self.setWindowTitle("거리 맞추기")
        self.setModal(True)
        scr = (parent.screen() if parent is not None else None) or QGuiApplication.primaryScreen()
        self.dpr = float(scr.devicePixelRatio())
        av = scr.availableGeometry()
        self.logical_w = max(px(320), min(px(600), int(av.width() * 0.8)))
        self.logical_h = max(px(130), min(int(self.logical_w * 0.46), int(av.height() * 0.9) - px(230)))
        self.step = 1
        self.first = 2
        self.sel = 2
        self.result = None
        self._build_src()

        lay = QVBoxLayout(self)
        lay.setContentsMargins(px(20), px(18), px(20), px(16))
        lay.setSpacing(px(10))
        self.sub = label("", "note")
        self.title = label("", "h2", wrap=True)
        lay.addWidget(self.sub)
        lay.addWidget(self.title)
        self.view = QLabel()
        self.view.setAlignment(Qt.AlignCenter)
        self.view.setFixedSize(self.logical_w, self.logical_h)
        lay.addWidget(self.view, 0, Qt.AlignHCenter)
        row = QHBoxLayout()
        row.setSpacing(px(8))
        row.addWidget(label("흐리게", "note"))
        self.btns = []
        for i in range(len(SCALES)):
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
        self.src = render_sample(round(self.logical_w * self.dpr), round(self.logical_h * self.dpr), self.dpr)
        self.cache = {}

    def _preview(self, k):
        if k not in self.cache:
            cfg = self.core.cfg
            f = 7.0 * SCALES[k] * self.dpr
            out = eng.near_filter(self.src, int(cfg.get("strength", 40)), f)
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
            self.sel = min(len(SCALES) - 1, max(0, self.first - 1))
        self.warn.setText("")
        self._choose(self.sel)
        lay = self.layout()
        m = lay.contentsMargins()
        w = self.logical_w + m.left() + m.right() + 4
        self.setFixedWidth(w)
        self.setFixedHeight(lay.totalHeightForWidth(w) + 2)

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
        far = self.sel
        if far < self.first:
            # 가까이서 읽히는 가장 희미한 것보다 먼 데서 안 읽히는 가장 진한 것이 더 희미하면
            # 둘을 함께 만족하는 값이 없다. 1단계 값을 그대로 쓴다.
            scale = SCALES[self.first]
            self.warn.setText("두 답이 서로 맞지 않아서 1단계에서 고른 %d번으로 정했어요." % (self.first + 1))
            self.btn_next.setEnabled(False)
            self.btn_cancel.setText("닫기")
            self.result = scale
            self.core.set_lab("near_scale", scale)
            return
        scale = round((SCALES[self.first] + SCALES[far]) / 2.0, 2)
        self.result = scale
        self.core.set_lab("near_scale", max(0.4, min(2.5, scale)))
        self.accept()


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
                "<span style='color:%s; font-size:20px'>&#9608;&#9608;&#9608;</span> %s"
                % (c, c if color else "읽을 수 없는 곳"))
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
        self._cur = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(px(16), px(16), px(6), 0)
        lay.setSpacing(px(10))
        top = label(TOP_NOTE, "note", wrap=True)
        top.setContentsMargins(px(4), 0, px(14), 0)
        lay.addWidget(top)
        page = Page()
        lay.addWidget(page, 1)
        box = page.box()
        self.try_btns, self.extras = {}, {}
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
            if key == "autosize":
                self.pitch_lbl = label("", "note")
                xl.addWidget(self.pitch_lbl)
            elif key == "scale":
                self._scale_controls(xl)
            elif key == "recolor":
                self._recolor_controls(xl)
        self.setMinimumSize(px(400), px(320))
        self._tick_t = QTimer(self, interval=1000)
        self._tick_t.timeout.connect(self._update_live)
        core.changed.connect(self.refresh)
        self.refresh()

    # ---- 부품
    def _scale_controls(self, xl):
        r = QHBoxLayout()
        r.setSpacing(px(8))
        self.scale_slider = QSlider(Qt.Horizontal)
        self.scale_slider.setRange(40, 250)
        self.scale_slider.setPageStep(10)
        self.scale_slider.setAccessibleName("보이는 거리")
        self.scale_slider.valueChanged.connect(self._scale_changed)
        self.scale_val = SliderValue().bind(self.scale_slider, 100)
        self.scale_val.setAccessibleName("보이는 거리")
        r.addWidget(label("가까이", "note"))
        r.addWidget(self.scale_slider, 1)
        r.addWidget(label("멀리", "note"))
        r.addWidget(self.scale_val)
        xl.addLayout(r)
        rb = QHBoxLayout()
        rb.setSpacing(px(8))
        self.btn_wiz = button("직접 보면서 맞추기…", on_click=self.open_calib)
        self.btn_scale_reset = button("기본값으로", on_click=lambda: self.core.set_lab("near_scale", 1.0))
        rb.addWidget(self.btn_wiz)
        rb.addWidget(self.btn_scale_reset)
        rb.addStretch(1)
        xl.addLayout(rb)

    def _recolor_controls(self, xl):
        self.recolor = QComboBox()
        for key, text, _d in RECOLORS:
            if key != "off":
                self.recolor.addItem(text, key)
        self.recolor.setAccessibleName("색 바꾸기")
        self.recolor.activated.connect(self._recolor_activated)
        xl.addWidget(self.recolor, 0, Qt.AlignLeft)
        self.recolor_note = label("", "note", wrap=True)
        xl.addWidget(self.recolor_note)
        self.tint_box = QWidget()
        br = QHBoxLayout(self.tint_box)
        br.setContentsMargins(0, 0, 0, 0)
        br.setSpacing(px(8))
        self.swatch = QLabel()
        self.swatch.setFixedSize(px(30), px(22))
        self.tint_lbl = label("", "note")
        self.btn_tint_auto = button("자동", tip="창 둘레의 색을 2초마다 읽어요",
                                    on_click=lambda: self.core.set_lab("tint_color", ""))
        self.btn_drop = button("화면에서 가져오기", on_click=self.start_dropper)
        self.btn_tint_pick = button("색 선택…", on_click=self._tint_dialog)
        for w in (self.swatch, self.tint_lbl, self.btn_tint_auto, self.btn_drop, self.btn_tint_pick):
            br.addWidget(w)
        br.addStretch(1)
        xl.addWidget(self.tint_box)

    def _panel_id(self):
        for t in self.core.targets():
            if t.get("special") == "lab":
                return t["id"]
        return None

    def toggle_feature(self, key):
        if key == self._cur:
            self.stop_feature()
        else:
            self.try_feature(key)

    def stop_feature(self):
        """시험을 그만둔다: 모든 실험 기능을 끄고 시험용 가림판을 없앤다."""
        for k in ("hybrid", "autosize", "blobs", "darkband"):
            self.core.set_lab(k, False)
        self.core.set_lab("recolor", "off")
        self._cur = None
        self.core.engine.post("lab_panel", False)
        self.refresh()

    def try_feature(self, key):
        """그 기능만 켜고(나머지는 끔), 시험용 가림판을 그 기능에 맞는 효과로 만들거나 바꾼다."""
        style = _test_styles()[key]
        if not style.get("decoy_image") and key == "hybrid":
            style = {"cover_mode": "decoy"}
        for k in ("hybrid", "autosize", "blobs", "darkband"):
            self.core.set_lab(k, k == key)
        cur = self.lab()["recolor"]
        self.core.set_lab("recolor", (cur if cur != "off" else "invert") if key == "recolor" else "off")
        self._cur = key
        self.core.engine.post("lab_panel", True, style)
        self.refresh()

    # ---- 값 읽기·쓰기
    def lab(self):
        d = dict(eng.LAB_DEFAULTS)
        d.update({k: v for k, v in (self.core.cfg.get("lab") or {}).items() if k in d})
        return d

    def _active_key(self, lab, has):
        if not has:
            return None
        for k in ("hybrid", "autosize", "blobs", "darkband"):
            if lab[k]:
                return k
        if lab["recolor"] != "off":
            return "recolor"
        return "scale" if self._cur == "scale" else None

    def refresh(self):
        lab = self.lab()
        has = self._panel_id() is not None
        self._cur = self._active_key(lab, has)
        for k, b in self.try_btns.items():
            on = k == self._cur
            set_checked(b, on)
            if b.objectName() != ("primary" if on else ""):
                b.setText("그만하기" if on else "시험하기")
                b.setObjectName("primary" if on else "")
                repolish(b)
            self.extras[k].setVisible(on and k in ("autosize", "scale", "recolor"))
        v = max(40, min(250, int(round(float(lab["near_scale"]) * 100))))
        if self.scale_slider.value() != v:
            set_quietly(self.scale_slider, self.scale_slider.setValue, v)
        self.scale_val.setText("%.2f배" % (v / 100.0))
        i = max(0, self.recolor.findData(lab["recolor"]))
        if self.recolor.currentIndex() != i:
            set_quietly(self.recolor, self.recolor.setCurrentIndex, i)
        desc = next((d for k, _t, d in RECOLORS if k == self.recolor.itemData(i)), "")
        self.recolor_note.setText(desc or "")
        self.recolor_note.setVisible(bool(desc))
        self.tint_box.setVisible(lab["recolor"] == "tint")
        self._update_live()

    def _scale_changed(self, v):
        self.scale_val.setText("%.2f배" % (v / 100.0))
        self.core.set_lab("near_scale", round(v / 100.0, 2))

    def _recolor_activated(self, i):
        self.core.set_lab("recolor", self.recolor.itemData(i))

    def _overlays(self):
        eng_ = self.core.engine
        try:
            with eng_.lock:
                return [(o.pitch, o.tint) for o in eng_.overlays.values()
                        if o.kind == "window" and o.enabled]
        except Exception:
            return []

    def _update_live(self):
        lab = self.lab()
        ovs = self._overlays()
        if lab["autosize"]:
            ps = sorted({int(p) for p, _t in ovs if p})
            self.pitch_lbl.setText("줄 간격: " + ", ".join("%d px" % p for p in ps[:3]) if ps else "줄 간격을 재는 중…")
        tc = lab["tint_color"]
        if tc:
            col, txt = tc, "선택한 색"
        else:
            auto = next((t for _p, t in ovs if t), None)
            col = auto or "#808080"
            txt = "자동" if auto else "색을 읽는 중…"
        self.swatch.setStyleSheet("background: %s; border: 1px solid %s; border-radius: 5px;" % (col, theme.hex_("edge_hover")))
        self.tint_lbl.setText(txt)
        self.btn_tint_auto.setEnabled(bool(tc))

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
        d.exec()
        self._calib = None
        self.refresh()

    # ---- 보일 때만 갱신
    def showEvent(self, ev):
        super().showEvent(ev)
        self._tick_t.start()
        self.refresh()

    def hideEvent(self, ev):
        super().hideEvent(ev)
        self._tick_t.stop()

    def closeEvent(self, ev):
        if self._dropper is not None and self._dropper.active:
            self._dropper.cancel()
        super().closeEvent(ev)
