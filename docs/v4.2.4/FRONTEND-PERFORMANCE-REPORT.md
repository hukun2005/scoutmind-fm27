# V4.2.4 前端性能与交互收口报告

> 范围：ECharts 按需加载、图表组件延迟加载、请求与缓存一致性、UI 收口核对。
> 约束：不推翻 V4.2 Intelligent Workspace / Premium Light，不改业务计算。

## 1. ECharts 按需加载

### 改动前

`src/components/EChart.vue`：

```ts
import * as echarts from 'echarts'   // 打包全部图表类型 + 组件
```

构建产物：`chart-*.js` **1,044.14 kB**（gzip 346.25 kB），由所有图表页面共享加载。

### 改动后

```ts
import * as echarts from 'echarts/core'
import { BarChart, LineChart, RadarChart, ScatterChart } from 'echarts/charts'
import { AriaComponent, GridComponent, LegendComponent, RadarComponent, TooltipComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'

echarts.use([...])
```

- 只注册实际使用的 4 种图表（line / bar / radar / scatter）与 grid / tooltip / legend / radar / aria / canvas；
- 未改变任何 option 生成逻辑，图表数据与计算结果完全一致；
- `EChart.vue` 原有的 `dispose()`（卸载）、`ResizeObserver`（尺寸变化重绘）、`setOption(..., { notMerge: true })`（避免旧系列残留）保持不变。

### 图表组件延迟加载

`DashboardView`、`DevelopmentView`、`CompareView`、`PlayerDetailView` 由静态导入改为：

```ts
const EChart = defineAsyncComponent(() => import('../components/EChart.vue'))
```

页面框架、表格与空状态先渲染，图表库在图表真正挂载时才下载；无图表的页面/首屏不再下载图表库。

### 体积对比

| 产物 | 改动前 | 改动后 | 变化 |
|---|---:|---:|---:|
| 图表 chunk | 1,044.14 kB | **511.60 kB** | **−51.0%** |
| gzip 图表 chunk | 346.25 kB | ~175.5 kB | **−49.3%** |
| 主入口 `index` | 1,198.53 kB | 1,172.30 kB | −2.2% |
| 图表页首屏 JS | 2,242.67 kB | 1,683.90 kB | **−24.9%** |
| 无图表页 JS | 1,198.53 kB | 1,172.30 kB | −2.2% |

构建验证：`npm run build`（`vue-tsc --noEmit && vite build`）PASS。

## 2. 请求与缓存一致性

V4.2.1 已完成的基础在本轮核对并保持：

| 机制 | 位置 | 状态 |
|---|---|---|
| 请求取消/超时/网络错误分类（AbortError 不当作离线） | `api/client.ts` | 保持 |
| 过期响应丢弃（`requestSeq`） | `stores/players.ts` | 保持 |
| 数据治理页请求守卫（离开页面取消、局部失败不清空整页） | `views/GovernanceView.vue` | 保持 |
| 发展榜单按存档缓存 + 数据版本失效 | `analytics/development.py` | 保持 |
| `data-health` 仅数据页请求，无全局轮询 | `views/DataView.vue` | 核对通过（无重复请求） |
| 路由级代码分割 | `router/index.ts` 动态导入 | 保持 |
| 图表实例释放/尺寸重绘 | `components/EChart.vue` | 保持 |

本轮新增：

- 图表库与图表组件改为按需加载（见第 1 节），减少首屏与无图表页的 JS 解析/执行时间；
- 发展页空状态改为展示后端 `empty_reason`，加载中 / 空 / 错误三态不混淆。

未发现跨存档缓存污染：发展榜单缓存键包含 `save_id` 与 `data_revision`；游戏时钟不缓存。

## 3. UI/UX 收口核对

| 页面 | 主题 | 空状态 | 加载态 | 结论 |
|---|---|---|---|---|
| 首页 | Premium Light | 统一组件 | 骨架/占位 | 一致 |
| 球员探索 | Premium Light | 统一 | 表格占位 | 一致 |
| 球员对比 | Premium Light | 统一 | 占位 | 一致 |
| 关注名单 | Premium Light | 统一 | 占位 | 一致 |
| 阵容分析 | Premium Light | 统一 | 占位 | 一致 |
| 球员发展 | Premium Light | **原因可解释**（新增） | 占位 | 一致 |
| 表现分析 | Premium Light | 统一 | 占位 | 一致 |
| 引援机会 | Premium Light | 统一 | 占位 | 一致 |
| 转会情报 | Premium Light | 统一 | 占位 | 一致 |
| AI 足球总监 | Premium Light | 统一 | 步骤进度 | 一致 |
| AI 球探助手 | Premium Light | 统一 | 步骤进度 | 一致 |
| 游戏数据 | Premium Light | 统一 | 分区加载 | 一致 |

未引入深色页面或单页主题覆盖；`v4.1` 主题一致性测试保持通过。

## 4. 性能记录

| 指标 | 数值 |
|---|---|
| 生产构建耗时 | ~11s |
| 图表 chunk gzip | ~175.5 kB（原 346.25 kB） |
| 图表页首屏 JS | 1,683.90 kB（原 2,242.67 kB） |
| 发展榜单（真实库 54,570 人，空状态诊断） | 0.67s，二次请求命中缓存 |
| 球员列表（真实库，50 条/页） | < 0.3s |

未以“构建体积变小”作为唯一指标：同时核对了请求数量（无新增重复请求）、图表实例生命周期与空/错误状态。

## 5. 剩余优化空间（未实施）

1. **Element Plus 全量注册**（`main.ts` `import ElementPlus from 'element-plus'`）是主入口 1.17 MB 的主因。
   改为按需注册需要逐组件迁移样式，超出本轮范围，且新增 `unplugin-vue-components` 属于新依赖，未引入。
2. 大数据表格仍为一次性渲染当前页（50 行），未做虚拟滚动；当前分页已限制数量，暂无必要。
3. 真实 46,308 人扫描的导入耗时偏高（见 V4.2.3 报告），属于后端写入路径优化，不在前端范围。
