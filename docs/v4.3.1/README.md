# V4.3.1 文档索引与兼容说明

日期：2026-11-29

## 报告

1. [基线审查与整合审计](V431_BASELINE_AND_INTEGRATION_AUDIT.md)
2. [PR 整合报告](V431_PR_INTEGRATION_REPORT.md)
3. [中文球员姓名报告](V431_CHINESE_PLAYER_NAME_REPORT.md)
4. [经理身份识别报告](V431_MANAGER_IDENTITY_REPORT.md)
5. [俱乐部切换报告](V431_CLUB_SWITCH_REPORT.md)
6. [持续诊断报告](V431_CONTINUOUS_DIAGNOSTICS_REPORT.md)
7. [AI 总监 UX 报告](V431_AI_DIRECTOR_UX_REPORT.md)
8. [最终验收报告](V431_FINAL_ACCEPTANCE_REPORT.md)

## 数据模型说明

本轮**没有新增数据库表或列**，沿用 V4.3 迁移 head `f7a8b9c0d1e2`，因此不需要新的 Alembic 迁移与回滚脚本。

- `manager_career_spells`：经理任期区间（V4.3 既有）。
- `squad_diagnostics`：诊断快照（V4.3 既有）；`inputs_json` 新增 `module_digests`、`roster_digest`、`unavailable_signals`；
  `payload_json` 新增 `manager`、`career_spell_id`、`data_version`、`diagnostic_version`、`affected_modules`、`affected_sections`。
- 球员中文名是**展示层派生字段**，不写入数据库：由 `app.localization.resolve_player_name_info()` 从离线游戏词表解析。
  这样不会为 5 万球员新增冗余列，也不会因姓名更新产生重复球员。

## Reader 兼容说明

- Reader 只读边界不变：未修改 FM27 进程内存、存档文件或游戏安装文件。
- 中文名构建脚本只读取：`lang_db.dat`、比赛/球探录制、存档 `.fm`；输出独立 JSON 词表。
- Reader 扫描载荷仍只有 `user_club_uid`，没有 `manager_name`；经理身份读取为 `BLOCKED`。
- 版本闸门、存档指纹与只读安全策略沿用 V3.2.9.2 / V4.2.5 既有实现。

## 回滚

- 代码回滚：还原到 `24d9372` 即可（本轮无 schema 变更）。
- 数据回滚：无需数据库降级；若需移除中文名，删除 `backend/app/localization/` 与相关引用即可，不影响英文原名。
