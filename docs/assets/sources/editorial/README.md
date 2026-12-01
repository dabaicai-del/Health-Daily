# Editorial 装饰与图注参考

参考图：[reference.png](reference.png)

## 1. 刊头装饰

- 在刊头 2px 主规则线下方、0.5px 发丝线上居中放置菱形 ornament。
- 图形：两侧 20px 细线 + 中心菱形 + 实心小点；整体 64 × 12。
- 装饰背景取 `var(--bg)`，遮住穿过它的规则线；颜色取强调色。
- 窄屏（≤480px）隐藏，避免和日期挤在一起。
- 实现：`frontend/src/App.tsx` 的 `.masthead-mark`，样式在 `theme.css`。

## 2. 栏目编号

- 每个 `.section-title` 顺序编号 `01 / 02 / 03…`。
- 编号使用展示衬线 12px、强调色，右侧接 0.5px 强调色分隔线。
- 标题与编号间距 10–12px，标题后的发丝线延伸到版心右边界。
- 实现：`.page { counter-reset: section; }` + `.section-title::before`，不需要在页面里手写编号。

## 3. 图注

- 统一用 `.fig-caption`：10px、0.14em 字距、次文字色。
- 默认右对齐，前面一条 20px 发丝线；空态插图内改为左对齐。
- 已应用于首页立绘图注和三个空态插图；后续新图注直接复用该类。

## 4. 图标规则

- 只使用 inline SVG，统一 `stroke="currentColor"`、`fill="none"`。
- 线宽 1–1.2px，圆头圆角，不填充。
- 新增图标不引入第二套图标库，不新增 npm 依赖。
- 装饰图形不承载状态语义；状态仍由文字、徽章和图案共同表达。
