# UIUX 2.1 AI 转会总监工作台

页面：`/transfer-director`
文件：`frontend/src/views/TransferDirectorView.vue`

## 1. 三段式决策工作台

在原有统计条与球员选择器之间新增 `决策工作台` 区块（`aria-label="决策工作台"`），默认在页面顶部可见：

### 市场机会

- 展示机会雷达返回的前 3 个候选：球员、俱乐部、位置、年龄、综合评分。
- 机会来源为推断时标记 `AI 推测`；已确认时标记 `已验证`。
- “热门位置需求（机会样本）”只统计当前机会样本中的位置分布，不宣称市场整体需求。
- 空状态说明“没有样本时不会生成虚构球员”。

### 交易决策

- 今日任务来自：
  - 机会摘要的 `contract_expiring`、`new_24h`、`ai_inferred`；
  - `overview.negotiations_total`。
- 每项任务可直接跳到机会雷达或谈判记录。
- 显示当前目标、买入/出售报价是否已生成，并跳转报价工作台。
- 明确“报价金额由确定性报价引擎计算；AI 只解释逻辑与风险”。

### AI 学习成果

- 已学习成交、条款样本、确认事件、模型置信度、最近学习时间。
- 样本不足时使用 `learning.available === false` 与后端 `message` 说明，不伪造数字。
- 明确“只统计真实成交样本；演示数据不计入学习”。

## 2. 保留的原有能力

- 机会雷达（统计、筛选、表格、详情抽屉、提醒）。
- 买入/出售/租借报价、预算提示、保存草稿、谈判事件与复盘。
- 合同与条款、俱乐部画像、成交策略、相似案例。
- 在线持续学习状态、暂停/恢复、重点俱乐部、最近动态。
- 后台扫描进度与取消。

## 3. 数据来源

| 区域 | 接口 |
| --- | --- |
| 总览 | `GET /transfer-director/overview` |
| 今日任务 | `GET /transfer-director/opportunities/summary` |
| 市场机会 | `GET /transfer-director/opportunities` |
| 学习成果 | `GET /transfer-director/learning-status` |
| 在线学习 | `GET /transfer-learning/status` |
| 谈判 | `GET /transfer-director/negotiations` |

未新增接口，未改变报价引擎与学习逻辑。

## 4. 测试

`frontend/tests/e2e/uiux-2.1.spec.ts` 校验：

- 三个区域标题渲染；
- 真实机会球员与 `AI 推测` 标记；
- 合同到期任务；
- 学习成果字段（已学习成交）。
