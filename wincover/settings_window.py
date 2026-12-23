# -*- coding: utf-8 -*-
"""설정 창(왼쪽 메뉴 + 오른쪽 내용)과 거기서 여는 창들: 방송·회의 프로그램, 프리셋 관리.

메인 창이 필요할 때 불러온다. 값은 모두 core.cfg 에 있고, 여기서는 보여 주고 바꾸기만 한다.
"""
import os
import time

from PySide6.QtCore import QEvent, QRectF, QSize, QStandardPaths, Qt, QTimer, Signal
from PySide6.QtGui import QFont, QKeySequence, QPainter, QShortcut
from PySide6.QtWidgets import (QApplication, QButtonGroup, QComboBox, QDialog, QDoubleSpinBox, QFileDialog,
                               QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QSlider,
                               QSpinBox, QStackedWidget, QStyle, QStyledItemDelegate, QVBoxLayout, QWidget)

from . import APP_NAME, meeting, shell, theme
from . import version as _version
from .controls import (NavButton, OnScreen, Page, Row, ScopeCard, Switch, ToastBar, button, icon_button, label,
                       screen_at_cursor, set_checked, set_quietly)
from .gui import (HOTKEY_LABELS, SCOPES, FlowLayout, HotkeyEdit, ask, ask_text, build_label, confirm_capture_only,
                  confirm_monitor_cover, icon_pixmap, josa, make_icon, preset_summary, qt_to_hotkey, tell)
from .inject import is_admin
from .theme import px
from .widgets import ProgramPickerDialog, SliderValue, asset_path, friendly_name


def exe_name(exe):
    """프로그램의 보기 좋은 이름."""
    return meeting.name(exe) or friendly_name(exe)


# ------------------------------------------------------------------ × 로 뺄 수 있는 이름표들
class Chips(QWidget):
    removed = Signal(object, str)       # 뺄 값들, 보이는 글

    def __init__(self):
        super().__init__()
        self._sig = None
        self.flow = FlowLayout(self, px(6), px(6))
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
            b = button("%s  ×" % text.replace("&", "&&"), "chip", tip="빼기",
                       on_click=lambda vs=tuple(values), t=text: self.removed.emit(vs, t))
            self.flow.addWidget(b)
        self.setVisible(bool(items))
        self.updateGeometry()


# ------------------------------------------------------------------ 단축키 한 줄
class HotkeyRow(Row):
    """단축키 하나: 이름 + 입력칸 + 지우기 + 경고. key = cfg 키.
    held(글)를 주면 바로 저장하지 않고 self.held 에만 담아 둔다(간단 설정)."""

    def __init__(self, core, key, note="", held=None):
        self.core, self.key, self.held = core, key, held
        self._msg = ""
        self.edit = HotkeyEdit()
        self.edit.setFixedWidth(px(150))
        self.edit.setAccessibleName(HOTKEY_LABELS[key])
        self.clear_btn = icon_button("close", "지우기", self._clear)
        super().__init__(HOTKEY_LABELS[key], self.edit, self.clear_btn, note=note)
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
                              or confirm_monitor_cover(self, self.core, "보스 키를 설정할까요?", "설정")):
            self._put(text)
        self.edit.set_hotkey(self.value())
        self.edit.clearFocus()
        self.refresh()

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
        if d.exec() and d.chosen_exes:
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
    def __init__(self, core, main):
        super().__init__(main)
        self.core, self.main = core, main
        self.setWindowTitle("프리셋 관리")
        self.setAttribute(Qt.WA_DeleteOnClose)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(px(16), px(16), px(16), px(14))
        lay.setSpacing(px(10))
        body = QHBoxLayout()
        body.setSpacing(px(10))
        self.lst = QListWidget()
        self.lst.setDragDropMode(QListWidget.InternalMove)      # 끌어서 순서 바꾸기
        self.lst.setDefaultDropAction(Qt.MoveAction)
        self.lst.setItemDelegate(PresetDelegate(self.lst))
        self.lst.model().rowsMoved.connect(lambda *_: core.reorder_presets(
            [self.lst.item(i).data(Qt.UserRole) for i in range(self.lst.count())]))
        self.lst.itemDoubleClicked.connect(lambda _i: self._apply())
        self.lst.currentRowChanged.connect(lambda _r: self._buttons())
        body.addWidget(self.lst, 1)
        side = QVBoxLayout()
        side.setSpacing(px(8))
        self.btn_apply = button("적용", "primary", on_click=self._apply)
        self.btn_rename = button("이름 바꾸기…", on_click=self._rename)
        self.btn_del = button("삭제", on_click=self._delete)
        for b in (self.btn_apply, self.btn_rename, self.btn_del):
            side.addWidget(b)
        side.addStretch(1)
        side.addWidget(button("닫기", on_click=self.close))
        body.addLayout(side)
        lay.addLayout(body, 1)
        lay.addWidget(label("끌어서 순서를 바꿀 수 있어요.", "note"))
        self.setMinimumSize(px(460), px(320))
        core.presets_changed.connect(self.fill)
        self.fill()

    def current(self):
        it = self.lst.currentItem()
        return it.data(Qt.UserRole) if it is not None else None

    def fill(self):
        names, cur = self.core.preset_names(), self.current()
        self.lst.blockSignals(True)
        self.lst.clear()
        for n in names:
            it = QListWidgetItem(n)
            it.setData(Qt.UserRole, n)
            it.setData(Qt.UserRole + 1, preset_summary(self.core.cfg["presets"][n]))
            self.lst.addItem(it)
        if names:
            self.lst.setCurrentRow(names.index(cur) if cur in names else 0)
        self.lst.blockSignals(False)
        self._buttons()

    def _buttons(self):
        for b in (self.btn_apply, self.btn_rename, self.btn_del):
            b.setEnabled(self.current() is not None)

    def _apply(self):
        n = self.current()
        if n:
            self.core.apply_preset_confirm(n, self)

    def _rename(self):
        old = self.current()
        new = ask_text(self, "이름 바꾸기", "프리셋 이름", old) if old else ""
        if new and new != old and not self.core.rename_preset(old, new):
            tell(self, "이미 있는 이름이에요.")

    def _delete(self):
        n = self.current()
        if n and ask(self, "프리셋 삭제", "프리셋 ‘%s’%s 삭제할까요?" % (n, josa(n, "을를")), "", "삭제", danger=True)[0]:
            self.core.delete_preset(n)

    def done(self, r):
        self.core.presets_changed.disconnect(self.fill)
        super().done(r)


# ------------------------------------------------------------------ 설정 창
class NavPane(QWidget):
    """왼쪽 메뉴 바탕."""

    def paintEvent(self, ev):
        p = QPainter(self)
        p.fillRect(self.rect(), theme.c("sunken"))
        p.fillRect(QRectF(self.width() - 1, 0, 1, self.height()), theme.c("line"))


class SettingsWindow(QWidget, OnScreen):
    PAGES = (("general", "일반", "settings"), ("auto", "자동 가리기", "bolt"), ("peek", "잠깐 보기", "eye"),
             ("keys", "단축키", "keyboard"), ("advanced", "고급", "wrench"), ("about", "정보", "info"))
    FILTER = "창가리기 설정 (*.json)"

    def __init__(self, core, main):
        super().__init__()
        self.core, self.cfg, self.main = core, core.cfg, main
        self.setWindowTitle("설정")
        self.setWindowIcon(make_icon(True))
        self.sw = {}                    # 켬/끔 설정: cfg 키 -> 스위치
        self.keys = []
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        nav = NavPane()
        nl = QVBoxLayout(nav)
        nl.setContentsMargins(px(10), px(14), px(11), px(12))
        nl.setSpacing(px(3))
        root.addWidget(nav)
        right = QVBoxLayout()
        right.setContentsMargins(px(20), px(16), px(8), 0)
        right.setSpacing(px(12))
        root.addLayout(right, 1)
        self.head = label("", "title")
        self.head.setContentsMargins(px(4), 0, 0, 0)
        right.addWidget(self.head)
        self.stack = QStackedWidget()
        right.addWidget(self.stack, 1)
        self.nav, self._names = {}, {}
        for i, (key, name, icon) in enumerate(self.PAGES):
            b = NavButton(icon, name)
            b.clicked.connect(lambda _=False, k=key: self.show_page(k))
            nl.addWidget(b)
            self.nav[key], self._names[key] = b, name
            page = Page()
            self.stack.addWidget(page)
            getattr(self, "_" + key)(page)
        nl.addStretch(1)
        nav.setFixedWidth(max(px(150), nav.sizeHint().width()))
        self.toast = ToastBar(self, core.undo, lambda: self.height() - px(14))
        QShortcut(QKeySequence.Undo, self, activated=core.undo)
        QShortcut(QKeySequence(Qt.Key_Escape), self, activated=self.close)
        core.changed.connect(self.refresh)
        core.undo_changed.connect(self._undo_changed)
        self.show_page("general")
        body = max(self.stack.widget(i).widget().minimumSizeHint().width() for i in range(self.stack.count()))
        self.setMinimumWidth(min(nav.width() + max(px(400), body + px(44)),
                                 int(screen_at_cursor().availableGeometry().width() * 0.9)))
        self.setMinimumHeight(px(340))
        self.fit_to(px(720), px(760), main)
        self.watch_screens()

    # ---- 창
    def show_page(self, key):
        i = [p[0] for p in self.PAGES].index(key)
        self.stack.setCurrentIndex(i)
        self.nav[key].setChecked(True)
        self.head.setText(self._names[key])

    def event(self, ev):
        if ev.type() == QEvent.WindowActivate:
            self.main._front = self
        return super().event(ev)

    def showEvent(self, ev):
        self.refresh(True)
        super().showEvent(ev)

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        if self.toast.isVisible():
            self.toast.place()

    def _undo_changed(self):
        if not self.core.can_undo() and self.toast.undo.isVisible():
            self.toast.hide()
        QTimer.singleShot(0, self, self._windows_state)     # 설정 초기화·그 되돌리기는 자동 실행도 바꾼다

    # ---- 쪽 만들기
    def _switch(self, key):
        s = self.sw[key] = Switch(small=True)
        s.toggled.connect(lambda v: self.core.set_option(key, v))
        return s

    def _general(self, p):
        core = self.core
        b = p.box("가릴 화면")
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(px(14), px(14), px(14), px(12))
        v.setSpacing(px(10))
        cards = QHBoxLayout()
        cards.setSpacing(px(10))
        self.scopes = {}
        grp = QButtonGroup(self)
        for key, name, _d in SCOPES:
            if key == "share" and not core.capture_only_available():
                continue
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
        b.add(Row("제목 표시줄도 가리기", self._switch("cover_titlebar")))
        b.add(Row("가려도 클릭 가능", self._switch("click_through"), note="새로 추가하는 것부터 적용돼요.",
                  help="가린 채로 아래 창을 클릭할 수 있어요.\n이미 추가한 것은 메인 화면의 목록에서 하나씩 바꾸세요."))
        b.add(Row("페이드 효과", self._switch("fade"), note="가림을 풀 때 서서히 사라져요."))
        b.add(Row("가린 곳에 테두리 표시", self._switch("share_border"), note="내 화면에만 보여요."))
        b.add(Row("빼거나 삭제할 때 확인하기", self._switch("confirm_remove")))
        b = p.box("시작")
        self.sw_auto = Switch(small=True)
        self.sw_auto.toggled.connect(self._set_autostart)
        b.add(Row("Windows 시작 시 자동 실행", self.sw_auto))
        self.sw_menu = Switch(small=True)
        self.sw_menu.toggled.connect(self._set_start_menu)
        b.add(Row("시작 메뉴에 추가", self.sw_menu))
        b.add(Row("간단 설정", button("열기", on_click=lambda: self.main.open_wizard()),
                  note="언제 가릴지 고르면 알맞게 설정해 드려요."))

    def _auto(self, p):
        core = self.core
        b = p.box("방송·회의")
        self.r_share = b.add(Row("방송·회의 중 자동 가리기", self._switch("share_auto"),
                                 help="방송 프로그램이 켜져 있거나 통화·회의를 하는 동안 목록에 있는 것을 모두 가리고, "
                                      "끝나면 원래대로 돌려놔요."))
        self.r_apps = b.add(Row("방송·회의 프로그램", button("편집…", on_click=self._edit_share_apps), sub=True))
        b = p.box("알림")
        b.add(Row("Windows 알림 가리기", self._switch("notify_cover"), note="알림이 뜨는 화면 오른쪽 아래를 가려요."))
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
        b.add(Row("자리 비움 시 가리기", self.sw_idle, note="마우스·키보드를 쓰지 않으면 가린 곳을 단색으로 바꿔요."))
        self.r_idle = b.add(Row("자리 비움으로 볼 시간", self.idle_n, self.idle_unit, sub=True))
        b.add(Row("화면 잠금 후에도 계속 가리기", self._switch("idle_after_lock"),
                  note="잠금을 풀어도 [가림 풀기]를 누를 때까지 단색으로 가려요."))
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

    def _peek(self, p):
        self.peek_note = p.add(label("", "note", wrap=True))        # 공유 화면에서는 어떻게 되는지
        self.peek_note.setContentsMargins(px(4), 0, px(4), px(3))
        b = p.box()
        self.keys.append(b.add(HotkeyRow(self.core, "reveal_key")))
        b.add(Row("현재 창만 보기", self._switch("reveal_when_active"), note="다른 창으로 옮겨 가면 다시 가려요."))
        self.r_type = b.add(Row("입력 중에는 보기", self._switch("reveal_typing")))
        self.typing = QDoubleSpinBox()
        self.typing.setRange(0.3, 10.0)
        self.typing.setSingleStep(0.1)
        self.typing.setDecimals(1)
        self.typing.setSuffix("초")
        self.typing.valueChanged.connect(lambda v: self.core.set_value("reveal_typing_sec", round(float(v), 1)))
        self.r_typing = b.add(Row("입력을 멈춘 뒤 다시 가리기까지", self.typing, sub=True))
        b = p.box()
        b.add(Row("마우스 주변만 보기", self._switch("spot_mouse"), note="글자를 입력하는 곳 주변도 보여요."))
        self.spot = {}
        self.spot_rows = []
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

    def _keys(self, p):
        b = p.box()
        for key, note in (("hotkey", ""), ("window_hotkey", "한 번 더 누르면 풀려요."),
                          ("panic_hotkey", "모든 모니터를 바로 가려요. 한 번 더 누르면 풀려요."), ("reveal_key", "")):
            self.keys.append(b.add(HotkeyRow(self.core, key, note)))

    def _advanced(self, p):
        core = self.core
        b = p.box()
        b.add(Row("하드웨어 가속 (GPU)", self._switch("use_gpu"), note="더 부드럽게 보여요. 화면이 이상하게 나오면 끄세요."))
        self.r_remote = b.add(Row(
            "원격 접속 호환 모드", self._switch("remote_view"),
            note="구글 원격 데스크톱, RustDesk, TeamViewer에서 가림이 안 보이면 켜세요.",
            help="구글(Chrome) 원격 데스크톱, RustDesk, Windows 원격 데스크톱은 접속하면 자동으로 적용돼요.\n"
                 "TeamViewer, AnyDesk는 직접 켜야 해요.\n"
                 "켜 두면 가린 곳의 테두리와 ‘잠깐 보기’로 연 내용이 캡처·녹화·화면 공유에도 보여요."))
        self.r_hide = b.add(Row("캡처·녹화·화면 공유에서 창가리기 창 숨기기", self._switch("hide_own_windows")))
        b.add(Row("창 추가 목록에 창가리기 창도 표시", self._switch("pick_own_windows")))
        self.title_mode = QComboBox()
        for key, text in (("off", "그대로"), ("clear", "지우기"), ("custom", "바꾸기")):
            self.title_mode.addItem(text, key)
        self.title_mode.setAccessibleName("작업 표시줄 제목")
        self.title_mode.activated.connect(lambda i: core.set_value("title_mask", self.title_mode.itemData(i)))
        r = b.add(Row("작업 표시줄 제목", self.title_mode, note="가린 창의 제목을 작업 표시줄과 Alt+Tab에서 지우거나 바꿔요."))
        self.title_text = QLineEdit()
        self.title_text.setPlaceholderText("바꿀 제목")
        self.title_text.setMaxLength(100)
        self.title_text.textEdited.connect(lambda t: core.set_value("title_text", t))
        r.add_below(self.title_text)
        if is_admin():
            b.add(Row("관리자 권한", label("관리자 권한으로 실행 중", "note")))
        else:
            b.add(Row("관리자 권한으로 다시 시작", button("다시 시작", on_click=self.main.relaunch_admin),
                      note="관리자 권한으로 실행한 프로그램이 제대로 가려지지 않을 때 필요해요."))
        b = p.box()
        b.add(Row("설정 파일", button("내보내기…", on_click=self._export), button("가져오기…", on_click=self._import),
                  help="프리셋에 저장된 창 제목도 파일에 들어가요."))
        b.add(Row("설정 초기화", button("초기화", on_click=lambda: core.reset_settings(self))))
        b.add(Row("실험실", button("열기", on_click=self.main.open_lab), note="아직 시험 중인 기능이에요."))

    def _about(self, p):
        b = p.box()
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(px(16), px(16), px(16), px(16))
        h.setSpacing(px(14))
        pic = QLabel()
        pic.setPixmap(icon_pixmap(make_icon(True), px(48), self.devicePixelRatioF()))
        h.addWidget(pic)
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
        p.box().add(Row("오픈 소스 라이선스", button("보기", on_click=self._licenses)))

    def _licenses(self):
        try:
            os.startfile(asset_path("licenses/THIRD_PARTY_NOTICES.txt"))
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

        auto = cfg["share_auto"]
        self.r_share.set_note(("지금 방송·회의 중이에요: " + core.sharing_name()) if auto and core.sharing else "")
        apps = []
        for e in core.share_apps():
            if exe_name(e) not in apps:
                apps.append(exe_name(e))
        self.r_apps.set_note(", ".join(apps[:3]) + (" 외 %d개" % (len(apps) - 3) if len(apps) > 3 else ""))
        self.r_apps.setEnabled(auto)
        self.r_notify.setEnabled(auto and cfg["notify_cover"])
        self.r_notify.set_note("" if auto else "‘방송·회의 중 자동 가리기’를 켜면 쓸 수 있어요.")
        self._sync_idle()
        self.app_chips.set_items([(exe_name(e), e) for e in cfg["auto_apps"]])
        self.kw_chips.set_items([(k, k) for k in cfg["title_keywords"]])

        for r in self.keys:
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
        text = ("‘공유 화면만’ 가리는 창은 이미 그대로 보여요." if scope == "share" else
                "나에게만 보여요. 캡처·녹화·화면 공유에서는 계속 가려져요." if core.peek_private() else
                "" if not core.remote_now() else
                ("‘원격 접속 호환 모드’가 켜져 있어서" if cfg["remote_view"] else "원격 접속 중에는")
                + " 캡처·녹화·화면 공유에도 보여요.")
        self.peek_note.setText(text)
        self.peek_note.setVisible(bool(text))
        for r in self.spot_rows:
            r.setEnabled(cfg["spot_mouse"])

        hidden = cfg["hide_own_windows"] and core.remote_now()
        self.r_hide.set_note("원격으로 접속한 화면에서도 안 보여요." if hidden else "", warn=True)
        self._combo(self.title_mode, cfg["title_mask"])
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

    def _idle_range(self):
        lo, hi = (1, 60) if self.idle_unit.currentData() == 60 else (5, 59)
        set_quietly(self.idle_n, lambda r: self.idle_n.setRange(*r), (lo, hi))

    # ---- 바꾸기
    def _set_scope(self, key):
        if key != self.core.scope() and (key != "share" or confirm_capture_only(self, self.core)):
            self.core.set_scope(key)
        self.refresh()

    def _idle_edited(self, *_):
        self._idle_range()
        self._idle_last = self.idle_n.value() * int(self.idle_unit.currentData())
        if self.sw_idle.isChecked():
            self.core.set_value("idle_cover_sec", self._idle_last)

    def _edit_share_apps(self):
        ShareAppsDialog(self.core, self).exec()

    def _add_auto_app(self):
        d = ProgramPickerDialog(self, title="항상 가릴 프로그램 추가", exclude=self.cfg["auto_apps"], typed=True)
        if d.exec() and d.chosen_exes:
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

    def _export(self):
        name = "창가리기 설정 %s.json" % time.strftime("%Y-%m-%d")
        path, _ = QFileDialog.getSaveFileName(self, "설정 내보내기", os.path.join(self._docs(), name), self.FILTER)
        if not path:
            return
        if self.core.export_settings(path):
            self.toast.show_text("‘%s’ 파일로 저장했어요" % os.path.basename(path))
        else:
            tell(self, "파일을 저장하지 못했어요.", "다른 폴더에 저장해 보세요.", QMessageBox.Warning)

    def _import(self):
        path, _ = QFileDialog.getOpenFileName(self, "설정 가져오기", self._docs(), self.FILTER)
        if path:
            self.core.import_settings(path, self)
