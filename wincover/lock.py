# -*- coding: utf-8 -*-
"""비밀번호: 창가리기를 열거나 종료할 때 묻는다. 설정 파일에는 되돌릴 수 없게 바꾼 것만 적는다."""
import ctypes
import hmac
import os

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLineEdit, QVBoxLayout

from . import APP_NAME, disguise
from .controls import button, label, run
from .theme import px

ROUNDS = 300000
_open = None            # 지금 묻고 있는 창


def _derive(text, salt, rounds):
    """PBKDF2-SHA256. Windows 의 것을 쓴다(배포판에는 OpenSSL 을 넣지 않는다)."""
    dll, h, out, raw = ctypes.WinDLL("bcrypt"), ctypes.c_void_p(), ctypes.create_string_buffer(32), text.encode("utf-8")
    if dll.BCryptOpenAlgorithmProvider(ctypes.byref(h), ctypes.c_wchar_p("SHA256"), None, 8):       # HMAC
        raise OSError("bcrypt")
    try:
        if dll.BCryptDeriveKeyPBKDF2(h, raw, len(raw), salt, len(salt), ctypes.c_ulonglong(rounds), out, 32, 0):
            raise OSError("bcrypt")
        return out.raw
    finally:
        dll.BCryptCloseAlgorithmProvider(h, 0)


def make(text):
    salt = os.urandom(16)
    return "%d$%s$%s" % (ROUNDS, salt.hex(), _derive(text, salt, ROUNDS).hex())


def fits(text, stored):
    try:
        rounds, salt, want = stored.split("$")
        return hmac.compare_digest(_derive(text, bytes.fromhex(salt), int(rounds)).hex(), want)
    except (ValueError, OSError):
        return False


def _field(name):
    e = QLineEdit()
    e.setEchoMode(QLineEdit.Password)
    e.setMaxLength(100)
    e.setMinimumWidth(px(300))
    e.setAccessibleName(name)
    return e


class PasswordDialog(QDialog):
    """stored 를 주면 맞는지 묻고, 주지 않으면 새로 정한다."""

    def __init__(self, title, info, yes, stored="", parent=None, danger=False):
        super().__init__(parent)
        self.stored = stored
        self.setWindowTitle(title)
        self.setWindowFlag(Qt.WindowStaysOnTopHint, True)       # 가림막 위에도 보이게
        lay = QVBoxLayout(self)
        lay.setContentsMargins(px(20), px(18), px(20), px(16))
        lay.setSpacing(px(8))
        if info:
            lay.addWidget(label(info, "note", wrap=True))
        lay.addWidget(label("비밀번호" if stored else "새 비밀번호"))
        self.first = _field("비밀번호")
        lay.addWidget(self.first)
        self.again = None
        if not stored:
            lay.addWidget(label("비밀번호 확인"))
            self.again = _field("비밀번호 확인")
            lay.addWidget(self.again)
        self.warn = label(" ", "warn")          # 글이 나와도 창 크기가 그대로이게
        lay.addWidget(self.warn)
        row = QHBoxLayout()
        row.addStretch(1)
        self.ok = button(yes, "danger" if danger else "primary", on_click=self._try)
        self.ok.setDefault(True)
        row.addWidget(self.ok)
        row.addWidget(button("취소", on_click=self.reject))
        lay.addLayout(row)
        for e in (self.first, self.again):
            if e is not None:
                e.textChanged.connect(self._typed)
        self._typed()
        self.first.setFocus()

    def _typed(self):
        self.warn.setText(" ")
        self.ok.setEnabled(bool(self.first.text() and (self.again is None or self.again.text())))

    def _try(self):
        if self.again is not None:
            if self.first.text() == self.again.text():
                self.accept()
                return
            self.warn.setText("비밀번호가 일치하지 않아요")
            self.again.selectAll()
            self.again.setFocus()
        elif fits(self.first.text(), self.stored):
            self.accept()
        else:
            self.first.clear()
            self.warn.setText("비밀번호가 맞지 않아요")
            self.first.setFocus()
            self.ok.setEnabled(False)


def _run(d):
    global _open
    if _open is not None:           # 이미 묻는 중이다
        _open.raise_()
        _open.activateWindow()
        return False
    _open = d
    try:
        QTimer.singleShot(0, d, lambda: (d.raise_(), d.activateWindow()))
        return bool(run(d))
    finally:
        _open = None


def _name():
    return "비밀번호" if disguise.hidden() else APP_NAME


def ask(stored, parent=None, title="", info="", yes="확인", danger=False):
    """비밀번호를 묻는다. 맞게 넣었으면 True."""
    return _run(PasswordDialog(title or _name(), info, yes, stored, parent, danger))


def choose(parent=None):
    """새 비밀번호를 정한다. 저장할 글, 취소하면 빈 글."""
    d = PasswordDialog("비밀번호 설정", "잊어버리면 찾을 수 없으니 꼭 기억해 두세요.", "설정", "", parent)
    return make(d.first.text()) if _run(d) else ""
