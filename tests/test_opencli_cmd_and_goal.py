# -*- coding: utf-8 -*-
"""OpenCLI 在 Windows 上绕开 .cmd、2.x JSON 输出解析、偶发失败重试，以及用户原话传到规划提示词。
全部 mock，不调真实 CLI / LLM。"""
import json
import subprocess
from unittest.mock import patch

import pytest

from utils import research
from utils.research import XiaoHongShu, _json_rows, _opencli_argv

URL = "https://www.xiaohongshu.com/search_result/abc?xsec_token=T=&xsec_source="
SHIM = ('@ECHO off\r\nendLocal & goto #_undefined_# 2>NUL || title %COMSPEC% & "%_prog%"  '
        '"%dp0%\\node_modules\\@jackwener\\opencli\\dist\\src\\main.js" %*\r\n')


def _cp(rc, out="", err=""):
    return subprocess.CompletedProcess(["x"], rc, out, err)


def _env(rows):
    return json.dumps({"ok": True, "data": rows}, ensure_ascii=False)


@pytest.fixture
def shim(tmp_path):
    js = tmp_path / "node_modules" / "@jackwener" / "opencli" / "dist" / "src" / "main.js"
    js.parent.mkdir(parents=True)
    js.write_text("", encoding="utf-8")
    cmd = tmp_path / "opencli.cmd"
    cmd.write_text(SHIM, encoding="utf-8")
    return cmd, js


@pytest.fixture
def xhs():
    with patch("utils.research._OPENCLI", "opencli"):
        yield XiaoHongShu(probe=False)


def test_cmd_shim_resolves_to_node_entry(shim):
    cmd, js = shim
    with patch("utils.research.shutil.which", return_value="/bin/node"):
        argv = _opencli_argv(str(cmd))
    assert argv[0] == "/bin/node"
    assert research.os.path.samefile(argv[1], js)


def test_non_cmd_or_unreadable_shim_kept(tmp_path):
    assert _opencli_argv("opencli") == ["opencli"]
    missing = str(tmp_path / "opencli.cmd")
    assert _opencli_argv(missing) == [missing]


def test_url_with_ampersand_never_goes_through_cmd(shim, tmp_path):
    cmd, _ = shim
    with patch("utils.research._OPENCLI", str(cmd)), \
         patch("utils.research.shutil.which", return_value="node"), \
         patch("utils.research.subprocess.run", return_value=_cp(0, _env([]))) as run:
        XiaoHongShu(probe=False).get_comments(URL)
    argv = run.call_args[0][0]
    assert argv[0] == "node" and URL in argv
    # 找不到 node 入口时宁可跳过，也不把 & 交给 cmd.exe
    bare = str(tmp_path / "x" / "opencli.cmd")
    with patch("utils.research._OPENCLI", bare), patch("utils.research.subprocess.run") as run:
        assert XiaoHongShu(probe=False).get_comments(URL) == []
    run.assert_not_called()


def test_json_rows_envelope_and_bare():
    rows = [{"a": 1}]
    assert _json_rows(_env(rows)) == rows
    assert _json_rows(json.dumps(rows)) == rows
    assert _json_rows("- rank: 1\n") is None
    assert _json_rows("") is None
    assert _json_rows('{"ok":false,"error":{}}') is None


def test_search_comments_note_parse_v2_json(xhs):
    def fake(argv, **k):
        kind = argv[2]
        return _cp(0, {
            "search": _env([{"rank": 1, "title": "标题: 带冒号", "url": URL}]),
            "comments": _env([{"rank": 1, "author": "甲", "text": "排队久", "likes": 3}]),
            "note": _env([{"field": "title", "value": "t"}, {"field": "content", "value": "正文"}]),
        }[kind])

    with patch("utils.research.subprocess.run", side_effect=fake), \
         patch("utils.research.urllib.request.urlopen", side_effect=AssertionError("不该走 Jina 兜底")):
        assert xhs.search("x")[0]["title"] == "标题: 带冒号"
        assert xhs.get_comments(URL) == [{"author": "甲", "text": "排队久", "likes": 3}]
        assert xhs.read_note_content(URL)["content"] == "正文"


def test_search_retries_transient_exec_error_once(xhs):
    err = json.dumps({"ok": False, "error": {"code": "COMMAND_EXEC", "message": "masonry collapsed"}})
    ok = _cp(0, _env([{"rank": 1, "title": "t", "url": URL}]))
    with patch("utils.research.time.sleep"), \
         patch("utils.research.subprocess.run", side_effect=[_cp(1, err), ok]) as run:
        assert len(xhs.search("x")) == 1
    assert run.call_count == 2
    with patch("utils.research.time.sleep"), \
         patch("utils.research.subprocess.run", return_value=_cp(1, err)) as run:
        assert xhs.search("x") == []
    assert run.call_count == 2
    assert xhs.connected


def test_goal_text_reaches_planner_context():
    from pipeline.steps.init import step_1_init
    from utils.parsers import _parse_goal
    goal = "厦门4天，第二天全天鼓浪屿"
    with patch("utils.llm.call_deepseek", return_value={"city": "厦门", "days": 4}):
        _, _, _, prefs = _parse_goal(goal)
    assert prefs["goal"] == goal
    with patch("utils.user_prefs.update_from_goal"), patch("utils.user_prefs.get_suggestions", return_value={}):
        assert step_1_init("厦门", 4, preferences=prefs)["goal"] == goal
        assert step_1_init("厦门", 4)["goal"] == "无"
