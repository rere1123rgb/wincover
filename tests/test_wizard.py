# -*- coding: utf-8 -*-
import copy
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import sandbox  # noqa: E402,F401
from PySide6.QtWidgets import QApplication  # noqa: E402
from wincover import config, gui  # noqa: E402
from wincover.wizard import EFFECTS, Wizard  # noqa: E402
from test_undo import FakeEngine  # noqa: E402


class WizardTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self._save = config.save
        config.save = lambda c: None
        self.cfg = copy.deepcopy(config.DEFAULTS)
        self.cfg["presets"] = {}
        self.core = gui.Core(self.cfg, FakeEngine())

    def tearDown(self):
        config.save = self._save

    def open(self, usage, first_run=True):
        w = Wizard(self.core, None, first_run=first_run)
        w.cards[usage].click()
        w._next()
        return w

    @staticmethod
    def shown(w):
        return {k for k, t in w.tiles.items() if not t.isHidden()}

    def test_share(self):
        w = self.open("share")
        self.assertEqual(w.effect(), "solid")
        self.assertEqual(self.shown(w), set(EFFECTS["share"]))
        self.assertFalse(w.tip.isHidden())
        self.assertTrue(w.boss.isHidden() and all(r.isHidden() for r in w.rows["near"]))
        w.sw["notify_cover"].setChecked(True)
        w.sw["share_auto"].setChecked(True)
        w.sw["use_gpu"].setChecked(False)
        w._next()
        c = self.cfg
        self.assertEqual((c["cover_mode"], c["usage"], self.core.scope()), ("solid", "share", "both"))
        self.assertTrue(c["notify_cover"] and c["share_auto"] and c["first_run_done"])
        self.assertFalse(c["use_gpu"])
        self.assertTrue(w.open_picker)

    def test_notices(self):
        for usage in ("share", "near", "both"):
            w = self.open(usage)
            self.assertFalse(w.r_notices.isHidden() or w.sw["notices"].isChecked())
        w.sw["notices"].setChecked(True)
        w._next()
        self.assertTrue(self.cfg["notices"])
        self.assertTrue(self.open("share", False).sw["notices"].isChecked())

    def test_near(self):
        w = self.open("near")
        self.assertEqual(w.effect(), "blur")
        self.assertTrue(w.tip.isHidden())
        self.assertFalse(w.sw["spot_mouse"].isChecked() or w.sw["idle"].isChecked())
        w.sw["idle"].setChecked(True)
        w.idle_min.setValue(3)
        w._next()
        self.assertEqual((self.cfg["idle_cover_sec"], self.cfg["usage"]), (180, "near"))
        self.assertFalse(self.cfg["share_auto"] or self.cfg["notify_cover"])

    def test_decoy_gets_default_picture(self):
        w = self.open("near")
        w.tiles["decoy"].click()
        w._next()
        self.assertEqual(self.cfg["cover_mode"], "decoy")
        self.assertEqual(self.cfg["decoy_image"], "excel")

    def test_warns_only_when_something_was_set(self):
        self.assertFalse(self.core.wizard_replaces())
        self.cfg["theme"] = "dark"                          # 간단 설정이 건드리지 않는 것
        self.assertFalse(self.core.wizard_replaces())
        self.cfg["strength"] = 90
        self.assertTrue(self.core.wizard_replaces())

    def test_skip_changes_only_first_run(self):
        before = copy.deepcopy(self.cfg)
        w = self.open("share")
        w.sw["notify_cover"].setChecked(True)
        w.reject()
        before["first_run_done"] = True
        self.assertEqual(self.cfg, before)
        self.assertFalse(w.open_picker)

    def test_nothing_chosen(self):
        w = Wizard(self.core, None, first_run=True)
        self.assertFalse(w.btn_next.isEnabled())

    def test_reopen_keeps_current_settings(self):
        self.cfg.update(first_run_done=True, usage="near", cover_mode="mosaic", strength=33, idle_cover_sec=30,
                        spot_mouse=True)
        self.core.set_scope("mine")
        w = self.open("near", first_run=False)
        self.assertEqual(w.effect(), "mosaic")
        self.assertTrue(w.sw["spot_mouse"].isChecked() and w.sw["idle"].isChecked())
        before = copy.deepcopy(self.cfg)
        w._next()
        self.assertEqual(self.cfg, before)          # 바꾼 것이 없으면 그대로(30초도 1분으로 바뀌지 않는다)
        self.assertEqual(self.core.scope(), "mine")
        self.assertFalse(w.open_picker)

    def test_other_purpose_keeps_what_is_on(self):
        """다시 열어 목적을 바꿔도, 보이는 스위치는 지금 설정이고 그대로 두면 꺼지지 않는다. [되돌리기]도 된다."""
        self.cfg.update(first_run_done=True, usage="near", share_auto=True, notify_cover=True, spot_mouse=True, idle_cover_sec=120)
        before = copy.deepcopy(self.cfg)
        said = []
        self.core.removed.connect(said.append)
        w = self.open("both", first_run=False)
        self.assertTrue(all(w.sw[k].isChecked() for k in ("share_auto", "notify_cover", "spot_mouse", "idle")))
        self.assertEqual(w.idle_min.value(), 2)
        w.sw["share_auto"].setChecked(False)
        w._next()
        self.assertEqual({k for k in before if before[k] != self.cfg[k]}, {"usage", "share_auto"})
        self.assertEqual((said, self.core.undo_text()), (["설정을 바꿨어요"], "간단 설정"))
        self.assertTrue(self.core.undo())
        self.assertEqual(self.cfg, before)

    def test_first_run_leaves_no_undo(self):
        w = self.open("near")
        w._next()
        self.assertFalse(self.core.can_undo())

    def test_cancel_when_reopened(self):
        self.cfg.update(first_run_done=True, usage="near")
        before = copy.deepcopy(self.cfg)
        w = self.open("share", first_run=False)
        w.sw["share_auto"].setChecked(True)
        w.reject()
        self.assertEqual(self.cfg, before)


if __name__ == "__main__":
    unittest.main()
