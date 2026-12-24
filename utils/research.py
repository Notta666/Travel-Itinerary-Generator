"""
小红书调研工具模块
==================
核心引擎：
  1. OpenCLI — 基于 Chrome 扩展，负责抓取真实笔记与评论。
  2. LLM 仿真（降级兜底）— 当 OpenCLI 未连接或抓取失败时，大模型自动生成高仿真笔记与防雷评价。

使用方式:
    from utils.research import XiaoHongShu
    xhs = XiaoHongShu()
    notes = xhs.search("上海美食推荐", limit=5)
"""
import subprocess
import json
import re
import os
import time
import shutil
import base64
import tempfile
import threading
import urllib.parse
import urllib.request


def _find_opencli():
    """查找 opencli 可执行文件路径"""
    which = shutil.which("opencli")
    if which:
        absp = os.path.abspath(which)
        # Windows: prefer .cmd wrapper over bare shell script
        if os.name == "nt":
            cmd_path = absp + ".cmd"
            if os.path.isfile(cmd_path):
                return cmd_path
        return absp
    candidates = [
        os.path.expanduser("~/AppData/Roaming/npm/opencli"),
        os.path.expanduser("~/AppData/Roaming/npm/opencli.cmd"),
        os.path.expanduser("~/.npm-global/bin/opencli"),
        os.path.expanduser("~/.npm-global/bin/opencli.cmd"),
    ]
    for p in candidates:
        abs_p = os.path.abspath(p)
        if abs_p.endswith(".cmd") and os.path.isfile(abs_p):
            return abs_p
        if os.path.isfile(abs_p):
            # On Windows, try .cmd variant first
            if os.name == "nt":
                cmd_p = abs_p + ".cmd"
                if os.path.isfile(cmd_p):
                    return cmd_p
            return abs_p
        if os.path.isfile(abs_p + ".cmd"):
            return abs_p + ".cmd"
    return None


_OPENCLI = _find_opencli()

_CMD_META = set('&|<>^%"')


def _opencli_argv(path):
    """opencli 的启动命令前缀。

    Windows 上 opencli.cmd 会让 cmd.exe 再解析一遍参数：笔记 URL 里的 `&` 被当成命令分隔符，
    命令以退出码 1 结束（URL 来自网页，也有命令注入风险）。所以从 .cmd 里取出真正的 JS 入口，
    直接用 node 启动；取不到时退回原路径。
    """
    if not path or not path.lower().endswith(".cmd"):
        return [path]
    base = os.path.dirname(path)
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            m = re.search(r'"%(?:~dp0|dp0%)\\?([^"%]+\.[cm]?js)"', f.read())
    except OSError:
        m = None
    if m:
        script = os.path.join(base, *m.group(1).split("\\"))
        local_node = os.path.join(base, "node.exe")
        node = local_node if os.path.isfile(local_node) else shutil.which("node")
        if node and os.path.isfile(script):
            return [node, script]
    return [path]


def _ensure_default_profile():
    """OpenCLI 默认 profile 自愈：若默认 profile 未连接但存在已连接 profile，自动切换默认。

    背景：Chrome 重启/换 profile 后，opencli 连接的 Browser Bridge profile 会变化，
    但默认 profile 仍指向旧的已断开 profile，导致 xiaohongshu search 全部
    BROWSER_CONNECT 失败（0 结果降级）。此函数在搜索前自动修复。
    返回: (fixed: bool, detail: str)
    """
    opencli_path = _find_opencli()
    if not opencli_path:
        return False, "opencli not installed"
    try:
        r = subprocess.run(
            _opencli_argv(opencli_path) + ["profile", "list"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=10,
            env=_opencli_env()
        )
        out = (r.stdout or "") + (r.stderr or "")
        # 找到已连接 profile（含 default 标记）
        connected = []
        json_profiles = None
        for obj in _iter_json_objects(out):
            data = obj.get("data")
            if isinstance(data, dict) and isinstance(data.get("profiles"), list):
                json_profiles = data["profiles"]
                break
        if json_profiles is not None:
            for p in json_profiles:
                if isinstance(p, dict) and p.get("connected"):
                    name = str(p.get("contextId") or p.get("name") or "").strip()
                    if name:
                        connected.append((name, bool(p.get("default"))))
        else:
            for line in out.splitlines():
                line = line.strip()
                if "— connected" in line or "- connected" in line:
                    name = line.split()[0].strip()
                    is_default = "default" in line
                    connected.append((name, is_default))
        if not connected:
            return False, "no connected profile"
        # 默认已指向已连接 profile → 无需修复
        for name, is_default in connected:
            if is_default:
                return False, f"default ok ({name})"
        # 默认未连接 → 切换到第一个已连接 profile
        target = connected[0][0]
        subprocess.run(
            _opencli_argv(opencli_path) + ["profile", "use", target],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=10,
            env=_opencli_env()
        )
        return True, f"auto-switched default to {target}"
    except Exception as e:
        return False, f"profile check error: {e}"


_CONNECT_TIMEOUT_DEFAULT = "15"


def _opencli_env():
    """opencli 子进程环境：把浏览器连接等待从默认 45s 缩到 15s（用户已设置则尊重）。"""
    env = os.environ.copy()
    env.setdefault("OPENCLI_BROWSER_CONNECT_TIMEOUT", _CONNECT_TIMEOUT_DEFAULT)
    return env


def _iter_json_objects(text):
    """依次产出 text 中可解析的 JSON 对象（dict）：先整段，再逐行（以 { 开头的行）。"""
    if not text:
        return
    candidates = [text.strip()]
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("{"):
            candidates.append(line)
    for cand in candidates:
        try:
            obj = json.loads(cand)
        except (ValueError, TypeError):
            continue
        if isinstance(obj, dict):
            yield obj


def _json_rows(text):
    """取 `-f json` 输出里的记录列表（1.x 为裸数组，2.x 包在 {"ok":true,"data":[...]} 里）；不是 JSON 返回 None。"""
    try:
        data = json.loads((text or "").strip())
    except (ValueError, TypeError):
        return None
    if isinstance(data, dict):
        data = data.get("data")
    if not isinstance(data, list):
        return None
    return [x for x in data if isinstance(x, dict)]


def _parse_daemon_status(out):
    """解析 `opencli daemon status` 输出（1.x 文本 / 2.x JSON 信封）。
    返回 (running: bool | None, extension_connected: bool)。"""
    for obj in _iter_json_objects(out):
        data = obj.get("data")
        if isinstance(data, dict):
            if "running" in data:
                running = bool(data["running"])
            elif "pid" in data:
                running = True
            else:
                running = None
            return running, bool(data.get("extensionConnected"))
    out = out or ""
    if "Daemon: not running" in out or "Daemon: stopped" in out:
        running = False
    elif "Daemon: running" in out:
        running = True
    else:
        running = None
    return running, "Extension: connected" in out


def _parse_opencli_error(text):
    """从 opencli 的 stderr/stdout 中解析错误信封（2.x JSON / 1.x YAML），返回 (code, message)；无则 ("", "")。"""
    if not text:
        return "", ""
    for obj in _iter_json_objects(text):
        err = obj.get("error")
        if isinstance(err, dict):
            return str(err.get("code") or ""), str(err.get("message") or "")
    if not re.search(r"^\s*error:\s*$", text, re.MULTILINE):
        return "", ""
    code_m = re.search(r"^\s+code:\s*(.+?)\s*$", text, re.MULTILINE)
    msg_m = re.search(r"^\s+message:\s*(.+?)\s*$", text, re.MULTILINE)
    code = code_m.group(1).strip().strip("'\"") if code_m else ""
    msg = msg_m.group(1).strip().strip("'") if msg_m else ""
    if len(msg) >= 2 and msg.startswith('"') and msg.endswith('"'):
        msg = msg[1:-1]
    return code, msg


_NOT_CONNECTED_MSG = "OpenCLI Chrome 插件未连接！请先打开 Chrome 浏览器，并确保 OpenCLI 扩展程序已启用且处于已连接状态（可打开小红书网页后重试）。"


def probe_opencli(wait_s=15):
    """
    探测 OpenCLI 是否可用：已安装 → daemon 运行（未运行则自动重启）→ Chrome 扩展已连接。
    返回: (ok: bool, message: str, details: dict)，details["code"] 为
    OK / NOT_INSTALLED / BROWSER_NOT_CONNECTED / TIMEOUT / EXCEPTION。
    """
    opencli_path = _find_opencli()
    if not opencli_path:
        return False, "未在系统中检测到 OpenCLI 命令。请使用 npm 命令全局安装：npm install -g @jackwener/opencli", {"code": "NOT_INSTALLED"}

    env = _opencli_env()

    def _run(args, timeout):
        return subprocess.run(
            _opencli_argv(opencli_path) + args,
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=timeout, env=env,
        )

    def _status():
        r = _run(["daemon", "status"], 8)
        return (r.stdout or "") + (r.stderr or "")

    try:
        out = _status()
        running, connected = _parse_daemon_status(out)
        if running is False:
            print("  🔧 OpenCLI 后台服务未运行，正在自动启动...")
            try:
                _run(["daemon", "restart"], 15)
            except subprocess.TimeoutExpired:
                pass
            out = _status()
            _, connected = _parse_daemon_status(out)

        deadline = time.monotonic() + max(wait_s, 0)
        tries = 0
        max_tries = max(int(wait_s), 1)
        while not connected and tries < max_tries and time.monotonic() < deadline:
            time.sleep(1)
            tries += 1
            out = _status()
            _, connected = _parse_daemon_status(out)

        # 默认 profile 自愈：避免默认 profile 指向已断开连接
        fixed, detail = _ensure_default_profile()
        if fixed:
            print(f"  🔧 OpenCLI 默认 profile 自愈: {detail}")

        if connected:
            return True, "OpenCLI 服务及 Chrome 插件连通正常！", {"code": "OK"}
        return False, _NOT_CONNECTED_MSG, {"code": "BROWSER_NOT_CONNECTED"}
    except subprocess.TimeoutExpired:
        return False, "OpenCLI 服务响应超时，请检查 OpenCLI daemon 及 Chrome 扩展程序是否处于运行状态。", {"code": "TIMEOUT"}
    except FileNotFoundError:
        return False, "未在系统中检测到 OpenCLI 命令。请使用 npm 命令全局安装：npm install -g @jackwener/opencli", {"code": "NOT_INSTALLED"}
    except Exception as e:
        return False, f"OpenCLI 检查发生异常: {str(e)}", {"code": "EXCEPTION"}


def check_opencli_status():
    """
    检查 OpenCLI 是否安装，以及 Chrome 扩展是否连接（供网页端提示用）。
    返回: (ok: bool, message: str, details: dict)
    """
    return probe_opencli()


def _safe_jina_url(url):
    """校验 Jina Reader 输入 URL 的合法性（必须为 http/https 且不含控制字符）"""
    if not isinstance(url, str) or not url:
        return None
    if not re.match(r'^https?://', url, re.IGNORECASE):
        return None
    if any(ord(c) < 32 for c in url):
        return None
    return url


class XiaoHongShu:
    """小红书搜索工具（OpenCLI 核心 + LLM 降级）"""

    def __init__(self, probe=True):
        self.connected = bool(_OPENCLI)
        self.unavailable_reason = "" if self.connected else "未找到 OpenCLI"
        self._simulated_cache = {}
        self._breaker_lock = threading.Lock()
        if self.connected and probe:
            # 一次性探测（daemon 自启 + 扩展连接 + profile 自愈），失败则直接熔断，后续不再等待
            ok, msg, det = probe_opencli()
            if not ok:
                self.connected = False
                self.unavailable_reason = msg
        if self.connected:
            print("   ✅ 小红书引擎: OpenCLI (Chrome Extension)")
        else:
            print(f"   ⚠️ 小红书不可用：{self.unavailable_reason}，将使用内置推荐库")

    # ================================================================
    # OpenCLI 统一调用 + 熔断
    # ================================================================

    @staticmethod
    def _fatal_reason(returncode, code, message):
        """判断错误是否致命（后续调用必然同样失败）；返回中文原因，非致命返回 ""。"""
        code_u = (code or "").upper()
        msg = message or ""
        if code_u == "BROWSER_CONNECT" or returncode == 69:
            return "Chrome 插件/浏览器未连接"
        if "AUTH" in code_u or "LOGIN" in code_u or any(k in msg for k in ("登录",)):
            return "小红书未登录"
        if code_u in ("ACCOUNT_RISK", "CAPTCHA_REQUIRED") or any(
                k in msg for k in ("验证码", "安全验证", "环境异常")):
            return "小红书触发风控/验证码"
        return ""

    def _trip(self, reason, code, message):
        with self._breaker_lock:
            if not self.connected:
                return
            self.connected = False
            self.unavailable_reason = reason
        print(f"  ⛔ 小红书 OpenCLI 不可用，已熔断（{reason}）：{code or '-'} {message[:120]}")

    def _run_opencli(self, args, timeout, retry_exec=False):
        """统一执行 opencli 子命令；成功返回 CompletedProcess，失败/不可用返回 None。
        retry_exec=True 时，页面渲染类的偶发错误（COMMAND_EXEC）重试一次。
        致命错误（浏览器未连接、未登录、风控）会触发熔断，之后不再起进程。"""
        if not self.connected or not _OPENCLI:
            return None
        label = " ".join(str(a) for a in args[:2])
        argv = _opencli_argv(_OPENCLI)
        if argv[0].lower().endswith(".cmd") and any(_CMD_META & set(str(a)) for a in args):
            print(f"  ⚠️ 小红书 {label} 已跳过：参数含 cmd 特殊字符，且未找到 OpenCLI 的 node 入口")
            return None
        try:
            r = subprocess.run(
                argv + list(args),
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=timeout, env=_opencli_env(),
            )
        except subprocess.TimeoutExpired:
            print(f"  ⏱️ 小红书 {label} 超时（{timeout}s）")
            return None
        except Exception as e:
            print(f"  ❌ 小红书 {label} 调用异常: {e}")
            return None
        if r.returncode != 0:
            code, message = _parse_opencli_error((r.stderr or "") + "\n" + (r.stdout or ""))
            reason = self._fatal_reason(r.returncode, code, message)
            if reason:
                self._trip(reason, code, message)
            elif retry_exec and code == "COMMAND_EXEC":
                print(f"  🔁 小红书 {label} 偶发失败，重试一次：{message[:80]}")
                time.sleep(1)
                return self._run_opencli(args, timeout)
            else:
                print(f"  ❌ 小红书 {label} 失败 (退出码 {r.returncode}) {code}: {message or (r.stderr or '').strip()[:120]}")
            return None
        return r

    # ================================================================
    # 搜索
    # ================================================================

    def search(self, query, limit=5, city=""):
        """搜索小红书笔记"""
        if city:
            query = f"{city}{query}"
        
        notes = []
        if self.connected:
            notes = self._search_opencli(query, limit)

        # 禁用大模型兜底（遵照用户硬性要求，拿不到数据就返回空）
        if not notes:
            print(f"  ⚠️ 真实数据获取为空或失败：\"{query}\"，且已禁用LLM仿真模拟。")

        return notes

    def _search_opencli(self, query, limit=5):
        """使用 OpenCLI 搜索"""
        query = re.sub(r'[\r\n\t;|<>&`$]', '', query).strip()
        if query.startswith("-"):
            query = "./" + query
        args = ["xiaohongshu", "search", query, "-f", "json", "--limit", str(limit)]
        r = self._run_opencli(args, 60, retry_exec=True)
        if r is None:
            return []
        try:
            output = r.stdout.strip()
            rows = _json_rows(output)
            if rows is not None:
                return [n for n in rows if n.get("title")]
            return self._parse_yaml_results(output) if output else []
        except Exception as e:
            print(f"❌ 小红书搜索结果解析失败: {e}")
            return []

    def search_food(self, city, limit=5):
        return self.search(f"{city}美食推荐", limit=limit)

    def search_tourist(self, city, limit=5):
        return self.search(f"{city}旅游攻略", limit=limit)

    def search_itinerary(self, city, days=3, limit=5):
        return self.search(f"{city}{days}日游攻略", limit=limit)

    # ================================================================
    # 评论
    # ================================================================

    def get_comments(self, note_url, limit=10):
        """获取笔记评论"""
        if self.connected:
            return self._get_comments_opencli(note_url, limit)
        return []

    def _get_comments_opencli(self, note_url, limit=10):
        """使用 OpenCLI 获取评论"""
        r = self._run_opencli(
            ["xiaohongshu", "comments", note_url, "-f", "json", "--limit", str(limit)], 35)
        if r is None:
            return []
        try:
            output = r.stdout.strip()
            if not output:
                return []
            raw = _json_rows(output)
            if raw is None:
                raw = self._parse_yaml_results(output)
            parsed = []
            for rc in raw:
                parsed.append({
                    "author": rc.get("author", "匿名"),
                    "text": rc.get("text", rc.get("title", "")),
                    "likes": int(rc.get("likes", 0)) if rc.get("likes") else 0
                })
            return parsed
        except Exception as e:
            print(f"⚠️ 解析小红书评论失败: {e}")
            return []

    def download_note_images(self, note_url, max_images=3):
        """下载笔记的图片并返回 base64 编码列表"""
        if not self.connected:
            return []
            
        tmp_dir = tempfile.mkdtemp(prefix="xhs_img_")
        try:
            self._run_opencli(
                ["xiaohongshu", "download", note_url, "-f", "yaml", "--output", tmp_dir], 60)
            images = []
            if os.path.exists(tmp_dir):
                for root, _, files in os.walk(tmp_dir):
                    for file in sorted(files):
                        if file.lower().endswith(('.jpg', '.jpeg', '.png', '.webp')):
                            filepath = os.path.join(root, file)
                            if os.path.getsize(filepath) < 5 * 1024 * 1024:
                                with open(filepath, "rb") as f:
                                    b64 = base64.b64encode(f.read()).decode("utf-8")
                                    images.append(b64)
                                if len(images) >= max_images:
                                    break
                    if len(images) >= max_images:
                        break
            return images
        except Exception as e:
            print(f"⚠️ 下载图片失败: {e}")
            return []
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    # ================================================================
    # 精读笔记
    # ================================================================

    def read_note_content(self, note_url):
        """精读小红书笔记内容（OpenCLI 或 Jina Reader）"""
        safe_url = _safe_jina_url(note_url)
        if not safe_url:
            return {"url": note_url, "content": "[读取失败: 无效的URL]"}

        # 优先通过 OpenCLI 获取
        if self.connected:
            r = self._run_opencli(["xiaohongshu", "note", safe_url, "-f", "json"], 35)
            try:
                if r is not None and r.stdout.strip():
                    content_str = ""
                    for item in _json_rows(r.stdout) or []:
                        if item.get("field") == "content":
                            content_str = item.get("value", "")
                            break
                    if content_str:
                        return {"url": safe_url, "title": "", "content": content_str}
            except Exception as e:
                print(f"  ⚠️ 小红书笔记解析失败，改用 Jina 兜底: {e}")

        # Jina Reader 兜底抓取网页内容
        try:
            url = "https://r.jina.ai/" + urllib.parse.quote(safe_url, safe='/:?=&')
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=15) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
            lines = raw.split("\n")
            content = "\n".join(
                line for line in lines
                if line.strip() and "cookie" not in line.lower() and len(line.strip()) > 10
            )
            return {"url": safe_url, "title": "", "content": content[:2000]}
        except Exception as e:
            return {"url": safe_url, "content": f"[读取失败: {e}]"}

    # ================================================================
    # LLM 仿真兜底
    # ================================================================

    def _generate_simulated_notes(self, query, limit=5):
        """利用 LLM 生成仿真的小红书笔记和评论进行高品质兜底
        # DEPRECATED: LLM 仿真降级已禁用
        """
        import hashlib
        from utils.llm import LLMClient

        client = LLMClient(provider="deepseek")
        system_prompt = "你是一个小红书资深旅游博主和当地吃喝玩乐排雷达人。"
        user_prompt = f"""请为搜索词“{query}”生成 {limit} 篇高度逼真的仿真小红书笔记及相关用户评论。
要求：
1. 必须包含非常真实且具体的景点、餐厅或路边摊名字，切勿全是抽象概念。
2. 笔记内容中应包含真实的游玩攻略、体验细节，以及明确的干货和避雷吐槽（如排队拥挤、名气大但难吃、特定时间段人巨多等）。
3. 每篇笔记底部要配有 3-4 条极具口语化和互动感的用户评论，既要有极力推荐的赞同，也要有吐槽排队的避雷反馈。
4. 返回 JSON 格式，结构如下（严格符合 JSON 规范）：
{{
  "notes": [
    {{
      "title": "符合小红书风格的笔记标题",
      "author": "博主小红书昵称",
      "content": "笔记详细正文内容...",
      "comments": [
        {{"author": "互动网友A", "text": "评论或赞同内容...", "likes": 12}},
        {{"author": "路人吐槽B", "text": "排队排了俩小时，不值！真的建议别去...", "likes": 5}}
      ]
    }}
  ]
}}
请只返回上述结构的 JSON 数据。"""
        try:
            res = client.call(system_prompt, user_prompt, response_format={"type": "json_object"})
            if isinstance(res, str):
                match = re.search(r"(\{.*\})", res.strip(), re.DOTALL)
                if match:
                    clean_json = match.group(1)
                else:
                    clean_json = res.strip()
                data = json.loads(clean_json)
            else:
                data = res

            notes_list = data.get("notes", [])
            query_hash = hashlib.md5(query.encode("utf-8")).hexdigest()[:8]
            
            parsed_notes = []
            for i, n in enumerate(notes_list):
                sim_url = f"http://simulated/{query_hash}/{i}"
                self._simulated_cache[sim_url] = n
                parsed_notes.append({
                    "title": n.get("title", ""),
                    "url": sim_url,
                    "author": n.get("author", "匿名博主")
                })
            print(f"     ✅ 成功模拟生成了 {len(parsed_notes)} 篇小红书仿真笔记及评论数据")
            return parsed_notes
        except Exception as e:
            print(f"  ❌ 模拟小红书笔记数据生成失败: {e}")
            return []

    # ================================================================
    # 解析辅助
    # ================================================================

    def _parse_yaml_results(self, yaml_text):
        """解析 opencli 返回的 YAML 格式结果"""
        notes = []
        current = {}
        for line in yaml_text.split("\n"):
            line = line.rstrip()
            if line.startswith("- rank:"):
                if current and current.get("title"):
                    notes.append(current)
                current = {"rank": line.split(":")[1].strip()}
            elif ":" in line and current is not None:
                key, _, value = line.partition(":")
                key = key.strip()
                value = value.strip().strip("'\"")
                if value == ">-":
                    current["_fold_" + key] = True
                    current[key] = ""
                elif key.startswith("_fold_"):
                    pass
                elif value and value != "null":
                    if key in ("http", "https"):
                        for k in list(current.keys()):
                            if k.startswith("_fold_"):
                                real_key = k[6:]
                                current[real_key] = line.strip().strip("'\"")
                                del current[k]
                                break
                    else:
                        current[key] = value
            elif line.strip().startswith("http") or line.strip().startswith("//"):
                for k in list(current.keys()):
                    if k.startswith("_fold_"):
                        real_key = k[6:]
                        current[real_key] = line.strip().strip("'\"")
                        del current[k]
                        break
        if current and current.get("title"):
            notes.append(current)
        return notes


# ---- 测试 ----
if __name__ == "__main__":
    xhs = XiaoHongShu()
    print("\n=== 搜索上海美食 ===")
    # PYTHONPATH=. python utils/research.py
    notes = xhs.search_food("上海", limit=3)
    for n in notes:
        print(f"  [{n.get('rank','?')}] {n.get('title','无标题')[:30]}")
        print(f"      作者: {n.get('author','?')} | 👍 {n.get('likes','?')}")
        print(f"      链接: {n.get('url','?')}")
        print()
