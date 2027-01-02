# -*- coding: utf-8 -*-
"""실험실: 그림 처리(labfx), 실험실 창과 시험용 영역이 함께 생기고 사라지는가, 옛 설정."""
import copy
import json
import os
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import sandbox  # noqa: E402,F401
from PIL import Image, ImageChops, ImageDraw                        # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel                  # noqa: E402

from wincover import config, gui, lab, labfx                        # noqa: E402
from test_undo import FakeEngine, panel                             # noqa: E402

app = QApplication.instance() or QApplication([])
OLD = {"hybrid": True, "autosize": True, "near_scale": 2.5, "blobs": True, "darkband": True, "recolor": "off",
       "tint_color": ""}                                            # 옛 버전이 저장하던 값


class LabEngine(FakeEngine):
    """실제 엔진처럼 시험용 영역을 하나만 둔다."""
    def post(self, *a):
        super().post(*a)
        if a[0] == "lab_panel":
            self.rows.pop(-9, None)
            if a[1]:
                self.rows[-9] = dict(panel(-9, "시험용 영역", (0, 0, 420, 260)), special="lab", lab=a[1], tint=None)
            self.on_change()


def lines(w, h, sc=1):
    """글처럼 가는 획이 늘어선 흰 바탕."""
    im = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(im)
    for y in range(6, h, round(16 * sc)):
        for x in range(5 + y % 7, w, round(6 * sc)):
            d.rectangle((x, y, x + round(sc) - 1, y + round(9 * sc)), fill=(20, 20, 20))
    return im


def spread(im, box=None):
    """바탕 회색(128)에서 가장 멀리 벗어난 정도."""
    lo, hi = (im.crop(box) if box else im).convert("L").getextrema()
    return max(128 - lo, hi - 128)


class PictureTest(unittest.TestCase):
    def under(self, page, x, y, w, h, sc):
        """화면 page 의 (x, y) 에 놓인 영역이 받는 그림."""
        m = labfx.margin(sc)
        return page.crop((x - m, y - m, x + w + m, y + h + m))

    def test_old_and_broken_values(self):
        self.assertEqual(labfx.values(OLD), labfx.DEFAULTS)
        for raw in (None, [], "x", {"distance": "12"}, {"distance": True}, {"distance": float("nan")}, {"tint_color": "red"},
                    {"tint_color": "#12345g"}, {"recolor": 3}, {"dark": None}):
            self.assertEqual(labfx.values(raw), labfx.DEFAULTS, raw)
        self.assertEqual(labfx.values({"distance": 300, "dark": -5, "tint_color": "#A0b1C2", "recolor": "tint"}),
                         dict(labfx.DEFAULTS, distance=100, dark=0, tint_color="#A0b1C2", recolor="tint"))

    def test_distance_from_unreadable_to_clear(self):
        for sc in (1, 1.5, 2):
            src = self.under(lines(500, 400, sc), 100, 100, 200, 120, sc)
            seen = [spread(labfx.near(src, (100, 100), sc, labfx.gain(v))) for v in (0,) + lab.STEPS + (100,)]
            self.assertLessEqual(max(seen[:2]), 2, sc)              # 가장 흐린 두 가지는 바로 앞에서도 안 읽힌다
            self.assertGreaterEqual(seen[-1], 70, sc)
            for a, b in zip(seen[1:], seen[2:-1]):
                self.assertGreater(b, a * 1.5, (sc, seen))

    def test_picture_stays_in_its_place_when_the_region_moves(self):
        """뭉개는 칸이 영역에 붙어 있으면, 1픽셀만 옮겨도 획 가장자리가 떨린다."""
        page = lines(600, 500)
        v = labfx.values({"recolor": "invert"})
        for feature in ("scale", "blobs", "recolor", "darkband"):
            for dx, dy in ((1, 0), (0, 1), (5, 3)):
                a = labfx.draw(feature, v, self.under(page, 100, 100, 200, 120, 1), (100, 100), 1).convert("RGB")
                b = labfx.draw(feature, v, self.under(page, 100 + dx, 100 + dy, 200, 120, 1), (100 + dx, 100 + dy), 1).convert("RGB")
                diff = ImageChops.difference(a.crop((dx, dy, 200, 120)), b.crop((0, 0, 200 - dx, 120 - dy)))
                self.assertLessEqual(max(hi for _lo, hi in diff.getextrema()), 2, (feature, dx, dy))

    def test_photos_go_and_letters_stay(self):
        page = lines(700, 400)
        page.paste(Image.radial_gradient("L").resize((200, 300)).rotate(20, fillcolor=90).convert("RGB"), (300, 40))
        page.paste(Image.effect_noise((200, 200), 60).convert("RGB"), (300, 80))
        src = self.under(page, 40, 40, 440, 300, 1)
        im = labfx.draw("blobs", labfx.DEFAULTS, src, (40, 40), 1)
        self.assertGreater(spread(im, (20, 20, 200, 280)), 60)      # 글
        self.assertLess(spread(im, (290, 70, 430, 210)), 8)         # 사진 안쪽

    def test_darker_and_darker(self):
        white = Image.new("RGB", (4, 4), "white")
        tops = [labfx.darken(white, v).getpixel((0, 0))[0] for v in range(0, 101, 25)]
        self.assertEqual((tops[0], tops[-1]), (110, 12))
        self.assertEqual(tops, sorted(tops, reverse=True))

    def test_paper_does_not_turn_back_and_forth(self):
        """밝은 창과 어두운 창에 걸쳐 있으면 조금만 바뀌어도 통째로 뒤집혔다."""
        def seen(levels, was=None):
            out = []
            for v in levels:
                was = labfx.is_dark(Image.new("RGB", (64, 64), (v,) * 3), was)
                out.append(was)
            return out
        self.assertEqual(seen((100, 120, 100, 120, 140)), [True] * 5)
        self.assertEqual(seen((120, 100, 120, 100, 85)), [False] * 5)
        self.assertEqual(seen((250, 20, 250)), [False, True, False])

    def test_main_color_ignores_a_few_letters(self):
        strip = Image.new("RGB", (1, 200), (200, 120, 40))
        strip.paste((0, 0, 0), (0, 20, 1, 60))
        self.assertEqual(labfx.main_color([strip, Image.new("RGB", (300, 1), (200, 120, 40))]), "#c87828")
        self.assertIsNone(labfx.main_color([]))
        self.assertFalse(labfx.far_apart("#c87828", "#cc7c2c"))
        self.assertTrue(labfx.far_apart("#c87828", "#c83828") and labfx.far_apart("#c87828", None))

    def test_edges_of_the_screen_are_filled(self):
        im = labfx.widen(Image.radial_gradient("L").convert("RGB"), 5, 0, 3, 2)
        self.assertEqual(im.size, (264, 258))
        self.assertEqual(im.getpixel((0, 40)), im.getpixel((5, 40)))
        self.assertEqual(im.getpixel((263, 257)), im.getpixel((260, 255)))


class LabWindowTest(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(config, "save")
        p.start()
        self.addCleanup(p.stop)
        self.cfg = copy.deepcopy(config.DEFAULTS)
        self.eng = LabEngine()
        self.core = gui.Core(self.cfg, self.eng, updater=mock.Mock())
        self.eng.on_change = self.core.changed.emit
        self.win = gui.MainWindow(self.core)
        self.addCleanup(self.win.close)

    def test_one_at_a_time_and_only_its_own_controls(self):
        w = self.win.open_lab()
        self.assertTrue(all(x.isHidden() for x in w.extras.values()))
        for key, title, _desc in lab.FEATURES:
            w.try_btns[key].click()
            op, k, t, rect = self.eng.posts[-1]
            self.assertEqual((op, k, t, len(rect)), ("lab_panel", key, title, 4))
            self.assertEqual([k for k, x in w.extras.items() if not x.isHidden()], [key])
            self.assertEqual([k for k, b in w.try_btns.items() if b.isChecked()], [key])
            self.assertEqual(w.try_btns[key].text(), "그만하기")
        w.try_btns[key].click()
        self.assertIsNone(w.region())
        self.assertTrue(all(x.isHidden() for x in w.extras.values()))

    def test_closing_the_window_ends_it(self):
        w = self.win.open_lab()
        w.try_btns["scale"].click()
        self.assertEqual(w.region()["lab"], "scale")
        w.close()
        self.assertEqual(self.eng.rows, {})
        w = self.win.open_lab()                                     # 다시 열어도 켜져 있지 않다
        self.assertFalse(any(b.isChecked() for b in w.try_btns.values()))
        self.assertEqual(self.cfg["lab"], {})                       # 켰는지는 저장하지 않는다

    def test_quitting_or_going_to_the_tray_ends_it(self):
        for quitting in (False, True):
            self.win.show()
            self.win.open_lab().try_btns["recolor"].click()
            self.core.quitting = quitting
            self.win.close()
            self.assertEqual(self.eng.rows, {}, quitting)

    def test_hiding_while_a_color_is_picked_keeps_it(self):
        self.win.show()
        w = self.win.open_lab()
        w.try_btns["recolor"].click()
        self.win._hide_ours()
        self.assertEqual(self.eng.rows[-9]["lab"], "recolor")
        self.win._show_ours()
        self.assertTrue(w.try_btns["recolor"].isChecked() and w.isVisible())

    def test_controls_set_the_values_the_engine_reads(self):
        w = self.win.open_lab()
        for name in ("distance", "letters", "dark"):
            w.sliders[name].slider.setValue(80)
            self.assertEqual(labfx.values(self.cfg["lab"])[name], 80)
        i = w.recolor.findData("tint")
        w.recolor.setCurrentIndex(i)
        w.recolor.activated.emit(i)
        w._dropped("#112233")
        self.assertEqual((self.cfg["lab"]["recolor"], self.cfg["lab"]["tint_color"]), ("tint", "#112233"))
        self.assertFalse(w.tint_box.isHidden() or w.btn_tint_auto.isHidden())
        w.btn_tint_auto.click()
        self.assertEqual(self.cfg["lab"]["tint_color"], "")
        self.assertTrue(w.btn_tint_auto.isHidden())

    def test_nothing_waits_for_ever(self):
        """아직 모르는 것(둘레의 색)이 있어도 '…하는 중'이라고 적지 않는다: 끝내 못 알아내면 계속 그렇게 보인다."""
        w = self.win.open_lab()
        self.core.set_lab("recolor", "tint")
        for key, *_ in lab.FEATURES:
            w.try_btns[key].click()
            self.assertEqual([x.text() for x in w.findChildren(QLabel) if "중…" in x.text()], [])

    def test_calibration_shows_what_the_region_will_show(self):
        d = lab.CalibDialog(self.core, self.win)
        self.addCleanup(d.close)
        src = labfx.widen(d.src, *[labfx.margin(d.dpr)] * 4)
        for k, v in enumerate(lab.STEPS):
            d._choose(k)
            want = lab.pil_to_pixmap(labfx.draw("scale", labfx.values({"distance": v}), src, (0, 0), d.dpr), d.dpr)
            self.assertEqual(d.view.pixmap().toImage(), want.toImage(), k)

    def test_calibration_result(self):
        for near, far, want in ((3, 3, lab.STEPS[3]), (1, 3, (lab.STEPS[1] + lab.STEPS[3]) // 2), (3, 1, lab.STEPS[3])):
            d = lab.CalibDialog(self.core, self.win)
            d._choose(near)
            d._next()
            self.assertEqual(d.sel, near)                           # 그대로 [완료]를 눌러도 어긋나지 않는다
            d._choose(far)
            d._next()
            self.assertEqual((d.result, self.cfg["lab"]["distance"]), (want, want))
            self.assertEqual(bool(d.warn.text()), far < near)
            d.close()

    def test_settings_of_an_old_version(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "설정.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump(dict(config.DEFAULTS, lab=OLD, presets={"옛 것": {"strength": 33, "lab": OLD}}), f, ensure_ascii=False)
            self.cfg.update(config.import_settings(path))
        w = self.win.open_lab()
        self.assertEqual(w.lab(), labfx.DEFAULTS)
        w.sliders["dark"].slider.setValue(70)
        self.assertEqual(self.cfg["lab"], dict(labfx.DEFAULTS, dark=70))        # 없어진 이름은 남지 않는다
        self.assertTrue(self.core.apply_preset("옛 것"))
        self.assertEqual((self.cfg["strength"], self.cfg["lab"]["dark"]), (33, 70))
        self.assertNotIn("lab", self.core.snapshot_preset())


if __name__ == "__main__":
    unittest.main()
