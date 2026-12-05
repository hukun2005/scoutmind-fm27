# V6.0 性能报告

## 1. 构建结果

- `npx vue-tsc --noEmit`：通过。
- `npm run build`：通过，构建耗时约 8.7s。
- 关键产物（gzip）：
  - `index.js` 1,212.69 kB → 404.82 kB
  - `EChart.js` 523.86 kB → 175.47 kB（异步 chunk）
  - `TransferDirectorView.js` 71.82 kB → 19.92 kB
  - `TransfersView.js` 57.49 kB → 18.12 kB
  - `DataView.js` 52.87 kB → 17.61 kB
  - `PlayersView.js` 43.99 kB → 13.70 kB
  - `PlayerDetailView.js` 42.58 kB → 14.31 kB

## 2. 优化措施

1. 图表库保持异步加载（`defineAsyncComponent`），首页首屏不阻塞。
2. 路由级代码分割沿用现有 Vite 配置，各页面独立 chunk。
3. 首页只保留必要首屏模块；覆盖度、趋势、导入记录收进 `<details>`，减少首屏 DOM。
4. 列表渲染沿用分页与既有虚拟化/分页策略，未新增全量渲染。
5. 视觉层只增加静态样式与少量 computed，未引入轮询或额外请求。

## 3. 与 V5.4 对比

- 新增组件仅 `ClubBadge`，无新依赖。
- 新增 CSS 主要为局部 scoped 样式，体积增量 < 15 kB（未压缩）。
- 未发现明显性能退化；`index.js` 体积与改造前同一量级。

## 4. 待优化项

- `index.js` 仍较大（404.82 kB gzip），可后续将 Element Plus 按需引入进一步拆分。
- ECharts 全量包 175.47 kB gzip，可按需注册图表类型。
- 首页在 1280×800 下需要滚动，属于信息密度取舍，不影响运行性能。

## 5. 结论

PASS（无明显退化）。以上为构建与静态分析结论；未进行真实 FM27 大数据量压测，此项标记为 **NOT_RUN（环境限制）**。
