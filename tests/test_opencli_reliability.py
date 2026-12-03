# -*- coding: utf-8 -*-
"""OpenCLI 小红书调研可靠性：探测 / 熔断 / 超时环境 / 调研步骤快速降级（全部 mock subprocess，不调真实 opencli）。"""
import os
import subprocess
import unittest
from unittest.mock import MagicMock, patch

from utils import research
from utils.research import XiaoHongShu, _parse_opencli_error, probe_opencli

NOISE = "Update available: 1.8.5 -> 1.9.0\nRun: npm i -g @jackwener/opencli\n"

CONNECT_ENVELOPE = (
    NOISE
    + "ok: false\n"
    + "error:\n"
    + "  code: BROWSER_CONNECT\n"
    + '  message: Browser profile "..." is not connected\n'
    + "  help: >-\n"
    + "    Open Chrome and enable the extension.\n"
    + "  exitCode: 69\n"
)

AUTH_ENVELOPE = (
    NOISE
    + "ok: false\n"
    + "error:\n"
    + "  code: AUTH_REQUIRED\n"
    + "  message: Not logged in\n"
    + "  exitCode: 77\n"
)

LOGIN_MSG_ENVELOPE = (
    "ok: false\n"
    "error:\n"
    "  code: COMMAND_FAILED\n"
    "  message: 请先登录小红书\n"
    "  exitCode: 1\n"
)

OTHER_ENVELOPE = "ok: false\nerror:\n  code: PARSE\n  message: bad output\n"


def _cp(rc=0, stdout="", stderr=""):
    return subprocess.CompletedProcess(args=[], returncode=rc, stdout=stdout, stderr=stderr)


def _status_dispatch(statuses, calls):
    """按调用顺序依次返回 daemon status 的输出（用尽后重复最后一个）；记录所有调用参数。"""
    it = iter(statuses)
    last = {"v": statuses[-1]}

    def fake_run(args, *a, **k):
        calls.append(list(args[1:]))
        if args[1:3] == ["daemon", "status"]:
            try:
                last["v"] = next(it)
            except StopIteration:
                pass
            return _cp(0, last["v"])
        return _cp(0, "")

    return fake_run


def _clear_timeout_env():
    os.environ.pop("OPENCLI_BROWSER_CONNECT_TIMEOUT", None)


class TestParseOpencliError(unittest.TestCase):
    def test_envelope_with_update_noise(self):
        code, msg = _parse_opencli_error(CONNECT_ENVELOPE)
        self.assertEqual(code, "BROWSER_CONNECT")
        self.assertEqual(msg, 'Browser profile "..." is not connected')

    def test_no_envelope(self):
        self.assertEqual(_parse_opencli_error(NOISE), ("", ""))
        self.assertEqual(_parse_opencli_error(""), ("", ""))
        self.assertEqual(_parse_opencli_error(None), ("", ""))


class TestProbe(unittest.TestCase):
    def test_not_installed(self):
        with patch("utils.research._find_opencli", return_value=None):
            ok, msg, det = probe_opencli()
        self.assertFalse(ok)
        self.assertEqual(det["code"], "NOT_INSTALLED")

    def test_daemon_not_running_restarts_then_connected(self):
        calls = []
        runner = _status_dispatch(
            ["Daemon: not running", "Daemon: running\nExtension: connected"], calls
        )
        with patch("utils.research._find_opencli", return_value="opencli"), \
             patch("utils.research.subprocess.run", side_effect=runner), \
             patch("utils.research.time.sleep"):
            ok, msg, det = probe_opencli(wait_s=15)
        self.assertTrue(ok)
        self.assertEqual(det["code"], "OK")
        self.assertIn(["daemon", "restart"], calls)

    def test_extension_never_connects_returns_quickly(self):
        calls = []
        runner = _status_dispatch(["Daemon: running\nExtension: not connected"], calls)
        clock = {"t": 0.0}

        def fake_monotonic():
            clock["t"] += 0.5
            return clock["t"]

        with patch("utils.research._find_opencli", return_value="opencli"), \
             patch("utils.research.subprocess.run", side_effect=runner), \
             patch("utils.research.time.sleep"), \
             patch("utils.research.time.monotonic", side_effect=fake_monotonic):
            ok, msg, det = probe_opencli(wait_s=15)
        self.assertFalse(ok)
        self.assertEqual(det["code"], "BROWSER_NOT_CONNECTED")
        self.assertIn("Chrome", msg)
        # daemon 在运行，不应重启
        self.assertNotIn(["daemon", "restart"], calls)
        # 轮询次数有界
        self.assertLessEqual(len([c for c in calls if c[:2] == ["daemon", "status"]]), 40)

    def test_timeout(self):
        with patch("utils.research._find_opencli", return_value="opencli"), \
             patch("utils.research.subprocess.run",
                   side_effect=subprocess.TimeoutExpired(cmd="opencli", timeout=5)):
            ok, msg, det = probe_opencli()
        self.assertFalse(ok)
        self.assertEqual(det["code"], "TIMEOUT")

    def test_check_status_wraps_probe(self):
        with patch("utils.research.probe_opencli",
                   return_value=(True, "OK", {"code": "OK"})) as p:
            self.assertEqual(research.check_opencli_status(), (True, "OK", {"code": "OK"}))
        p.assert_called_once()


class TestBreakerAndEnv(unittest.TestCase):
    def _xhs(self):
        with patch("utils.research._OPENCLI", "opencli"):
            return XiaoHongShu(probe=False)

    def test_connect_error_trips_breaker(self):
        xhs = self._xhs()
        self.assertTrue(xhs.connected)
        with patch("utils.research._OPENCLI", "opencli"), \
             patch("utils.research.subprocess.run",
                   return_value=_cp(69, "", CONNECT_ENVELOPE)) as run:
            self.assertEqual(xhs.search("上海美食"), [])
            self.assertEqual(run.call_count, 1)
            self.assertFalse(xhs.connected)
            self.assertTrue(xhs.unavailable_reason)
            # 熔断后不再起进程
            self.assertEqual(xhs.search("上海攻略"), [])
            self.assertEqual(xhs.get_comments("https://www.xiaohongshu.com/explore/1"), [])
            self.assertEqual(xhs.download_note_images("https://www.xiaohongshu.com/explore/1"), [])
            self.assertEqual(run.call_count, 1)

    def test_exit_69_without_envelope_trips(self):
        xhs = self._xhs()
        with patch("utils.research._OPENCLI", "opencli"), \
             patch("utils.research.subprocess.run", return_value=_cp(69, "", "boom")):
            xhs.search("x")
        self.assertFalse(xhs.connected)

    def test_auth_error_trips_breaker(self):
        xhs = self._xhs()
        with patch("utils.research._OPENCLI", "opencli"), \
             patch("utils.research.subprocess.run",
                   return_value=_cp(77, "", AUTH_ENVELOPE)) as run:
            self.assertEqual(xhs.search("x"), [])
            self.assertFalse(xhs.connected)
            xhs.get_comments("https://www.xiaohongshu.com/explore/1")
            self.assertEqual(run.call_count, 1)

    def test_login_message_trips_breaker(self):
        xhs = self._xhs()
        with patch("utils.research._OPENCLI", "opencli"), \
             patch("utils.research.subprocess.run",
                   return_value=_cp(1, "", LOGIN_MSG_ENVELOPE)):
            xhs.search("x")
        self.assertFalse(xhs.connected)
        self.assertIn("登录", xhs.unavailable_reason)

    def test_other_error_does_not_trip(self):
        xhs = self._xhs()
        with patch("utils.research._OPENCLI", "opencli"), \
             patch("utils.research.subprocess.run", return_value=_cp(1, "", OTHER_ENVELOPE)):
            self.assertEqual(xhs.search("x"), [])
        self.assertTrue(xhs.connected)

    def test_timeout_does_not_trip(self):
        xhs = self._xhs()
        with patch("utils.research._OPENCLI", "opencli"), \
             patch("utils.research.subprocess.run",
                   side_effect=subprocess.TimeoutExpired(cmd="opencli", timeout=60)):
            self.assertEqual(xhs.search("x"), [])
        self.assertTrue(xhs.connected)

    def test_note_falls_back_to_jina_after_trip(self):
        xhs = self._xhs()
        with patch("utils.research._OPENCLI", "opencli"), \
             patch("utils.research.subprocess.run",
                   return_value=_cp(69, "", CONNECT_ENVELOPE)) as run, \
             patch("utils.research.urllib.request.urlopen", side_effect=OSError("offline")):
            res = xhs.read_note_content("https://www.xiaohongshu.com/explore/1")
            self.assertEqual(run.call_count, 1)
            self.assertIn("读取失败", res["content"])
            xhs.read_note_content("https://www.xiaohongshu.com/explore/2")
            self.assertEqual(run.call_count, 1)

    def test_every_call_gets_connect_timeout_env(self):
        xhs = self._xhs()
        envs = []

        def fake_run(args, *a, **k):
            envs.append(k.get("env"))
            return _cp(0, "")

        with patch("utils.research._OPENCLI", "opencli"), \
             patch.dict("os.environ", {}), \
             patch("utils.research.subprocess.run", side_effect=fake_run), \
             patch("utils.research.urllib.request.urlopen", side_effect=OSError("offline")):
            _clear_timeout_env()
            xhs.search("x")
            xhs.get_comments("https://www.xiaohongshu.com/explore/1")
            xhs.download_note_images("https://www.xiaohongshu.com/explore/1")
            xhs.read_note_content("https://www.xiaohongshu.com/explore/1")
        self.assertGreaterEqual(len(envs), 4)
        for e in envs:
            self.assertEqual(e["OPENCLI_BROWSER_CONNECT_TIMEOUT"], "15")

    def test_user_timeout_respected(self):
        with patch.dict("os.environ", {"OPENCLI_BROWSER_CONNECT_TIMEOUT": "30"}):
            self.assertEqual(research._opencli_env()["OPENCLI_BROWSER_CONNECT_TIMEOUT"], "30")
        with patch.dict("os.environ", {}):
            _clear_timeout_env()
            self.assertEqual(research._opencli_env()["OPENCLI_BROWSER_CONNECT_TIMEOUT"], "15")

    def test_probe_commands_use_env(self):
        calls_env = []

        def fake_run(args, *a, **k):
            calls_env.append(k.get("env"))
            return _cp(0, "Daemon: running\nExtension: connected")

        with patch("utils.research._find_opencli", return_value="opencli"), \
             patch("utils.research.subprocess.run", side_effect=fake_run), \
             patch("utils.research.time.sleep"):
            probe_opencli()
        self.assertTrue(calls_env)
        for e in calls_env:
            self.assertIn("OPENCLI_BROWSER_CONNECT_TIMEOUT", e)

    def test_init_probe_failure_sets_unavailable(self):
        with patch("utils.research._OPENCLI", "opencli"), \
             patch("utils.research.probe_opencli",
                   return_value=(False, "插件未连接", {"code": "BROWSER_NOT_CONNECTED"})):
            xhs = XiaoHongShu()
        self.assertFalse(xhs.connected)
        self.assertIn("插件未连接", xhs.unavailable_reason)

    def test_init_probe_false_skips_probe(self):
        with patch("utils.research._OPENCLI", "opencli"), \
             patch("utils.research.probe_opencli") as p:
            xhs = XiaoHongShu(probe=False)
        p.assert_not_called()
        self.assertTrue(xhs.connected)


class TestStepResearchFailFast(unittest.TestCase):
    def test_unavailable_xhs_skips_everything_and_reports(self):
        from pipeline.steps.research import step_2_research
        xhs = MagicMock()
        xhs.connected = False
        xhs.unavailable_reason = "Chrome 插件未连接"
        events = []
        ctx = {"city": "上海", "multi_cities": ["上海"]}
        with patch("pipeline.steps.research.time.sleep"):
            out = step_2_research(
                ctx, xhs=xhs,
                progress_callback=lambda s, m, p: events.append((s, m, p)),
            )
        self.assertEqual(xhs.search.call_count, 0)
        self.assertEqual(xhs.read_note_content.call_count, 0)
        self.assertEqual(out["preferences"]["research_source"], "default_pois")
        msgs = [m for s, m, p in events if s == "research"]
        self.assertTrue(
            any("小红书不可用" in m and "Chrome 插件未连接" in m and "内置推荐库" in m for m in msgs),
            msgs,
        )


if __name__ == "__main__":
    unittest.main()
