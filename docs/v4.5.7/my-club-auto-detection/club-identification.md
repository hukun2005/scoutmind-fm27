# 当前执教俱乐部识别（V4.5.7）

## 1. 识别链路

```
用户经理 person
  → contract (PERO_FULL_CONTRACT)
  → team (CON_TEAM)
  → club (TEAM_CLUB)
  → meta.myClub / meta.myClubUid / meta.myClubRep
  → 扫描协议 clubs[].is_user_club = true
  → fm_saves.user_club_id（payload_clubs 来源）
```

同时保留团队经理指针反向校验：遍历俱乐部球队，`TEAM_MANAGER ∈ 人类经理地址集合` 时确认本队。

## 2. 俱乐部名解析

俱乐部对象名称位于 `+0xC0`（全名）与 `+0xC8`（短名）。真实内存：

```
0xC0 = 埃弗顿足球俱乐部
0xC8 = 埃弗顿
```

FM27 在中文界面下名称是中文。修复前 `PlausibleClub` 只接受拉丁字母，因此两个名称都被拒绝。
修复后接受任意 Unicode 字母，中文名称正常返回。

## 3. 稳定 UID

- 读取器在 meta 输出 `myClubUid`（俱乐部对象 `OBJ_DUNI`，真实值 `650`）；
- 协议 `clubs[]` 增加可选的 `external_uid`（当前后端模型未持久化，见限制）；
- 后端俱乐部 UID 仍由名称稳定派生：`fs-<unicode-slug>`，保证同一存档内唯一、跨扫描稳定。

修复前后端 slug：

```
修复前：fs-unknown（所有中文俱乐部）
修复后：fs-埃弗顿足球俱乐部 / fs-维尼亚德尔马埃弗顿（不同）
```

## 4. 自动设置本队

`backend/app/ingestion/importer.py::_import_clubs`：

```python
if record.is_user_club and save.user_club_id is None:
    resolver.set_user_club(club.id, source=SOURCE_PAYLOAD_CLUBS)
```

规则：

- 只在 `user_club_id` 为空时自动写入，**不覆盖用户显式选择**；
- 来源记录为 `payload_clubs`；
- 同一存档的不同扫描结果一致，不会重复写；
- 不同存档各自一份 `fm_saves.user_club_id`，互不影响。

## 5. 失败与歧义

| 情况 | 行为 |
|---|---|
| 读不到经理合同/球队 | `myClub=null`，前端保持未识别 |
| 多个有效人类经理 | 读取器置空，后端 `CLUB_UNRESOLVED` |
| 俱乐部名解析失败 | `club_uid` 为空，不猜俱乐部 |
| 兼容性未通过 | 扫描前被门禁阻止，不产生本队数据 |

## 6. 真实结果

```
俱乐部：埃弗顿足球俱乐部
联赛：英格兰超级联赛
数据库 ID：1355
来源：payload_clubs
```
