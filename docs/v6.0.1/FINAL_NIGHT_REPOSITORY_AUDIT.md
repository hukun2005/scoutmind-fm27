# V6.0.1 最后一夜仓库与 PR 审计

- 审计时间：2026-12-06（本地）
- 审计分支：`release/v6.0.1-final-acceptance`（从合并后的 main 新建）
- 状态口径：PASS / PARTIAL / FAIL / BLOCKED / NOT_RUN

## PR #71

| 项目 | 值 |
| --- | --- |
| 审计前 main | `45de2c0cf7639d22d52f6d9312c61ca873892030` |
| PR #71 head | `4748082638688056cc07b9ff1cb049ddd71ffbb1` |
| 最终 CI run | `47545704589`（Backend / .NET / Frontend / Playwright / Upload / PostgreSQL / Quality Gate 全绿） |
| Review | 无 review，未要求 review；`mergeStateStatus=CLEAN` |
| 合并方式 | merge commit |
| 合并结果 | `9038f18bc5dbf289d0465e1cfd66bc1b254cbcce`，2026-12-05T18:57:43Z |
| 合并后 main | `9038f18` |

合并前没有新的未推送提交；工作区干净。PR #71 的主体是 6.0.1 版本号、fmsave 打包、27.1.1 版本闸门、真实账本接线、每存档初始化状态与窗口国家/赛季修正。

## 其他开放 PR

| PR | 分支 | 结论 |
| --- | --- | --- |
| #69 | `release/v6.0.0-installer` | 仍开放；内容为 6.0.0 版本号与安装包，已被 #71 的 6.0.1 取代。未擅自关闭，已在 PR 留言说明。 |

## 今晚使用的基线

- 代码基线：`9038f18`（PR #71 合并提交）。
- 今晚分支只提交验收报告，不修改业务代码；因此安装包与代码基线和 main 一致。
- 安装包在今晚基于 `9038f18` 重新完整构建（前端 + 后端 + NSIS）。

## 结论

- PR #71 已按保护规则正常合并，CI 全绿。
- 剩余开放 PR 只有已被取代的 #69，不影响 6.0.1 发布。
- 今晚验收以 `9038f18` 为唯一代码基线。
