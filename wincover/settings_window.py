# -*- coding: utf-8 -*-
"""설정 창(왼쪽 메뉴 + 오른쪽 내용)과 거기서 여는 창들: 방송·회의 프로그램, 프리셋 관리.

메인 창이 필요할 때 불러온다. 값은 모두 core.cfg 에 있고, 여기서는 보여 주고 바꾸기만 한다.
"""
import os
import time

from PySide6.QtCore import QEvent, QPointF, QRect, QRectF, QSize, QStandardPaths, Qt, QTimer, Signal
from PySide6.QtGui import QFont, QFontMetrics, QGuiApplication, QKeySequence, QPainter, QPen, QShortcut
from PySide6.QtWidgets import (QApplication, QButtonGroup, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFrame,
                               QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox,
                               QScrollArea, QSlider, QSpinBox, QStackedWidget, QStyle, QStyledItemDelegate, QVBoxLayout,
                               QWidget)

from . import APP_NAME, config, disguise, meeting, report, shell, theme, uninstall
from . import version as _version
from . import boss
from .controls import (BellMark, HelpDot, NavButton, OnScreen, Page, Row, ScopeCard, Switch, ToastBar, button, icon_button, label, rich_tip,
                       run, screen_at_cursor, set_checked, set_quietly, show_if)
from .gui import (BOSS_HELP, HOTKEY_LABELS, IDLE_MODES, LOCK_MODES, SCOPES, FlowLayout, HotkeyEdit, ask, ask_text, build_label,
                  confirm_capture_only, confirm_monitor_cover, icon_pixmap, josa, make_icon, preset_lines, preset_summary,
                  qt_to_hotkey, tell)
from .iconpick import IconChoice, IconStrip, ask_file
from .theme import px
from .widgets import (MUTE_HELP, MUTE_NOTE, NOTIFY_NOTE, TITLE_MODES, ProgramPickerDialog, SliderValue, friendly_name,
                      sync_mute_row, title_choice)
from .win import is_admin


def exe_name(exe):
    """프로그램의 보기 좋은 이름."""
    return meeting.name(exe) or friendly_name(exe)


# ------------------------------------------------------------------ × 로 뺄 수 있는 이름표들
class Chips(QWidget):
    removed = Signal(object, str)       # 뺄 값들, 보이는 글
    LONG = 300                          # 이보다 긴 글은 …로 줄인다

    def __init__(self):
        super().__init__()
        self._sig = None
        self.flow = FlowLayout(self, 6, 6)
        self.flow.setContentsMargins(0, 0, 0, 0)
        self.hide()

    def set_items(self, items):
        """items: [(보이는 글, 값)]. 보이는 글이 같은 것들은 이름표 하나로 합친다."""
        items = tuple(items)
        if items == self._sig:
            return
        self._sig = items
        while self.flow.count():
            it = self.flow.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        same = {}
        for text, value in items:
            same.setdefault(text, []).append(value)
        for text, values in same.items():
            short = self.fontMetrics().elidedText(text, Qt.ElideRight, px(self.LONG))
            b = button("%s  ×" % short.replace("&", "&&"), "chip", tip="빼기" if short == text else rich_tip(text),
                       on_click=lambda vs=tuple(values), t=text: self.removed.emit(vs, t))
            self.flow.addWidget(b)
        self.setVisible(bool(items))
        self.updateGeometry()


# ------------------------------------------------------------------ 단축키 한 줄
REMOTE_NOTE = "구글 원격 데스크톱, RustDesk, TeamViewer에서 가림이 안 보이면 켜세요."
HIDE_NOTE = "창가리기 프로그램 창이 캡처, 녹화, 화면 공유에 나오지 않게 해요."
MOUSE_NOTE = "마우스 옆면에 있는 뒤로·앞으로 버튼을 보스 키로 써요. 정해 둔 버튼의 원래 기능은 쓸 수 없어요."
PRESS_NOTES = {"vanish": "목록에 있는 창을 모두 숨겨요. 꺼 둔 창도 숨겨요. 한 번 더 누르면 돌아와요.",
               "panic": "모니터 전체를 ‘보여 줄 화면’에서 고른 화면으로 덮어요. "}
UNCOVER_NOTES = {"float_do": "가린 동안에는 플로팅 버튼이 안 보여요. 풀 때는 화면 가리기 단축키를 누르거나, 마우스를 화면 오른쪽 아래로 옮겨 [가림 풀기]를 누르세요.",
                 "mouse_do": "풀 때는 한 번 더 누르거나, 마우스를 화면 오른쪽 아래로 옮겨 [가림 풀기]를 누르세요."}
REVEAL_NOTE = "정해 둔 키를 누르고 있는 동안만 가린 내용이 보이고, 손을 떼면 다시 가려져요."


class GpuRow(Row):
    """하드웨어 가속 스위치. 이 PC에서 쓸 수 없으면 흐리게."""

    def __init__(self, core, switch):
        super().__init__("하드웨어 가속 (GPU)", switch)
        self.core = core
        self.refresh()

    def refresh(self):
        ok = self.core.gpu_usable()
        self.setEnabled(ok)
        self.set_note("더 부드럽게 보여요. 화면이 이상하게 나오면 끄세요." if ok else "이 PC에서는 쓸 수 없어요.")


class HotkeyRow(Row):
    """단축키 하나: 이름 + 입력칸 + 지우기 + 경고. key = cfg 키.
    held(글)를 주면 바로 저장하지 않고 self.held 에만 담아 둔다(간단 설정)."""

    def __init__(self, core, key, note="", held=None, title=""):
        self.core, self.key, self.held = core, key, held
        self._msg = ""
        self.edit = HotkeyEdit()
        self.edit.setFixedWidth(px(150))
        self.edit.setAccessibleName(title or core.hotkey_label(key))
        self.clear_btn = icon_button("close", "지우기", self._clear)
        super().__init__(title or core.hotkey_label(key), self.edit, self.clear_btn, note=note)
        self.edit.editingFinished.connect(self._finished)
        self.warn = self.add_below(label("", "warn", wrap=True))
        self.warn.hide()
        QApplication.instance().focusChanged.connect(self._focus_changed)

    def _focus_changed(self, old, new):
        """입력하는 동안은 등록을 풀어, 누른 키가 바로 켜기/끄기로 먹히지 않게 한다."""
        now, was = new is not None and self.edit.focused(new), old is not None and self.edit.focused(old)
        if now != was:
            self.core.hotkey_suspend(now, self.key)

    def _finished(self):
        text = qt_to_hotkey(self.edit.keySequence())
        self._msg = self.core.hotkey_problem(text, self.key)
        if not self._msg and (self.key != "panic_hotkey" or text in ("", self.value())
                              or confirm_monitor_cover(self, self.core, "보스 키를 설정할까요?", "설정", text, self.core.cfg["boss_button"])):
            self._put(text)
        self.edit.set_hotkey(self.value())
        self.edit.clearFocus()
        self.refresh()

    def forget(self):
        self._msg = ""

    def _clear(self):
        self._msg = ""
        self.edit.set_hotkey("")
        self._put("")
        self.refresh()

    def value(self):
        return self.core.hotkey_value(self.key) if self.held is None else self.held

    def _put(self, text):
        if self.held is None:
            self.core.set_hotkey(text, self.key)
        else:
            self.held = text

    def release(self):
        """더 쓰지 않을 때: 풀어 둔 단축키를 되살린다."""
        try:
            QApplication.instance().focusChanged.disconnect(self._focus_changed)
        except (RuntimeError, TypeError):
            pass
        self.core.hotkey_suspend(False, self.key)

    def refresh(self):
        hk = self.value()
        if not self.edit.focused():
            self.edit.set_hotkey(hk)
        self.clear_btn.setEnabled(bool(hk))
        msg = self._msg or ("다른 프로그램에서 이미 쓰고 있는 단축키예요."
                            if hk and self.held is None and self.core.hotkey_ok(self.key) is False else "")
        if msg != self.warn.text():
            self.warn.setText(msg)
        self.warn.setVisible(bool(msg))


# ------------------------------------------------------------------ 방송·회의 프로그램
class ShareAppsDialog(QDialog):
    def __init__(self, core, parent):
        super().__init__(parent)
        self.core = core
        self.setWindowTitle("방송·회의 프로그램")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(px(20), px(18), px(20), px(16))
        lay.setSpacing(px(8))
        self.groups = []
        for title, fits in (("켜져 있으면 방송 중으로 봐요", lambda e: not meeting.is_talk(e)),
                            ("통화·회의를 하고 있을 때만 회의 중으로 봐요", meeting.is_talk)):
            head = label(title, "group")
            chips = Chips()
            chips.removed.connect(lambda v, name: core.take_out("share_apps", v, name))
            lay.addWidget(head)
            lay.addWidget(chips)
            lay.addSpacing(px(8))
            self.groups.append((head, chips, fits))
        lay.addStretch(1)
        row = QHBoxLayout()
        row.setSpacing(px(8))
        row.addWidget(button("추가…", icon="add", on_click=self._add))
        self.btn_reset = button("기본값으로", on_click=lambda: core.set_share_apps([]))
        row.addWidget(self.btn_reset)
        row.addStretch(1)
        done = button("닫기", on_click=self.accept)
        done.setDefault(True)
        row.addWidget(done)
        lay.addLayout(row)
        self.setMinimumSize(px(460), px(300))
        core.changed.connect(self.refresh)
        self.refresh()

    def refresh(self):
        apps = self.core.share_apps()
        for head, chips, fits in self.groups:
            items = [(exe_name(e), e) for e in apps if fits(e)]
            chips.set_items(items)
            head.setVisible(bool(items))
        self.btn_reset.setEnabled(not self.core.share_apps_is_default())

    def _add(self):
        d = ProgramPickerDialog(self, title="방송·회의 프로그램 추가", exclude=self.core.share_apps(), typed=True)
        if run(d) and d.chosen_exes:
            self.core.set_share_apps(self.core.share_apps() + d.chosen_exes)

    def done(self, r):
        self.core.changed.disconnect(self.refresh)
        super().done(r)


# ------------------------------------------------------------------ 프리셋 관리
class PresetDelegate(QStyledItemDelegate):
    """이름 아래에 담긴 내용을 작은 글씨로."""

    def sizeHint(self, option, index):
        return QSize(super().sizeHint(option, index).width(), px(48))

    def paint(self, painter, option, index):
        opt = option.__class__(option)
        self.initStyleOption(opt, index)
        text, opt.text = opt.text, ""
        opt.widget.style().drawControl(QStyle.CE_ItemViewItem, opt, painter, opt.widget)
        r = QRectF(opt.rect).adjusted(px(10), px(5), -px(10), -px(5))
        painter.save()
        for t, name, h, al in ((text, "accent_text" if opt.state & QStyle.State_Selected else "text", px(20), 13),
                               (index.data(Qt.UserRole + 1) or "", "muted", px(18), 12)):
            f = QFont(opt.font)
            f.setPixelSize(px(al))
            painter.setFont(f)
            painter.setPen(theme.c(name))
            painter.drawText(QRectF(r.left(), r.top(), r.width(), h), Qt.AlignVCenter | Qt.AlignLeft,
                             painter.fontMetrics().elidedText(t, Qt.ElideRight, int(r.width())))
            r.setTop(r.top() + h)
        painter.restore()


class PresetDialog(QDialog):
    """왼쪽은 프리셋 목록, 오른쪽은 고른 프리셋에 담긴 것."""

    def __init__(self, core, main):
        super().__init__(main)
        self.core, self.main = core, main
        self.setWindowTitle("효과 프리셋 관리")
        self.setAttribute(Qt.WA_DeleteOnClose)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(px(16), px(16), px(16), px(14))
        lay.setSpacing(px(12))
        body = QHBoxLayout()
        body.setSpacing(px(16))
        left = QVBoxLayout()
        left.setSpacing(px(6))
        self.lst = QListWidget()
        self.lst.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.lst.setDragDropMode(QListWidget.InternalMove)      # 끌어서 순서 바꾸기
        self.lst.setDefaultDropAction(Qt.MoveAction)
        self.lst.setItemDelegate(PresetDelegate(self.lst))
        self.lst.setAccessibleName("효과 프리셋 목록")
        self.lst.model().rowsMoved.connect(lambda *_: core.reorder_presets(
            [self.lst.item(i).data(Qt.UserRole) for i in range(self.lst.count())]))
        self.lst.itemDoubleClicked.connect(lambda _i: self._apply())
        self.lst.currentRowChanged.connect(lambda _r: self._show())
        left.addWidget(self.lst, 1)
        self.order_note = label("끌어서 순서를 바꿀 수 있어요.", "note")
        left.addWidget(self.order_note)
        body.addLayout(left, 5)
        right = QVBoxLayout()
        right.setSpacing(px(8))
        self.title = label("", "h2", wrap=True)
        right.addWidget(self.title)
        self.view = QScrollArea()
        self.view.setWidgetResizable(True)
        self.view.setFrameShape(QFrame.NoFrame)
        self.view.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        right.addWidget(self.view, 1)
        self.btn_apply = button("적용", "primary", on_click=self._apply)
        self.btn_over = button("지금 설정으로 덮어쓰기…", on_click=self._overwrite)
        self.btn_rename = button("이름 바꾸기…", on_click=self._rename)
        self.btn_del = button("삭제", on_click=self._delete)
        flow = FlowLayout(None, 8, 8)
        flow.setContentsMargins(0, 0, 0, 0)
        for b in (self.btn_apply, self.btn_over, self.btn_rename, self.btn_del):
            flow.addWidget(b)
        right.addLayout(flow)
        body.addLayout(right, 7)
        lay.addLayout(body, 1)
        foot = QHBoxLayout()
        foot.setSpacing(px(8))
        foot.addWidget(button("지금 설정을 저장…", icon="add", on_click=self._save))
        self.btn_back = button("기본 효과 프리셋 다시 추가", on_click=core.restore_presets)
        foot.addWidget(self.btn_back)
        foot.addStretch(1)
        foot.addWidget(button("닫기", on_click=self.close))
        lay.addLayout(foot)
        self.resize(px(640), px(460))
        self.setMinimumSize(px(480), px(320))
        core.presets_changed.connect(self.fill)
        self.fill()

    def current(self):
        it = self.lst.currentItem()
        return it.data(Qt.UserRole) if it is not None else None

    def fill(self, pick=None):
        names, cur, row = self.core.preset_names(), pick or self.current(), self.lst.currentRow()
        self.lst.blockSignals(True)
        self.lst.clear()
        for n in names:
            it = QListWidgetItem(n)
            it.setData(Qt.UserRole, n)
            it.setData(Qt.UserRole + 1, preset_summary(self.core.cfg["presets"][n]))
            self.lst.addItem(it)
        if names:
            self.lst.setCurrentRow(names.index(cur) if cur in names else max(0, min(row, len(names) - 1)))
        self.lst.blockSignals(False)
        self.order_note.setVisible(len(names) > 1)
        self.btn_back.setVisible(bool(self.core.lost_presets()))
        self._show()

    def _show(self):
        """고른 프리셋에 담긴 것."""
        n = self.current()
        self.title.setText(n or "저장한 효과 프리셋이 없어요")
        for b in (self.btn_apply, self.btn_over, self.btn_rename, self.btn_del):
            b.setVisible(n is not None)
        w = QWidget()
        g = QGridLayout(w)
        g.setContentsMargins(0, 0, px(8), 0)
        g.setHorizontalSpacing(px(14))
        g.setVerticalSpacing(px(7))
        g.setColumnStretch(1, 1)
        lines = preset_lines(self.core.cfg["presets"][n]) if n else []
        for i, (what, v) in enumerate(lines):
            a, b = label(what, "note", wrap=True), label(v, wrap=True)
            b.setTextFormat(Qt.PlainText)
            g.addWidget(a, i, 0, Qt.AlignTop)
            g.addWidget(b, i, 1, Qt.AlignTop)
        g.setRowStretch(len(lines), 1)
        self.view.setWidget(w)

    def _apply(self):
        n = self.current()
        if n:
            self.core.choose_preset(n, self)

    def _save(self):
        n = self.main.save_preset(self)
        if n:
            self.fill(n)

    def _overwrite(self):
        n, core = self.current(), self.core
        if not n:
            return
        ok, _ = ask(self, "효과 프리셋 덮어쓰기", "‘%s’%s 지금 설정으로 덮어쓸까요?" % (n, josa(n, "을를")),
                          "\n".join("· " + x for x in core.preset_diff(n, back=True)), "덮어쓰기")
        if ok:
            changed = core.save_preset(n, False)
            (core.removed if changed else core.toast).emit("효과 프리셋 ‘%s’%s 덮어썼어요" % (n, josa(n, "을를")))

    def _rename(self):
        old = self.current()
        new = ask_text(self, "이름 바꾸기", "효과 프리셋 이름", old) if old else ""
        if new and new != old:
            if self.core.rename_preset(old, new):
                self.fill(new)
            else:
                tell(self, "이미 있는 이름이에요.")

    def _delete(self):
        n = self.current()
        if n and ask(self, "효과 프리셋 삭제", "효과 프리셋 ‘%s’%s 삭제할까요?" % (n, josa(n, "을를")), "", "삭제", danger=True)[0]:
            self.core.delete_preset(n)

    def done(self, r):
        self.core.presets_changed.disconnect(self.fill)
        super().done(r)


# ------------------------------------------------------------------ 창가리기 창의 이름과 아이콘
class OwnPreview(QWidget):
    """밖에서 보이는 우리 모습: 제목 표시줄, 작업 표시줄 단추, 트레이(켜졌을 때와 꺼졌을 때)."""
    PARTS = ("제목 표시줄", "작업 표시줄", "트레이")

    def __init__(self):
        super().__init__()
        self.setFixedHeight(px(84))

    def paintEvent(self, ev):
        name, icon = disguise.look()
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        n, y, h, gap = px(16), px(14), px(38), px(10)
        bar, tray = px(108), px(126)
        x, rects = px(14), []
        for w in (self.width() - 2 * px(14) - bar - tray - 2 * gap, bar, tray):
            rects.append(QRectF(x + .5, y + .5, w - 1, h - 1))
            x += w + gap
        f = QFont(self.font())
        f.setPixelSize(px(11))
        for r, text in zip(rects, self.PARTS):
            p.setPen(theme.c("edge"))
            p.setBrush(theme.c("sunken"))
            p.drawRoundedRect(r, px(6), px(6))
            p.setFont(f)
            p.setPen(theme.c("muted"))
            p.drawText(QRectF(r.left(), r.bottom() + px(3), r.width(), px(16)), Qt.AlignCenter, text)
        mid = y + (h - n) // 2

        def put(ic, at):
            ic.paint(p, QRect(round(at), mid, n, n))
        r = rects[0]                                # 제목 표시줄
        put(icon, r.left() + px(11))
        p.setPen(QPen(theme.c("muted"), max(1.0, px(10) / 10)))
        q = px(9)
        some = range(0 if r.width() > px(170) else 2, 3)        # 최소화, 최대화, 닫기. 좁으면 닫기만
        for i in some:
            a = QRectF(round(r.right() - px(20) - (2 - i) * px(25)) + .5, round(r.center().y() - q / 2) + .5, q, q)
            if i == 0:
                p.drawLine(QPointF(a.left(), a.center().y()), QPointF(a.right(), a.center().y()))
            elif i == 1:
                p.setBrush(Qt.NoBrush)
                p.drawRect(a)
            else:
                p.drawLine(a.topLeft(), a.bottomRight())
                p.drawLine(a.bottomLeft(), a.topRight())
        f.setPixelSize(px(12))
        p.setFont(f)
        p.setPen(theme.c("text"))
        t = QRectF(r.left() + px(35), r.top(), r.width() - px(35) - px(1 + 25 * len(some)), r.height())
        p.drawText(t, Qt.AlignVCenter | Qt.AlignLeft, QFontMetrics(f).elidedText(name, Qt.ElideRight, int(t.width())))
        r = rects[1]                                # 작업 표시줄: 가운데가 우리 단추
        p.setPen(Qt.NoPen)
        for i in (-1, 0, 1):
            c = r.center().x() + i * px(32)
            if i:
                p.setBrush(theme.c("edge"))
                p.drawRoundedRect(QRectF(round(c - n / 2), mid, n, n), px(4), px(4))
                continue
            p.setBrush(theme.c("press"))
            p.drawRoundedRect(QRectF(c - px(15), r.center().y() - px(15), px(30), px(30)), px(5), px(5))
            p.setBrush(theme.c("accent"))
            p.drawRoundedRect(QRectF(c - px(6), r.center().y() + px(11), px(12), px(3)), px(1.5), px(1.5))
            put(icon, c - n / 2)
        r = rects[2]                                # 트레이
        f.setPixelSize(px(11))
        p.setFont(f)
        p.setPen(theme.c("muted"))
        for i, (on, text) in enumerate(((True, "켜짐"), (False, "꺼짐"))):
            a = r.left() + px(11) + i * px(56)
            put(disguise.tray_icon(on), a)
            p.drawText(QRectF(a + n + px(4), r.top(), px(36), r.height()), Qt.AlignVCenter | Qt.AlignLeft, text)


# ------------------------------------------------------------------ 설정 창
class NavPane(QWidget):
    """왼쪽 메뉴. 창이 낮으면 메뉴만 따로 스크롤된다."""

    def __init__(self):
        super().__init__()
        inner, out = QWidget(), QVBoxLayout(self)
        out.setContentsMargins(0, 0, 0, 0)
        self.lay = QVBoxLayout(inner)
        self.lay.setSpacing(px(3))
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.area.setFocusPolicy(Qt.NoFocus)
        self.area.setWidget(inner)
        inner.setAutoFillBackground(False)      # setWidget 이 켠다
        out.addWidget(self.area)
        self._fit_bar()

    def fit(self, room):
        """너비를 글에 맞춘다. 그러면 room 보다 넓어질 때는 아이콘만 남긴다."""
        items = self.findChildren(NavButton)
        for short in (False, True):
            for b in items:
                b.set_short(short)
            w = max(px(150 if not short else 0), px(10) + max(b.sizeHint().width() for b in items) + px(12))
            if w <= room:
                break
        self.setFixedWidth(w)
        self._fit_bar()

    def _fit_bar(self):
        """스크롤 막대는 오른쪽 여백 자리에 들어간다."""
        low = self.lay.totalSizeHint().height() > self.height()
        self.lay.setContentsMargins(px(10), px(14), 0 if low else px(11), px(12))

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self._fit_bar()

    def paintEvent(self, ev):
        p = QPainter(self)
        p.fillRect(self.rect(), theme.c("sunken"))
        p.fillRect(QRectF(self.width() - 1, 0, 1, self.height()), theme.c("line"))


class SettingsWindow(QWidget, OnScreen):
    PAGES = (("general", "일반", "settings"), ("auto", "자동 가리기", "bolt"), ("peek", "잠깐 보기", "eye"),
             ("boss", "보스 키", "work"), ("keys", "단축키", "keyboard"), ("password", "비밀번호", "lock"), ("advanced", "고급", "wrench"), ("about", "정보", "info"))
    FILTER = "%s (*.json)"

    def __init__(self, core, main):
        super().__init__()
        self.core, self.cfg, self.main = core, core.cfg, main
        self.setWindowTitle("설정")
        self.sw = {}                    # 켬/끔 설정: cfg 키 -> 스위치
        self.ways = {}                  # 가리는 방법: cfg 키 -> 고르는 칸
        self.keys = []
        self.marks = {}                 # 바로 가기로 올 수 있는 상자
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        nav = self._nav = NavPane()
        root.addWidget(nav)
        right = QVBoxLayout()
        right.setContentsMargins(px(20), px(16), px(8), 0)
        right.setSpacing(px(12))
        root.addLayout(right, 1)
        self.head = label("", "title")
        self.head.setContentsMargins(px(4), 0, 0, 0)
        self.head_help = HelpDot("")
        line = QHBoxLayout()
        line.setSpacing(px(6))
        line.addWidget(self.head)
        line.addWidget(self.head_help)
        line.addStretch(1)
        right.addLayout(line)
        self.stack = QStackedWidget()
        right.addWidget(self.stack, 1)
        self.nav, self._names = {}, {}
        for i, (key, name, icon) in enumerate(self.PAGES):
            b = NavButton(icon, name)
            b.clicked.connect(lambda _=False, k=key: self.show_page(k))
            nav.lay.addWidget(b)
            self.nav[key], self._names[key] = b, name
            page = Page()
            self.stack.addWidget(page)
            getattr(self, "_" + key)(page)
        nav.lay.addStretch(1)
        self.toast = ToastBar(self, core.undo, self._toast_area, Qt.AlignRight | Qt.AlignVCenter)
        QShortcut(QKeySequence.Undo, self, activated=core.undo)
        QShortcut(QKeySequence(Qt.Key_Escape), self, activated=self.close)
        core.changed.connect(self.refresh)
        core.undo_changed.connect(self._undo_changed)
        self._screens = QTimer(self, singleShot=True, interval=700)     # 모니터를 꽂거나 빼면 신호가 여러 번 온다
        self._screens.timeout.connect(self._screens_changed)
        app = QApplication.instance()
        for signal in (app.screenAdded, app.screenRemoved, app.primaryScreenChanged):
            signal.connect(self._screens_soon)
        self.show_page("general")
        self._set_least(screen_at_cursor())
        self.fit_to(px(720), px(760), main)

    # ---- 창
    def _toast_area(self):
        """알림을 띄울 자리: 쪽 이름의 오른쪽. 누를 것이 없다."""
        at, x = self.stack.geometry(), self.head.geometry().left() + self.head.sizeHint().width() + px(12)
        if not self.head_help.isHidden():
            x += self.head_help.width() + px(6)
        return QRect(x, px(4), at.right() - px(10) - x, at.top() - px(4))

    def _set_least(self, screen):
        """왼쪽 메뉴의 너비와 창의 최소 크기를 글에 맞춘다."""
        nav, av = self._nav, screen.availableGeometry()
        body = px(44) + max(self.stack.widget(i).widget().minimumSizeHint().width() for i in range(self.stack.count()))
        nav.fit(av.width() - (self.frameGeometry().width() - self.width()) - body)
        self.setMinimumSize(min(nav.width() + max(px(468), body), int(av.width() * 0.9)),
                            min(px(340), int(av.height() * 0.85)))

    def rescaled(self):
        self._set_least(self.screen())
        self._draw_logo()
        if self.toast.isVisible():
            self.toast.place()

    def show_page(self, key, mark=""):
        """mark = 그 쪽에서 바로 보여 줄 상자(self.marks)."""
        i = [p[0] for p in self.PAGES].index(key)
        self.stack.setCurrentIndex(i)
        self.nav[key].setChecked(True)
        self._nav.area.ensureWidgetVisible(self.nav[key])
        self.head.setText(self._names[key])
        self.head_help.set_text(BOSS_HELP if key == "boss" else "")
        if mark:
            QTimer.singleShot(0, self, lambda: self.stack.widget(i).go_to(self.marks[mark]))

    def event(self, ev):
        if ev.type() == QEvent.WindowActivate:
            self.main._front = self
        return super().event(ev)

    def showEvent(self, ev):
        for r in self.keys + self.list_keys:         # 지난번에 못 쓴 키의 안내
            r.forget()
        self.refresh(True)
        super().showEvent(ev)

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        if self.toast.isVisible():
            self.toast.place()

    def _undo_changed(self):
        self.toast.undo_changed(self.core.last_step())
        QTimer.singleShot(0, self, self._windows_state)     # 설정 초기화·그 되돌리기는 자동 실행도 바꾼다

    # ---- 쪽 만들기
    def _switch(self, key):
        s = self.sw[key] = Switch(small=True)
        s.toggled.connect(lambda v: self.core.set_option(key, v))
        return s

    def _general(self, p):
        core = self.core
        b = self.marks["scope"] = p.box("가릴 화면")
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(px(14), px(14), px(14), px(12))
        v.setSpacing(px(10))
        cards = QHBoxLayout()
        cards.setSpacing(px(10))
        self.scopes = {}
        grp = QButtonGroup(self)
        for key, name, _d in SCOPES:
            c = ScopeCard(name, key != "share", key != "mine")
            c.clicked.connect(lambda _=False, k=key: self._set_scope(k))
            grp.addButton(c)
            cards.addWidget(c, 1)
            self.scopes[key] = c
        v.addLayout(cards)
        self.scope_note = label("", "note", wrap=True)
        v.addWidget(self.scope_note)
        b.add(w)
        b = p.box("가리기")
        self.title_mode, self.title_text = title_choice(TITLE_MODES)
        self.title_mode.activated.connect(lambda i: core.set_value("title_mask", self.title_mode.itemData(i)))
        self.title_text.textEdited.connect(lambda t: core.set_value("title_text", t))
        b.add(Row("작업 표시줄 제목", self.title_mode, note="가린 창의 제목을 작업 표시줄과 Alt+Tab에서 지우거나 바꿔요. "
                  "창마다 다르게 하려면 메인 화면 목록에서 그 창의 [설정]을 누르세요. "
                  "영역은 창이 아니라서 제목이 없어요.")).add_below(self.title_text)
        self.icon_ch = IconChoice()
        self.icon_ch.changed.connect(lambda v: core.set_value("icon_mask", v))
        b.add(Row("작업 표시줄 아이콘", self.icon_ch, note="가린 창의 아이콘을 작업 표시줄과 Alt+Tab에서 지우거나 바꿔요. "
                  "작업 표시줄에 고정해 둔 프로그램은 옆에 따로 나와요. 바뀌지 않는 프로그램도 있어요."))
        b.add(Row("작업 표시줄 미리보기 가리기", self._switch("preview_mask"),
                  note="가린 창은 작업 표시줄과 Alt+Tab의 미리보기에 아이콘만 나와요."))
        b.add(Row("가려도 클릭 가능", self._switch("click_through"),
                  help="켜짐: 흐리게 가려져 있어도 그 창을 평소처럼 클릭해서 쓸 수 있어요.\n"
                       "꺼짐: 가린 곳을 클릭해도 반응하지 않아요. 잘못 누르는 걸 막고 싶을 때 끄세요.\n\n"
                       "항목마다 따로 정할 수도 있어요. 따로 정한 항목은 여기서 바꿔도 그대로예요."))
        b.add(Row("제목 표시줄도 가리기", self._switch("cover_titlebar")))
        self.r_mute = b.add(Row("가릴 때 소리도 끄기", self._switch("cover_mute"), note=MUTE_NOTE, help=MUTE_HELP))
        b.add(Row("가린 곳에 테두리 표시", self._switch("share_border"), note="내 화면에만 보여요."))
        b.add(Row("페이드 효과", self._switch("fade"), note="가림을 풀 때 서서히 사라져요."))
        b.add(Row("빼거나 삭제할 때 확인하기", self._switch("confirm_remove")))
        b.add(Row("최근 이미지 기억하기", self._switch("keep_images"),
                  note="‘이미지’ 효과에서 고른 이미지를 3개까지 기억해요. 끄면 기록도 지워져요."))
        b = p.box("창 숨기기")
        b.add(Row("숨긴 프로그램 소리 끄기", self._switch("hide_mute"),
                  note="그 프로그램의 소리만 꺼요. 브라우저는 창 하나만 숨겨도 그 브라우저의 소리가 모두 꺼져요."))
        b.add(Row("트레이 아이콘도 숨기기", self._switch("hide_tray"),
                  note="숨긴 프로그램이 작업 표시줄 오른쪽에 둔 아이콘도 숨겨요. 숨길 수 없는 프로그램도 있어요."))
        b.add(Row("알림도 숨기기", self._switch("hide_notify"),
                  note="창을 숨긴 동안에는 다른 프로그램의 Windows 알림도 안 보여요. 놓친 알림은 알림 센터에 남아요."))
        b = p.box("시작")
        self.sw_auto = Switch(small=True)
        self.sw_auto.toggled.connect(self._set_autostart)
        b.add(Row("Windows 시작 시 자동 실행", self.sw_auto))
        self.sw_menu = Switch(small=True)
        self.sw_menu.toggled.connect(self._set_start_menu)
        self.r_menu = b.add(Row("시작 메뉴에 추가", self.sw_menu))
        b.add(Row("간단 설정", button("열기", on_click=lambda: self.main.open_wizard()),
                  note="언제 가릴지 고르면 알맞게 설정해 드려요."))
        self._own(p)

    def _own(self, p):
        core = self.core
        b = self.marks["own"] = p.box("창가리기 창")
        self.r_hide = b.add(Row("캡처·녹화·화면 공유에서 숨기기", self._switch("hide_own_windows"), note=HIDE_NOTE))
        self.own_view = b.add(OwnPreview())
        self.own_name = QComboBox()
        for key, text in (("off", "그대로"), ("clear", "지우기"), ("custom", "바꾸기")):
            self.own_name.addItem(text, key)
        self.own_name.setAccessibleName("이름")
        self.own_name.activated.connect(lambda i: core.set_value("own_name", self.own_name.itemData(i)))
        self.r_own = b.add(Row("이름", self.own_name))
        self.own_text = self.r_own.add_below(QLineEdit())
        self.own_text.setAccessibleName("바꿀 이름")
        self.own_text.setMaxLength(60)
        self.own_text.textEdited.connect(lambda t: core.set_value("own_name_text", t))
        self.own_icons = b.add(Row("아이콘", button("파일에서…", on_click=self._pick_icon))).add_below(IconStrip())
        self.own_icons.picked.connect(lambda k: core.set_value("own_icon", k))
        s = self._switch("notices")
        b.add(Row("창가리기 알림", BellMark(s), s,
                  note="‘이 창을 가렸어요’, ‘회의가 시작돼서 모두 가렸어요’ 같은 안내를 화면 구석에 잠깐 보여 줘요. "
                       "캡처와 화면 공유에는 안 나와요."))
        b.add(Row("창을 닫으면 종료하기", self._switch("close_quits"), note="꺼 두면 창을 닫아도 트레이에서 계속 실행돼요."))
        b.add(Row("창가리기 창도 가리기 대상에 포함", self._switch("pick_own_windows"),
                  note="가릴 창을 고를 때 창가리기 창도 목록에 나와요."))

    def _password(self, p):
        b = p.box()
        self.sw_pass = Switch(small=True)
        self.sw_pass.toggled.connect(self._set_password)
        b.add(Row("비밀번호 사용", self.sw_pass, note="창가리기를 열거나 종료할 때 비밀번호를 물어봐요. 창을 닫거나 최소화하면 다시 잠겨요."))
        self.btn_pass = button("바꾸기…", on_click=lambda: self._set_password(True))
        self.r_pass = b.add(Row("비밀번호 바꾸기", self.btn_pass))
        p.add(label("트레이 메뉴나 플로팅 버튼으로 가림을 풀 때도 물어봐요. 단축키와 마우스 옆 버튼은 묻지 않아요.\n"
                    "작업 관리자로 끝내는 것은 막지 못해요.\n\n"
                    "비밀번호를 잊었다면 작업 관리자에서 창가리기를 끝내고 아래 파일을 지우세요. 모든 설정이 처음 상태로 돌아가요.\n"
                    "%LOCALAPPDATA%\\WinCover\\settings.json", "note", wrap=True))

    def _set_password(self, on):
        self.core.set_password(on, self)
        self._sync_password()

    def _sync_password(self):
        on = bool(self.cfg["password"])
        set_checked(self.sw_pass, on)
        self.r_pass.setEnabled(on)

    def _auto(self, p):
        core = self.core
        b = p.box("항상 가리기")
        r = b.add(Row("항상 가릴 프로그램", button("추가…", on_click=self._add_auto_app),
                      note="창이 열리면 자동으로 가려요."))
        self.app_chips = r.add_below(Chips())
        self.app_chips.removed.connect(lambda v, name: core.take_out("auto_apps", v, name))
        r = b.add(Row("항상 가릴 창 제목", note="제목에 이 글자가 들어 있으면 자동으로 가려요."))
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(px(8))
        self.kw = QLineEdit()
        self.kw.setPlaceholderText("예: 카카오톡")
        self.kw.setAccessibleName("항상 가릴 창 제목")
        self.kw.returnPressed.connect(self._add_keyword)
        h.addWidget(self.kw, 1)
        h.addWidget(button("추가", on_click=self._add_keyword))
        r.add_below(w)
        self.kw_chips = r.add_below(Chips())
        self.kw_chips.removed.connect(lambda v, name: core.take_out("title_keywords", v, name))
        b = p.box("방송·회의")
        self.r_share = b.add(Row("방송·회의 중 자동 가리기", self._switch("share_auto"),
                                 help="방송 프로그램이 켜져 있거나 통화·회의를 하는 동안 목록에 있는 것을 모두 가리고, "
                                      "끝나면 원래대로 돌려놔요."))
        self.r_apps = b.add(Row("방송·회의 프로그램", button("편집…", on_click=self._edit_share_apps)))
        b = p.box("알림")
        b.add(Row("Windows 알림 가리기", self._switch("notify_cover"), note=NOTIFY_NOTE))
        self.r_notify = b.add(Row("방송·회의 중에만", self._switch("notify_only_sharing"), sub=True))
        b = p.box("자리 비움")
        self.idle_n = QSpinBox()
        self.idle_n.setRange(1, 60)
        self.idle_n.setAccessibleName("자리 비움으로 볼 시간")
        self.idle_unit = QComboBox()
        self.idle_unit.addItem("초", 1)
        self.idle_unit.addItem("분", 60)
        self.idle_n.valueChanged.connect(self._idle_edited)
        self.idle_unit.activated.connect(lambda _i: self._idle_edited())
        self.sw_idle = Switch(small=True)
        self.sw_idle.toggled.connect(lambda on: core.set_value("idle_cover_sec", self._idle_last if on else 0))
        self._idle_last = 60
        b.add(Row("자리 비움 시 가리기", self.sw_idle, note="마우스와 키보드를 쓰지 않으면 아래 방법으로 가려요. 다시 쓰면 원래대로 돌아와요."))
        self.r_idle = b.add(Row("자리 비움으로 볼 시간", self.idle_n, self.idle_unit, sub=True))
        self.r_idle_mode = b.add(self._ways("idle_mode", IDLE_MODES))
        b = p.box("화면 잠금")
        b.add(Row("화면 잠금 후에도 가려 두기", self._switch("lock_cover"),
                  note="깜빡 잊고 가리지 않은 채 자리를 비웠다가 PC가 잠겼을 때(Win+L, 절전) 도움이 돼요. "
                       "잠금을 풀어도 [가림 풀기]를 누를 때까지 가려 둬요."))
        self.r_lock_mode = b.add(self._ways("lock_mode", LOCK_MODES))

    def _ways(self, key, ways):
        """가리는 방법을 고르는 줄."""
        cb = self.ways[key] = QComboBox()
        for k, text in ways.items():
            cb.addItem(text, k)
        cb.setAccessibleName("가리는 방법")
        cb.activated.connect(lambda i: self.core.set_value(key, cb.itemData(i)))
        return Row("가리는 방법", cb, sub=True)

    def _peek(self, p):
        self.peek_note = p.add(label("", "note", wrap=True))        # 공유 화면에서는 어떻게 되는지
        self.peek_note.setContentsMargins(px(4), 0, px(4), px(3))
        b = p.box()
        b.add(Row("사용 중에는 보기", self._switch("reveal_when_active"),
                  note="가린 창을 쓰는 동안 보이고, 다른 창으로 옮겨 가면 다시 가려요."))
        self.r_type = b.add(Row("입력 중에는 보기", self._switch("reveal_typing")))
        self.typing = QDoubleSpinBox()
        self.typing.setRange(0.3, 10.0)
        self.typing.setSingleStep(0.1)
        self.typing.setDecimals(1)
        self.typing.setSuffix("초")
        self.typing.valueChanged.connect(lambda v: self.core.set_value("reveal_typing_sec", round(float(v), 1)))
        self.r_typing = b.add(Row("입력을 멈춘 뒤 다시 가리기까지", self.typing, sub=True))
        self.keys.append(b.add(HotkeyRow(self.core, "reveal_key", REVEAL_NOTE)))
        b = p.box()
        b.add(Row("마우스 주변만 보기", self._switch("spot_mouse"), note="가린 채로 마우스가 있는 곳 주변만 보여요."))
        self.spot = {}
        self.spot_rows = [b.add(Row("글자 입력하는 곳도 보기", self._switch("spot_caret"), sub=True,
                                    note="키보드로 글을 쓰는 동안, 쓰고 있는 자리 주변도 보여요."))]
        for key, name, lo, hi in (("spot_radius", "범위", 30, 200), ("spot_strength", "선명도", 10, 100)):
            sl = QSlider(Qt.Horizontal)
            sl.setRange(lo, hi)
            sl.setPageStep(10)
            sl.setFixedWidth(px(190))
            sl.setAccessibleName("마우스 주변 " + name)
            val = SliderValue().bind(sl)
            val.setAccessibleName("마우스 주변 " + name)
            sl.valueChanged.connect(lambda v, k=key, t=val: (t.setText(str(v)), self.core.set_value(k, int(v))))
            self.spot[key] = (sl, val)
            self.spot_rows.append(b.add(Row(name, sl, val, sub=True)))
        self.shape = QComboBox()
        self.shape.addItem("원", "circle")
        self.shape.addItem("가로줄", "band")
        self.shape.setAccessibleName("마우스 주변 모양")
        self.shape.activated.connect(lambda i: self.core.set_value("spot_shape", self.shape.itemData(i)))
        self.spot_rows.append(b.add(Row("모양", self.shape, sub=True)))

    def _boss(self, p):
        core = self.core
        b = p.box("창 숨기기")
        self.keys.append(b.add(HotkeyRow(core, "vanish_hotkey", "목록에 있는 창이 모두 사라져요. 꺼 둔 창도 숨겨요. 한 번 더 누르면 돌아와요.", title="단축키")))
        self.btn_vanish = button("실행", on_click=lambda: core.engine.post("vanish"))
        b.add(Row("지금 해 보기", self.btn_vanish))
        b.add(Row("지금 쓰고 있는 창도 같이 숨기기", self._switch("vanish_active"), note="목록에 없는 창이어도 숨겨요."))
        b.add(Row("창을 숨길 때 PC 소리 끄기", self._switch("vanish_mute"), note="다른 프로그램의 소리도 모두 꺼져요."))
        b = p.box("화면 가리기")
        self.keys.append(b.add(HotkeyRow(core, "panic_hotkey", "모니터 전체를 다른 화면으로 덮어요. 한 번 더 누르면 닫혀요.", title="단축키")))
        b.add(Row("지금 해 보기", button("실행", on_click=self._try_boss),
                  note="단축키를 한 번 더 누르거나, 마우스를 화면 오른쪽 아래로 옮기면 나오는 [가림 풀기]로 닫아요."))
        self.boss_box = p.box("모니터")
        self.boss_map = self.boss_box.add(boss.MonitorMap())
        self.boss_map.picked.connect(self._pick_monitor)
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(px(14), 0, px(14), px(12))
        h.setSpacing(px(12))
        h.addWidget(label("모니터를 누르면 그 모니터의 화면만 바꿔요. 아래 화면을 모니터로 끌어다 놓아도 돼요.", "note", wrap=True), 1)
        self.boss_all = button("모든 모니터", on_click=lambda: self._pick_monitor(None))
        keep = self.boss_all.sizePolicy()
        keep.setRetainSizeWhenHidden(True)      # 나왔다 들어가도 옆의 글이 움직이지 않게
        self.boss_all.setSizePolicy(keep)
        h.addWidget(self.boss_all, 0, Qt.AlignVCenter)
        self.boss_box.add(w)
        self.boss_shown = p.box("보여 줄 화면")
        self.boss = self.boss_shown.add(boss.BossScreen())
        self.boss.edited.connect(lambda what: self._set_boss(what, self.boss_map.chosen))
        self._drag = boss.DragScreens(self.boss.gallery, self.boss_map, p)
        self._drag.dropped.connect(self._drop_boss)
        b = p.box()
        b.add(Row("화면을 가릴 때 PC 소리 끄기", self._switch("boss_mute")))
        b.add(Row("가려도 클릭 가능", self._switch("boss_click"),
                  note="켜짐: 화면만 가려요. 클릭과 키보드 입력은 뒤에 있는 창에 그대로 들어가요.\n꺼짐: 클릭과 키보드 입력도 막아요."))
        self.sw_button = Switch(small=True)
        self.sw_button.toggled.connect(self._boss_button)
        self.r_button = b.add(Row("가림 풀기 버튼", self.sw_button))
        b = p.box("마우스로 보스 키 누르기")
        b.add(Row("플로팅 버튼", self._switch("float_button"),
                  note="화면에 작은 버튼을 띄워 두고, 클릭하면 아래에서 고른 보스 키를 실행해요. 캡처와 화면 공유에는 안 나와요."))
        self.press_do, self.r_press = {}, {}
        self._press_row(b, "float_do", "플로팅 버튼")
        self.float_look = QComboBox()
        for key, text in (("circle", "원"), ("dot", "작은 점"), ("ring", "고리"), ("bar", "막대"), ("icon", "아이콘"), ("file", "이미지 파일")):
            self.float_look.addItem(text, key)
        self.float_look.setAccessibleName("플로팅 버튼 디자인")
        self.float_look.activated.connect(self._set_float_look)
        self.btn_float = button("선택…", on_click=self._pick_float)
        r = b.add(Row("디자인", self.btn_float, self.float_look, sub=True))
        self.float_icons = r.add_below(IconStrip(only_icons=True))
        self.float_icons.picked.connect(lambda k: core.set_value("float_icon", k))
        self.float_clear = QSlider(Qt.Horizontal)
        self.float_clear.setRange(*config.LIMITS["float_clear"])
        self.float_clear.setPageStep(10)
        self.float_clear.setFixedWidth(px(190))
        self.float_clear.setAccessibleName("플로팅 버튼 투명도")
        self.float_num = SliderValue().bind(self.float_clear)
        self.float_num.setAccessibleName("플로팅 버튼 투명도")
        self.float_clear.valueChanged.connect(lambda v: (self.float_num.setText(str(v)), core.set_value("float_clear", int(v))))
        clear = b.add(Row("투명도", self.float_clear, self.float_num, sub=True))
        self.btn_home = button("처음 위치로", on_click=lambda: core.set_value("float_at", []))
        self.float_rows = [r, clear, b.add(Row("위치", self.btn_home, note="버튼을 끌어서 옮길 수 있어요.", sub=True))]
        self.mouse = QComboBox()
        for key, text in (("", "사용 안 함"), ("back", "뒤로 버튼"), ("forward", "앞으로 버튼")):
            self.mouse.addItem(text, key)
        self.mouse.setAccessibleName("마우스 버튼")
        self.mouse.activated.connect(lambda i: core.set_value("mouse_button", self.mouse.itemData(i)))
        self.r_mouse = b.add(Row("마우스 옆 버튼", self.mouse, note=MOUSE_NOTE))
        self._press_row(b, "mouse_do", "마우스 옆 버튼")

    def _press_row(self, box, key, name):
        """바로 위의 버튼이 실행할 보스 키."""
        c = self.press_do[key] = QComboBox()
        for what, text in (("vanish", "창 숨기기"), ("panic", "화면 가리기")):
            c.addItem(text, what)
        c.setAccessibleName(name + "으로 실행할 보스 키")
        c.activated.connect(lambda i: self._set_press(key, i))
        self.r_press[key] = box.add(Row("실행할 보스 키", c, sub=True))

    def _set_press(self, key, i):
        what = self.press_do[key].itemData(i)
        if what != "panic" or self.cfg[key] == what \
                or confirm_monitor_cover(self, self.core, "화면 가리기로 바꿀까요?", "바꾸기", self.core.hotkey_value("panic_hotkey")):
            self.core.set_value(key, what)
        self._sync_press()

    def _set_float_look(self, i):
        what = self.float_look.itemData(i)
        if what == "file" and not self.cfg["float_file"]:
            self._pick_float()
        else:
            self.core.set_value("float_look", what)
        self._sync_press()

    def _pick_float(self):
        f = self._ask_icon()
        if f:
            self.core.set_values({"float_file": f, "float_look": "file"})

    def _sync_float(self):
        cfg = self.cfg
        self._combo(self.float_look, cfg["float_look"])
        self.btn_float.setVisible(cfg["float_look"] == "file")
        self.float_icons.setVisible(cfg["float_look"] == "icon")
        self.float_icons.show_state(cfg["float_icon"], False)
        if self.float_clear.value() != cfg["float_clear"]:
            set_quietly(self.float_clear, self.float_clear.setValue, cfg["float_clear"])
        self.float_num.setText(str(cfg["float_clear"]))
        for r in self.float_rows:
            r.setEnabled(cfg["float_button"])
        self.btn_home.setEnabled(bool(cfg["float_at"]))

    def _sync_press(self):
        self._sync_float()
        for key, row in self.r_press.items():
            what = self.cfg[key]
            row.set_note(PRESS_NOTES[what] + (UNCOVER_NOTES[key] if what == "panic" else ""))
            row.setEnabled(bool(self.cfg["float_button" if key == "float_do" else "mouse_button"]))
            self._combo(self.press_do[key], what)
        self._combo(self.mouse, self.cfg["mouse_button"])
        bad = bool(self.cfg["mouse_button"]) and self.core.engine.mouse_ok is False
        self.r_mouse.set_note("이 PC에서는 마우스 버튼을 쓸 수 없어요." if bad else MOUSE_NOTE, warn=bad)

    def _screens_soon(self, *_):
        self._screens.start()

    def _screens_changed(self):
        self.boss_map.forget()
        self._sync_boss()

    def _pick_monitor(self, no):
        self.boss_map.chosen = no
        self._sync_boss()

    def _set_boss(self, what, no):
        """모니터 no(None = 모두)에 보일 것을 정한다."""
        new = boss.with_screen(self.cfg, self.boss_map.keys, no, what)
        if new is None:
            self.toast.show_text("모니터 하나는 가려야 해요" if no else "가리지 않을 모니터를 먼저 누르세요")
        else:
            self.core.set_value("boss_style", new[0])
            self.core.set_value("boss_monitors", new[1])
        self._sync_boss()

    def _drop_boss(self, key, no):
        what = self.boss.make(key)
        if what is not None:
            self.boss_map.chosen = no
            self._set_boss(what, no)

    def _sync_boss(self):
        self.btn_vanish.setText("다시 보기" if self.core.engine.vanished else "실행")
        m, mons = self.boss_map, self.core.monitors()
        m.show_monitors(mons, self.core.monitor_keys)
        now = boss.screens(self.cfg, m.keys)
        m.show_screens(now)
        shown = [now[m.chosen]] if m.chosen else list(now.values()) or [self.cfg["boss_style"]]
        self.boss.show_style(shown[0] if all(x == shown[0] for x in shown) else None)
        many = len(mons) > 1
        for w in (self.boss_box, self.boss_box.title):
            show_if(w, many)
        self.boss.gallery.offer(boss.OFF, many)
        show_if(self.boss_all, m.chosen is not None)
        self.boss_shown.title.setText("보여 줄 화면" + (" · 모니터 %d" % m.chosen if m.chosen else " · 모든 모니터" if many else ""))

    def _boss_button(self, on):
        hk = self.core.hotkey_value("panic_hotkey")
        if on or ask(self, "보스 키", "가림 풀기 버튼을 없앨까요?",
                     "보스 키 화면을 단축키(%s)로만 닫을 수 있어요.\n단축키를 잊으면 %sPC에서 로그아웃해야 풀려요."
                     % (hk, "시작 메뉴에서 ‘%s’%s 다시 실행하거나, " % (disguise.label(), josa(disguise.label(), "을를"))
                        if shell.start_menu_registered() else ""),
                     "없애기", icon=QMessageBox.Warning, careful=True)[0]:
            self.core.set_value("boss_button", on)
        self._sync_button()

    def _sync_button(self):
        """단축키로 풀 수 없으면 버튼을 없앨 수 없다."""
        on, can = self.cfg["boss_button"], bool(self.core.hotkey_value("panic_hotkey")) and self.core.hotkey_ok("panic_hotkey") is not False
        set_checked(self.sw_button, on or not can)
        self.r_button.setEnabled(can)
        self.r_button.set_note("켜짐: 마우스를 화면 오른쪽 아래로 옮기면 버튼이 나와요.\n꺼짐: 버튼 없이 단축키로만 닫아요." if can else
                               "보스 키 단축키를 정하면 끌 수 있어요.")

    def _try_boss(self):
        if confirm_monitor_cover(self, self.core, "보스 키를 실행할까요?", "실행", self.core.hotkey_value("panic_hotkey")):
            self.core.engine.post("panic")

    def _keys(self, p):
        b = p.box()
        for key, note in (("hotkey", ""), ("window_hotkey", "한 번 더 누르면 풀려요."),
                          ("vanish_hotkey", "목록에 있는 창을 모두 숨겨요. 한 번 더 누르면 돌아와요."),
                          ("panic_hotkey", "‘보스 키’에서 정한 화면을 바로 띄워요. 한 번 더 누르면 닫혀요."), ("reveal_key", REVEAL_NOTE)):
            self.keys.append(b.add(HotkeyRow(self.core, key, note)))
        self.list_box = p.box("목록 전환")
        self.keys.append(self.list_box.add(HotkeyRow(self.core, "next_list_hotkey", "누를 때마다 다음 목록으로 바뀌어요.")))
        self.list_keys, self._list_sig = [], None
        self.core.lists_changed.connect(self._list_rows)
        self._list_rows()

    def _list_rows(self):
        """목록마다의 전환 단축키 줄. 목록이 바뀌면 다시 만든다."""
        sig = [(p["id"], p["name"]) for p in self.core.lists()]
        if sig != self._list_sig:
            self._list_sig = sig
            for r in self.list_keys:
                r.release()
                self.list_box.take(r)
            self.list_keys = [self.list_box.add(HotkeyRow(self.core, "list:%d" % i)) for i, _name in sig]
        for r in self.list_keys:
            r.refresh()

    def _advanced(self, p):
        core = self.core
        b = p.box()
        self.r_remote = b.add(Row(
            "원격 접속 호환 모드", self._switch("remote_view"),
            note=REMOTE_NOTE,
            help="구글(Chrome) 원격 데스크톱, RustDesk, Windows 원격 데스크톱은 접속하면 자동으로 적용돼요.\n"
                 "TeamViewer, AnyDesk는 직접 켜야 해요.\n"
                 "켜 두면 가린 곳의 테두리와 ‘잠깐 보기’로 연 내용이 캡처·녹화·화면 공유에도 보여요."))
        if is_admin():
            b.add(Row("관리자 권한", label("관리자 권한으로 실행 중", "note")))
        else:
            b.add(Row("관리자 권한으로 다시 시작", button("다시 시작", on_click=self.main.relaunch_admin),
                      note="관리자 권한으로 실행한 프로그램이 제대로 가려지지 않을 때 필요해요."))
        b.add(Row("항상 관리자 권한으로 실행", self._switch("as_admin"), note="다음에 켤 때부터 적용돼요. 켤 때마다 Windows가 허용할지 물어봐요."))
        self.r_gpu = b.add(GpuRow(core, self._switch("use_gpu")))
        b = p.box()
        b.add(Row("설정 파일", button("내보내기…", on_click=self._export), button("가져오기…", on_click=self._import),
                  help="고른 이미지 파일의 위치도 들어가요. 창 목록은 이 PC에서만 쓸 수 있어서 들어가지 않아요."))
        b.add(Row("설정 초기화", button("초기화", on_click=self._reset)))
        b.add(Row("실험실", button("열기", on_click=self.main.open_lab), note="아직 시험 중인 기능이에요."))

    def _about(self, p):
        b = p.box()
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(px(16), px(16), px(16), px(16))
        h.setSpacing(px(14))
        self.logo, self._icon = QLabel(), make_icon(True)
        self._draw_logo()
        h.addWidget(self.logo)
        v = QVBoxLayout()
        v.setSpacing(px(2))
        v.addStretch(1)
        v.addWidget(label(APP_NAME, "h1"))
        v.addWidget(label(build_label(_version.BUILD), "note"))
        v.addStretch(1)
        h.addLayout(v, 1)
        self.btn_update = button("업데이트 확인", on_click=lambda: self.main.open_update(None))
        h.addWidget(self.btn_update)
        b.add(w)
        b.add(Row("자동 업데이트", self._switch("update_auto"), note="가림이 꺼져 있을 때 설치해요."))
        self.sw_popup = Switch(small=True)
        self.sw_popup.toggled.connect(lambda v: self.core.set_option("update_no_popup", not v))
        self.r_popup = b.add(Row("새 버전 알림", self.sw_popup))
        b = p.box()
        b.add(Row("진단 정보", button("복사", on_click=self._copy_report),
                  note="문제를 알릴 때 함께 보내 주세요. 창 제목과 프로그램 이름은 들어가지 않아요."))
        b.add(Row("오픈 소스 라이선스", button("보기", on_click=self._licenses)))
        if uninstall.possible():
            b = p.box()
            b.add(Row("창가리기 제거", button("제거", on_click=lambda: self.core.ask_uninstall(self)),
                      note="프로그램 파일과 자동 실행, 시작 메뉴 등록을 지워요."))

    def _draw_logo(self):
        self.logo.setPixmap(icon_pixmap(self._icon, px(48), self.devicePixelRatioF()))

    def _copy_report(self):
        core, r = self.core, lambda s: s.devicePixelRatio()
        gpu = "쓸 수 없음" if not core.gpu_usable() else "켜짐" if self.cfg["use_gpu"] else "꺼짐"
        screens = [(round(s.size().width() * r(s)), round(s.size().height() * r(s)), r(s)) for s in QGuiApplication.screens()]
        QGuiApplication.clipboard().setText(report.text(self.cfg, screens, core.engine.snapshot_ex(), gpu))
        self.toast.show_text("복사했어요")

    def _licenses(self):
        try:
            os.startfile(config.asset_path("licenses/THIRD_PARTY_NOTICES.txt"))
        except OSError:
            tell(self, "파일을 열지 못했어요.")

    # ---- 그리기
    def refresh(self, force=False):
        if not (force is True or self.isVisible()):
            return
        core, cfg = self.core, self.cfg
        for key, s in self.sw.items():
            set_checked(s, cfg[key])
        scope = core.scope()
        for key, c in self.scopes.items():
            set_checked(c, key == scope)
        self.scope_note.setText(next(d for k, _n, d in SCOPES if k == scope))
        if force is True:
            self._windows_state()
        self._sync_own()

        auto = cfg["share_auto"]
        self.r_share.set_note(("지금 방송·회의 중이에요: " + core.sharing_name()) if auto and core.sharing else "")
        apps = []
        for e in core.share_apps():
            if exe_name(e) not in apps:
                apps.append(exe_name(e))
        self.r_apps.set_note(", ".join(apps[:3]) + (" 외 %d개" % (len(apps) - 3) if len(apps) > 3 else ""))
        self.r_notify.setEnabled(cfg["notify_cover"])
        self._sync_idle()
        self.r_gpu.refresh()
        self.app_chips.set_items([(exe_name(e), e) for e in cfg["auto_apps"]])
        self.kw_chips.set_items([(k, k) for k in cfg["title_keywords"]])

        for r in self.keys + self.list_keys:
            r.refresh()
        if abs(self.typing.value() - cfg["reveal_typing_sec"]) > 0.01:
            set_quietly(self.typing, self.typing.setValue, cfg["reveal_typing_sec"])
        self.r_typing.setEnabled(cfg["reveal_typing"])
        admin = cfg["reveal_typing"] and any(t.get("admin") for t in core.targets())      # 눌린 키가 우리에게 보이지 않는다
        self.r_type.set_note("관리자 권한으로 실행한 프로그램은 창가리기도 관리자 권한으로 다시 시작해야 보여요." if admin else
                             "글자를 입력하고 있는 창만 보여요.", warn=admin)
        for key, (sl, val) in self.spot.items():
            if sl.value() != cfg[key]:
                set_quietly(sl, sl.setValue, cfg[key])
            val.setText(str(cfg[key]))
        self._combo(self.shape, cfg["spot_shape"])
        text = ("‘공유 화면만’ 가릴 때는 나에게 늘 그대로 보여요." if scope == "share" else
                "나에게만 보여요. 캡처·녹화·화면 공유에서는 계속 가려져요." if core.peek_private() else
                "" if not core.remote_now() else
                ("‘원격 접속 호환 모드’가 켜져 있어서" if cfg["remote_view"] else "원격 접속 중에는")
                + " 캡처·녹화·화면 공유에도 보여요.")
        self.peek_note.setText(text)
        self.peek_note.setVisible(bool(text))
        for r in self.spot_rows:
            r.setEnabled(cfg["spot_mouse"] or any(t.get("spot") for t in core.targets()))

        self._sync_boss()
        self._sync_button()
        self._sync_press()
        self._sync_password()

        sync_mute_row(self.r_mute, scope)
        seen = bool(getattr(core.engine, "remote_on", False)) and not cfg["remote_view"]       # 원격 접속을 알아채서 저절로 켜진 것
        set_checked(self.sw["remote_view"], cfg["remote_view"] or seen)
        self.sw["remote_view"].setEnabled(not seen)
        self.r_remote.set_tag("자동으로 켜짐" if seen else "")
        self.r_remote.set_note("지금 원격으로 접속 중이라 켜져 있어요. 접속이 끝나면 저절로 꺼져요." if seen else REMOTE_NOTE)
        remote = cfg["hide_own_windows"] and core.remote_now()
        self.r_hide.set_note(("‘원격 접속 호환 모드’가 켜져 있으면" if cfg["remote_view"] else "원격 접속 중에는") + " 숨기지 않아요."
                             if remote else HIDE_NOTE, warn=remote)
        self._combo(self.title_mode, cfg["title_mask"])
        self.icon_ch.show_value(cfg["icon_mask"])
        self.title_text.setVisible(cfg["title_mask"] == "custom")
        if self.title_text.text() != cfg["title_text"]:
            set_quietly(self.title_text, self.title_text.setText, cfg["title_text"])

        set_checked(self.sw_popup, not cfg["update_no_popup"])
        self.r_popup.setEnabled(not cfg["update_auto"])
        self.r_popup.set_note("‘자동 업데이트’를 켜면 알림 없이 설치돼요." if cfg["update_auto"] else "")
        self.btn_update.setText("업데이트" if core.update_available() else "업데이트 확인")

    @staticmethod
    def _combo(cb, value):
        i = cb.findData(value)
        if i >= 0 and cb.currentIndex() != i:
            set_quietly(cb, cb.setCurrentIndex, i)

    def _sync_own(self):
        cfg = self.cfg
        self.own_view.update()
        self._combo(self.own_name, cfg["own_name"])
        self.r_own.set_note("작업 관리자에는 원래 이름으로 보여요." if disguise.hidden() else "")
        self.own_text.setVisible(cfg["own_name"] == "custom")
        self.own_text.setPlaceholderText(disguise.suggested() or "이름")
        if self.own_text.text() != cfg["own_name_text"]:
            set_quietly(self.own_text, self.own_text.setText, cfg["own_name_text"])
        self.own_icons.show_state(cfg["own_icon"], bool(cfg["own_icon_file"]))
        self._menu_note()

    def _sync_idle(self):
        sec = int(self.cfg["idle_cover_sec"])
        on = sec > 0
        if on:
            self._idle_last = sec
        sec = max(5, min(3600, self._idle_last))
        unit = 60 if sec >= 60 else 1
        self._combo(self.idle_unit, unit)
        self._idle_range()
        set_quietly(self.idle_n, self.idle_n.setValue, max(1, round(sec / unit)))
        set_checked(self.sw_idle, on)
        self.r_idle.setEnabled(on)
        self.r_idle_mode.setEnabled(on)
        self.r_lock_mode.setEnabled(self.cfg["lock_cover"])
        for key, cb in self.ways.items():
            self._combo(cb, self.cfg[key])
        self.r_idle_mode.set_note("꺼 둔 것까지 켜서 정해 둔 효과로 가리고, 돌아오면 다시 꺼요." if self.cfg["idle_mode"] == "all" else
                                  "꺼 둔 것은 켜지 않아요.")
        self.r_lock_mode.set_note("꺼 둔 것까지 켜서 정해 둔 효과로 가려요. 목록에 없는 창은 그대로 보여요." if self.cfg["lock_mode"] == "all"
                                  else "아무것도 가리지 않은 채 잠겼어도 임시로 모두 가려 줘요.")

    def _idle_range(self):
        lo, hi = (1, 60) if self.idle_unit.currentData() == 60 else (5, 59)
        set_quietly(self.idle_n, lambda r: self.idle_n.setRange(*r), (lo, hi))

    # ---- 바꾸기
    def _reset(self):
        if self.core.reset_settings(self):
            self._idle_last = 60            # 꺼 둔 ‘자리 비움’ 칸에 보일 시간도 처음 것으로
            self.refresh()

    def _set_scope(self, key):
        if key != self.core.scope() and (key != "share" or confirm_capture_only(self, self.core)):
            self.core.set_scope(key)
        self.refresh()

    def _idle_edited(self, *_):
        self._idle_range()
        self._idle_last = self.idle_n.value() * int(self.idle_unit.currentData())
        if self.sw_idle.isChecked():
            self.core.set_value("idle_cover_sec", self._idle_last)

    def _ask_icon(self):
        return ask_file(self)

    def _pick_icon(self):
        f = self._ask_icon()
        if f:
            self.core.set_value("own_icon_file", f)
            self.core.set_value("own_icon", "file")

    def _edit_share_apps(self):
        run(ShareAppsDialog(self.core, self))

    def _add_auto_app(self):
        d = ProgramPickerDialog(self, title="항상 가릴 프로그램 추가", exclude=self.cfg["auto_apps"], typed=True)
        if run(d) and d.chosen_exes:
            self.core.add_auto_apps(d.chosen_exes)

    def _add_keyword(self):
        if self.core.add_keyword(self.kw.text()):
            self.kw.clear()
        else:
            self.kw.selectAll()

    # ---- Windows 연동
    def _windows_state(self):
        set_checked(self.sw_auto, shell.autostart_enabled())
        set_checked(self.sw_menu, shell.start_menu_registered())
        self._menu_note()

    def _menu_note(self):
        name = disguise.label()
        self.r_menu.set_note("시작 메뉴에 보이는 이름: " + name if self.sw_menu.isChecked() and name != APP_NAME else "")

    def _set_autostart(self, on):
        if not shell.set_autostart(on):
            tell(self, "자동 실행 설정을 바꾸지 못했어요.", icon=QMessageBox.Warning)
        self._windows_state()

    def _set_start_menu(self, on):
        if not (shell.register_start_menu() if on else shell.unregister_start_menu()):
            tell(self, "시작 메뉴를 바꾸지 못했어요.", icon=QMessageBox.Warning)
        self._windows_state()

    # ---- 설정 파일
    @staticmethod
    def _docs():
        return QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation)

    @staticmethod
    def _file_kind():
        return "설정" if disguise.hidden() else "창가리기 설정"

    def _export(self):
        what = self._file_kind()
        name = "%s %s.json" % (what, time.strftime("%Y-%m-%d"))
        path, _ = QFileDialog.getSaveFileName(self, "설정 내보내기", os.path.join(self._docs(), name), self.FILTER % what)
        if not path:
            return
        if self.core.export_settings(path):
            self.toast.show_text("‘%s’ 파일로 저장했어요" % os.path.basename(path))
        else:
            tell(self, "파일을 저장하지 못했어요.", "다른 폴더에 저장해 보세요.", QMessageBox.Warning)

    def _import(self):
        path, _ = QFileDialog.getOpenFileName(self, "설정 가져오기", self._docs(), self.FILTER % self._file_kind())
        if path:
            self.core.import_settings(path, self)
