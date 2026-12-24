# Changelog

All notable changes to this project will be documented in this file.

## [Unreleased]
### Added
- **手册地图改用高德原生地图**：从网页端打开手册且配置了 `AMAP_JS_KEY` 时加载高德 JS 地图，否则用内置 Leaflet + 高德瓦片；手册文件不含 Key；地图不再套水墨滤镜，保留高德原色
- **分段路线**：每段按实际道路画线（步行 / 骑行 / 打车 / 公交地铁 / 轮渡），列出距离与用时，点击放大，并可跳转高德导航；跨水路段自动改按轮渡查询
- **内嵌底图**：每天一张 + 全程一张高德静态地图写进 HTML，预览器拦掉外部请求或断网时也有完整地图
- 地图图钉旁直接标地点名并自动避让，每天一个颜色；机场、车站太远时默认只框住主要活动区

## [4.0.0] - 2026-12-02
### Changed
- **水墨留白改版**：网页端与图文手册统一为「水墨留白」视觉，品牌改名「行旅手记」（原 TripGenius）；宣纸底色 + 朱砂点缀、衬线字体、直角淡彩照片、深浅色主题（`html.dark`，localStorage 键 `tg-theme`）；动效仅淡入/墨线推进，并遵循 `prefers-reduced-motion`
- **手册重构**：新增 `utils/brochure/view.py`（取数结果 → 纯数据视图）与 `renderer.py`（Jinja2 渲染），手册为单文件自包含 HTML；照片加载失败自动换成文字卡；地图标记含「宿」、选中酒店与路线联动
- **字体与地图离线化**：内嵌思源宋体预子集（SIL OFL）、随包内置 Leaflet 1.9.4（高德瓦片）；离线时文字/字体/标记/路线可用，照片与瓦片需联网
- 新增 `scripts/build_ink_fonts.py`（重建字体子集）与 `scripts/render_ink_samples.py`（离线样张）；运行依赖新增 `fonttools`、`brotli`（手册生成时按用字子集化字体）
- 导出格式（ics/gpx/kml）、流水线逻辑、LLM 提示词与网页端 API 结构不变；`generate_brochure` 末尾新增关键字参数 `budget_estimated=False`

## [3.9.0] - 2026-11-27
### Changed
- **测试隔离**：`tests/conftest.py` 把运行时写入引到临时目录（`TRAVEL_STATE_DIR` / `TRAVEL_OUTPUTS_DIR`），清代理并关掉 urllib 的系统代理，Key 一律假值，禁用 opencli / flyai；会话结束检查项目 `data/`、`outputs/` 未被改动
- **依赖与版本**：`requirements.txt` 只留运行依赖，新增 `requirements-dev.txt`；CI 与 Dockerfile 统一 Python 3.13；CI 去掉 `black --check`，只跑 flake8 语法级检查与 pytest
- **路径与配置**：新增 `utils/paths.py` 集中路径；`.env` 只由 `utils/config` 读取（新增 `get_setting`，同键重复时警告）；网页端去掉 python-dotenv
- **网页端默认只本机访问**：直接运行时 `HOST` 默认 `127.0.0.1`（Docker 不变）
- **图片源开关**：`IMAGE_FREE_SOURCES`（默认 on）控制 360 / 百度 / Bing；Wikimedia 请求的 User-Agent 去掉 agent 名
- README：环境变量清单、架构树、测试说明、图片来源声明

### Fixed
- `FlyAIApiClient.query_poi_ticket` 改读客户端自己的缓存目录（原写死项目 `data/cache/flyai`）

## [3.8.0] - 2026-11-18
### Added
- **多格式导出**：新增 `utils/exporters.py`（手写标准格式，无新增依赖）——`to_ics()`（RFC 5545：有日期+时段的 slot 为 `TZID=Asia/Shanghai` 定时事件并附 VTIMEZONE，无钟点的为全天事件；SUMMARY/LOCATION/GEO/DESCRIPTION 含交通、备注、价格及来源；UID=`sha1(行程id+日期+名称)@travel-itinerary`；CRLF、75 octets 折行、文本转义）、`to_gpx()`（GPX 1.1，每天一个 `<rte>`）、`to_kml()`（KML 2.2，每天一个 Folder，含 Placemark 与当日路线 LineString）；无坐标的点在 GPX/KML 中跳过并在 metadata/description 注明数量；坐标优先取 slot 自身，其次按名称回查 `poi_enriched`
- `deliver` 在手册同目录输出 `<base>.ics/.gpx/.kml`（任一导出失败只记 warning，不影响手册/报告），终端结果新增三行路径
- 手册顶部新增“导出”按钮组（日历 .ics / GPX / KML 相对链接、“打印 / 存为 PDF”调用 `window.print()`）与 `@media print` 样式（隐藏按钮与地图控件、每日卡片 `page-break-inside: avoid`、黑白友好）
- Web：新增 `GET /download/{task_id}/{ext}`（扩展名白名单 ics/gpx/kml，沿用 OUTPUTS_DIR 路径穿越防护）；`/result/{task_id}` 页面内的导出链接自动改写为该路由
- 新增测试 `tests/test_exporters.py`

## [3.7.0] - 2026-11-18
### Added
- **数据溯源与时效**：新增 `utils/provenance.py`——`stamp(value, source, fetched_at=None, ttl_hours=None)` 返回 `{value, source, fetched_at(ISO8601 带时区), ttl_hours}`，`is_stale()` / `unwrap()`（兼容旧裸值）；默认 TTL：价格/门票 24h、营业时间 720h、天气 6h、交通时刻 24h；source 取值 `amap` / `flyai` / `weather:<provider>` / `llm`
- 数据产生处新增**并行字段**（原字段保持不变）：`flyai_prices.{flight,train,hotel}.price_meta`（交通另有 `schedule_meta`）、`flyai_prices.tickets[*].price_meta`、行程 POI/餐厅 `cost_meta`、POI `opening_hours` + `opening_hours_meta`（高德 `business.opentime_*`）、天气 `weather.meta`；多城市汇总保留各 meta
- `fetched_at` 取数据**实际取得时间**：`FlyAIApiClient.fetch_times[品类]` 在缓存命中时为缓存写入时间、实时查询为当前时间；门票 regex 路径取 POI 缓存的 `cached_at`
- LLM 生成的价格一律 `source=llm`，手册/报告标注「AI 估算，请核实」；与高德候选数据一致的价格视为 `amap` 透传
- **POI 存在性二次校验**（enrich）：无高德 id 的 POI 按「名称+城市」调用新增的 `AMapClient.place_text_checked()`（区分「查无」与「请求失败」）；查无 → `verified=False`、排到 `poi_enriched` 末尾（降权）并在手册/报告标注「未在地图中检索到，请核实」；请求失败 → `verified=None`（未知，不降权）
- **手册展示**：带 meta 的字段渲染小号灰字「来源 · 更新于 MM-DD HH:mm」；超过 TTL 整行灰显并提示「可能已变化，出行前请核实」；页脚新增「数据说明」小节（数据源与时效规则，TTL 取自 `utils.provenance`）；所有动态文本经 HTML 转义，Jinja2 autoescape 保持开启
- Markdown 报告价格/营业时间后追加 `（来源，更新于…）`
- 新增测试 `tests/test_provenance.py`

### Fixed
- 手册：高德周边酒店返回了价格时，`cost_display` 未赋值导致渲染抛 `UnboundLocalError`（被 deliver 吞掉后整本手册缺失）；现正确显示 `¥价格` 与来源

## [3.6.1] - 2026-11-18
### Added
- **防幻觉校验**：新增 `utils/schema.py`（pydantic v2 模型 `Itinerary/Day/Slot/POIRef`，`extra="allow"` 不丢字段）与 `validate_itinerary(raw, candidates, distance_matrix=None)`：POI 须属于输入候选集（id 精确 / 名称规范化相等 / 名称包含且坐标 ≤100m），同日时间段不重叠、相邻交通时长 ≤ 距离矩阵估计×1.5（后两项仅记 issue）
- planner Fusion 接入校验：含非候选 POI 或结构错误时把 issues 回灌 LLM 重试最多 1 次，仍不合格则剔除并写入 `validation: {removed, issues}`；手册封面在 `removed > 0` 时显示“已移除 N 项未经验证的地点”（Jinja2 autoescape 保持开启）；多城市结果汇总各城 validation
- 名称匹配：slot 无坐标时，规范化名称与恰好一个候选存在包含关系（较短名长度≥2）即放行并回填候选 id/坐标；命中多个候选记 `ambiguous` issue 并剔除；有坐标时仍按 100m 规则
- 新增测试 `tests/test_schema_validation.py`、`tests/test_offline_guard.py`；`requirements.txt` 增加 `pydantic>=2`

### Fixed
- `planner.py` 传给 LLM 的距离矩阵此前因 `isinstance` 判断把 dict 单元全部变 0；现取 `distance`（米）换算为公里，并新增 `_matrix_cell_km` 与断言 prompt 含非零矩阵的测试

### Changed
- **测试离线化**：新增 `tests/conftest.py`——默认禁止对非本机地址的 socket 连接、图片抓取 `get_photos` 返回无图、相关模块 `time.sleep` 置空；`TR_TESTS_ALLOW_NETWORK=1` 可跳过。全量 `pytest tests -q` 由 7 分钟以上降至约 16 秒

## [3.6.0] - 2026-11-17
### Added
- **CI 测试 job**：`.github/workflows/lint.yml` 新增 `test` job（ubuntu / Python 3.11 / `pytest tests -q`，使用占位环境变量，无真实密钥）
- **容器化**：新增 `Dockerfile`（python:3.11-slim、非 root、HEALTHCHECK `/health`）、`docker-compose.yml`（宿主机仅绑定 127.0.0.1，卷挂载 `data/`、`outputs/`）、`.dockerignore`
- **统一日志**：新增 `utils/log.py`（`get_logger` / `log_step` / `set_task_id`，`LOG_FORMAT=json|text`，json 含 `ts, level, logger, msg, task_id, step, elapsed_ms`）

### Changed
- `pipeline/` 与 `webapp/` 下的 `print(` 统一替换为 logger 调用（CLI 最终交付路径输出保留 print）
- README：修正测试数量，新增“Docker 运行”“日志”小节

### Removed
- 删除空文件 `webapp/tasks.db`（实际数据库为 `data/tasks.db`）；`.gitignore` 增补 `*.bak_*`、`data/tasks.db*`

## [3.5.8] - 2026-08-14
### Security
- **XSS 根除（P0×2）**：`utils/brochure/renderer.py` 启用 Jinja2 `select_autoescape` 模板级转义；`__init__.py` `all_hotels_json` 经 `_js_json()` 中和 `</script>`（此前仅修 map_items_json/popup）。city/cover_extra/accommodation/tips/美食/rating/transit/天气字段现均转义落盘
- **CORS 门控**：`webapp/config.py` 加载 `.env`（python-dotenv）并实现 `CORS_ALLOW_ALL` 双确认，杜绝误开 `*`
- **API_TOKEN 鉴权 + 限流**：`/generate`、`/cancel` 接入可选 API_TOKEN 校验（Bearer/x-api-key/token）；每 IP 10 次/分钟限流（429）

### Fixed
- **崩溃类（P1）**：`pricing_and_transport` dep_date NameError、`enrich` 空 `min()` ValueError、多城 days<城市数 `planner` ZeroDivision、`task_manager` 取消竞态（CAS 原子 UPDATE，不再覆盖 cancelled）
- **数据诚信（铁律）**：`weather.py` 历史天气缺测不再静默填 30/22°C，改显式"缺测"；`geocode.py` 删上海中心硬编码兜底（121.4737/31.2304），改城市前缀重编码 + `unresolved` 标注
- **限流实效**：`amap_api.py` `_rate_limit` 锁内真正 `sleep`（原仅置时间戳导致突发 429）
- **tasks.db 无限增长（M3）**：`db.py` 启动 TTL 清理 + VACUUM；重启时重置 pending/running 僵尸任务

### Changed
- **SSE 取消 UX**：`/stream` 新增 cancelled 分支，取消后前端不再假死
- **小红书调研并发**：`research.py` 串行 sleep 改 `ThreadPoolExecutor(max_workers=3)`
- **测试覆盖**：新增 `test_e2e.py`、`test_network.py`，增强 `test_audit_fixes.py`/`test_weather.py`/`test_goal_parser.py`/`test_pipeline_robustness.py`；全量 98 passed

## [3.5.7] - 2026-08-09
### Added
- **根目录 ASGI 入口**：新增 `main.py` 转发，支持从项目根目录 `uvicorn main:app` 启动 WebApp
- **测试覆盖增强**：新增 `test_brochure_unresolved.py`（未解析模板变量检查）、`test_geocode_integrity.py`、`test_planner_none_coord.py`，测试套件 45 项全部通过

### Fixed
- **手册出行建议字体大小不一**：每日提醒 `<li class="dt">` 与 Day 标题 `.dt` 样式类名冲突（每日提醒被误放大为标题字号），改为独立 `tip-day` 类，统一 `font-size:0.95rem`
- **Day 卡片标题配色不协调**：`.dh` 渐变由蓝紫色系（hsl 210+）改为与主题协调的青绿系（hsl 172+），渐变上文字统一白色
- **Day 卡片文字未垂直居中**：`.dh` 由 `align-items:baseline` 改为 `align-items:center`，子元素 `line-height:1`，padding 上下微调，实现字形级垂直居中（偏移 ≤3px）
- **CORS/安全**：`.gitignore` 补充 `webapp/tasks.db`、`.workbuddy/` 排除项；`reports/research_notes.md` 移出版本控制

### Changed
- **前端交互重构**：WebApp 前端全面重构（样式变量体系、SSE 进度、主题切换、下载/取消按钮），AGY 交付并双轨审查

## [3.5.6] - 2026-07-01
### Removed
- **完全移除 Playwright 残留**：`utils/playwright_xhs.py` 已删除，README 中所有 Playwright 引用替换为 OpenCLI（文档树、数据源表、注意事项、致谢）
- **清理冗余编号**：README 注意事项编号重复(两个 #4)已修正

### Changed
- **项目架构文档**：README 目录树移除已删除的 `playwright_xhs.py` 文件项
- **Hermes Skill 同步**：travel-itinerary-pipeline skill 描述、脚本(xhs_login.py)、参考文档(playwright-xhs-engine.md)全部清理

## [3.5.5] - 2026-07-01
### Security
- **CORS 加固**：`allow_origins=["*"]` 改为由环境变量 `CORS_ORIGINS` 控制，默认仅允许 `localhost:8080` 和 `127.0.0.1:8080`
- **WebApp 绑定地址**：`host="0.0.0.0"` 改为 `host="127.0.0.1"`，仅本地可访问，避免暴露到局域网
- **输入校验**：`/generate` 端点 `goal` 参数添加长度限制（500 字符上限）
- **XSS 修复**：`ui.js:showError()` 改用 `textContent` 替代 `innerHTML` 插入动态消息
- **硬编码路径清理**：`flyai_api.py` 移除 `C:\Users\Notta` 硬编码兜底，仅依赖环境变量

### Added
- **CORS 环境变量**：`.env.example` 新增 `CORS_ORIGINS` 配置项说明
- **安全审查**：项目通过全面安全审查，确认无硬编码密钥、`.env` 已 gitignored、无 SQL 注入与 eval 风险

### Changed
- CHANGELOG 格式标准化

## [3.5.4] - 2026-07-01
### Added
- **FLYAI 品牌统一**：前端所有 Hermes/HERMES 字样替换为 FLYAI（title/footer/mockup-label/使用指南/CSS注释）
- **飞猪 FlyAI 致谢**：README 致谢首位添加 FlyAI 开放平台

### Fixed
- **P0 Loading 界面空白**：`index.html` 缺失 `#loadingTemplate` 元素，导致 `ui.js:showLoading()` 模板克隆失败，加载态完全不显示。修复：内容迁入 `<template id="loadingTemplate">`，`<div id="loading">` 作空容器按需 clone
- **P0 DOM 永久损毁**：`showError`/`cancelCurrentTask` 直接覆写 `loadingEl.innerHTML` 销毁内部节点（`#quoteText`/`#stepProgress`），二次生成时 JS 抛出 `TypeError: Cannot set properties of null`。修复：模板方案每次全新 clone
- **P0 假数据冒充真实价格（数据诚信）**：飞猪 API 无返回时 `brochure/__init__.py` 自动生成 `hash(name)%150` 门票价、`hash(name)%500` 酒店价，外观与真实数据无异。修复：无数据时标注"暂无报价"，不做假
- **P0 硬编码开放时间**：所有景点统一显示 `"08:30 - 17:30"`。修复：从 `_tdi.get("open_hours")` 获取，无数据不显示
- **P0 捏造票种折扣**：学生票 `pm_val*0.5`、亲子票 `pm_val*2.5` 无任何事实依据。修复：仅显示飞猪返回的真实票价
- **P1 120s 假进度条**：CSS `@keyframes progress 120s linear` 完全忽略 SSE 推送的真实 `pct`，10s 完成跳到 100%、卡住时到 100% 挂起。修复：CSS 动画移除 → JS 绑定 SSE `msg.pct` 动态更新 `width`，0.5s 过渡
- **P1 SSE 重连耗尽后 UI 永久卡死**：3 次重连失败仅 `console.error`，无 UI 回调，按钮锁死在取消态、loading 无限转。修复：重连耗尽后触发 `onDone({ message: '连接中断' })` 恢复 UI
- **P1 版本号 4 处不一致**：FastAPI `2.4.0` / footer `v3.0.0` / CSS/JS cache `v=3.0.1` / import `v=3.0.1`。修复：全部同步至 **v3.5.4**（main.py + index.html×3 + main.js×4）
- **P2 轮播文案直接闪烁**：`quotes.js` 操作 `.fade-out/.fade-in` CSS 类但 `style.css` 无对应定义。修复：补齐 `opacity/transform` 过渡样式
- **P2 背景动画 GPU 过载**：`gradientBg` 20s 周期修改 `background-position` 导致每帧重绘，低配机帧率暴跌。修复：周期延长至 80s
- **P2 按钮文本不一致**：`resetButton()` 硬编码 `🚀 规划行程`，HTML 原始为 `✨ 极速规划`。修复：统一为后者

### Security
- `.gitignore` 补漏 3 处敏感文件：`data/xhs_storage.json`（小红书会话）/ `data/custom_images/` / `xiaohongshu-downloads/`
- 安全审查通过：无硬编码 API Key、`.env` 已 gitignored、产物和缓存均已排除

### Changed
- README 致谢重构：移除 3 个纯理念启发项目（trip-map-builder/map-creator/AI-Trip-Planner）及参考理念段落，保留 7 个实际依赖

## [2.4.0] - 2026-07-01
### Added
- **多城市串联规划**：省份+≥5天行程自动生成多城市路线（如浙江10日→杭州+绍兴+宁波+乌镇+千岛湖），按天平均分配，各城市独立跑 pipeline 后合并行程
- **高铁/航班详情展示**：一键预订总览中展示具体车次号(G7331)、出发/到达站、时间、座位等级；航班号(MU6549)、航司、机场航站楼、起降时间
- **门票预订入口**：新增 `query_poi_ticket_booking()` 通过 ai-search 智能搜索门票预订链接
- **交通方式重评估**：Step 5.6 基于高德实际驾车距离 + FlyAI 实时票价 + 预算约束用 LLM 综合决策交通方式（覆盖 Step 0 的猜测）
- **预算×人数约束注入**：Bull/Bear/Fusion 三段 prompt 增加出行人数×单价=总支出的硬约束
- **全网黑食品过滤**：提取层明确标注"西湖醋鱼"类游客陷阱菜品为"全网黑"，Bear/Fusion 一票否决
- **AGY 锁自动解锁**：bridge 检测到僵尸 agy.exe 进程时自动 taskkill 后重试

### Fixed
- **图片分类精准化**：美食/景点双轨道关键词搜索 + URL 反模式过滤，防止西湖→西湖醋鱼图片混淆
- **酒店顺路优化**：从质心搜索改为路线中点+POI聚类多点搜索 + 顺路评分排序
- **性能优化**：图片查询量降 75%（关键词缩减 4→2、查询顺序反转、分级抖动 0.05-0.15s）
- **牛熊字样去除**：用户可见位置（进度消息/打印输出/WebUI）不再出现 🐂🐻 和 Bull/Bear 术语，改为"多方案路线辩论"和方案A/B
- **等待语料丰富化**：WebUI 加载页展示 13 条按实际工序定制的轮播文案，SSE 消息自动截掉"Step X/Y:"前缀避免与进度条重复
- **酒店卡片主图**：`_main_pic` 为空时自动网络搜索补图

### Changed
- `flyai_api.py.query_flight/query_train` 返回结构化 `segments` 字段（替代旧的 raw `journeys`）
- `brochure.html` 新增 `.booking-section / .bi-row / .bi-detail / .btn-booking` 样式
- `check_agy_lock()` 新增 `force_unlock=True` 自动杀僵尸进程

## [2.0.1] - 2026-06-30
### Fixed
- **Web App crash in background threads**: `run_pipeline()` called `signal.signal()` in non-main threads when running via the FastAPI web app (`webapp/main.py`), crashing with `ValueError: signal only works in main thread`. This affected all web app users (e.g. Xiaohongshu visitors) who triggered a generation. Signal registration/restoration is now guarded by `threading.current_thread() is threading.main_thread()`, so Ctrl+C handling works in CLI mode while web app background threads run safely.

### Changed
- `pipeline/run_pipeline.py`: `signal.signal()` calls (lines 704-706, 808) wrapped with main-thread guard; `original_handler` defaults to `None` and only restored when previously captured.

## [2.2.0] - 2026-06-30
### Added
- **Playwright 小红书引擎**：新建 `utils/playwright_xhs.py` 模块，基于 Playwright + Chromium 替代 OpenCLI。`utils/research.py` 重构为双引擎策略（Playwright 首选 → OpenCLI 降级），开机自检自动切换
- **交互式登录工具**：`playwright_xhs.py --login` 打开浏览器窗口让用户手动登录小红书，登录态保存至 `data/xhs_storage.json` 复用

### Changed
- `utils/research.py`：`XiaoHongShu` 类重构，Playwright 作为主引擎，OpenCLI 保留为降级方案
- `requirements.txt`：新增 `playwright>=1.40.0`

## [2.1.2] - 2026-06-30
### Fixed
- **DeepSeek JSON 被截断**：7 天以上行程输出 JSON 超过 max_tokens 被截断，解析失败后降级到规则引擎生成通用垃圾行程。Bull/Bear 提至 6000、Fusion 提至 8000（拉满 DeepSeek 上限）
- **预算输入框歧义**：placeholder 写"默认按 1500/人/天计算"让人误解为日预算，实际是总预算。改为"填写总预算，如 5000（留空按 1500/人/天估算）"

### Changed
- `pipeline/steps/planner.py`：max_tokens Bull/Bear 4000→6000，Fusion 6000→8000

## [2.1.1] - 2026-06-30
### Fixed
- **图片出图率低**：`_fetch_photos()` 全局 `_last_fetch_time` 无锁竞争导致多线程并发时限流失效，部分请求被限流返回空。新增 `threading.Lock` 保护限流状态，Web 搜索引擎额外加 0.15s 间隔避免触发风控
- **Gaode 图片被 HTTPS 转换搞崩**：高德图片服务器 `store.is.autonavi.com` 不支持 HTTPS，强制转换后全挂。改为仅非高德来源的 HTTP 才转 HTTPS
- **WebApp 按钮交互不生效**：旧服务进程一直运行未重启，静态文件被浏览器缓存。新增 `?v=2.1.1` 缓存爆破参数，修复重置时未清理 `boxShadow` 和 `cancel-state` CSS 类的问题
- **Footer 版本号**：`v1.2.0` → `v2.1.0`

### Changed
- `utils/brochure/__init__.py`：`_fetch_photos()` 增加线程锁 + HTTPS 智能转换 + 双层降级（省份精确→city+name 兜底）
- `webapp/static/app.js`：修复 `resetButton()` 未清理样式残留
- `webapp/static/style.css`：新增 `.cancel-state` 样式
- `webapp/templates/index.html`：静态文件加 `v=2.1.1` 缓存参数

## [2.1.0] - 2026-06-30
### Added
- **规划行程按钮二次点击可取消**：任务运行中按钮变红"⏹️ 取消规划"，再次点击调用 `POST /cancel/{task_id}` 中断 pipeline，每个步骤前检查取消标记（`CancelledError`），清理取消标记后优雅退出
- **图片搜索增加省份上下文**：新增 `_CITY_PROVINCE` 映射（71 城），`_get_search_query()` 构建 `省份+城市+名称` 搜索词。景点搜索如 `上海市上海外滩`、`浙江省杭州西湖`；美食追加 ` 美食` 后缀如 `广东省广州陶陶居 美食`
- **端到端测试**：`tests/test_amap_client.py` 新增限流/重试测试

### Fixed
- **WebApp 500 Internal Server Error**：`TemplateResponse(request, name, context)` 签名调用修复（Starlette 1.0.1 + Jinja2 3.1.6 兼容性），之前错误地传入了 `(name, context)` 导致 Jinja2 cache_key 拿到 dict 报 `TypeError: unhashable type: 'dict'`
- **`signal.signal()` 在后台线程中调用崩溃**：移至主线程初始化

### Changed
- `utils/image_fetcher.py` — `get_photos()` 新增 `category` 参数，高德用 `city+name`，Web 引擎用 `province+city+name`
- `utils/brochure/__init__.py` — `_fetch_photos()` 和 `_fetch_photos_batch()` 支持 3-tuple `(name, city, category)`，区分景点/美食搜图策略
- `webapp/static/app.js` — 全面重写任务状态管理，新增 `currentTaskId` / `cancelCurrentTask()` / `resetButton()`

## [2.0.0] - 2026-06-29
### Added
- **Pipeline modularization**: `step_2_research()` and `step_6_plan_itinerary()` extracted to `pipeline/steps/research.py` and `pipeline/steps/planner.py`
- **Unified API Key management**: `utils/config.py` centralizes all API key loading, eliminating 5 duplicate implementations across the codebase
- **LLMClient multi-provider abstraction**: `utils/llm.py` now supports provider abstraction with `LLMClient` class (DeepSeek backend), preserving `call_deepseek()` backward compatibility
- **Jinja2 template engine**: Brochure HTML generation migrated from 300-line f-string concatenation to `utils/brochure/templates/brochure.html` Jinja2 template
- **Frontend externalization**: `webapp/main.py` reduced from ~1080 to 351 lines — HTML/CSS/JS extracted to `webapp/templates/index.html`, `webapp/static/style.css`, `webapp/static/app.js`
- **Server-Sent Events (SSE)**: Webapp replaced 3-second polling with real-time `EventSource` streaming via FastAPI `StreamingResponse`
- **SQLite task persistence**: Webapp tasks persisted to `data/tasks.db` instead of in-memory dict (survives restart)
- **Progress callback mechanism**: `run_pipeline()` accepts `progress_callback(step, message, pct)` for real-time step tracking
- **LLM call retry**: `call_deepseek()` now has exponential backoff retry (max 3 attempts, 1s/2s/4s) for network/rate-limit failures
- **User preference learning**: `update_from_goal()` and `get_suggestions()` now active in `step_1_init()`
- **Test suite**: 5 test files with 40 tests covering goal parser, budget parser, config loader, AMap client (mocked), and weather
- **Dynamic lodging instruction**: Replaced hardcoded 5-day Guangzhou itinerary with `_build_lodging_instruction(context)` that adapts to any city/days/start_date
- **Dynamic season description**: Hardcoded "6月底夏季" replaced with `_season()` from `tips.py`
- **Dynamic city centers**: `city_centers` dict replaced with runtime geocoding via AMap API
- **`data/tasks.db`** added to `.gitignore`

### Changed
- `run_pipeline.py` reduced from 1408 to 954 lines (-32%) via steps extraction
- `webapp/main.py` reduced from 1083 to 351 lines (-68%) via frontend externalization
- `brochure.py` converted from single file to `utils/brochure/` package (`__init__.py` + `renderer.py` + Jinja2 template)
- Image fetch parallelism: `_fetch_photos_batch()` `max_workers` 2→4
- Fusion prompt now uses summarized Bull/Bear data instead of full JSON injection (reduced token usage)
- All 15 bare `except:` blocks replaced with specific exception types (`Exception`, `OSError`, `json.JSONDecodeError`)
- All 11 function-body imports moved to module level
- `requirements.txt` now declares `fastapi>=0.100.0`, `uvicorn>=0.23.0`, `jinja2>=3.0.0`

### Removed
- `utils/planner.py` — dead code (fully replaced by Step 6 in run_pipeline.py)
- `web/template.html` — unused template
- `utils/brochure.py` — replaced by `utils/brochure/` package
- `data/cache/_qq_deliver.py` — one-off script, not part of project
- `data/MEMORY.md` — placeholder, no code references
- `step_7_render_html()` — no-op function
- `TEMPLATE_PATH`, `DATA_DIR`, `OUTPUTS_DIR` globals — refactored to local scope

## [1.2.1] - 2026-06-29
### Fixed
- Cross-city geocoding drift and image mismatch in multi-city itineraries (e.g. Shunde Qinghui Garden matching to Guangzhou Asia International Hotel, Zhuhai Qinglulu matching to Guangzhou Love Hotel).

### Added
- Specific city extraction in Step 2 (XHS extraction) for both sights and foods.
- Fast LLM city classification fallback in Step 3 (sights) and Step 4 (foods) for manual or default POIs to automatically map names to their destination cities before geocoding.

### Changed
- Step 3 and Step 4 geocoding logic to prioritize and restrict search boundaries to the exact target cities.

## [1.2.0] - 2026-06-29
### Added
- 360 Image Search (`image.so.com` JSON API) integration as primary fallback in `utils/image_fetcher.py` for highly robust landmark/restaurant images.
- Precise hotel selection logic: daily `accommodation_city` property in itinerary with coordinate filtering (45km radius) to avoid cross-city drift during transit days.
- City-scoped geocoding: each activity slot has a specific city designation, prefixing queries (e.g. "珠海金悦轩...") to prevent drift in border regions (e.g., Macau vs. Zhuhai).

### Changed
- Refactored brochure builder and budget calculator to fully support dynamic `people_count` and total daily budget calculations (removed hardcoded `2` factor).
- Enhanced fallback image cache to degrade gracefully using randomized beautiful CSS gradients when all image search engines fail.

## [1.1.0] - 2026-06-28
### Added
- Web App (`webapp/main.py`): FastAPI web interface with Y2K-style UI, async task execution
- `utils/weather.py`: Gaode weather API with real-time forecast and historical fallback
- `utils/image_fetcher.py`: Multi-engine image fetching (Gaode→Baidu→Bing) with 7-day cache
- `utils/user_prefs.py`: User preference memory system (auto-learn city/transport/budget)
- Interactive map hotel tab: green markers for hotel recommendations
- Mobile-responsive web app homepage with random rotating destination tags (24 locations)

### Changed
- Xiaohongshu research upgraded to dual-channel (food + attractions), now embedded as fixed Step 2
- brochure weather display fixed: now shows trip-date weather (not today's); beyond 3-day uses historical average
- Restaurant coordinate matching: list-format compatibility + 100km sanity check
- Budget parsing: "共" character triggers total budget ÷ days logic
- Geocoding disambiguation: city center deviation detection + V5 POI search fallback
- OpenCLI auto-reconnect on disconnect
- Hotel card layout: flex layout with aligned ratings/price/distance

### Security
- Removed hardcoded AMAP_KEY from `utils/image_fetcher.py` (was exposed as literal string)
- Removed hardcoded AMAP_KEY fallback from `utils/weather.py`

## [1.0.0] - 2026-06-28
### Added
- First public release of Travel-Itinerary-Generator.
- 9-step pipeline orchestration in `pipeline/run_pipeline.py`.
- Dynamic brochure HTML builder with integrated Leaflet maps in `utils/brochure.py`.
- Geocoding and places enrichment utilizing AMap (Gaode) Web Service API in `utils/amap_api.py`.
- Oppositional routing (Bull/Bear/Fusion) leveraging DeepSeek API in `utils/planner.py`.
- Tips and safety guides using LLM in `utils/tips.py`.
- OpenCLI小红书 crawler wrapper in `utils/research.py`.
- `.env.example`, `LICENSE`, `CONTRIBUTING.md`, and `requirements.txt` for open source readiness.

### Changed
- Refactored AMap API client and brochure builder to dynamically load API keys from environment/`.env` files instead of hardcoding them.
- Updated DeepSeek loading methods to secure project scope configurations.
- Sanitized filenames and terminal query inputs to mitigate path traversal and command injection threats.
- Added a robust rule-based planner fallback in Step 6 to handle API timeouts/network failures gracefully.
