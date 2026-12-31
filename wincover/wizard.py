# -*- coding: utf-8 -*-
"""간단 설정(처음 켤 때 + 설정의 [간단 설정]): 쓰는 목적을 묻고 알맞은 설정을 한 번에 맞춘다.

[시작하기]를 눌러야 설정이 바뀐다. [건너뛰기]·닫기는 아무것도 바꾸지 않는다(처음 켤 때만 '마쳤음'으로 표시).
"""
from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QFont, QPainter, QPen
from PySide6.QtWidgets import (QAbstractButton, QButtonGroup, QDialog, QFrame, QHBoxLayout, QScrollArea, QSizePolicy,
                               QSpinBox, QStackedWidget, QVBoxLayout, QWidget)

from . import decoys, theme
from .boss import screen_name
from .controls import TAB_FOCUS, BellMark, Box, OnScreen, Row, Switch, button, label
from .scale import outside
from .settings_window import GpuRow, HotkeyRow
from .theme import px
from .widgets import MODE_DESC, MODE_SHORT, MODES, NOTIFY_NOTE, STYLE_KEYS, EffectTile

USAGES = (
    ("share", "cast", "화면을 공유하거나 녹화할 때", "상대방 화면이나 영상에 보이지 않아요"),
    ("near", "people", "옆이나 뒤에서 누가 볼 때", "내 모니터를 봐도 무슨 내용인지 몰라요"),
    ("both", "hidden", "둘 다", ""),
)
# 사용 목적별로 고를 수 있는 가림 효과(첫째가 기본)
EFFECTS = {"share": ("solid", "blur"), "near": ("blur", "near", "decoy"), "both": ("blur", "solid", "near")}
# 가림 효과를 바꿀 때 함께 맞추는 값
EFFECT_EXTRA = {"solid": {"opacity": 100}, "blur": {"strength": 55}, "near": {"strength": 60, "gray": True, "dim": 30}}

# 이 창이 바꾸는 설정(이미 바꿔 둔 것이 있으면 열기 전에 알려 준다)
KEYS = ("cover_mode", "strength", "opacity", "gray", "dim", "share_auto", "notify_cover", "spot_mouse", "idle_cover_sec",
        "panic_hotkey", "use_gpu", "capture_blur", "capture_only_all", "hide_own_windows")


class ChoiceCard(QAbstractButton):
    """큰 선택 단추: 아이콘 + 이름 + 한 줄 설명."""

    def __init__(self, icon, title, desc):
        super().__init__()
        self.setText(title)
        self._icon, self._desc = icon, desc
        self._ring = False
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setAttribute(Qt.WA_Hover)
        self.setAccessibleDescription(desc)

    def sizeHint(self):
        return QSize(px(300), px(94))

    minimumSizeHint = sizeHint

    def focusInEvent(self, ev):
        self._ring = ev.reason() in TAB_FOCUS
        super().focusInEvent(ev)

    def focusOutEvent(self, ev):
        self._ring = False
        super().focusOutEvent(ev)

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        on = self.isChecked()
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setPen(QPen(theme.c("accent" if on or self._ring else "soft_edge" if self.underMouse() else "line"),
                      2 if on else 1))
        p.setBrush(theme.c("soft" if on else "surface"))
        p.drawRoundedRect(r, px(11), px(11))
        d, n = px(46), px(24)
        tile = QRectF(px(17), (self.height() - d) / 2, d, d)
        p.setPen(Qt.NoPen)
        p.setBrush(theme.c("accent" if on else "soft"))
        p.drawRoundedRect(tile, px(11), px(11))
        theme.paint_icon(p, self._icon, QRectF(tile.center().x() - n / 2, tile.center().y() - n / 2, n, n),
                         theme.c("on_accent" if on else "accent_text"))
        x, w = px(78), self.width() - px(92)
        f = QFont(self.font())
        f.setPixelSize(px(15))
        f.setBold(True)
        p.setFont(f)
        p.setPen(theme.c("text"))
        h1, h2 = px(23), px(19) if self._desc else 0
        y = (self.height() - h1 - h2) / 2
        p.drawText(QRectF(x, y, w, h1), Qt.AlignVCenter | Qt.AlignLeft,
                   p.fontMetrics().elidedText(self.text(), Qt.ElideRight, w))
        if self._desc:
            p.setFont(self.font())
            p.setPen(theme.c("muted"))
            p.drawText(QRectF(x, y + h1, w, h2), Qt.AlignVCenter | Qt.AlignLeft,
                       p.fontMetrics().elidedText(self._desc, Qt.ElideRight, w))


class Dots(QWidget):
    """몇 번째 쪽인지."""

    def __init__(self, n):
        super().__init__()
        self._n, self._i = n, 0
        self.setFixedSize(px(16) * n + px(8), px(10))

    def set_index(self, i):
        self._i = i
        self.setAccessibleName("%d / %d" % (i + 1, self._n))
        self.update()

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        d, x = px(7), 0.0
        for k in range(self._n):
            w = px(19) if k == self._i else d
            p.setBrush(theme.c("accent" if k == self._i else "edge"))
            p.drawRoundedRect(QRectF(x, (self.height() - d) / 2, w, d), d / 2, d / 2)
            x += w + px(6)


class Wizard(QDialog, OnScreen):
    TITLES = (("언제 가리고 싶으세요?", "알맞게 설정해 드려요. 나중에 언제든지 바꿀 수 있어요."),
              ("이렇게 설정할게요", "필요한 것만 바꾸세요."))

    def __init__(self, core, parent=None, first_run=False):
        super().__init__(parent)
        self.core, self.cfg = core, core.cfg
        self.first_run = first_run
        self.reopen = bool(self.cfg.get("first_run_done"))
        self.open_picker = False        # 끝난 뒤 [창 추가]를 바로 연다
        self._finished_ok = False
        self._filled = None             # 2쪽을 마지막으로 채운 사용 목적
        self._whole = False             # 창 전체가 스크롤되는 중인가(scrolls)
        self.setWindowTitle("간단 설정")
        root = QVBoxLayout(self)
        root.setContentsMargins(px(24), px(22), px(24), px(18))
        root.setSpacing(px(4))
        self.title = label("", "title", wrap=True)
        self.sub = label("", "note", wrap=True)
        root.addWidget(self.title)
        root.addWidget(self.sub)
        root.addSpacing(px(10))
        self.stack = QStackedWidget()
        root.addWidget(self.stack, 1)
        self._build_usage()
        self._build_options()

        root.addSpacing(px(10))
        bar = QHBoxLayout()
        bar.setSpacing(px(8))
        self.btn_skip = button("건너뛰기" if first_run else "취소", on_click=self.reject)
        self.btn_prev = button("이전", on_click=lambda: self._go(0))
        self.btn_next = button("다음", "primary", on_click=self._next)
        self.btn_next.setDefault(True)
        self.dots = Dots(self.stack.count())
        bar.addWidget(self.btn_skip)
        bar.addStretch(1)
        bar.addWidget(self.dots)
        bar.addStretch(1)
        bar.addWidget(self.btn_prev)
        bar.addWidget(self.btn_next)
        root.addLayout(bar)
        self.setMinimumWidth(px(440))
        self.resize(px(520), px(420))
        self._go(0)
        self._tall = self._longest() / theme.factor()
        self.fit_to(px(520), px(self._tall), parent)

    # ---- 크기: 쪽을 넘겨도 그대로이게 처음부터 긴 쪽에 맞추되 작업 영역 안에서만(넘치면 스크롤)
    def _longest(self):
        out = [self._page_height(0)]
        for u in ("share", "near"):     # '둘 다'는 줄이 많아서 스크롤한다
            self._populate(u)
            out.append(self._page_height(1))
        return max(out)

    def _page_height(self, i):
        w = self.width() - px(48)
        for x in (self.title, self.sub):
            x.ensurePolished()          # 아직 띄우기 전이면 글꼴이 정해지지 않았다
        lay = self.stack.widget(i).widget().layout()
        lay.activate()
        inside = lay.totalHeightForWidth(w - px(4)) if lay.hasHeightForWidth() else lay.totalSizeHint().height()
        head = sum(x.heightForWidth(w) if x.hasHeightForWidth() else x.sizeHint().height()
                   for x in (self.title, self.sub)) + px(4) * 6
        return inside + head + px(60) + self.btn_next.sizeHint().height()

    def scrolls(self, on):
        """창 전체가 스크롤되면(scale.Scroller) 쪽이 따로 스크롤하지 않게 지금 쪽을 다 편다."""
        self._whole = on
        for i in range(self.stack.count()):
            page, w, h = self.stack.widget(i), 0, 0
            if on and i == self.stack.currentIndex():
                lay = page.widget().layout()
                lay.activate()
                w = lay.totalMinimumSize().width()
                h = lay.totalHeightForWidth(max(w, self.width() - outside(self).width() - px(48)))
            page.setMinimumSize(w, h)

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        if self._whole:
            self.scrolls(True)

    def rescaled(self):
        self.resize(self.width(), min(px(self._tall), int(self.screen().availableGeometry().height() * 0.9)))
        if self.isVisible():
            self.ensure_on_screen()

    def _page(self):
        host = QWidget()
        lay = QVBoxLayout(host)
        lay.setContentsMargins(px(1), px(1), px(3), px(1))
        lay.setSpacing(px(10))
        sa = QScrollArea()
        sa.setWidgetResizable(True)
        sa.setFrameShape(QFrame.NoFrame)
        sa.setWidget(host)
        self.stack.addWidget(sa)
        return lay

    # ---- 1쪽: 쓰는 목적
    def _build_usage(self):
        lay = self._page()
        self.cards = {}
        grp = QButtonGroup(self)
        for key, icon, title, desc in USAGES:
            c = ChoiceCard(icon, title, desc)
            c.clicked.connect(self._sync_buttons)
            grp.addButton(c)
            lay.addWidget(c)
            self.cards[key] = c
        lay.addStretch(1)
        if self.cfg.get("usage") in self.cards:
            self.cards[self.cfg["usage"]].setChecked(True)

    def usage(self):
        return next((k for k, c in self.cards.items() if c.isChecked()), "")

    # ---- 2쪽: 목적별 설정
    def _build_options(self):
        lay = self._page()
        self.tip = QFrame()
        self.tip.setObjectName("notice")
        tl = QVBoxLayout(self.tip)
        tl.setContentsMargins(px(14), px(9), px(14), px(9))
        tl.addWidget(label("화면을 공유할 때 ‘전체 화면’을 선택하세요. 창이나 탭 하나만 골라 공유하면 가려지지 않아요.",
                           wrap=True))
        lay.addWidget(self.tip)
        # 가림 효과
        box = Box()
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(px(16), px(12), px(16), px(12))
        v.setSpacing(px(8))
        v.addWidget(label("가림 효과"))
        row = QHBoxLayout()
        row.setSpacing(px(8))
        self.tiles = {}
        grp = QButtonGroup(self)
        for key, text in MODES:
            t = EffectTile(key, MODE_SHORT.get(key, text), "")
            t.setAutoExclusive(False)
            t.setMinimumWidth(px(74))
            t.setMaximumWidth(px(110))
            t.set_params(dict({k: self.cfg.get(k, "") for k in STYLE_KEYS}, **EFFECT_EXTRA.get(key, {})))
            t.clicked.connect(self._sync_rows)
            grp.addButton(t)
            row.addWidget(t, 1)
            self.tiles[key] = t
        row.addStretch(1)
        v.addLayout(row)
        self.mode_note = label("", "note", wrap=True)
        v.addWidget(self.mode_note)
        box.add(w)
        lay.addWidget(box)
        # 그 밖의 설정
        box = Box()
        lay.addWidget(box)
        self.sw = {k: Switch(small=True) for k in ("share_auto", "notify_cover", "hide_own_windows", "spot_mouse", "idle", "notices", "use_gpu")}
        self.idle_min = QSpinBox()
        self.idle_min.setRange(1, 60)
        self.idle_min.setSuffix("분")
        self.idle_min.setAccessibleName("자리 비움으로 볼 시간")
        self.sw["idle"].toggled.connect(self.idle_min.setEnabled)
        self.boss = HotkeyRow(self.core, "panic_hotkey", "누르면 %s이 떠요. 한 번 더 누르면 닫혀요."
                              % ("모니터마다 정한 화면" if self.cfg["boss_monitors"] else screen_name(self.cfg["boss_style"])),
                              held=self.cfg.get("panic_hotkey", ""))
        self.rows = {
            "share": [Row("방송·회의 중 자동 가리기", self.sw["share_auto"]),
                      Row("Windows 알림 가리기", self.sw["notify_cover"], note=NOTIFY_NOTE),
                      Row("창가리기 창 숨기기", self.sw["hide_own_windows"], note="캡처·녹화·화면 공유에 보이지 않아요.")],
            "near": [Row("마우스 주변만 보기", self.sw["spot_mouse"]),
                     Row("자리 비움 시 가리기", self.idle_min, self.sw["idle"],
                         note="마우스와 키보드를 쓰지 않으면 %s, 다시 쓰면 원래대로 돌아와요."
                              % ("목록에 있는 것을 모두 가리고" if self.cfg["idle_mode"] == "all" else "가리는 중인 곳을 단색으로 바꾸고")), self.boss]}
        self.r_notices = Row("창가리기 알림", BellMark(self.sw["notices"]), self.sw["notices"],
                             note="‘이 창을 가렸어요’ 같은 안내를 화면 구석에 잠깐 보여 줘요. 캡처와 화면 공유에는 안 나와요.")
        self.r_gpu = GpuRow(self.core, self.sw["use_gpu"])
        for r in [self.r_notices] + self.rows["share"] + self.rows["near"] + [self.r_gpu]:
            box.add(r)
        lay.addStretch(1)
        self.sw["notices"].setChecked(bool(self.cfg["notices"]))
        self.sw["use_gpu"].setChecked(bool(self.cfg.get("use_gpu", True)))

    def effect(self):
        return next((k for k, t in self.tiles.items() if t.isChecked()), "blur")

    def _populate(self, usage):
        """2쪽을 목적에 맞는 기본값(다시 열었을 때는 지금 설정)으로 채운다."""
        cfg, cur = self.cfg, self.cfg.get("cover_mode", "blur")
        keys = list(EFFECTS[usage]) + ([cur] if self.reopen and cur not in EFFECTS[usage] else [])
        for k, t in self.tiles.items():
            t.setVisible(k in keys)
        self.tiles[cur if self.reopen else keys[0]].setChecked(True)
        for k in ("share_auto", "notify_cover", "spot_mouse"):
            self.sw[k].setChecked(self.reopen and bool(cfg[k]))
        self.sw["hide_own_windows"].setChecked(not self.reopen or bool(cfg["hide_own_windows"]))
        sec = int(cfg.get("idle_cover_sec", 0)) if self.reopen else 0
        self.sw["idle"].setChecked(sec > 0)
        self.idle_min.setValue(max(1, min(60, round(sec / 60))))
        self.idle_min.setEnabled(sec > 0)
        self.tip.setVisible(usage != "near")
        for part in ("share", "near"):
            for r in self.rows[part]:
                r.setVisible(usage in (part, "both"))
        self.boss.refresh()
        self.r_gpu.refresh()
        self._sync_rows()

    def _sync_rows(self, *_):
        self.mode_note.setText(MODE_DESC.get(self.effect(), " "))      # 비어 있어도 한 줄을 차지해서 아래가 움직이지 않게

    # ---- 값 모으기
    def changes(self):
        """고른 값으로 바꿀 설정 {키: 값}(순서 유지). 안 보이는 줄의 값은 건드리지 않는다."""
        u, mode, cfg = self.usage(), self.effect(), self.cfg
        fits = {"share": ("both", "share"), "near": ("both", "mine"), "both": ("both",)}[u]
        now = self.core.scope()
        ch = {"scope": now if self.reopen and now in fits else "both", "cover_mode": mode}
        if mode != cfg.get("cover_mode"):               # 효과를 바꿀 때만 그 효과의 알맞은 세기 등을 함께 맞춘다
            ch.update(EFFECT_EXTRA.get(mode, {}))
        if mode == "decoy" and not (cfg.get("decoy_image") or cfg.get("decoy_exe")):
            ch["decoy_image"] = decoys.DEFAULT
        if u in ("share", "both"):
            ch["share_auto"] = self.sw["share_auto"].isChecked()
            ch["notify_cover"] = self.sw["notify_cover"].isChecked()
            if ch["share_auto"] and ch["notify_cover"] and not (cfg["share_auto"] and cfg["notify_cover"]):
                ch["notify_only_sharing"] = True
            ch["hide_own_windows"] = self.sw["hide_own_windows"].isChecked()
        if u in ("near", "both"):
            ch["spot_mouse"] = self.sw["spot_mouse"].isChecked()
            old = int(cfg.get("idle_cover_sec", 0))
            if not self.sw["idle"].isChecked():
                ch["idle_cover_sec"] = 0
            elif not old or max(1, round(old / 60)) != self.idle_min.value():     # 30초처럼 정해 둔 값은 그대로
                ch["idle_cover_sec"] = self.idle_min.value() * 60
            ch["panic_hotkey"] = self.boss.value()
        ch["notices"] = self.sw["notices"].isChecked()
        ch["use_gpu"] = self.sw["use_gpu"].isChecked()
        return ch

    # ---- 쪽 이동
    def _go(self, i):
        if i == 1 and self._filled != self.usage():
            self._filled = self.usage()
            self._populate(self._filled)
        self.stack.setCurrentIndex(i)
        self.title.setText(self.TITLES[i][0])
        self.sub.setText(self.TITLES[i][1])
        self.dots.set_index(i)
        self.btn_prev.setVisible(i > 0)
        self.btn_next.setText("다음" if i == 0 else "시작하기" if self.first_run else "적용")
        self._sync_buttons()
        if self._whole:
            self.scrolls(True)

    def _sync_buttons(self, *_):
        self.btn_next.setEnabled(self.stack.currentIndex() > 0 or bool(self.usage()))

    def _next(self):
        if self.stack.currentIndex() == 0:
            self._go(1)
            return
        self.core.apply_wizard(self.changes(), self.usage())
        self.open_picker = self.first_run
        self._finished_ok = True
        self.accept()

    # ---- 끝내기
    def done(self, r):
        self.boss.release()
        if not self._finished_ok and self.first_run:
            self.core.skip_wizard()
        super().done(r)
