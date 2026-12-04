# UIUX 2.1 截图报告

## 1. 截图目录

- 改造后：`docs/uiux-2.1/screenshots/`
- 改造前（UIUX 2.0 基线）：`docs/uiux-2.0/screenshots/01-overview.png` 等

本机没有 FM27 与真实存档，截图脚本使用固定演示报文，仅用于布局与响应式验收；数字不代表真实业务数据。

## 2. 改造后截图（4 档分辨率 × 4 页面）

| 页面 | 1280×800 | 1366×768 | 1440×900 | 1920×1080 |
| --- | --- | --- | --- | --- |
| 首页 | `overview-1280x800.png` | `overview-1366x768.png` | `overview-1440x900.png` | `overview-1920x1080.png` |
| 转会情报 | `transfers-1280x800.png` | `transfers-1366x768.png` | `transfers-1440x900.png` | `transfers-1920x1080.png` |
| AI 转会总监 | `transfer-director-1280x800.png` | `transfer-director-1366x768.png` | `transfer-director-1440x900.png` | `transfer-director-1920x1080.png` |
| 球员详情 | `player-detail-1280x800.png` | `player-detail-1366x768.png` | `player-detail-1440x900.png` | `player-detail-1920x1080.png` |

## 3. 改造前 → 改造后对照

| 页面 | 改造前 | 改造后 |
| --- | --- | --- |
| 首页 | `docs/uiux-2.0/screenshots/01-overview.png` | `docs/uiux-2.1/screenshots/overview-1440x900.png` |
| 转会情报 | `docs/uiux-2.0/screenshots/06-transfers.png` | `docs/uiux-2.1/screenshots/transfers-1440x900.png` |
| AI 转会总监 | `docs/uiux-2.0/screenshots/07-transfer-director.png` | `docs/uiux-2.1/screenshots/transfer-director-1440x900.png` |
| 球员详情 | `docs/uiux-2.0/screenshots/03-player-detail.png` | `docs/uiux-2.1/screenshots/player-detail-1440x900.png` |

## 4. 观察

- 首页：四项 KPI 一行展示；阵容短板雷达与合同风险并排；资金流向卡片在首屏下方。
- 转会页：首屏可见标题状态、五项指标、筛选、表格与右侧“当前页费用结构”。
- AI 转会总监：首屏可见市场机会、交易决策、AI 学习成果三列。
- 1280 下表格列较多，使用表格内部横向滚动，不撑破页面。

## 5. 复现命令

```powershell
cd frontend
npm run dev -- --host 127.0.0.1 --port 5173
# 另开终端
node scripts/uiux-2.1-screenshots.mjs
```
