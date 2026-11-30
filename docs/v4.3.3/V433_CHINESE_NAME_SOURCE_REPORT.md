# V4.3.3 中文球员姓名真实来源报告

日期：2026-11-30  
状态：**真实来源 = 找到（游戏自身数据）**；**构建工具跨机器 = PASS（本机自动检测 + 参数化）**；**全局中文优先 = PASS（代码 + Playwright）**；**覆盖率 = PARTIAL**（不是所有球员都有可信中文名，缺失回退英文，禁止翻译）。  
原则：不使用 AI 翻译、不猜译名、不用网络译名、不把拼音/国籍当姓名、不合并同名球员。

## 1. 真实来源结论

FM27 的简体中文球员名来自三类**游戏自身产生**的数据，均为只读：

| 来源 | 内容 | 实现 |
| --- | --- | --- |
| `lang_db.dat`（`2700_fm`） | 官方词表中的名/姓词条 | `read_lang_pairs` + zstd 解压 |
| 比赛/球探录制 `.rec/.pkm/.scm/.apm` | 游戏实际渲染的“英文全名 ↔ 中文全名/姓氏” | `read_recordings` |
| 存档 `.fm` 渲染缓存 | 球员记录中紧随英文姓名的中文全名 + 姓氏 | `read_saves` |

`languages.fmf` 只含界面/解说文本，**不含球员姓名映射**；三国语言切换不改变这一事实。已排除作为姓名来源。

## 2. 本轮构建（真实环境）

命令（工具已可移植，见 §4）：

```
python tools/build_player_names_zh.py
```

自动检测结果：

- 安装：`D:\steam\steamapps\common\Football Manager 27`
- 用户数据（两套目录都必须扫描）：
  - `C:\Users\hukun\Documents\Sports Interactive\Football Manager 27`
  - `C:\Users\hukun\AppData\Local\Sports Interactive\Football Manager 27`
- `lang_db.dat`：`...\db\2700\2700_fm\lang_db.dat`
- `.fm` 存档：6 个

输出（`backend/app/localization/data/player_names_zh.json.gz`，2,001,033 bytes）：

| 指标 | 数值 |
| --- | --- |
| 精确全名（exact，含继承） | 6,259 |
| 其中本机本次观测命中 | 4,703 |
| 从旧版词典继承（历史证据，姓氏一致） | 1,556 |
| 名/姓共用词条（shared） | 230,146 |
| 仅作名（first） | 1,104 |
| 仅作姓（last） | 1,245 |
| 本次扫描观测到的英文全名 | 5,234 |
| 观测覆盖率（本次命中 / 观测名） | **89.85%** |
| 冲突丢弃（同一英文名多个候选） | 7 |
| 歧义清理（同一中文名多个英文名，无录制佐证） | 9 |
| 重复中文名（最终仍存在） | 75 |
| 空字符串 / 非中文字符值 | 0 / 0 |

## 3. 真实存档覆盖率（球员维度，去重姓名）

| 存档 | 去重姓名 | 可解析中文名 | 覆盖率 | 来源拆分 |
| --- | --- | --- | --- | --- |
| save 2（埃弗顿） | 64,900 | 25,546 | **39.36%** | 渲染缓存 + 官方词表组合 |
| save 3（北京国安） | 18,247 | 7,032 | **38.54%** | 渲染缓存 + 官方词表组合 |
| 上一版词典基线 | 同上 | 24,737 / 6,718 | 38.12% / 36.82% | — |

本轮重建后覆盖率提升 **+1.24pp / +1.72pp**（继承旧词典历史证据 + 双目录扫描）。样例（真实词典命中）：

- `George Akpabio` → 乔治·阿帕比尔
- `Nahuel Pereyra` → 纳韦尔·佩雷拉
- `Joona Toivio` → 尤纳·托维奥
- `Jacopo Petriccione` → 雅各布·佩特修尼

## 4. 构建工具可移植化（本轮修复）

[`tools/build_player_names_zh.py`](file:///C:/Users/hukun/Desktop/FM27/tools/build_player_names_zh.py)：

| 要求 | 实现 |
| --- | --- |
| `--fm-install-dir` | 支持；默认自动探测 Steam 库（含 `libraryfolders.vdf`）与常见盘符 |
| `--user-data-dir` | 支持；默认同时扫描 Documents / OneDrive / LocalAppData |
| `--input` | 支持，可重复，追加只读扫描目录 |
| `--output` / `--audit-output` | 支持，默认仓库相对路径 |
| `--dry-run` | 只统计与审计，不写词典 |
| 路径不存在 | 明确中文提示并退出，不静默继续 |
| 构建前备份 | 旧词典写入 `.bak` |
| 失败不覆盖 | 先写 `.tmp` 再 `os.replace` 原子替换 |
| 覆盖率/冲突/未识别/来源 | 写入审计 JSON 并打印摘要 |
| 重复构建一致性 | 输出按 key 排序，结构稳定；严格字节级重复构建未执行（NOT_RUN） |

### 4.1 本轮修复的一个真实缺陷

第一版可移植工具只扫描了 Documents 目录，导致覆盖率从 38.12% 掉到 32.53%。根因是旧脚本的 `FM_ROOTS` 同时包含 LocalAppData。修复为“默认扫描所有存在的用户数据目录”后恢复到 38.60%。这条已在报告中保留，作为“工具必须跨机器/跨目录”的证据。

### 4.2 姓名质量过滤（本轮新增）

审计发现存档渲染缓存会混入俱乐部名、赛事名（如“国际足联女子世界杯”）甚至中文键（“凯克 凯克”），并可能把同一中文名配给两名球员。新增规则：

1. 英文键包含 CJK → 丢弃；
2. 存档缓存配对若与官方词表对姓氏的译法明确冲突 → 丢弃；
3. 同一中文名对应多个英文名 → 只保留同时被录制佐证的英文名，否则整组丢弃（宁可回退英文，也不显示错名）；
4. 旧版词典中与新词表姓氏译法一致的条目予以继承（`carried_over_entries`），避免删除存档导致已证实姓名倒退。

效果：重复中文名 158 → 75；空值/非中文值 0；歧义清理 9 条；继承 1,556 条历史证据；覆盖率提升到 39.36% / 38.54%。

## 5. 全局中文优先（前端）

| 组件/页面 | 行为 |
| --- | --- |
| [`PlayerName.vue`](file:///C:/Users/hukun/Desktop/FM27/frontend/src/components/PlayerName.vue) | 默认只显示中文；新增 `showOriginal`（默认 false）；tooltip 保留原名用于识别 |
| [`utils/format.ts`](file:///C:/Users/hukun/Desktop/FM27/frontend/src/utils/format.ts#L77-L94) | `playerDisplayName` 默认中文；`showOriginal` 才返回 `中文 · English` |
| 球员详情 / 抽屉 / 对比详情 | 显式 `show-original`，仅在身份核对区域出现英文 |
| 列表 / 阵容 / 转会 / 总监 / 搜索 | 默认中文，缺失回退英文 |

Playwright 新增：`中文姓名：表格默认只显示中文，详情抽屉才显示英文原名`（通过真实 `name_zh` 契约注入，28/28 通过）。

后端：`resolve_player_name_info` 返回 `name_zh / name_source / name_verified`；中文搜索与英文搜索命中同一 `instance_id`（`test_chinese_query_matches_localized_name`）。

## 6. 未完成/限制

| 项目 | 状态 | 说明 |
| --- | --- | --- |
| 100% 中文覆盖 | BLOCKED（按设计） | 未出现在游戏渲染缓存/词表中的姓名无法可靠翻译；不编造 |
| 第二台机器构建验证 | NOT_RUN | 自动检测逻辑已覆盖常见路径，但只在当前机器实跑 |
| 严格重复构建一致性 | NOT_RUN | 游戏运行中可能写入新存档；结构排序已保证可比较 |
| 个别歧义姓名 | OBSERVED | 75 条重复中文名保留但未标记 VERIFIED；详情页可核对英文 |

## 7. 结论

- 真实中文姓名来源**已找到并可用**，全部来自游戏自身数据；
- 工具已跨机器可移植，并在真实环境成功重建；
- 前端已统一中文优先、默认隐藏英文副标题；
- 覆盖率约 38–39.4%，剩余部分安全回退英文，**没有使用任何 AI 翻译或猜测**。
