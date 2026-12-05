# V6.0 发布检查清单

## 1. 视觉与页面

- [x] 所有 21 个业务路由采用统一浅色视觉
- [x] 统一 AppShell（深色侧栏 + 白色顶栏 + #F2F6FC 工作区）
- [x] 统一 PageHeader / KpiCard / SectionCard / 表格 / 状态标签
- [x] 首页按参考图 1 重构（Hero → KPI → 建议/雷达/动态 → 资金流/合同风险）
- [x] AI 转会总监按参考图 2 重构（页头 + 4 KPI + 三段式工作台 + 页签）
- [x] 球员详情深色 Hero 改为浅色
- [x] 高级诊断入口保留且默认折叠
- [x] 无旧深色内容区遗留

## 2. 功能保留

- [x] 八大中心与全部路由
- [x] 16 条历史重定向
- [x] 多存档隔离与顶栏存档切换
- [x] 货币显示切换
- [x] 球员唯一 ID 与中文姓名优先
- [x] 转会交易、费用结构、条款、租借、买断
- [x] AI 学习中心与自动学习
- [x] 数据同步、导入、覆盖度、修复
- [x] 身份复核 / 治理入口

## 3. 数据真实性

- [x] 空状态不伪造数据
- [x] 未知金额 `—`
- [x] 演示数据 / AI 推测 / 未验证有文字标注
- [x] 未完成交易不进入成交统计
- [x] 同期同步状态来自真实 session / 导入记录

## 4. 质量门禁

- [x] `npx vue-tsc --noEmit`
- [x] `npm run build`
- [x] `npx playwright test`（162/162）
- [ ] ESLint（仓库无配置，NOT_RUN）
- [ ] 后端 pytest（未受影响，NOT_RUN）
- [ ] PostgreSQL 迁移 job（未受影响，NOT_RUN）
- [ ] Windows 安装包构建（本轮未执行）
- [ ] 真实 FM27 环境验收（BLOCKED）

## 5. 交付物

- [x] `V6_UIUX_PRE_AUDIT.md`
- [x] `V6_UIUX_DESIGN_SYSTEM.md`
- [x] `V6_UIUX_ROUTE_MAPPING.md`
- [x] `V6_UIUX_COMPONENT_REPORT.md`
- [x] `V6_UIUX_PAGE_MIGRATION_REPORT.md`
- [x] `V6_UIUX_DATA_INTEGRATION_REPORT.md`
- [x] `V6_UIUX_RESPONSIVE_REPORT.md`
- [x] `V6_UIUX_PERFORMANCE_REPORT.md`
- [x] `V6_UIUX_ALL_PAGES_SCREENSHOTS.md`
- [x] `V6_UIUX_TEST_REPORT.md`
- [x] `V6_UIUX_RELEASE_CHECKLIST.md`
- [x] 截图 87 张（84 张页面 × 分辨率 + 3 张状态）
- [x] 截图脚本 `scripts/v6-uiux-screenshots.mjs`

## 6. Git 与发布

- [x] 在独立分支 `feature/v6-uiux` 工作
- [x] 未直接修改 main
- [x] 未合并任何 PR
- [x] 未修改 Branch Protection / Required Checks / Auto Merge
- [ ] 推送分支与 CI（见提交记录；本机 git 代理不可用时标记 BLOCKED）

## 7. 环境阻塞

1. 本机无法连接 GitHub git 端口（代理 127.0.0.1:7897 不可用），push 可能失败；`gh` API 可用。
2. 无 FM27 客户端与真实存档，真实数据验收待补。
3. 未生成 Windows 安装包（如需交付需另执行打包脚本）。
