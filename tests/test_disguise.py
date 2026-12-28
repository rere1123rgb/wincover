# -*- coding: utf-8 -*-
"""창가리기 자신의 이름과 아이콘을 지우거나 바꾸기: 모든 창, 트레이, 아이콘 파일, 설정 창, 시작 메뉴."""
import copy
import ctypes
import json
import os
import runpy
import shutil
import struct
import sys
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import sandbox  # noqa: E402,F401
from PySide6.QtCore import QSize                                    # noqa: E402
from PySide6.QtGui import QColor, QImage                            # noqa: E402
from PySide6.QtWidgets import (QApplication, QColorDialog, QDialog, QFileDialog, QMessageBox, QSystemTrayIcon,  # noqa: E402
                               QWidget)

from wincover import config, disguise, engine as eng, gui, iconset, ownicons, shell, theme, widgets, win      # noqa: E402
from wincover.lab import CalibDialog                                # noqa: E402
from wincover.preview import PreviewWindow                          # noqa: E402
from wincover.settings_window import ShareAppsDialog                # noqa: E402
from wincover.wizard import Wizard                                  # noqa: E402
from test_undo import FakeEngine, panel, window                     # noqa: E402

app = QApplication.instance() or QApplication([])
TELL = ("창가리기", "WinCover", "가림", "가릴", "가리기", "공유", "위장", "영역", "방송", "거리", "메모장")
SHELL32 = os.path.join(os.environ["SystemRoot"], "System32", "shell32.dll")
HIDE = (dict(own_name="custom", own_name_text=" 회의록 ", own_icon="doc"),
        dict(own_name="custom", own_name_text="", own_icon="calc"),
        dict(own_name="custom", own_name_text="", own_icon="none"),
        dict(own_name="clear", own_name_text="회의록", own_icon="none"),
        dict(own_name="clear", own_name_text="", own_icon="window"))
NAMES = ("회의록", "계산기", "", "", "")


def shown(w):
    """Windows 가 받는 제목: Qt 가 표시 이름을 붙이는 규칙 그대로(진짜 창으로는 dev/look/names.py 가 본다)."""
    t, name = w.windowHandle().title(), app.applicationDisplayName()
    return t if t.endswith(name) else (t + " - " if t else "") + name


def picture(ic, n=32):
    return ic.pixmap(QSize(n, n), 1.0).toImage().convertToFormat(QImage.Format_ARGB32)


def differs(a, b):
    """두 그림이 가장 많이 다른 곳의 차이(투명한 만큼 옅은 색으로). 아이콘 파일을 거치면 1~2쯤 달라진다."""
    a, b = (im.convertToFormat(QImage.Format_ARGB32_Premultiplied) for im in (a, b))
    return max(abs(x - y) for x, y in zip(bytes(a.constBits()), bytes(b.constBits()))) if a.size() == b.size() else 255


def colours(im):
    """보이는 화소들의 (빛깔의 세기, 불투명도)."""
    cs = [im.pixelColor(x, y) for x in range(im.width()) for y in range(im.height())]
    return [(max(c.red(), c.green(), c.blue()) - min(c.red(), c.green(), c.blue()), c.alpha()) for c in cs if c.alpha() > 40]


class Case(unittest.TestCase):
    def setUp(self):
        self.said = []
        for p in (mock.patch.object(config, "save"), mock.patch.object(eng, "list_windows", lambda: []),
                  mock.patch.object(widgets, "running_programs", lambda: []),
                  mock.patch.object(shell, "autostart_enabled", lambda: False),
                  mock.patch.object(gui.Core, "check_async", lambda *a, **k: None),
                  mock.patch.object(gui, "PreviewWindow", lambda mons, remote: PreviewWindow(
                      mons, lambda _rect, w, h: QImage(w, h, QImage.Format_RGB32), None, remote))):
            p.start()
            self.addCleanup(p.stop)
        self.eng = FakeEngine()
        self.eng.rows = {1: window(1, "메모장  [notepad]"), 2: panel(2, "영역 1", (0, 0, 300, 200), {"cover_mode": "solid"})}
        self.core = gui.Core(copy.deepcopy(config.DEFAULTS), self.eng, updater=mock.Mock())
        self.cfg = self.core.cfg
        self.main = gui.MainWindow(self.core)
        self.addCleanup(self.close)
        shutil.rmtree(disguise.FOLDER, True)
        disguise._saved.clear()

    def close(self):
        for w in app.topLevelWidgets():
            if w.isVisible():
                w.close()
        disguise.setup(dict(config.DEFAULTS))

    def set(self, **kw):
        for k, v in kw.items():
            self.core.set_value(k, v)

    def settings(self):
        self.main.show_settings("general")
        return self.main._settings


class WindowsTest(Case):
    def windows(self):
        """우리 프로그램의 모든 창."""
        m, core = self.main, self.core
        m.show()
        m.show_settings("general")
        out = [m, m._settings]
        for w in (m.open_effect(), m.open_presets(), m.open_picker(), m.open_lab(), m.open_preview(), m.open_update(None)):
            out.append(w)
        m.open_style(1)
        out.append(m._style_dlgs[core.target(1)["uid"]])
        out += [Wizard(core, None, first_run=True), widgets.RegionDialog(core, m), widgets.DecoyPickerDialog({}, m),
                ShareAppsDialog(core, m), widgets.ProgramPickerDialog(m, title="항상 가릴 프로그램 추가"), CalibDialog(core, m),
                gui.TargetApplyDialog(core, core.targets(), m), QColorDialog(m)]
        for w in out:
            w.show()
        self.assertEqual(len({type(w) for w in out}), len(out) - 1)         # 가림 효과 창과 한 대상의 설정 창은 같은 것
        return out

    def boxes(self):
        """확인 창·알림 창·이름을 적는 창: [(본래 제목, 보이는 제목, 아이콘)]."""
        seen = []

        def run(d):
            d.show()
            seen.append((d.windowTitle(), shown(d), d.windowHandle().icon()))
            d.close()
        m = self.main
        with mock.patch.object(QMessageBox, "exec", run), mock.patch.object(QDialog, "exec", run):
            gui.tell(m, "글")
            for title in ("종료", "삭제", "목록에서 빼기", "가릴 화면 바꾸기"):
                gui.ask(m, title, "글", "", "예")
            gui.ask_text(m, "이름 바꾸기", "이름")
        return seen

    def test_every_window_in_every_mode(self):
        """켜 둔 채로 바꿔도, 그 뒤에 떠도 이름과 아이콘이 맞다."""
        ws = self.windows()
        before = [shown(w) for w in ws]
        self.assertEqual(before[:2], ["창가리기", "설정 - 창가리기"])
        self.assertTrue(all(t.endswith("창가리기") for t in before))
        own = picture(ownicons.make_icon(True))
        for w in ws:
            self.assertEqual(picture(w.windowHandle().icon()), own)
        for kw, name in zip(HIDE, NAMES):
            self.set(**kw)
            now = [(w.windowTitle(), shown(w)) for w in ws]
            pic = picture(ownicons.to_icon(ownicons.pictures(kw["own_icon"])))
            for title, t, ic in self.boxes():
                now.append((title, t))
                self.assertEqual(picture(ic), pic, title)
            for title, t in now:
                plain = title in ("설정", "프리셋 관리", "실험실", "업데이트", "간단 설정", "종료", "삭제", "목록에서 빼기", "이름 바꾸기")
                self.assertEqual(t.strip(), " - ".join(x for x in (title if plain else "", name) if x), title)
                self.assertFalse([x for x in TELL if x in t], (title, t))
            for w in ws:
                self.assertEqual(picture(w.windowHandle().icon()), pic, type(w).__name__)
        self.set(own_name="off", own_icon="app")
        self.assertEqual([shown(w) for w in ws], before)
        for w in ws:
            self.assertEqual(picture(w.windowHandle().icon()), own)

    def test_only_the_name_changes(self):
        """아이콘은 그대로 두고 이름만 바꿔도 떠 있는 창에 모두 다시 적는다(같은 제목이라도)."""
        ws = self.windows()
        self.set(own_name="custom", own_icon="doc")
        written = []
        with mock.patch.object(disguise, "dress", lambda w, again=False, real=disguise.dress: (written.append((w, again)), real(w, again))):
            self.set(own_name_text="회의록")
        self.assertLessEqual({(w, True) for w in ws}, set(written))
        self.assertEqual({shown(w) for w in ws if w.windowTitle() in ("가림 효과", "공유 화면 미리보기", "창가리기")}, {"회의록"})

    def test_windows_opened_later(self):
        self.set(own_name="custom", own_name_text="회의록", own_icon="folder")
        pic = picture(disguise.icon("folder"))
        for title, want in (("공유 화면 미리보기", "회의록"), ("앞으로 생길 창", "회의록"), ("설정", "설정 - 회의록"),
                            ("프리셋 저장", "프리셋 저장 - 회의록"), ("‘메모장’ 설정", "회의록"), ("", "회의록")):
            for kind in (QWidget, QDialog):
                w = kind(self.main) if kind is QDialog else kind()
                w.setWindowTitle(title)
                w.show()
                self.assertEqual((shown(w), w.windowTitle()), (want, title))
                self.assertEqual(picture(w.windowHandle().icon()), pic)
                w.close()

    def test_title_changed_while_hidden(self):
        """감춘 동안 바뀐 제목도 보이지 않고, 그대로로 돌리면 새 제목이 나온다."""
        w = QWidget()
        w.setWindowTitle("영역 1")
        w.show()
        self.assertEqual(shown(w), "영역 1 - 창가리기")
        self.set(own_name="custom", own_name_text="회의록")
        w.setWindowTitle("영역 2")
        self.assertEqual(shown(w), "회의록")
        w.hide()
        self.set(own_name="off")
        w.show()
        self.assertEqual(shown(w), "영역 2 - 창가리기")
        w.close()

    def test_settings_changed_all_at_once(self):
        self.main.show()
        self.set(own_name="custom", own_name_text="회의록", own_icon="memo")
        with mock.patch.object(gui, "ask", lambda *a, **k: (True, [on for _t, on in a[5]])):
            self.assertTrue(self.core.reset_settings())
            self.assertEqual(shown(self.main), "창가리기")
            self.assertEqual(picture(self.main.windowHandle().icon()), picture(ownicons.make_icon(True)))
            self.core.undo()
            self.assertEqual((shown(self.main), self.cfg["own_icon"]), ("회의록", "memo"))

    def test_look(self):
        """알림처럼 이름과 아이콘을 따로 그리는 곳이 쓰는 값."""
        self.assertEqual(disguise.look()[0], "창가리기")
        for kw, name in zip(HIDE, NAMES):
            self.set(**kw)
            n, ic = disguise.look()
            want = picture(disguise.icon(kw["own_icon"]))
            self.assertEqual((n, ic.isNull()), (name, kw["own_icon"] == "none"))
            self.assertTrue(ic.isNull() or picture(ic) == want)
            self.assertEqual(picture(self.main.windowIcon()), want)         # 창에는 투명한 것이라도 있어야 exe 의 아이콘이 안 나온다
            self.assertTrue(disguise.label())
            self.assertNotIn("창가리기", disguise.label())

    def test_engine_is_told(self):
        self.eng.posts.clear()
        self.set(own_name="clear")
        self.assertIn(("own_name",), self.eng.posts)

    def test_title_the_engine_gives_back(self):
        """우리 창을 가리는 동안 이름을 감췄으면 가림을 풀 때 본래 이름이 되살아나지 않는다."""
        titles = {1: "창가리기", 2: "창가리기 소개 - 브라우저", 3: None}
        for mode, want in (("off", "창가리기"), ("clear", " ")):
            e = mock.Mock(cfg={"own_name": mode}, tid=0, overlays={i: mock.Mock(target=i, orig_title=t) for i, t in titles.items()})
            with mock.patch.multiple(eng, user32=mock.Mock(), window_text=lambda h: " ",
                                     window_pid=lambda h: eng.MY_PID + (h == 2)):
                eng.Engine._name_windows(e)
            self.assertEqual([o.orig_title for o in e.overlays.values()], [want, titles[2], None])

    def test_quit_question(self):
        asked = []
        with mock.patch.object(gui, "ask", lambda *a, **k: (asked.append(a[2]), (False, False))[1]):
            self.core.ask_quit()
            self.set(own_name="clear")
            self.core.ask_quit()
        self.assertIn("창가리기", asked[0])
        self.assertNotIn("창가리기", asked[1])

    def test_wrong_settings_file(self):
        self.set(own_name="clear")
        with mock.patch.object(gui, "tell") as told:
            self.assertFalse(self.core.import_settings(__file__))
        self.assertNotIn("창가리기", told.call_args[0][1])

    def test_start_failure(self):
        """시작하지 못했을 때의 창. 이름을 감췄으면 여기에도 나오지 않는다."""
        for mode, tells in (("off", True), ("clear", False), ("custom", False)):
            with mock.patch("wincover.app.main", side_effect=RuntimeError), mock.patch.object(config, "log"), \
                    mock.patch.object(config, "load", lambda: dict(config.DEFAULTS, own_name=mode)), \
                    mock.patch.object(ctypes.windll.user32, "MessageBoxW") as box, self.assertRaises(SystemExit) as end:
                runpy.run_path(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "wincover_main.pyw"))
            text, title = box.call_args[0][1:3]
            self.assertEqual((end.exception.code, "창가리기" in text, title), (1, tells, "창가리기" if tells else None))

    def test_our_untitled_windows_can_still_be_covered(self):
        u = mock.Mock()
        u.IsWindowVisible.return_value, u.GetWindow.return_value, u.GetWindowLongPtrW.return_value = 1, 0, 0
        with mock.patch.multiple(eng, user32=u, is_cloaked=lambda h: False, window_text=lambda h: " ",
                                 _own_helper=lambda h: False):
            for pid, own, want in ((eng.MY_PID, True, True), (eng.MY_PID, False, False), (eng.MY_PID + 1, True, False)):
                with mock.patch.multiple(eng, window_pid=lambda h, p=pid: p, INCLUDE_OWN=own):
                    self.assertEqual(eng.is_pickable(5), want)


class TrayTest(Case):
    def tray(self):
        with mock.patch.object(QSystemTrayIcon, "show"):
            return gui.Tray(self.core, self.main)

    def test_tooltip(self):
        t = self.tray()

        def tips():
            out = []
            for on in (True, False):
                for r in self.eng.rows.values():
                    r["enabled"] = on
                self.core.changed.emit()
                out.append(t.tray.toolTip())
            return out
        self.assertEqual(tips(), ["창가리기 - 2개 가리는 중", "창가리기 - 꺼짐"])
        for kw, name in zip(HIDE, NAMES):
            self.set(**kw)
            self.assertEqual(tips(), [name + " · 2" if name else "2", name])
        with mock.patch.object(type(self.core), "sharing", True, create=True):
            self.assertFalse([x for x in tips() if "방송" in x])

    def test_both_states_in_every_kind(self):
        t = self.tray()
        for kind in iconset.KINDS:
            self.set(own_icon=kind)
            on, off = (picture(disguise.tray_icon(x), 16) for x in (True, False))
            self.assertGreater(differs(on, off), 70, kind)
            self.assertTrue(colours(on) and colours(off), kind)             # 누를 곳은 늘 있다
            self.assertEqual(picture(t.tray.icon(), 16), on, kind)
            if kind != "none":
                self.assertEqual(on, picture(disguise.icon(), 16), kind)
                self.assertLess(max(c for c, _a in colours(off)), 20 if iconset.FAMILY[kind] != "app" else 30, kind)      # 꺼지면 색이 빠진다
                if not iconset.source(kind) and kind not in ("gear_gray", "gear_mac", "app_black", "win_mac"):
                    self.assertGreater(max(c for c, _a in colours(on)), 30, kind)

    def test_menu(self):
        t = self.tray()
        t.rebuild()
        self.assertEqual(t.menu.actions()[0].text(), "창가리기 열기")
        self.set(own_name="custom", own_name_text="회의록")
        t.rebuild()
        self.assertEqual(t.menu.actions()[0].text(), "열기")


class FileTest(Case):
    """고른 파일의 아이콘."""

    def setUp(self):
        super().setUp()
        self.dir = tempfile.mkdtemp(prefix="아이콘 ")
        self.addCleanup(shutil.rmtree, self.dir, True)

    def path(self, name, data=None):
        p = os.path.join(self.dir, name)
        if data is not None:
            with open(p, "wb") as f:
                f.write(data)
        return p

    def image(self, name, w=100, h=100, color="#cc2244"):
        im = QImage(w, h, QImage.Format_ARGB32)
        im.fill(QColor(color))
        self.assertTrue(im.save(self.path(name)))
        return self.path(name)

    def use(self, path):
        f = disguise.take(path)
        self.assertTrue(f, path)
        self.set(own_icon_file=f, own_icon="file")
        return picture(disguise.icon())

    def test_kinds_of_files(self):
        ico = self.path("그림.ico", ownicons.ico([ownicons.picture("gear", n) for n in ownicons.SIZES]))
        self.assertLess(differs(self.use(ico), picture(disguise.icon("gear"))), 4)
        self.assertEqual(self.use(self.image("그림.png")).pixelColor(16, 16), QColor("#cc2244"))
        wide = self.use(self.image("넓은 그림.png", 200, 100))
        self.assertEqual((wide.size(), wide.pixelColor(16, 2).alpha(), wide.pixelColor(16, 16)), (QSize(32, 32), 0, QColor("#cc2244")))
        self.assertGreater(self.use(self.image("사진.jpg")).pixelColor(16, 16).red(), 190)
        dll = self.use(SHELL32)
        self.assertTrue(colours(dll))
        for name, icon, want in (("프로그램.lnk", SHELL32, dll), ("따로 정한 아이콘.lnk", ico, picture(disguise.icon("gear")))):
            win.write_shortcut(self.path(name), os.path.join(os.environ["SystemRoot"], "System32", "cmd.exe"), icon=icon)
            self.assertLess(differs(self.use(self.path(name)), want), 4, name)

    def test_files_without_an_icon(self):
        good = ownicons.ico([ownicons.picture("gear", 32)])
        for p in (self.path("글.ico", "아이콘이 아님".encode("utf-8")), self.path("빈 것.png", b""), self.path("없는 것.ico"), self.dir,
                  self.path("글.txt", b"abc"), self.path("잘린 것.ico", good[:40]), self.path("깨진 것.lnk", b"\x4c\0\0\0" * 9),
                  self.path("프로그램이 아님.exe", b"MZ" + b"\0" * 200), self.path("큰 척.ico", struct.pack("<HHH", 0, 1, 65535))):
            self.assertEqual(disguise.take(p), "", p)
        self.assertFalse(os.path.isdir(disguise.FOLDER) and os.listdir(disguise.FOLDER))

    def test_works_without_the_file(self):
        self.main.show()
        red = self.use(self.image("그림.png"))
        shutil.rmtree(self.dir)
        disguise._icon.cache_clear()
        disguise.apply()
        self.assertEqual(picture(self.main.windowHandle().icon()), red)
        self.assertEqual(disguise.icon_file(), disguise._copy())

    def test_stored_copy_is_gone_or_broken(self):
        """본래 아이콘이 아니라 평범한 것이 대신 나온다."""
        self.use(self.image("그림.png"))
        spare = picture(disguise.icon(disguise.SPARE))
        for broken in (True, False):
            if broken:
                with open(disguise._copy(), "wb") as f:
                    f.write(b"x" * 50)
            else:
                os.remove(disguise._copy())
            disguise._icon.cache_clear()
            self.assertEqual(picture(disguise.icon()), spare)
            self.assertNotEqual(picture(disguise.tray_icon(True)), picture(disguise.tray_icon(False)))
        self.assertTrue(os.path.isfile(disguise.icon_file()))

    def test_icon_file_for_the_taskbar(self):
        self.assertEqual(disguise.icon_file(), "")
        for kind in iconset.KINDS[1:]:
            self.set(own_icon=kind)
            ims = ownicons.load(disguise.icon_file())
            self.assertEqual([im.width() for im in ims], list(ownicons.SIZES), kind)
            self.assertLess(differs(ims[3], picture(disguise.icon())), 4, kind)
            if kind != "none":          # Windows 가 읽어도 같다
                self.assertLess(differs(ownicons.read(disguise.icon_file())[3], picture(disguise.icon())), 4, kind)

    def test_no_room_to_store(self):
        """폴더에 쓸 수 없어도 죽지 않는다."""
        with mock.patch.object(disguise, "FOLDER", self.image("그림.png")):
            self.assertEqual(disguise.take(SHELL32), "")
            self.set(own_icon="memo")
            self.assertEqual(disguise.icon_file(), "")
        self.assertEqual(picture(disguise.icon()), picture(ownicons.to_icon(ownicons.pictures("memo"))))


class ConfigTest(Case):
    def test_choices(self):
        self.assertEqual(set(config.CHOICES["own_icon"]), {"file"} | set(iconset.KINDS))
        self.assertEqual(set(disguise.KEYS), {k for k in config.DEFAULTS if k.startswith("own_")})
        self.assertLessEqual(set(disguise.KEYS), set(config.LOCAL_KEYS))
        self.assertFalse(set(disguise.KEYS) & set(config.PRESET_KEYS))

    def test_values(self):
        for key, v, want in (("own_name", "x", None), ("own_name", 1, None), ("own_name", "clear", "clear"), ("own_icon", "x", None),
                             ("own_icon", "file", "file"), ("own_name_text", 5, None), ("own_name_text", "가\n나\0다\u202e", "가나다"),
                             ("own_name_text", "가" * 200, "가" * 60), ("own_icon_file", "0123456789ab.ico", "0123456789ab.ico"),
                             ("own_icon_file", r"\\server\x.ico", ""), ("own_icon_file", "//server/0123456789ab.ico", ""),
                             ("own_icon_file", r"..\0123456789ab.ico", ""), ("own_icon_file", r"C:\0123456789ab.ico", ""),
                             ("own_icon_file", "0123456789ab.ico\n", "")):
            self.assertEqual(config.fit_all({key: v}, [key]).get(key), want, (key, v))

    def test_stays_on_this_pc(self):
        self.set(own_name="custom", own_name_text="회의록", own_icon="memo")
        os.makedirs(config.DATA_DIR, exist_ok=True)
        path = os.path.join(config.DATA_DIR, "a.json")
        config.export_settings(self.cfg, path)
        with open(path, encoding="utf-8") as f:
            self.assertNotIn('"own_', f.read())
        with open(path, "w", encoding="utf-8") as f:        # settings.json 을 통째로 받아 왔을 때
            json.dump(dict(config.DEFAULTS, own_name="clear", own_icon="file", own_icon_file=r"\\server\x.ico"), f)
        with mock.patch.object(gui, "ask", lambda *a, **k: (True, False)):
            self.assertTrue(self.core.import_settings(path))
        self.assertEqual([self.cfg[k] for k in disguise.KEYS], ["custom", "회의록", "memo", ""])
        self.assertEqual(app.applicationDisplayName(), "회의록")


class SettingsTest(Case):
    def test_name(self):
        s = self.settings()
        self.assertTrue(s.own_text.isHidden())
        for i, mode in enumerate(("off", "clear", "custom")):
            s.own_name.setCurrentIndex(i)
            s.own_name.activated.emit(i)
            self.assertEqual((self.cfg["own_name"], s.own_text.isHidden()), (mode, mode != "custom"))
        s.own_text.setText("회")
        for text in ("회의", "회의록"):         # 적는 동안 바로 바뀐다
            s.own_text.setText(text)
            s.own_text.textEdited.emit(text)
            self.assertEqual(shown(s), "설정 - " + text)
        s.own_text.setText("")
        s.own_text.textEdited.emit("")
        s.own_icons.tiles["calendar"].click()
        self.assertEqual((s.own_text.placeholderText(), shown(s)), ("달력", "설정 - 달력"))

    def test_icons(self):
        s = self.settings()
        tiles = s.own_icons.tiles
        self.assertEqual(list(tiles), [key for key, _name, _rows in iconset.FAMILIES] + ["file"])
        self.assertTrue(tiles["file"].isHidden())
        for key in ("memo", "none", "app"):
            tiles[key].click()
            self.assertEqual((self.cfg["own_icon"], [k for k, b in tiles.items() if b.isChecked()]), (key, [key]))
            tiles[key].click()              # 고른 것을 또 눌러도 풀리지 않는다
            self.assertEqual([k for k, b in tiles.items() if b.isChecked()], [key])

    def test_icon_from_a_file(self):
        s = self.settings()
        with mock.patch.object(QFileDialog, "getOpenFileName", return_value=(SHELL32, "")):
            s._pick_icon()
        tile = s.own_icons.tiles["file"]
        self.assertEqual((self.cfg["own_icon"], tile.isHidden(), tile.isChecked()), ("file", False, True))
        kept = self.cfg["own_icon_file"]
        s.own_icons.tiles["memo"].click()       # 다른 것을 골라도 남아 있어서 다시 고를 수 있다
        self.assertFalse(tile.isHidden())
        with mock.patch.object(QFileDialog, "getOpenFileName", return_value=(__file__, "")), \
                mock.patch("wincover.settings_window.tell") as told:
            s._pick_icon()
        self.assertEqual((told.call_count, self.cfg["own_icon"], self.cfg["own_icon_file"]), (1, "memo", kept))
        with mock.patch.object(QFileDialog, "getOpenFileName", return_value=("", "")):
            s._pick_icon()
        self.assertEqual((self.cfg["own_icon"], self.cfg["own_icon_file"]), ("memo", kept))

    def test_preview_follows(self):
        s = self.settings()
        seen = [s.own_view.grab().toImage()]
        for kw in HIDE[:2] + HIDE[3:]:
            self.set(**kw)
            seen.append(s.own_view.grab().toImage())
        for i, a in enumerate(seen):
            self.assertFalse(any(a == b for b in seen[:i]))

    def test_export_name(self):
        s = self.settings()
        for mode, tells in (("off", True), ("clear", False)):
            self.set(own_name=mode)
            with mock.patch.object(QFileDialog, "getSaveFileName", return_value=("", "")) as asked:
                s._export()
            self.assertEqual("창가리기" in "".join(asked.call_args[0][1:]), tells)


class PreviewButtonTest(Case):
    """[공유 화면 미리보기] 단추."""

    def test_text_goes_when_narrow(self):
        m, b = self.main, self.main.btn_preview
        m.show()
        m.resize(900, 700)
        app.processEvents()
        self.assertEqual((b.text(), m.PREVIEW in b.toolTip()), (m.PREVIEW, False))
        m.setMinimumWidth(0)
        m.resize(420, 700)
        app.processEvents()
        self.assertEqual((b.text(), b.toolTip().split("\n")[0]), ("", m.PREVIEW))

    def test_icon_stays_inside(self):
        from PySide6.QtCore import QRectF, Qt
        from PySide6.QtGui import QPainter
        for n in (16, 20, 24, 25, 30, 32, 40, 48, 64):
            im = QImage(n + 20, n + 20, QImage.Format_ARGB32_Premultiplied)
            im.fill(Qt.transparent)
            p = QPainter(im)
            theme.paint_icon(p, "preview", QRectF(10, 10, n, n), QColor("black"))
            p.end()
            ink = [(x, y) for x in range(n + 20) for y in range(n + 20) if im.pixelColor(x, y).alpha() > 8]
            xs, ys = [x for x, _y in ink], [y for _x, y in ink]
            self.assertGreaterEqual((min(xs), min(ys)), (10, 10), n)
            self.assertLessEqual((max(xs), max(ys)), (n + 9, n + 9), n)
            self.assertGreater(max(xs) - min(xs), n * .9)


class StartMenuTest(unittest.TestCase):
    def setUp(self):
        self.assertTrue(shell.MENU.startswith(os.environ["LOCALAPPDATA"]))          # 진짜 시작 메뉴가 아니다
        shutil.rmtree(shell.MENU, True)
        os.makedirs(shell.MENU)
        self.addCleanup(shutil.rmtree, shell.MENU, True)
        for p in (mock.patch.object(shell, "_shown", (shell.APP_NAME, "")), mock.patch.object(shell, "autostart_enabled", lambda: False)):
            p.start()
            self.addCleanup(p.stop)

    @staticmethod
    def names():
        return sorted(os.listdir(shell.MENU))

    @staticmethod
    def at(name):
        return os.path.join(shell.MENU, name)

    def test_on_and_off(self):
        self.assertFalse(shell.start_menu_registered())
        self.assertTrue(shell.register_start_menu())
        self.assertEqual((self.names(), shell.start_menu_registered()), (["창가리기.lnk"], True))
        exe, args, _folder = shell.target()
        self.assertEqual(win.read_shortcut(self.at("창가리기.lnk"))[:2], (exe, args))
        self.assertTrue(shell.unregister_start_menu())
        self.assertEqual((self.names(), shell.start_menu_registered()), ([], False))

    def test_follows_the_name(self):
        shell.show_as("메모", SHELL32)
        self.assertEqual(self.names(), [])              # 등록하지 않았으면 만들지 않는다
        shell.register_start_menu()
        self.assertEqual((self.names(), win.read_shortcut(self.at("메모.lnk"))[2]), (["메모.lnk"], SHELL32))
        shell.show_as('회의/록: "1"?', "")
        self.assertEqual(self.names(), ["회의 록   1.lnk"])
        shell.show_as("창가리기", "")
        self.assertEqual(self.names(), ["창가리기.lnk"])

    def test_only_the_case_changes(self):
        shell.show_as("zoom", "")
        shell.register_start_menu()
        shell.show_as("Zoom", SHELL32)
        self.assertEqual((self.names(), win.read_shortcut(self.at("Zoom.lnk"))[2]), (["Zoom.lnk"], SHELL32))
        shell.show_as("ZOOM", SHELL32, now=False)           # 바꾸자마자 껐으면 다음에 켤 때
        with mock.patch.object(sys, "frozen", True, create=True):
            shell.heal()
            self.assertEqual(self.names(), ["ZOOM.lnk"])
            with mock.patch.object(shell, "register_start_menu") as again:
                shell.heal()
                again.assert_not_called()

    def test_leaves_others_alone(self):
        exe, args, _folder = shell.target()
        win.write_shortcut(self.at("메모.lnk"), SHELL32)
        win.write_shortcut(self.at("직접 만든 것.lnk"), exe, args)
        shell.show_as("메모", "")
        shell.register_start_menu()
        self.assertEqual(self.names(), ["메모 (2).lnk", "메모.lnk", "직접 만든 것.lnk"])
        shell.register_start_menu()
        self.assertEqual(len(self.names()), 3)
        shell.unregister_start_menu()
        self.assertEqual(self.names(), ["메모.lnk", "직접 만든 것.lnk"])
        self.assertEqual(win.read_shortcut(self.at("메모.lnk"))[0].lower(), SHELL32.lower())

    def test_repaired_at_the_next_start(self):
        with mock.patch.object(sys, "frozen", True, create=True), mock.patch.object(shell, "log") as log:
            shell.heal()
            self.assertEqual(self.names(), [])          # 끈 것을 만들지 않는다
            win.write_shortcut(self.at("창가리기.lnk"), SHELL32)           # 옛 자리를 가리킨다
            shell.heal()
            self.assertEqual(win.read_shortcut(self.at("창가리기.lnk"))[0].lower(), sys.executable.lower())
            shell.show_as("메모", SHELL32, now=False)     # 이름을 바꾸자마자 껐다
            self.assertEqual(self.names(), ["창가리기.lnk"])
            shell.heal()
            self.assertEqual(self.names(), ["메모.lnk"])
            with mock.patch.object(shell, "register_start_menu") as again:
                shell.heal()
                self.assertEqual(again.call_count, 0)
                shell.show_as("메모", os.path.join(shell.MENU, "없는 것.ico"), now=False)
                shell.heal()
                self.assertEqual(again.call_count, 1)
            log.assert_not_called()

    def test_not_writable(self):
        with mock.patch.object(shell, "MENU", __file__), mock.patch.object(shell, "log") as log:
            self.assertFalse(shell.register_start_menu())
            self.assertEqual(log.call_count, 1)


class FollowTest(Case):
    def test_waits_until_the_name_is_written(self):
        """이름을 적는 동안에는 시작 메뉴를 건드리지 않고, 다음에 켤 때 안 쓰는 아이콘을 지운다."""
        self.addCleanup(setattr, disguise, "_later", None)
        self.addCleanup(setattr, disguise, "_told", None)
        self.addCleanup(shutil.rmtree, shell.MENU, True)
        with mock.patch.object(shell, "_shown", (shell.APP_NAME, "")):
            shell.register_start_menu()
            disguise.follow_start_menu()
            for t in ("회", "회의", "회의록"):
                self.set(own_name="custom", own_name_text=t)
            self.assertEqual((os.listdir(shell.MENU), disguise._later.isActive()), (["창가리기.lnk"], True))
            disguise._later.timeout.emit()
            self.assertEqual(os.listdir(shell.MENU), ["회의록.lnk"])
            old, new = (disguise.take(p) for p in (SHELL32, os.path.join(os.environ["SystemRoot"], "explorer.exe")))
            self.assertTrue(old and new and old != new)
            self.set(own_icon="file", own_icon_file=new)
            disguise.follow_start_menu()
            self.assertEqual(os.listdir(disguise.FOLDER), [new])
            self.assertEqual(shell._shown, ("회의록", disguise._copy()))

    def test_taskbar_is_told_of_every_look(self):
        """Windows 는 묶는 단위마다 아이콘과 이름을 기억한다. 아이콘은 바로, 이름은 다 적었을 때 단위가 바뀌어야 새 것이 나온다."""
        self.addCleanup(setattr, disguise, "_later", None)
        self.addCleanup(setattr, disguise, "_told", None)
        told = []
        with mock.patch.object(disguise, "set_taskbar", lambda h, *spec: told.append(spec)), \
                mock.patch.object(disguise.QGuiApplication, "platformName", lambda: "windows"), \
                mock.patch.object(shell, "show_as") as menu:
            win = gui.MainWindow(self.core)
            self.addCleanup(win.close)
            win.show()
            disguise.follow_start_menu()
            seen = []
            for kind in ("doc", "memo", "doc", "calc"):
                self.set(own_icon=kind)
                seen.append(told[-1][0])
                self.assertIn(kind + ".ico", told[-1][2])
            self.assertEqual((len(set(seen)), seen[0] == seen[2]), (3, True))
            self.assertTrue(all(i.startswith("WinCover.Plain.") for i in seen))
            n = len(told)
            for t in ("회", "회의", "회의록"):
                self.set(own_name="custom", own_name_text=t)
            self.assertEqual(len(told), n)
            disguise._later.timeout.emit()
            self.assertEqual((told[-1][3], len({x[0] for x in told})), ("회의록", 4))
            self.assertEqual(menu.call_args[0][0], "회의록")
            self.set(own_name="off", own_icon="app")
            self.assertEqual(told[-1], ())                  # 본래 모습이면 아무것도 알려 주지 않는다
        self.assertEqual(shell.taskbar_id("창가리기", ""), "WinCover.App")


if __name__ == "__main__":
    unittest.main()
