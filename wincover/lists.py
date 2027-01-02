# -*- coding: utf-8 -*-
"""목록 탭: 가릴 것들의 조합을 여러 벌 두고 바꿔 쓴다. 맨 윗줄의 탭과, 탭을 추가하거나 고치는 창."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QCheckBox, QDialog, QHBoxLayout, QLineEdit, QMenu, QTabBar, QVBoxLayout, QWidget

from . import config
from .controls import button, icon_button, label, run
from .theme import px


class _Bar(QTabBar):
    def minimumSizeHint(self):
        """Qt 는 넘기는 버튼 자리를 늘 남겨서, 탭이 하나면 옆이 빈다."""
        s = super().minimumSizeHint()
        s.setWidth(min(s.width(), self.sizeHint().width()))
        return s


class ListTabs(QWidget):
    """맨 윗줄의 탭들과 [+]. 오른쪽 클릭으로 고치고, 끌어서 순서를 바꾼다."""
    adding = Signal()
    editing = Signal(int)
    copying = Signal(int)
    deleting = Signal(int)

    def __init__(self, core):
        super().__init__()
        self.core, self._sig, self._quiet = core, None, False
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(px(2))
        self.bar = _Bar()
        self.bar.setObjectName("lists")
        self.bar.setMovable(True)
        self.bar.setExpanding(False)
        self.bar.setDrawBase(False)
        self.bar.setUsesScrollButtons(True)
        self.bar.setElideMode(Qt.ElideNone)         # 많으면 줄이지 말고 넘겨 본다. 긴 이름만 refresh 가 줄인다
        self.bar.setAccessibleName("목록")
        self.bar.setContextMenuPolicy(Qt.CustomContextMenu)
        self.bar.customContextMenuRequested.connect(self._menu)
        self.bar.currentChanged.connect(self._picked)
        self.bar.tabMoved.connect(lambda *_: core.move_lists(self.ids()))
        self.bar.tabBarDoubleClicked.connect(lambda i: i >= 0 and self.editing.emit(self.bar.tabData(i)))
        lay.addWidget(self.bar, 0, Qt.AlignVCenter)
        self.btn_add = icon_button("add", "목록 추가", self.adding.emit)
        lay.addWidget(self.btn_add, 0, Qt.AlignVCenter)
        lay.addStretch(1)
        self.refresh()

    def ids(self):
        return [self.bar.tabData(i) for i in range(self.bar.count())]

    def _picked(self, i):
        if not self._quiet and i >= 0 and self.bar.tabData(i) is not None:
            self.core.switch_list(self.bar.tabData(i))

    def refresh(self):
        """탭들을 지금의 목록에 맞춘다(신호 없이)."""
        lists, now = self.core.lists(), self.core.list_shown()
        sig = [(p["id"], p["name"], self.core.hotkey_value("list:%d" % p["id"])) for p in lists]
        self._quiet = True
        try:
            if sig != self._sig:
                self._sig = sig
                while self.bar.count() > len(sig):
                    self.bar.removeTab(self.bar.count() - 1)
                while self.bar.count() < len(sig):
                    self.bar.addTab("")
                for i, (n, name, hk) in enumerate(sig):
                    self.bar.setTabData(i, n)
                    self.bar.setTabText(i, self.bar.fontMetrics().elidedText(name, Qt.ElideRight, px(130)).replace("&", "&&"))
                    self.bar.setTabToolTip(i, name + (" (%s)" % hk if hk else ""))
            at = next((i for i, x in enumerate(sig) if x[0] == now), 0)
            if self.bar.currentIndex() != at:
                self.bar.setCurrentIndex(at)
        finally:
            self._quiet = False
        self.btn_add.setEnabled(len(sig) < config.LISTS_MAX)

    def rescaled(self):
        self._sig = None
        self.refresh()

    def menu_for(self, n):
        m = QMenu(self)
        m.addAction("이름·단축키 바꾸기…").triggered.connect(lambda: self.editing.emit(n))
        m.addAction("복제").triggered.connect(lambda: self.copying.emit(n))
        a = m.addAction("삭제…")
        a.setEnabled(self.bar.count() > 1)
        a.triggered.connect(lambda: self.deleting.emit(n))
        return m

    def _menu(self, pos):
        i = self.bar.tabAt(pos)
        if i >= 0:
            m = self.menu_for(self.bar.tabData(i))
            m.setAttribute(Qt.WA_DeleteOnClose)
            m.popup(self.bar.mapToGlobal(pos))


class ListDialog(QDialog):
    """목록을 추가하거나(n = None) 이름과 단축키를 바꾸는 창."""

    def __init__(self, core, n=None, parent=None):
        super().__init__(parent)
        from .settings_window import HotkeyRow
        self.core, self.n = core, n
        self.setWindowTitle("목록 추가" if n is None else "목록 설정")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(px(20), px(18), px(20), px(16))
        lay.setSpacing(px(8))
        lay.addWidget(label("이름"))
        self.name = QLineEdit(core.free_name() if n is None else core.list_name(n))
        self.name.setMaxLength(config.LIST_NAME_MAX)
        self.name.setMinimumWidth(px(400))
        self.name.selectAll()
        lay.addWidget(self.name)
        key = "list:%d" % (n or 0)
        self.key = HotkeyRow(core, key, "누르면 이 목록으로 바뀌어요.", held=core.hotkey_value(key), title="전환 단축키")
        self.key.v.setContentsMargins(0, px(9), 0, px(9))
        self.key.refresh()
        lay.addWidget(self.key)
        self.copy = QCheckBox("지금 목록을 복사해서 시작하기")
        self.copy.setChecked(True)
        self.note = label("빈 목록으로 시작하면 지금 가리거나 숨긴 것이 모두 풀려요.", "note", wrap=True)
        if n is None and core.has_targets():
            lay.addWidget(self.copy)
            lay.addWidget(self.note)
        row = QHBoxLayout()
        row.addStretch(1)
        self.ok = button("추가" if n is None else "확인", "primary", on_click=self.accept)
        self.ok.setDefault(True)
        row.addWidget(self.ok)
        row.addWidget(button("취소", on_click=self.reject))
        lay.addSpacing(px(6))
        lay.addLayout(row)
        self.name.textChanged.connect(lambda t: self.ok.setEnabled(bool(t.strip())))
        self.name.setFocus()

    def done(self, r):
        self.key.release()
        super().done(r)

    @staticmethod
    def add(core, parent):
        d = ListDialog(core, None, parent)
        if run(d):
            core.add_list(d.name.text(), d.key.value(), d.copy.isChecked())

    @staticmethod
    def edit(core, n, parent):
        d = ListDialog(core, n, parent)
        if run(d):
            core.edit_list(n, d.name.text(), d.key.value())


def fill_menu(menu, core):
    """트레이 메뉴에 목록들을 넣는다. 지금 것에는 표시가 붙는다. 하나뿐이면 넣지 않는다."""
    lists = core.lists()
    if len(lists) < 2:
        return
    m = menu if len(lists) <= 8 else menu.addMenu("목록")
    m.addSection("목록") if m is menu else None
    for p in lists:
        hk = core.hotkey_value("list:%d" % p["id"])
        a = m.addAction(p["name"].replace("&", "&&") + ("\t" + hk if hk else ""))
        a.setCheckable(True)
        a.setChecked(p["id"] == core.list_shown())
        a.triggered.connect(lambda _=False, n=p["id"]: core.switch_list(n))
    menu.addSeparator()
