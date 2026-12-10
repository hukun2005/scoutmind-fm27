# ScoutMind FM27 中文名称补丁安装器

此目录仅提供安全安装/卸载脚本，不捆绑或转载第三方补丁文件。

## 推荐来源（请从原作者页面下载）

- PlayGM FM27 内核汉化：https://playgm.cc/thread-987030-1-1.html
- PlayGM FM27 懒人包（整合内容，谨慎避免重复安装）：https://www.playgm.cc/forum.php?mod=viewthread&tid=987205

作者 2026-12-03 的更新说明覆盖五大联赛常见球员名及多个欧洲联赛，但并非承诺所有球员 100% 中文。缺少可信中文姓名时必须保留游戏原名，不允许 ScoutMind 自动翻译。

## 安装

1. 退出 FM27。
2. 从 PlayGM 原帖下载适用于当前 FM27 数据库版本的中文名称补丁并解压。
3. 解压目录应包含 2700/lnc、2700/dbc、2700/edt。若原帖版本结构不同，不要强行安装。
4. PowerShell 运行：

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\Install-ScoutMind-FM27-NamePatch.ps1 -PatchRoot 'D:\Downloads\FM27-Chinese-Pack'
```

如未自动找到游戏目录，增加 -GamePath 参数。先预演可增加 -WhatIf。

安装器只合并补丁提供的文件，不会用第三方补丁目录替换整个 2700 数据库。安装前完整备份原数据库到 %LOCALAPPDATA%\ScoutMind\FM27NamePatch\backups；不会修改 Documents 中的存档、游戏进程或内存。

## 卸载

退出游戏后运行：

```powershell
.\Uninstall-ScoutMind-FM27-NamePatch.ps1
```

卸载从备份恢复原始数据库。备份不会自动删除。

## 兼容性

- 本方案按新存档验收。DBC/EDT/数据库级名称修改通常要求新开档；不承诺旧存档同步更新。
- FM27 27.1 中文环境下，普通 LNC 对部分中日韩球员姓名存在限制；需使用作者提供的内核汉化数据资源，不能仅靠 LNC 承诺中文姓名。
- 默认数据库目录为 2700。游戏更新新增其他数据库版本时，必须确认补丁作者明确支持后再使用对应目录。
- Steam 文件验证或游戏更新可能还原原文件。更新后先检查兼容性。
- 不要叠加多个会覆盖相同 lnc/dbc/edt 文件的实名修复包。

## 验收

- [ ] 确认游戏构建和数据库版本与补丁兼容
- [ ] 抽查五大联赛及目标欧洲联赛俱乐部全名/简称/昵称
- [ ] 抽查球员中文名，确认来自补丁原始资源
- [ ] 确认缺失中文名时保留原文
- [ ] 新建存档验证
- [ ] 卸载后原始数据库恢复

第三方补丁内容归原作者所有。本仓库不包含第三方 LNC/DBC/EDT 或词典文件。