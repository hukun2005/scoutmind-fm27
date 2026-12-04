# 全球球员中文姓名库

## 1. 存储位置与结构

- 运行时词典：`backend/app/localization/data/player_names_zh.json.gz`（约 2 MB）
- 构建脚本：`tools/build_player_names_zh.py`
- 审核报告：`backend/app/localization/data/player_names_zh.json.audit.json`
- 解析 API：`backend/app/localization/player_name_zh.py`

词典结构：

```json
{
  "version": 2,
  "exact": {"jordan pickford": "乔丹·皮克福德"},
  "first": {"jordan": "乔丹"},
  "last": {"pickford": "皮克福德"},
  "shared": {"...": "..."},
  "rejected": {"...": "候选冲突原因"}
}
```

## 2. 球员身份键

- 姓名库以 **规范化英文全名** 为键（NFKD 去重音、小写、去多余空格），仅用于展示。
- 球员主键始终是存档内唯一 `save_local_uid`（= FM UID）；姓名更新不会新建球员。
- 同名球员：姓名库只提供显示文本，不参与球员合并；球员合并只使用 UID + 存档身份。
- 冲突处理：同一英文名对应多个不同中文全名时不写入 `exact`，记录到 `rejected`。

## 3. 解析优先级（`resolve_player_name_info`）

1. `exact` 精确全名命中 → `source=fm27_render_cache`，`verified=true`
2. `name_zh` 已由导入器写入（读取器/存档姓名）→ 最高优先，直接使用
3. `first + last` token 唯一对照 → `source=fm27_lang_db`，`verified=true`
4. 未命中 → `name_zh=null`，前端显示英文原名

## 4. 更新流程

1. 新存档/录像扫描 → 生成候选 (英文全名, 中文全名)。
2. 与语言库 token 交叉校验；同一英文名多候选则丢弃。
3. 重建 `player_names_zh.json.gz` 并更新 audit。
4. 导入器只对新球员或 `name_zh` 为空的球员写入，不覆盖已确认值。
5. 搜索索引同时包含 `full_name` 与 `name_zh`，无需重建。

## 5. 统计口径（本存档）

| 指标 | 数值 |
|---|---|
| 有可靠中文名 | 22,063 |
| 匹配成功 | 22,063 |
| 匹配率 | 38.66% |
| 无可靠中文名 | 35,018 |
| 名称冲突 | 记录于 `rejected`（如 christian nørgaard） |
| 未验证数量 | 0（未验证不写入正式名称库） |
