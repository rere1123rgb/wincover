# -*- coding: utf-8 -*-
"""원격 접속을 알아채는 규칙과, 그때 가림막이 캡처(=원격 화면)에 찍히는지."""
import os
import sys
import unittest
from unittest import mock

import sandbox  # noqa: E402,F401
from wincover import config, engine as eng     # noqa: E402


def session(procs, lines):
    with mock.patch.object(eng, "process_cmdline", lambda pid: lines.get(pid)):
        return eng.remote_session([(name, pid, 0) for name, pid in procs])


class RemoteSessionTest(unittest.TestCase):
    def test_rustdesk_only_while_connected(self):
        exe = '"C:\\Program Files\\RustDesk\\RustDesk.exe" '
        procs = [("rustdesk.exe", 1), ("rustdesk.exe", 2)]
        self.assertEqual(session(procs, {1: exe + "--service", 2: exe + "--tray"}), (False, set()))
        self.assertEqual(session(procs, {1: exe + "--tray", 2: exe + "--cm"}), (True, set()))

    def test_unreadable_process_is_not_a_connection(self):
        self.assertEqual(session([("rustdesk.exe", 7)], {}), (False, {7}))

    def test_chrome_remote_desktop(self):
        self.assertEqual(session([("remoting_host.exe", 1)], {}), (False, set()))
        self.assertEqual(session([("remoting_desktop.exe", 2)], {}), (True, set()))

    def test_program_list(self):
        self.assertIn((os.path.basename(sys.executable).lower(), os.getpid(), os.getppid()), eng.process_table())

    def test_watcher_tells_only_changes(self):
        """막 켜져서 아직 못 읽은 프로그램은 한 번 더 보고, 접속이 시작·종료될 때만 엔진에 알린다."""
        e, told, looks = eng.Engine(dict(config.DEFAULTS)), [], []
        idle, busy = [("a.exe", 1, 0)], [("a.exe", 1, 0), ("rustdesk.exe", 5, 1)]
        tables, lines = iter([idle, busy, busy, [], idle, idle]), iter([None, "rustdesk.exe --cm"])     # [] = 목록을 못 받음
        with mock.patch.object(eng, "process_table", lambda: next(tables)), \
                mock.patch.object(eng, "process_cmdline", lambda _pid: next(lines)), \
                mock.patch.object(e, "post", lambda *c: told.append((c, e._remote_proc))), \
                mock.patch.object(e, "_watch_pause", lambda: looks.append(e._remote_proc) or len(looks) == 6):
            e._watch()
        self.assertEqual(looks, [False, False, True, True, False, False])
        self.assertEqual(told, [(("watch",), True), (("watch",), False)])

    def test_own_command_line_is_readable(self):
        self.assertIn("python", (eng.process_cmdline(os.getpid()) or "").lower())


class InCaptureTest(unittest.TestCase):
    def engine(self, **cfg):
        c = dict(config.DEFAULTS)
        c.update(cfg)
        return eng.Engine(c)

    def cover(self, **kw):
        o = eng.Overlay(1, "t", "panel" if kw.get("full_monitor") else "window", (0, 0, 10, 10))
        for k, v in kw.items():
            setattr(o, k, v)
        return o

    def test_mine_shows_in_capture_only_while_remote(self):
        e = self.engine(capture_blur=False)
        self.assertFalse(e._in_capture(self.cover()))
        self.assertEqual(e.helper_affinity(), eng.WDA_EXCLUDEFROMCAPTURE)
        e.remote_on = True
        self.assertTrue(e._in_capture(self.cover()) and e.window_mode)
        self.assertEqual(e.helper_affinity(), eng.WDA_NONE)

    def test_manual_remote_option(self):
        e = self.engine(capture_blur=False, remote_view=True)
        self.assertTrue(e._in_capture(self.cover()))

    def test_monitor_cover_stays_out_without_a_visible_way_to_release(self):
        e = self.engine(capture_blur=False)
        e.remote_on = True
        self.assertFalse(e._in_capture(self.cover(full_monitor=True)))
        self.assertTrue(e._in_capture(self.cover(full_monitor=True, special="panic")))

    def test_share_only_cover_is_in_capture(self):
        e = self.engine(capture_blur=False, capture_only_all=True)
        for c in (self.cover(), self.cover(kind="panel"), self.cover(full_monitor=True)):
            self.assertTrue(e._in_capture(c) and e.window_mode and e._only_shared(c))
        # 보스 키와 자리 비움은 내 화면을 가리려고 쓰는 것이다
        self.assertFalse(e._only_shared(self.cover(full_monitor=True, special="panic")))
        e.idle = True
        self.assertFalse(e._only_shared(self.cover()))

    def test_gpu_is_not_given_effects_it_cannot_draw(self):
        e = self.engine(cover_mode="solid")
        e.gpu_available = True
        o = self.cover(gpu=mock.Mock())
        with mock.patch.object(e, "_rect_of", return_value=(0, 0, 10, 10)), \
                mock.patch.object(e, "_gpu_params", return_value=(p := mock.Mock(view=0, nspots=0))):
            e._gpu_push(o)
            o.gpu.set.assert_not_called()
            e.cfg["cover_mode"] = "blur"
            e._gpu_push(o)
        o.gpu.set.assert_called_once_with(p, force=False)

    def test_fading_takes_the_same_time_on_a_busy_pc(self):
        e, o, now = self.engine(fade=True), self.cover(fading_out=True), [100.0]
        with mock.patch.object(eng.time, "monotonic", lambda: now[0]):
            self.assertFalse(e._fade_step(o))
            first = o.alpha
            self.assertLess(first, 1.0)
            self.assertFalse(e._fade_step(o))               # 같은 순간에 또 불려도 더 빨라지지 않고
            self.assertEqual(o.alpha, first)
            now[0] += 0.03
            self.assertFalse(e._fade_step(o))
            now[0] += 0.3                                   # 늦게 불리면 그만큼 한꺼번에
            self.assertTrue(e._fade_step(o))
            o.alpha, o.fading_out = 0.4, False              # 다시 보일 때는 바로 진하게
            self.assertTrue(e._fade_step(o) and o.alpha == 1.0)

    def test_mouse_area(self):
        """그림으로 가릴 때 마우스 주변은 GPU 로 연다. '공유 화면만'·자리 비움 가림에는 열지 않는다."""
        e = self.engine(cover_mode="decoy")
        e.gpu_available = True
        o = self.cover()
        self.assertFalse(e._want_gpu(o, e._st(o)))                  # 가만히 있는 그림은 한 번 그리면 끝
        e.cfg["spot_mouse"] = True
        for mode in ("decoy", "solid", "image", "blur", "mosaic", "near"):
            e.cfg["cover_mode"] = mode
            self.assertTrue(e._want_gpu(o, e._st(o)) and e._spot_on(o), mode)
        e.cfg["capture_only_all"] = True                            # 나에게는 이미 모두 보인다
        self.assertFalse(e._spot_on(o))
        self.assertEqual(e._spots(o, (-9999, -9999, 99999, 99999)), [])
        e.cfg["capture_only_all"] = False
        e.idle, e.away = True, "solid"
        self.assertFalse(e._spot_on(o) or e._want_gpu(o, e._st(o)))

    def test_picture_is_redrawn_only_when_it_changes(self):
        e = self.engine(cover_mode="solid", color="#102030", cover_text="비공개")
        o, at = self.cover(), (0, 0, 60, 40)
        key, paint = e._flat(o, e._st(o), at)
        d = eng.Dib(60, 40)
        self.addCleanup(d.free)
        paint(d)
        self.assertEqual(bytes(d.buffer())[:3], b"\x30\x20\x10")     # BGR
        self.assertEqual(e._flat(o, e._st(o), at)[0], key)
        e.cfg["cover_text"] = "회의 중"
        self.assertNotEqual(e._flat(o, e._st(o), at)[0], key)
        self.assertNotEqual(e._flat(o, e._st(o), (0, 0, 61, 40))[0], key)

    def test_reason_for_an_unreadable_window(self):
        e = self.engine(cover_mode="decoy", spot_mouse=True)
        o = self.cover(target=5)
        with mock.patch.object(eng, "needs_admin", return_value=True) as na, mock.patch.object(eng, "window_pid", return_value=9):
            e._check_spot(o, True, False, False)
            self.assertEqual((o.spot_ok, o.admin), (False, True))      # 마우스를 올려 보기 전에도 안다
            e._check_spot(o, True, True, True)
            self.assertTrue(o.spot_ok)                                  # 받아지면(화면에서 받는 방식 등) 알리지 않는다
            e._check_spot(o, True, True, False)
            self.assertFalse(o.spot_ok)
            e._check_spot(o, False, False, False)
            self.assertTrue(o.spot_ok)
            na.assert_called_once()

    def test_own_process_needs_no_admin(self):
        self.assertFalse(eng.needs_admin(os.getpid()))


class OwnedWindowTest(unittest.TestCase):
    """가린 창이 띄운 창: 대화상자는 가리고, 메뉴·그림자는 그대로 둔다."""
    def kind(self, ex=0, cls="#32770", rect=(100, 100, 400, 200), owner=10):
        e = eng.Engine(dict(config.DEFAULTS))
        e.overlays[10] = eng.Overlay(10, "t")
        u = mock.Mock()
        u.GetWindow.side_effect = lambda h, _: owner if h == 20 else 0
        u.IsWindowVisible.return_value, u.IsIconic.return_value = 1, 0
        u.GetWindowLongPtrW.return_value = ex
        u.GetClassNameW.side_effect = lambda h, buf, n: setattr(buf, "value", cls)
        with mock.patch.object(eng, "user32", u), mock.patch.object(eng, "is_cloaked", lambda h: False), \
                mock.patch.object(eng, "_dpi_scale", lambda h: 1.0), \
                mock.patch.object(eng, "frame_rect", lambda h: rect if h == 20 else (0, 0, 800, 600)):
            return e._owned_kind(20)

    def test_kinds(self):
        self.assertEqual(self.kind(), (10, "dialog"))
        self.assertEqual(self.kind(owner=99), (None, None))                 # 가리지 않은 창의 것
        self.assertEqual(self.kind(cls="#32768"), (10, "menu"))
        self.assertEqual(self.kind(ex=eng.WS_EX_NOACTIVATE), (10, "menu"))
        self.assertEqual(self.kind(rect=(0, 0, 60, 20)), (10, "menu"))
        self.assertEqual(self.kind(ex=eng.WS_EX_TRANSPARENT), (None, None))
        shadow = (-10, -10, 820, 620)
        self.assertEqual(self.kind(ex=eng.WS_EX_LAYERED, rect=shadow), (None, None))
        self.assertEqual(self.kind(rect=shadow), (10, "dialog"))


if __name__ == "__main__":
    unittest.main()
