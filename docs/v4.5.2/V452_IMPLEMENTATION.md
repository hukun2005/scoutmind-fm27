# V4.5.2 实现说明：FM27 游戏内转会历史直采引擎

## 1. 目标与边界

V4.5.2 停止把“合同链推导”当作历史转会主数据源，改为**直接读取 FM27 游戏内的转会历史页面**。
合同链、fmsave、FMSuperScout 仍保留，但只用于身份核对与交叉验证，不得替代游戏内交易记录。

红线（全部在代码中落实）：

- 未知金额 = `NULL`，绝不写 0；
- 只有来源明确为自由转会/解约时才允许金额 0；
- 租借不自动计为永久转会；
- `AGREED` 与 `COMPLETED` 分离；
- OCR 结果未经校验不得进入“已验证交易事实库”；
- 只读导航白名单，禁止报价/签约/出售/确认交易/保存存档；
- 用户操作其他窗口时暂停，不抢占输入。

## 2. 模块结构

目录：`backend/app/services/game_transfer_history/`

| 模块 | 职责 |
| --- | --- |
| `config.py` | 进程名、窗口标题、页面锚点、金额/窗口常量 |
| `models.py` | `OcrLine`、`PageMeta`、`PageDetection`、`ParsedTransferRow`、`CapturedPage` |
| `money.py` | 多币种/多语言金额解析（€/£/$、万/亿、K/M/B、未披露/自由/租借、歧义标记） |
| `ocr.py` | Windows OCR（`Windows.Media.Ocr`，离线）与模拟 OCR（测试） |
| `capture.py` | 窗口发现、`PrintWindow` 只读截图、前台/用户操作检测、DPI 处理 |
| `page_detector.py` | 页面状态机、赛季/窗口识别、页面指纹、列表末尾检测 |
| `row_parser.py` | 以“日期单元格”为锚点解析表格行，金额拆分，置信度分级 |
| `validator.py` | 球员/俱乐部身份匹配、页面级校验 |
| `safety.py` | 只读动作白名单与违规记录 |
| `checkpoint.py` | JSON 断点、幂等页键、枚举项重试计数 |
| `navigation.py` | OCR 闭环导航（招募 → 转会 → 转会历史），固定坐标回退 |
| `import_coordinator.py` | 落库：采集页/行、独立证据、交易账本、还原事件 |
| `coverage.py` | 覆盖率统计（分母来自实际发现） |
| `discovery.py` | 页面能力探测报告（只记录实测） |

配套：

- CLI：`scripts/game_transfer_collector_cli.py`（`--discover` / `--image` / `--live` / `--live-nav`）；
- API：`backend/app/api/routes_game_transfer.py`；
- 迁移：`backend/alembic/versions/b7c8d9e0f1a2_v452_game_transfer_capture.py`；
- 测试：`backend/tests/test_v452_game_transfer_capture.py`（40 项，全部 SIMULATED）。

## 3. 数据模型（复用优先）

新增 4 张采集表，**不重建**任何既有表：

- `game_transfer_capture_sessions`：存档 + 作用域（俱乐部/联赛/国家）+ 赛季/窗口；
- `game_transfer_capture_pages`：截图路径、截图 SHA-256、OCR 原文、页面指纹、检测结果；
- `game_transfer_capture_rows`：候选行（保留 OCR 原文、置信度、验证状态、去重键）；
- `game_transfer_capture_checkpoints`：断点与重试。

复用 V4.5.1：

- `transfer_evidence_records`：每行写入一条独立证据（来源 `FM27_TRANSFER_HISTORY`，附带截图哈希与页面指纹）；
- `reconstructed_transfer_events`：经 `HistoricalTransferReconstructionEngine` 生成的事件；
- `transfer_history`：通过既有 `import_transfer_rows` 写入真实交易账本（`source_kind=game_ui`）；
- `clubs` / `player_instances` / `players`：身份匹配。

数据关系：

`CaptureSession → CapturePage → CaptureRow → TransferEvidence → ReconstructedTransferEvent → Transfer`

## 4. 采集流程

1. 识别 FM27 窗口（`UnityWndClass`），确认前台；
2. `PrintWindow` 截图（不抢焦点）+ 计算像素 SHA-256；
3. OCR（Windows 离线引擎）→ 文本行 + 包围盒；
4. 页面状态机判定 `TRANSFER_HISTORY` / `TRANSFER_LIST` / 其他；
5. 以日期单元格为锚点解析行，按页面宽度划分列带；
6. 身份匹配（球员/俱乐部），歧义降级；
7. 校验与置信度分级（HIGH / MEDIUM / LOW / REJECTED）；
8. 落库 + 交易账本导入 + 事件还原；
9. 写检查点（幂等页键）。

## 5. 导航与安全

`Fm27Navigator.open_transfer_history_guided()` 使用 OCR 动态定位菜单：

1. 顶部“招募”；
2. 下拉菜单第 6 项“转会”（用“概要/候选名单”的 y 计算间距）；
3. 子菜单“转会历史”。

安全约束：

- 每一步都经 `SafetyGate.require()`；
- 前台不是游戏时直接中止，不抢焦点；
- 未知界面 `record_unknown_ui()` 并停止；
- 仅允许打开菜单/切换页面/选择赛季/翻页，禁止任何写操作。

## 6. API

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/game-transfer/status` | 游戏连接、会话、覆盖率、最后同步、能力摘要 |
| GET | `/game-transfer/sessions` | 采集会话列表 |
| GET | `/game-transfer/sessions/{id}/pages` | 页面证据 |
| GET | `/game-transfer/sessions/{id}/rows` | 候选行（可按验证状态过滤） |
| GET | `/game-transfer/coverage` | 覆盖率 |
| GET | `/game-transfer/discovery` | 页面能力报告 |
| POST | `/game-transfer/control` | 写控制文件（start/pause/resume/stop），由桌面采集器轮询 |

## 7. 已知限制

- **FM27 没有全球转会列表**：世界菜单只有 国家/地区、俱乐部、赛事、洲。全球覆盖必须按俱乐部/联赛逐项枚举；
- 俱乐部转会历史页单页只显示少量行（本次样本 5 条/分节），分页/滚动尚未在实机验证；
- Windows OCR 对中文球员/俱乐部名有误识别（见 `OCR_FIELD_ACCURACY.md`）；
- 桌面 Agent 目前通过 CLI 托管采集，C# 常驻托管与前端状态面板尚未完成（列为后续工作）。
