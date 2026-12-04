# UIUX_DESIGN_SYSTEM — Elite Football Intelligence (V5.0)

令牌唯一来源：`frontend/src/styles/tokens.css`。Element Plus 变量在同一文件的 `:root` 覆盖，
页面与组件禁止硬编码颜色；新增颜色先加令牌再引用。

## 1. 色彩

| 语义 | 令牌 | 值 |
| --- | --- | --- |
| 应用背景 | `--sm-bg-primary` | `#F5F7FA` |
| 卡片 | `--sm-surface` | `#FFFFFF` |
| 主导航 | `--sm-nav-bg` | `#14243A` |
| 导航浮起块 | `--sm-nav-bg-2` | `#1B2F49` |
| 导航文字 / 强调 | `--sm-nav-text` / `--sm-nav-text-strong` | `#A9B6C9` / `#FFFFFF` |
| 导航分组标题 | `--sm-nav-muted` | `#6D7F96` |
| 品牌蓝（强调） | `--sm-accent-blue` | `#3478F6` |
| 成功 | `--sm-status-success` | `#16A36A` |
| 警告 | `--sm-status-warning` | `#E9A23B` |
| 错误 | `--sm-status-danger` | `#D94B4B` |
| 主文字 | `--sm-text-primary` | `#182334` |
| 次级文字 | `--sm-text-secondary` | `#6B7788` |
| 三级文字 | `--sm-text-tertiary` | `#98A3B3` |
| 边框 | `--sm-border-subtle` | `#E5EAF1` |
| 英雄区渐变 | `--sm-gradient-hero` | `#14243A → #1B3050 → #1F3F6D` |

规则：

1. 深色只用于两处：主导航、页面英雄区（首页 / 球员详情），且必须带 `data-dark-surface` 标记。
2. 语义色只表达状态，不做装饰；状态不得只用颜色表达，必须同时有文字或图标。
3. 禁止紫色、荧光色、大面积渐变、过度玻璃拟态。

## 2. 布局

| 令牌 | 值 | 说明 |
| --- | --- | --- |
| `--sm-sidebar-width` | 232px | 展开侧栏（规范区间 220–250） |
| `--sm-sidebar-width-rail` | 68px | 图标轨（规范区间 64–76） |
| `--sm-topbar-height` | 60px | 顶栏（规范区间 56–68） |
| `--sm-page-max` | 1680px | 内容最大宽度 |
| 中心页签 | 40px | 顶栏下方，随中心切换 |

内容结构：侧栏 → 顶栏（面包屑 + 全局搜索 + 同步状态 + 币种 + 存档 + 通知 + 用户）→ 中心页签 → 内容区（`max-width: 1680px` 居中，24px 内边距）。
响应式：≤1199px 自动图标轨；≤900px 侧栏变抽屉；≤640px 收起币种与面包屑。

## 3. 字体与数字

- 字体栈：`Inter, -apple-system, Segoe UI, Microsoft YaHei, PingFang SC, Hiragino Sans GB, system-ui`。
- 层级：页面标题 26px / 区块标题 17px / 正文 14px / 辅助 13px / 标注 12px / 微标 11px。
- 数字：`font-variant-numeric: tabular-nums`，金额统一右对齐或等宽对齐，缺失显示 `—`。

## 4. 间距与圆角

- 间距阶：4 / 8 / 12 / 16 / 24 / 32 / 40 / 48 / 64。
- 圆角：输入与按钮 8px、面板 12px、浮层 16px、胶囊 999px。
- 阴影：`--sm-shadow-1`（卡片）、`--sm-shadow-2`（悬浮）、`--sm-shadow-float`（抽屉/浮层），不使用彩色发光。

## 5. 组件形态

| 组件 | 规范 |
| --- | --- |
| 侧栏条目 | 高 30px，圆角 8，激活背景 `rgba(52,120,246,.18)` + 左侧 2px 品牌蓝条 + 白字 |
| 中心分组标题 | 11px 次级色 + 序号；整行为按钮，默认全部展开，点击折叠/展开，右侧箭头旋转 -90°，`aria-expanded` 同步；图标轨下隐藏箭头 |
| 中心页签 | 13px，激活品牌蓝 + 2px 下划线 |
| 卡片 | 白底 1px 边框 12 圆角，标题 17px 半粗，只有 `accent` 卡片有顶部光线 |
| KPI 卡 | 标签 12px 次级色，数值 26px 半粗左对齐，说明 11px |
| 表格 | 表头 11px 半粗 + 浅灰底，行高 7px/14px 上下内边距，数值列右对齐 |
| 按钮 | 主按钮品牌蓝实色白字，次按钮白底描边；危险操作需二次确认 |
| 状态 | 加载 = 骨架；空 = EmptyState；错误 = ErrorState + 重试；部分数据 = 明确缺失说明 |

## 6. 动效

- 路由切换 220ms 淡入上移；卡片 hover 仅桌面指针设备抬升 2px。
- `prefers-reduced-motion` 与用户偏好 `html[data-reduce-motion="1"]` 均将动效压到 1ms。
