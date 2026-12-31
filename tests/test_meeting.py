# -*- coding: utf-8 -*-
"""방송·회의 중인지 가리기, 그때 켜고 끄기, '현재 창 가리기' 단축키."""
import os
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

import sandbox  # noqa: E402,F401
from wincover import config, engine as eng, meeting         # noqa: E402

APPS = set(meeting.DEFAULT)


class RulesTest(unittest.TestCase):
    def setUp(self):
        self.users, self.sound = {}, set()          # 마이크를 쓰는 프로그램: 시작한 시각 / 소리를 내는 프로세스
        self.keys = {}                              # 프로세스 번호 -> (기록에 적히는 이름들, 켜진 시각)
        for name, fn in (("device_users", lambda: dict(self.users)), ("sounding_pids", lambda: set(self.sound)),
                         ("process_keys", lambda pid: self.keys.get(pid, (set(), 0)))):
            p = mock.patch.object(meeting, name, fn)
            p.start()
            self.addCleanup(p.stop)
        self.w = meeting.Watcher()
        self.addCleanup(self.w.close)

    def check(self, *procs, now=0.0):
        return self.w.check(APPS, list(procs), now)

    def test_broadcast_programs_count_while_running(self):
        self.assertEqual(self.check(("explorer.exe", 4, 0)), "")
        self.assertEqual(self.check(("obs64.exe", 9, 4)), "obs64.exe")

    def test_messenger_needs_the_microphone(self):
        discord = ("discord.exe", 7, 4)
        self.keys[7] = ({"c:#discord.exe"}, 100)
        self.assertEqual(self.check(discord), "")
        self.users["c:#other.exe"] = 150
        self.assertEqual(self.check(discord), "")
        self.users["c:#discord.exe"] = 90           # 켜지기 전의 기록: 갑자기 꺼졌을 때 남은 것
        self.assertEqual(self.check(discord), "")
        self.users["c:#discord.exe"] = 150
        self.assertEqual(self.check(discord), "discord.exe")

    def test_store_app_and_its_parts(self):
        self.keys[21] = ({"c:#x#ms-teams_modulehost.exe", "msteams_8wekyb3d8bbwe"}, 10)
        self.users["msteams_8wekyb3d8bbwe"] = 20
        self.assertEqual(self.check(("ms-teams.exe", 20, 4), ("ms-teams_modulehost.exe", 21, 20)), "ms-teams.exe")

    def test_web_view_belongs_to_the_program_that_started_it(self):
        procs = [("ms-teams.exe", 1, 0), ("msedgewebview2.exe", 2, 1), ("msedgewebview2.exe", 3, 2),
                 ("notes.exe", 5, 0), ("msedgewebview2.exe", 6, 5)]
        self.assertEqual(meeting.owners(APPS, procs), {1: "ms-teams.exe", 2: "ms-teams.exe", 3: "ms-teams.exe"})

    def test_program_started_from_a_messenger_is_its_own(self):
        procs = [("discord.exe", 1, 0), ("whale.exe", 2, 1), ("game.exe", 3, 1)]
        self.assertEqual(meeting.owners(APPS, procs), {1: "discord.exe", 2: "whale.exe"})

    def test_web_views_in_a_circle(self):
        procs = [("msedgewebview2.exe", 1, 2), ("msedgewebview2.exe", 2, 1)]    # 번호가 다시 쓰이면 생길 수 있다
        self.assertEqual(meeting.owners(APPS, procs), {})

    def test_zoom_sharing_host(self):
        self.assertEqual(self.check(("zoom.exe", 1, 0)), "")
        self.assertEqual(self.check(("zoom.exe", 1, 0), ("cpthost.exe", 2, 1)), "zoom.exe")

    def test_call_sound_without_a_microphone(self):
        discord = ("discord.exe", 7, 4)
        self.sound = {7}
        self.assertEqual([bool(self.check(discord, now=t)) for t in (0, 2, 4, 6)], [False, False, False, True])
        self.sound = set()
        self.assertEqual(self.check(discord, now=8), "")
        self.sound = {7}                            # 알림음: 짧다
        self.assertEqual(self.check(discord, now=10), "")
        self.assertEqual(self.check(discord, now=14), "")

    def test_sound_that_just_began(self):
        """막 나기 시작한 소리는 통화인지 아직 모른다. 프로그램을 껐다 켜면 처음부터 다시 듣는다."""
        discord, seen, self.sound = ("discord.exe", 7, 4), [], {7}
        for t, procs in ((0, [discord]), (4, [discord]), (6, []), (8, [discord]), (14, [discord])):
            seen.append((self.check(*procs, now=t), self.w.unsure))
        self.assertEqual(seen, [("", True), ("", True), ("", False), ("", True), ("discord.exe", True)])

    def test_browser_sound_is_not_a_call(self):
        self.sound = {7}
        self.assertEqual([self.check(("chrome.exe", 7, 4), now=t) for t in (0, 4, 8, 12)], [""] * 4)

    def test_real_calls_answer(self):
        """진짜 기록·소리 목록을 읽어도 오류가 없다."""
        mock.patch.stopall()
        self.assertIsInstance(meeting.device_users(), dict)
        self.assertIsInstance(meeting.sounding_pids(), set)
        keys, born = meeting.process_keys(os.getpid())
        self.assertTrue(born > 0 and any(k.endswith("#" + os.path.basename(sys.executable).lower()) or "python" in k
                                         for k in keys))


class EngineCase(unittest.TestCase):
    def setUp(self):
        cfg = dict(config.DEFAULTS, share_auto=True)
        self.e = e = eng.Engine(cfg)
        self.fired = []
        e._fire = lambda name, data: self.fired.append((name, data))
        for name in ("sync_all", "_notify", "_kick", "_sync_titles"):
            setattr(e, name, lambda *a, **k: None)
        p = mock.patch.object(eng, "log", lambda *_: None)
        p.start()
        self.addCleanup(p.stop)
        self.now = [100.0]
        p = mock.patch.object(eng.time, "monotonic", lambda: self.now[0])
        p.start()
        self.addCleanup(p.stop)

    def cover(self, i, on):
        o = self.e.overlays[i] = SimpleNamespace(id=i, enabled=on, special=None, last=1)
        return o


class SharingTest(EngineCase):
    def end(self):
        self.now[0] += eng.SHARE_HOLD + 1
        self.e._set_sharing("")

    def test_only_what_the_meeting_turned_on_goes_off(self):
        a, b = self.cover(1, True), self.cover(2, False)
        self.e._set_sharing("zoom.exe")
        self.assertEqual((a.enabled, b.enabled, self.e.sharing), (True, True, True))
        self.end()
        self.assertEqual((a.enabled, b.enabled, self.e.sharing), (True, False, False))
        self.assertEqual(self.fired, [("sharing", (True, "zoom.exe", 1)), ("sharing", (False, "", 1))])

    def test_short_gap_does_not_uncover(self):
        b = self.cover(2, False)
        self.e._set_sharing("discord.exe")
        self.now[0] += eng.SHARE_HOLD - 1
        self.e._set_sharing("")
        self.assertTrue(b.enabled and self.e.sharing)
        self.e._set_sharing("discord.exe")
        self.now[0] += eng.SHARE_HOLD - 1
        self.e._set_sharing("")
        self.assertTrue(b.enabled and self.e.sharing)

    def test_program_taken_off_the_list_ends_at_once(self):
        b = self.cover(2, False)
        self.e._set_sharing("discord.exe")
        self.e.cfg["share_apps"] = ["zoom.exe"]
        self.e._set_sharing("")
        self.assertFalse(b.enabled or self.e.sharing)

    def test_another_program_takes_over(self):
        b = self.cover(2, False)
        self.e._set_sharing("discord.exe")
        self.e._set_sharing("obs64.exe")
        self.assertEqual((self.e.sharing_app, b.enabled, len(self.fired)), ("obs64.exe", True, 1))

    def test_turning_the_option_off_leaves_covers(self):
        b = self.cover(2, False)
        self.e._set_sharing("discord.exe")
        self.e.cfg["share_auto"] = False
        self.e._scan_share_apps()
        self.assertEqual((b.enabled, self.e.sharing, self.e.sharing_app), (True, False, ""))

    def test_notifications_alone(self):
        """자동 가리기를 꺼 두어도 알림 자리는 방송·회의 중에만 가릴 수 있다."""
        e, b = self.e, self.cover(2, False)
        e.cfg.update(share_auto=False, notify_cover=True, notify_only_sharing=True)
        e._share_now = "obs64.exe"
        e._scan_share_apps()
        self.assertEqual((e._share_now, e._meeting(), e.sharing, b.enabled), ("obs64.exe", True, False, False))
        e._share_now = ""
        self.assertTrue(e._meeting())
        self.now[0] += eng.SHARE_HOLD + 1
        self.assertFalse(e._meeting())
        e.cfg["notify_cover"] = False
        e._scan_share_apps()
        self.assertIsNone(e._share_now)

    def test_waits_until_saved_covers_are_back(self):
        self.e._born, self.e._ready, self.e._share_now = self.now[0], False, "obs64.exe"
        b = self.cover(2, False)
        self.e._scan_share_apps()
        self.assertFalse(b.enabled)
        self.e._ready = True
        self.e._scan_share_apps()
        self.assertTrue(b.enabled)


    def test_covered_until_the_first_answer(self):
        """막 켜서 회의 중인지 아직 모르면, 끄라고 해도 가리던 것은 첫 대답을 들을 때까지 가린다."""
        self.e._ready = True
        for app in ("", "obs64.exe"):
            a = self.e.overlays[-1] = eng.Overlay(-1, "영역 1", "panel", (0, 0, 9, 9))
            a.enabled = True
            self.e._share_now = None
            self.e._set_up(a, {"enabled": False})
            self.e._scan_share_apps()
            self.assertTrue(a.enabled)
            self.e._share_now = app
            self.e._scan_share_apps()
            self.assertEqual((a.enabled, self.e.sharing, len(self.fired)), (bool(app), bool(app), bool(app)))      # 회의가 없었으면 조용히 끈다
        self.end()
        self.assertFalse(a.enabled)
        a.enabled, self.e._share_now = True, ""
        self.e._set_up(a, {"enabled": False})           # 회의가 없는 것을 알면 바로 끈다
        self.assertFalse(a.enabled)


class WindowHotkeyTest(EngineCase):
    def press(self, fg, pickable=True):
        with mock.patch.object(eng.user32, "GetForegroundWindow", lambda: fg), \
                mock.patch.object(eng.user32, "GetAncestor", lambda h, _f: h), \
                mock.patch.object(eng, "is_pickable", lambda _h: pickable), \
                mock.patch.object(eng, "window_label", lambda _h: "x"):
            self.e._on_window_hotkey()
        return self.fired[-1][1]

    def test_on_off_on(self):
        def add(h, _label):
            o = self.e.overlays.get(h) or self.cover(h, False)
            o.enabled = True
            return o
        self.e._add = add
        self.assertEqual([self.press(5), self.press(5), self.press(5)], ["on", "off", "on"])
        self.assertTrue(self.e.overlays[5].enabled)

    def test_nothing_to_cover(self):
        self.e._add = mock.Mock()
        self.assertIsNone(self.press(0))
        self.assertIsNone(self.press(8, pickable=False))
        self.e._add.assert_not_called()

    def test_choice_during_a_meeting_stays(self):
        self.e._add = lambda h, _l: self.e.overlays[h]
        o = self.cover(5, False)
        self.e._set_sharing("zoom.exe")
        self.assertTrue(o.enabled)
        self.press(5)                               # 회의 중에 직접 껐다
        o.enabled = True                            # 다시 직접 켰다
        self.now[0] += eng.SHARE_HOLD + 1
        self.e._set_sharing("")
        self.assertTrue(o.enabled)


if __name__ == "__main__":
    unittest.main()
