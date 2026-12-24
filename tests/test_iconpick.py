# -*- coding: utf-8 -*-
"""비슷한 아이콘을 펼쳐서 고르기: 목록과 그림, 펼치고 접기, 키보드, 이 PC 에 없는 아이콘."""
import os
import re
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import sandbox  # noqa: E402,F401
from PySide6.QtCore import QPoint, Qt                               # noqa: E402
from PySide6.QtGui import QCursor                                   # noqa: E402
from PySide6.QtTest import QTest                                    # noqa: E402
from PySide6.QtWidgets import QWidget                               # noqa: E402

from wincover import disguise, icondraw, iconpick, iconset, ownicons        # noqa: E402
from test_disguise import Case, app, picture                        # noqa: E402

REPS = {key: [row[0] for row in rows] for key, _name, rows in iconset.FAMILIES}


class ListTest(unittest.TestCase):
    def test_rows(self):
        self.assertEqual(len(iconset.KINDS), sum(len(rows) for rows in REPS.values()))
        for key, kinds in REPS.items():
            self.assertEqual(kinds[0], key)                 # 대표가 맨 앞이고, 전부터 쓰던 이름표 그대로다
            self.assertFalse(iconset.source(key), key)      # 대표는 어느 PC 에나 있다
            names = [iconset.label(k) for k in kinds]
            self.assertEqual(len(set(names)), len(names), key)
        for k in iconset.KINDS:                             # 아이콘 파일의 이름이 된다
            self.assertRegex(k, re.compile(r"[a-z0-9_]+\Z"))
            self.assertRegex(iconset.source(k), re.compile(r"(app:.+![\w.]+|[\w\\.]+,-?\d+)?\Z"), k)

    def test_pictures(self):
        """직접 그린 것은 어느 크기에서나 비어 있지 않고, 같은 종류 안에서 서로 다르다."""
        for key, kinds in REPS.items():
            ours = [k for k in kinds if not iconset.source(k) and k != "none"]
            for n in (16, 17, 24, 33, 48, 256):
                ims = [icondraw.draw(k, n) for k in ours]
                for i, im in enumerate(ims):
                    self.assertEqual((im.width(), im.height()), (n, n))
                    seen = sum(im.pixelColor(x, y).alpha() > 128 for x in range(0, n, max(1, n // 16)) for y in range(0, n, max(1, n // 16)))
                    self.assertGreater(seen, 40, (ours[i], n))
                    self.assertFalse(any(im == b for b in ims[:i]), (ours[i], n))


class PickTest(Case):
    def setUp(self):
        super().setUp()
        self.s = self.settings()
        self.strip = self.s.own_icons
        for _ in range(3):                  # 자리가 다 잡힌 뒤에
            app.processEvents()
            self.s.stack.currentWidget().ensureWidgetVisible(self.strip)
        for p in (mock.patch.object(QWidget, "isActiveWindow", lambda _w: True), mock.patch.object(ownicons, "warm"),
                  mock.patch.object(iconpick, "LEAVE_MS", 10 ** 9)):       # 시험하는 동안에는 마우스가 다른 곳에 있다
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.strip.fold)

    def shown(self):
        return {k: v for k, v in self.strip.shown.items() if k != v}

    def test_pick_a_similar_one(self):
        """고른 것이 그 종류의 칸에 보이고, 다른 종류로 가면 대표로 돌아온다."""
        self.strip.unfold("folder")
        s = self.strip.similar
        self.assertEqual((self.strip.opened(), s.kinds[0], s.isVisible()), ("folder", "folder", True))
        self.assertLessEqual({"folder_win11", "folder_win10", "folder_mac"}, set(s.kinds))
        at = s.cell(s.kinds.index("folder_mac")).center()
        QTest.mouseMove(s, at)
        QTest.mouseClick(s, Qt.LeftButton, Qt.NoModifier, at)
        self.assertEqual((self.cfg["own_icon"], self.shown(), s.chosen), ("folder_mac", {"folder": "folder_mac"}, "folder_mac"))
        self.assertEqual([k for k, b in self.strip.tiles.items() if b.isChecked()], ["folder"])
        self.assertEqual(self.strip.opened(), "folder")             # 펼친 채로 여러 개를 눌러 견줄 수 있다
        self.strip.tiles["folder"].click()                          # 보이는 것을 다시 눌러도 그대로
        self.assertEqual(self.cfg["own_icon"], "folder_mac")
        self.strip.tiles["memo"].click()
        self.assertEqual((self.cfg["own_icon"], self.shown()), ("memo", {}))
        self.assertEqual(picture(self.strip.tiles["folder"].icon()), picture(disguise.icon("folder")))

    def test_every_family_fits(self):
        for key, kinds in REPS.items():
            self.strip.unfold(key)
            if len(kinds) < 2:
                self.assertEqual(self.strip.opened(), REPS_BEFORE(key), key)
                continue
            s = self.strip.similar
            self.assertEqual(self.strip.opened(), key)
            cells = [s.cell(i) for i in range(len(s.kinds))]
            self.assertTrue(all(s.body().contains(c) for c in cells))
            self.assertFalse(any(a.intersects(b) for i, a in enumerate(cells) for b in cells[:i]))
            self.assertEqual([s.index_at(c.center()) for c in cells], list(range(len(cells))))
            av = self.s.screen().availableGeometry()
            self.assertTrue(av.contains(s.body().translated(s.pos())), key)
            self.assertFalse(s.grab().toImage().isNull())

    def test_mouse(self):
        """마우스를 올리면 펼치고, 벗어나 있으면 접는다. 펼친 것으로 건너가는 동안에는 그대로다."""
        tile, now = self.strip.tiles["calc"], [QPoint(-900, -900)]
        with mock.patch.object(iconpick._Tile, "underMouse", lambda b: b is tile), mock.patch.object(QCursor, "pos", lambda: now[0]), \
                mock.patch.object(iconpick, "LEAVE_MS", 280):
            for key in ("memo", "calc"):
                self.strip._hovered(key)
            self.assertEqual(self.strip.opened(), "calc")
            s = self.strip.similar
            for p in (tile.mapToGlobal(tile.rect().center()), s.mapToGlobal(s.cell(0).center()), s.mapToGlobal(s.body().center())):
                now[0] = p
                for _ in range(20):
                    self.strip._look()
                self.assertEqual(self.strip.opened(), "calc")
            now[0] = QPoint(-900, -900)
            self.strip._look()
            self.assertEqual(self.strip.opened(), "calc")           # 잠깐 벗어난 것으로는 접지 않는다
            for _ in range(20):
                if self.strip.opened():
                    self.strip._look()
            self.assertEqual(self.strip.opened(), "")
            self.strip._hovered("calc")
            self.s.move(self.s.x() + 40, self.s.y() + 10)
            self.strip._look()
            self.assertEqual(self.strip.opened(), "")               # 창이 움직이면 제자리가 아니다

    def test_folds_with_the_page(self):
        self.strip.unfold("gear")
        self.s.show_page("auto")
        app.processEvents()
        self.assertEqual(self.strip.opened(), "")

    def test_keys(self):
        tile = self.strip.tiles["folder"]
        tile.setFocus()
        QTest.keyClick(tile, Qt.Key_Down)
        s = self.strip.similar
        self.assertEqual((self.strip.opened(), s.at), ("folder", 0))
        for key, want in ((Qt.Key_Right, 1), (Qt.Key_Right, 2), (Qt.Key_Left, 1), (Qt.Key_Down, 1 + s.cols), (Qt.Key_Up, 1), (Qt.Key_Up, 1)):
            QTest.keyClick(tile, key)
            self.assertEqual(s.at, want)
        self.strip._look()
        self.assertEqual(self.strip.opened(), "folder")             # 마우스가 어디 있든 키보드로 펼친 것은 그대로
        QTest.keyClick(tile, Qt.Key_Return)
        self.assertEqual((self.cfg["own_icon"], self.strip.opened()), (s.kinds[1], ""))
        QTest.keyClick(tile, Qt.Key_Down)
        QTest.keyClick(tile, Qt.Key_Escape)
        self.assertEqual((self.strip.opened(), self.s.isVisible()), ("", True))      # 설정 창까지 닫히지 않는다
        with mock.patch.object(iconpick._Tile, "underMouse", lambda b: b is self.strip.tiles["gear"]):
            self.strip._hovered("gear")                             # 키보드를 쓴 뒤에도 마우스로 펼쳐진다
        self.assertEqual((self.strip.opened(), self.strip.similar.at), ("gear", -1))
        self.strip.tiles["gear"].setFocus()
        QTest.keyClick(self.strip.tiles["gear"], Qt.Key_Down)       # 마우스로 펼친 것을 키보드로 이어받는다
        self.assertEqual((self.strip.opened(), self.strip.similar.at), ("gear", 0))

    def test_only_what_this_pc_has(self):
        with mock.patch.object(ownicons, "_shown", {}), mock.patch.object(ownicons, "_from_windows", lambda _k, _n: None):
            self.strip.unfold("window")
            self.assertEqual(self.strip.similar.kinds, ["window", "win_mac"])
            self.set(own_icon="win_cmd")                            # 전에 고른 것이 없어졌다: 본래 아이콘을 보이지는 않는다
            disguise._icon.cache_clear()
            self.assertEqual(picture(disguise.icon()), picture(ownicons.to_icon(ownicons.pictures("window"))))
            self.assertEqual(os.path.basename(disguise.icon_file()), "window.ico")
        disguise._icon.cache_clear()

    def test_suggested_name(self):
        self.set(own_name="custom", own_name_text="", own_icon="win_cmd")
        self.assertEqual((disguise.name(), app.applicationDisplayName()), ("명령 프롬프트", "명령 프롬프트"))
        for kind, want in (("folder_mac", "폴더"), ("doc_excel", "Excel"), ("app_red", ""), ("window", "")):
            self.set(own_icon=kind)
            self.assertEqual(disguise.suggested(), want)

    def test_an_app_icon_is_kept(self):
        """앱의 아이콘은 한 번 고르면 저장해 둔 것을 쓴다(켤 때 기다리지 않게)."""
        kind = "calc_new"
        ims = [ownicons.picture("calc", n) for n in ownicons.SIZES]
        with mock.patch.object(ownicons, "_shown", {(kind, n): im for n, im in zip(ownicons.SIZES, ims)}):
            self.set(own_icon=kind)
            self.assertTrue(os.path.isfile(disguise.icon_file()))
        disguise._icon.cache_clear()
        with mock.patch.object(ownicons, "_shown", {}), mock.patch.object(ownicons, "_from_windows", side_effect=AssertionError):
            self.assertEqual(picture(disguise.icon()), picture(ownicons.to_icon(ims)))
            self.assertTrue(disguise.icon_file().endswith(kind + ".ico"))
        disguise._icon.cache_clear()

    def test_scale(self):
        self.strip.unfold("app")
        self.strip.rescaled()
        self.assertEqual(self.strip.tiles["app"].iconSize().width(), iconpick.px(iconpick.PICTURE))


def REPS_BEFORE(key):
    """하나뿐인 종류는 펼쳐지지 않으므로, 그 앞의 것이 그대로 펼쳐져 있다."""
    keys = list(REPS)
    return next(k for k in reversed(keys[:keys.index(key)]) if len(REPS[k]) > 1)


if __name__ == "__main__":
    unittest.main()
