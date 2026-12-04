# 当前经理与执教俱乐部识别

## 1. 数据来源

读取器 `Dumper.cs` 从存档/内存中解析：

- `meta.manager`：当前用户经理显示名（实测 `kun hu`）
- `meta.managerUid`：经理唯一 ID（实测 `2002090505`）
- `meta.myClub`：当前执教俱乐部（实测 `埃弗顿足球俱乐部`）
- `meta.myClubUid`：俱乐部内存 UID（实测 `650`）

## 2. 规则

1. 排除占位名/空名/编辑器占位名。
2. 多个经理且无法唯一确定用户经理时置空，不猜测。
3. 仅当经理 UID 存在且任职关系有效时写入 `MyClubContext`；否则保留“未确认”。
4. 俱乐部按 `managerUid → 当前任职 → clubUid` 解析，不使用历史缓存或俱乐部名猜测。
5. 俱乐部 UID 在 `clubs.uid` 中为 Unicode slug（`fs-` + 规范化名称），中文俱乐部可稳定落库。

## 3. 服务层

`backend/app/services/club_context.py` 统一输出：

```json
{
  "save": {...},
  "manager": {"name": "kun hu", "uid": "2002090505"},
  "club": {"id": 784, "name": "埃弗顿足球俱乐部", "uid": "fs-..."},
  "compatibility": {"status": "supported", "game_build": "26797085"},
  "squad_synced_at": "...",
  "context_version": 1
}
```

所有页面通过该服务读取本队，不在前端各自推断。

## 4. 验证

- 自动化：`backend/tests/test_v457_my_club_auto_detection.py`（7 项，含多经理/无任职/退出重启）。
- 真实存档：经理 `kun hu`，本队埃弗顿，阵容 23 一线队 + 44 青年队（见 `squad-data-coverage.md`）。
