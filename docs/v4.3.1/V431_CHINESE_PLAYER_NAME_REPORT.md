# V4.3.1 游戏内简体中文球员姓名报告

日期：2026-11-29  
状态口径：`PASS` / `PARTIAL` / `FAIL` / `NOT_RUN` / `BLOCKED`

## 一、结论摘要

- **姓名来源是真实的 FM27 游戏数据**：`lang_db.dat` 官方词表、比赛/球探录制文件（`.rec/.pkm/.scm/.apm`）、存档 `.fm` 中的游戏渲染姓名缓存。
- **没有使用任何 AI 翻译、网络译名或人工猜测**；无法可靠确定时返回空，界面回退英文原名。
- 真实存档（`save_id=2`，52,348 个不同姓名）实测覆盖率 **41.02%**（21,475 人）。
- 剩余 58.98% 无法获得中文名，原因已定位且如实保留。
- 真实 FM27 简体中文界面逐人对照：`NOT_RUN`（本次未启动游戏人工核对）。

## 二、Reader 实际读取的字段

| 层级 | 字段 | 是否含中文 |
| --- | --- | --- |
| 最大扫描载荷 `ScanEnvelope` / `players` | `name`（first + second + common name） | 否，仅英文原文 |
| 存档 `players` / `player_snapshots` | 单一 `full_name` | 否 |
| Reader dump / FMSuperScout 导出 | `name` | 否 |
| `lang_db.dat` | 名/姓词条（键 + 中文 + 英文） | 是（组件级） |
| `.rec/.pkm/.scm/.apm` | 人物 ID + 中文全名 + 中文姓 | 是（逐人渲染） |
| `.fm` 存档 | 英文字段 + 中文全名 + 中文姓 | 是（逐人渲染缓存） |

Reader 本身**不能**直接输出独立的中文姓名字段；中文名由离线构建器从上述游戏文件中提取，属于只读接入，未修改 Reader 内存只读边界。

## 三、数据模型与 API 字段

在现有球员模型上扩展展示层字段，不新建重复实体、不改历史迁移：

| 字段 | 含义 |
| --- | --- |
| `name` | 现有英文兼容名称（不变） |
| `name_original` | 原始英文全名 |
| `name_zh` | 游戏内官方简体中文名（可空） |
| `name_language` | 有译名时 `zh-CN`，否则 `null` |
| `name_source` | `fm27_render_cache` 或 `fm27_lang_db_components` |
| `name_verified` | 是否有可信游戏来源 |

已覆盖接口：球员列表/详情/快照、阵容、发展、表现、转会候选、关注名单、AI 总监推荐与球员卡片、治理导出数据。

## 四、真实数据验收

环境：`C:\Users\hukun\Desktop\FM27\backend\data\scoutmind.db`，只读连接（`mode=ro`），存档 `真实数据样本 FMSuperScout 2026-07-14`。

### 4.1 覆盖率

```
不同姓名：52,348
有官方中文名：21,475
覆盖率：41.02%
词典规模：exact 4,293 / shared 230,136 / first 1,001 / last 976
```

### 4.2 20 名不同国家样本

| 国家 | 英文名 | 中文名 | 来源 |
| --- | --- | --- | --- |
| 西班牙 | Adrián Sardinero | — | 缺失 |
| 意大利 | Nunzio Di Roberto | — | 缺失 |
| 法国 | Geoffrey Ghesquière | — | 缺失 |
| 英格兰 | Harvey Marchant | — | 缺失 |
| 德国 | Joshua Kimmich | 约书亚·基米希 | render_cache |
| 葡萄牙 | João Paredes | 若昂·帕雷德斯 | lang_db |
| 墨西哥 | Julián Quiñones | — | 缺失 |
| 日本 | Akihiro Kumakawa | 秋广·熊川 | lang_db |
| 巴西 | Brenner | — | 缺失 |
| 美国 | Miguel Ibarra | — | 缺失 |
| 阿根廷 | Cristián Ivanobski | — | 缺失 |
| 加拿大 | Cyrus Rollocks | — | 缺失 |
| 韩国 | Kang-In Lee | 李刚仁 | render_cache |
| 苏格兰 | Scott McTominay | 斯科特·麦克托米奈 | render_cache |
| 伊朗 | Mohammad Reza Mehdizadeh | — | 缺失 |
| 塞内加尔 | Racine Coly | 拉辛·科利 | lang_db |
| 爱尔兰 | Ethan Boyle | — | 缺失 |
| 哥伦比亚 | José Luis Moreno | — | 缺失 |
| 摩洛哥 | Badr Boulahroud | — | 缺失 |
| 尼日利亚 | George Akpabio | 乔治·阿帕比尔 | lang_db |

### 4.3 已验证译名样例（20 条）

`George Akpabio → 乔治·阿帕比尔`、`Guy Tchonou → 居伊·卓努`、`Nahuel Pereyra → 纳韦尔·佩雷拉`、`Diego Lacerra → 迭戈·莱切拉`、`Nick Cowburn → 尼克·考伯恩`、`Rafael Santos → 拉斐尔·桑托斯`、`Luca Mastrantonio → 卢卡·马斯特兰托尼奥`、`Racine Coly → 拉辛·科利`、`Akihiro Kumakawa → 秋广·熊川`、`Victor Munoz → 维克托·穆尼奥斯`、`Keheran Ganova → 科黑兰·加诺瓦`、`Jesús Cedenilla → 赫苏斯·塞德尼利亚`、`Giacomo Gambetta → 贾科莫·甘贝塔`、`João Paredes → 若昂·帕雷德斯`、`Abdoulaye Kanté → 阿卜杜拉耶·坎特`、`Amadou Soukouna → 阿马杜·索科纳`、`Rédah Atassi → 瑞达赫·阿塔西`、`Rachid Bouhenna → 拉希德·布亨纳`、`Jason Gibon → 杰森·吉本`、`Robin Taillan → 罗宾·塔伊兰`。

### 4.4 同名球员

真实存档中同名组示例：João Silva 12 人、Pablo García 10 人、David 10 人、Vitinho 9 人、Rodri 9 人、Mario 9 人、Diego García 9 人、Álvaro González 8 人、Álvaro García 8 人、Pedro 8 人。

- 身份仍由 `instance_id` / `save_local_uid` 区分；同名不会合并。
- 同名球员会得到相同中文名（因为游戏对同一姓名渲染相同），但记录和详情互不覆盖。

## 五、验收测试

| 编号 | 场景 | 状态 | 说明 |
| --- | --- | --- | --- |
| CN01 | 真实简体中文存档获取游戏内姓名 | PASS（数据）/ NOT_RUN（界面） | 41.02% 来自真实游戏文件；未逐人对照游戏界面 |
| CN02 | 有中文名时全局默认显示中文 | PASS | `PlayerName` / `playerDisplayName` 统一，前端构建通过 |
| CN03 | 中文名缺失正确回退、不伪造 | PASS | `resolve_player_name_info` 缺失返回 `None`，有测试 |
| CN04 | 中文搜索 | PASS | `query=波比` 命中，API 测试通过 |
| CN05 | 英文搜索 | PASS | 与中文查询返回同一 `instance_id` |
| CN06 | 同名球员正确区分身份 | PARTIAL | 身份可区分；显示名相同且无法按姓名区分（游戏本身如此） |
| CN07 | 中文名更新不产生重复球员 | PASS | 同名双人导入后仍为 2 条 |
| CN08 | AI 推荐使用统一中文名 | PASS | `director` 推荐与球员卡片输出 `name_zh` |
| CN09 | 历史转会使用统一中文名 | PARTIAL | 候选接口已输出 `name_zh`；历史转会视图按后端返回名称显示，未逐页截图验证 |
| CN10 | 数据导出名称一致 | PARTIAL | 前端播放器导出仅治理队列（身份复核字段）；未新增球员 CSV 导出 |

## 六、仍无法获取中文名的原因（真实结论）

1. 官方中文名不是存档字段；游戏对同一英文名的多个译法由**姓名行变体键**决定。
2. 该键不暴露在运行时姓名对象中（6,542 个已验证词条的最佳键精确率仅 76%，按语言/姓名行 ID/算术变换全部证伪）。
3. 离线只能使用“游戏实际渲染过的姓名”缓存（存档/录制），因此覆盖率随玩家比赛与存档增长，当前 41.02%。
4. 在获得逐人变体键或游戏显示名函数调用能力前，**不做任何推断补全**。

## 七、结论

中文姓名链路已接入真实游戏数据，前端全局统一，搜索与身份匹配通过自动化测试；覆盖率与缺失原因是真实且可复核的。真实 FM27 界面逐人核对未执行，不能标记为完整 PASS。
