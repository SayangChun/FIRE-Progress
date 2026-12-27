"""把最新数据渲染成一个可以直接看的静态页（GitHub Pages 用）。

和 README 的关系：README 是给 GitHub 上的读者看的，这个页面是给手机浏览器看的。
两者共用 data/latest.json，所以数字不会打架；图表复用 reports/ 下的 SVG。

唯一的例外是**资产走势图**：README 里只能放静态 SVG（GitHub 会剥离脚本），
所以这里用内嵌 JSON + 原生 JS 画成日 / 周 / 月 / 年 K 线（红涨绿跌 + 均线），
支持周期切换、缩放与拖拽——「看每天的走势」这件事只有网页版能做到。
不引任何外部库，断网也能开。

用法：
    python scripts/site.py                  # 输出到 site/
    python scripts/site.py --out /tmp/site   # 输出到别处（CI 用）
"""

from __future__ import annotations

import argparse
import json
import shutil
from datetime import date as _date
from pathlib import Path

from . import config as cfgmod
from .blocks import whv_verdict
from .fmt import money

# 资产顺序固定，避免 dict 顺序变化导致页面上下跳
ASSET_LABELS = {
    "sp500": "标普500基金",
    "ndx100": "纳指100基金",
    "stablecoin": "稳定币",
    "broker_wealth": "券商理财",
    "cash_cny": "人民币活钱",
    "emergency_reserve": "应急储备（小荷包）",
}

CSS = """
:root {
  --bg: #ffffff;
  --bg-soft: #f6f7f8;
  --fg: #1f2328;
  --muted: #5c6670;
  --line: #e6e8eb;
  --accent: #c2410c;
  --accent-soft: #fdf0e7;
  --up: #15803d;
  --down: #b91c1c;
  /* K 线用 A 股惯例（红涨绿跌），与页面盈亏的绿盈红亏相反 */
  --k-up: #dc2626;
  --k-down: #16a34a;
  --k-flat: #9ca3af;
  --k-grid: #eceef1;
  --k-axis: #cfd6dd;
  --k-ghost: #2563eb;
  --k-tag: #2563eb;
  --k-ma5: #d97706;
  --k-ma10: #2563eb;
  --k-ma20: #c026d3;
  --k-ma30: #059669;
  --k-sim: #b45309;
  --k-sim-soft: rgba(180, 83, 9, 0.07);
}
@media (prefers-color-scheme: dark) {
  :root {
    --bg: #0d1117;
    --bg-soft: #161b22;
    --fg: #e6edf3;
    --muted: #9198a1;
    --line: #262c34;
    --accent: #f0b429;
    --accent-soft: #2a2113;
    --up: #3fb950;
    --down: #f85149;
    --k-up: #f87171;
    --k-down: #4ade80;
    --k-flat: #9ca3af;
    --k-grid: #1e2530;
    --k-axis: #333b45;
    --k-ghost: #60a5fa;
    --k-tag: #3b82f6;
    --k-ma5: #fbbf24;
    --k-ma10: #60a5fa;
    --k-ma20: #e879f9;
    --k-ma30: #34d399;
    --k-sim: #fbbf24;
    --k-sim-soft: rgba(251, 191, 36, 0.07);
  }
}
* { box-sizing: border-box; }
html { -webkit-text-size-adjust: 100%; }
body {
  margin: 0;
  background: var(--bg);
  color: var(--fg);
  font-family: ui-sans-serif, system-ui, -apple-system, "PingFang SC",
    "Microsoft YaHei", "Segoe UI", sans-serif;
  font-size: 16px;
  line-height: 1.7;
  font-variant-numeric: tabular-nums;
}
main { max-width: 42rem; margin: 0 auto; padding: 28px 20px 64px; }
h1, h2, h3 { line-height: 1.3; font-weight: 600; }
h2 {
  font-size: 1.05rem;
  margin: 40px 0 12px;
  padding-bottom: 8px;
  border-bottom: 1px solid var(--line);
}
p { margin: 10px 0; }
a { color: var(--accent); text-decoration: none; }
a:hover { text-decoration: underline; }
.muted { color: var(--muted); font-size: 0.85rem; }

.hero { margin-bottom: 8px; }
.eyebrow {
  font-size: 0.78rem;
  letter-spacing: 0.12em;
  color: var(--muted);
  margin: 0 0 6px;
}
.hero .pct {
  font-size: 3rem;
  font-weight: 700;
  margin: 0;
  letter-spacing: -0.02em;
}
.bar {
  height: 10px;
  background: var(--bg-soft);
  border-radius: 999px;
  overflow: hidden;
  margin: 14px 0 10px;
}
.bar > span {
  display: block;
  height: 100%;
  background: var(--accent);
  border-radius: 999px;
  min-width: 3px;
}
.hero .sub { margin: 0; font-size: 0.95rem; }

.grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(8.5rem, 1fr));
  gap: 1px;
  background: var(--line);
  border: 1px solid var(--line);
  border-radius: 10px;
  overflow: hidden;
  margin: 18px 0 0;
}
.grid div { background: var(--bg); padding: 12px 14px; min-width: 0; }
.grid dt { font-size: 0.76rem; color: var(--muted); margin: 0 0 2px; }
.grid dd { margin: 0; font-size: 1.02rem; font-weight: 600; overflow-wrap: anywhere; }

table { width: 100%; border-collapse: collapse; font-size: 0.92rem; }
th, td { padding: 8px 6px; border-bottom: 1px solid var(--line); text-align: left; }
th { color: var(--muted); font-weight: 500; font-size: 0.8rem; }
td.num, th.num { text-align: right; }
tr:last-child td { border-bottom: 0; }
.total td { font-weight: 600; }

figure { margin: 14px 0 0; }
figure img { width: 100%; height: auto; display: block; }
figcaption { font-size: 0.8rem; color: var(--muted); margin-top: 8px; }

details {
  margin: 14px 0 0;
  border: 1px solid var(--line);
  border-radius: 10px;
  padding: 0 14px;
}
details[open] { padding-bottom: 12px; }
summary {
  cursor: pointer;
  padding: 12px 0;
  font-weight: 500;
  list-style: none;
}
summary::-webkit-details-marker { display: none; }
summary::before { content: "＋ "; color: var(--muted); }
details[open] summary::before { content: "－ "; }

.note {
  background: var(--bg-soft);
  border-left: 3px solid var(--accent);
  border-radius: 0 8px 8px 0;
  padding: 10px 14px;
  font-size: 0.85rem;
  color: var(--muted);
  margin: 14px 0 0;
}
.note strong { color: var(--fg); font-weight: 600; }
.warn { border-left-color: var(--down); }
.up { color: var(--up); }
.down { color: var(--down); }

footer {
  margin-top: 48px;
  padding-top: 16px;
  border-top: 1px solid var(--line);
  font-size: 0.8rem;
  color: var(--muted);
}

/* ---- 可缩放的资产走势 K 线图（行情软件风格） ----
   README 里的 SVG 是静态图，GitHub 会剥离脚本；只有这个页面能交互。
   图内横纵拖拽都要接管，所以 svg 上禁用浏览器手势；图注 / 按钮区仍可滚动页面。 */
.zoom {
  margin: 12px 0 0;
  touch-action: pan-y;
}
.zoom svg {
  width: 100%;
  height: auto;
  display: block;
  touch-action: none;
  cursor: crosshair;
  user-select: none;
}
.zoom svg:active { cursor: grabbing; }
.zoom svg:focus { outline: none; }
.zoom svg:focus-visible { outline: 2px solid var(--accent); outline-offset: 3px; border-radius: 4px; }
.zoom-bar, .seg-bar {
  display: flex;
  gap: 8px;
  align-items: center;
  margin-top: 8px;
}
.zoom-bar button, .seg-bar button {
  font: inherit;
  font-size: 0.85rem;
  line-height: 1;
  padding: 6px 12px;
  border: 1px solid var(--line);
  border-radius: 6px;
  background: var(--bg-soft);
  color: var(--fg);
  cursor: pointer;
}
.zoom-bar button:hover, .seg-bar button:hover { border-color: var(--accent); }
.seg-bar { flex-wrap: wrap; gap: 6px; }
.seg-bar button.active {
  background: var(--accent);
  border-color: var(--accent);
  color: var(--bg);
  font-weight: 600;
}
.zoom-bar .span-txt {
  margin-left: auto;
  font-size: 0.78rem;
  color: var(--muted);
  font-variant-numeric: tabular-nums;
  /* flex 子项默认 min-width:auto，长文本会把整行撑出屏幕 */
  min-width: 0;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
/* 图表里的文字统一用系统无衬线，数字等宽对齐 */
.ac-tick, .ac-matxt, .ac-head-title, .ac-head-item, .ac-head-muted,
.ac-head-up, .ac-head-down, .ac-head-flat, .ac-head-sim, .ac-legend,
.ac-sim-label, .ac-tag-txt, .ac-sub-label {
  font-family: ui-sans-serif, system-ui, -apple-system, "PingFang SC", "Segoe UI", sans-serif;
}
.ac-tick { fill: var(--muted); }
.ac-grid { stroke: var(--k-grid); stroke-width: 1; }
.ac-grid-v { stroke: var(--k-grid); stroke-width: 1; }
.ac-box { fill: none; stroke: var(--k-axis); stroke-width: 1; }
/* K 线：红涨绿跌（A 股惯例），与页面盈亏的绿盈红亏刻意分开 */
.ac-candle-up { fill: var(--k-up); }
.ac-candle-down { fill: var(--k-down); }
.ac-candle-flat { fill: var(--k-flat); }
.ac-wick-up { stroke: var(--k-up); stroke-width: 1; }
.ac-wick-down { stroke: var(--k-down); stroke-width: 1; }
.ac-wick-flat { stroke: var(--k-flat); stroke-width: 1; }
/* 副图变动额柱 */
.ac-bar-up { fill: var(--k-up); opacity: 0.78; }
.ac-bar-down { fill: var(--k-down); opacity: 0.78; }
.ac-bar-flat { fill: var(--k-flat); opacity: 0.6; }
.ac-sub-label { fill: var(--muted); }
/* 均线 MA5 / MA10 / MA20 / MA30 */
.ac-ma { fill: none; stroke-width: 1.3; stroke-linejoin: round; stroke-linecap: round; }
.ac-ma5 { stroke: var(--k-ma5); }
.ac-ma10 { stroke: var(--k-ma10); }
.ac-ma20 { stroke: var(--k-ma20); }
.ac-ma30 { stroke: var(--k-ma30); }
.ac-ma5t { fill: var(--k-ma5); }
.ac-ma10t { fill: var(--k-ma10); }
.ac-ma20t { fill: var(--k-ma20); }
.ac-ma30t { fill: var(--k-ma30); }
/* 虚构模拟区间（无逐日记录，按复利曲线补齐）：底色带 + 斜纹蜡烛 + 虚线均线 */
.ac-sim-band { fill: var(--k-sim-soft); }
.ac-sim-edge { stroke: var(--k-sim); stroke-width: 1; stroke-dasharray: 4 3; opacity: 0.65; }
.ac-sim-label { fill: var(--k-sim); font-weight: 600; }
.ac-patbg-up { fill: var(--k-up); opacity: 0.18; }
.ac-patbg-down { fill: var(--k-down); opacity: 0.18; }
.ac-patbg-flat { fill: var(--k-flat); opacity: 0.18; }
.ac-patline-up { stroke: var(--k-up); stroke-width: 1.2; opacity: 0.85; }
.ac-patline-down { stroke: var(--k-down); stroke-width: 1.2; opacity: 0.85; }
.ac-patline-flat { stroke: var(--k-flat); stroke-width: 1.2; opacity: 0.85; }
.ac-sim-bar-up { opacity: 0.75; }
.ac-sim-bar-down { opacity: 0.75; }
.ac-sim-bar-flat { opacity: 0.6; }
.ac-ma-sim { stroke-dasharray: 3 3; opacity: 0.55; }
/* 顶栏：日期 + 开高低收 + 涨跌 + 均线值 */
.ac-head-title { fill: var(--fg); font-weight: 600; }
.ac-head-item { fill: var(--fg); }
.ac-head-muted { fill: var(--muted); }
.ac-head-up { fill: var(--k-up); }
.ac-head-down { fill: var(--k-down); }
.ac-head-flat { fill: var(--muted); }
.ac-head-sim { fill: var(--k-sim); }
.ac-legend { fill: var(--muted); }
.ac-legend-sim { fill: var(--k-sim); }
/* 无逐日数据的虚线与孤立记录 */
.ac-ghost {
  fill: none;
  stroke: var(--k-ghost);
  stroke-width: 1.6;
  stroke-dasharray: 5 4;
  opacity: 0.55;
}
.ac-anchor { fill: none; stroke: var(--k-ghost); stroke-width: 2; }
/* 最新价：横向虚线 + 右侧轴上的现价标签 */
.ac-last-line { stroke-width: 1; stroke-dasharray: 2 3; opacity: 0.55; }
.ac-last-line-up { stroke: var(--k-up); }
.ac-last-line-down { stroke: var(--k-down); }
.ac-last-line-flat { stroke: var(--k-flat); }
.ac-tag-up { fill: var(--k-up); }
.ac-tag-down { fill: var(--k-down); }
.ac-tag-flat { fill: var(--k-flat); }
.ac-tag-blue { fill: var(--k-tag); }
.ac-tag-txt {
  fill: #ffffff;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}
/* 十字光标：竖线吸附最近的 K 线，横线磁吸到该 K 线的收盘价 */
.ac-hover-line {
  stroke: var(--muted);
  stroke-width: 1;
  stroke-dasharray: 3 3;
  opacity: 0.6;
}
.ac-hover-dot {
  fill: var(--bg);
  stroke: var(--k-tag);
  stroke-width: 2;
}
/* 坐标轴拖动区：横轴左右拖、纵轴上下拖，调整每格单位长度（缩放） */
.ac-axis-hit { fill: transparent; pointer-events: all; touch-action: none; }
.ac-axis-hit-x { cursor: ew-resize; }
.ac-axis-hit-y { cursor: ns-resize; }
"""


def pct(value: float, decimals: int = 1) -> str:
    return f"{value:.{decimals}f}%"


# 可缩放资产走势图的脚本。原生 JS，不引任何外部库——这页面要能在
# 大陆网络下打开，CDN 多挂一次就多一个坏掉的理由。
# 数据从 <script type="application/json"> 里读，t 是「距基准日的天数」，
# 整数传输，避开浏览器时区解析的坑。
CHART_JS = r"""
(function () {
  var dataEl = document.getElementById('ac-data');
  var svg = document.getElementById('ac-svg');
  if (!dataEl || !svg) return;

  var pts;
  try { pts = JSON.parse(dataEl.textContent || '[]'); } catch (e) { pts = []; }
  if (!pts || pts.length < 2) {
    var f = document.getElementById('ac-figure');
    if (f) f.style.display = 'none';
    return;
  }

  var baseEl = document.getElementById('ac-base');
  var baseIso = '2020-01-01';
  try { baseIso = JSON.parse(baseEl.textContent || '""') || baseIso; } catch (e) {}
  var BASE = Date.parse(baseIso + 'T00:00:00Z');
  if (!isFinite(BASE)) BASE = Date.parse('2020-01-01T00:00:00Z');
  var EPOCH = Date.UTC(2020, 0, 1);
  var E0 = Math.round((BASE - EPOCH) / 86400000);

  var NS = 'http://www.w3.org/2000/svg';
  // 布局：顶栏三行（行情信息 / 均线 / 图例）→ 主图（K 线 + 均线）→ 副图（变动额）→ 横轴日期
  var W = 680, H = 420;
  var PL = 8, PR = 62, PT = 58;
  var PW = W - PL - PR;
  var MAIN_H = 252;
  var GAP = 14;
  var SUB_T = PT + MAIN_H + GAP;
  var SUB_H = 62;
  var SUB_B = SUB_T + SUB_H;
  var XLABEL_Y = SUB_B + 16;
  var t0 = pts[0].t, t1 = pts[pts.length - 1].t;

  // 只有逐日实测（k=0）与虚构模拟（k=3）才画 K 线；
  // k=1 起点假设、k=2 孤立记录仍画虚线/空心圆
  var realPts = [], simPts = [];
  for (var r0 = 0; r0 < pts.length; r0++) {
    if (pts[r0].k === 0) realPts.push(pts[r0]);
    else if (pts[r0].k === 3) simPts.push(pts[r0]);
  }
  var seriesPts = simPts.concat(realPts);
  seriesPts.sort(function (p, q) { return p.t - q.t; });
  var firstRealT = realPts.length ? realPts[0].t : t0;
  var firstSimT = simPts.length ? simPts[0].t : null;
  // 模拟段的假设参数（月存额、年化、存款日）由 Python 侧算好内嵌
  var simMeta = null;
  var simEl = document.getElementById('ac-sim');
  if (simEl) {
    try { simMeta = JSON.parse(simEl.textContent || 'null'); } catch (e) {}
  }

  var PERIOD_LABEL = { day: '日线', week: '周线', month: '月线', year: '年线' };
  var MA_DEFS = [
    { n: 5, cls: 'ac-ma5', name: 'MA5' },
    { n: 10, cls: 'ac-ma10', name: 'MA10' },
    { n: 20, cls: 'ac-ma20', name: 'MA20' },
    { n: 30, cls: 'ac-ma30', name: 'MA30' }
  ];

  var period = 'day';
  var candles = [];
  var mas = [];
  var view = { a: t0, b: t1 };
  var bounds = { lo: t0, hi: t1 };
  var meta = { hasAssume: false, hasAnchor: false, hasSim: false, realCount: 0, simCount: 0 };
  var geom = null;     // draw() 算完坐标映射后写进来，drawHover() 读
  var hoverPx = null;  // 指针在 viewBox 下的 x / y；null = 不显示十字光标
  var hoverPy = null;
  var xUnitTxt = '—';  // 当前横轴每格单位（xTicks 算完写进来，状态栏用）
  var yRange = null;   // 纵轴手动刻度范围 { lo, hi }；null = 自动贴合可见数据
  var axisDrag = null; // 正在拖动坐标轴：{ id, mode, sx, sy, a, b, yLo, yHi }
  var panY = null;     // 绘图区拖拽的纵向快照：{ id, sy, lo, hi, active }

  var defs = document.createElementNS(NS, 'defs');
  function makeClip(id, y, h) {
    var cp = document.createElementNS(NS, 'clipPath');
    cp.setAttribute('id', id);
    var r = document.createElementNS(NS, 'rect');
    r.setAttribute('x', PL);
    r.setAttribute('y', y);
    r.setAttribute('width', PW);
    r.setAttribute('height', h);
    cp.appendChild(r);
    defs.appendChild(cp);
  }
  makeClip('acClipMain', PT, MAIN_H);
  makeClip('acClipSub', SUB_T, SUB_H);
  // 虚构模拟段用斜纹填充：和实心蜡烛（实测）一眼能分开
  function makeSimPattern(id, dir) {
    var sp = document.createElementNS(NS, 'pattern');
    sp.setAttribute('id', id);
    sp.setAttribute('width', 4);
    sp.setAttribute('height', 4);
    sp.setAttribute('patternUnits', 'userSpaceOnUse');
    sp.setAttribute('patternTransform', 'rotate(45)');
    sp.appendChild(el('rect', { width: 4, height: 4, 'class': 'ac-patbg-' + dir }));
    sp.appendChild(el('line', {
      x1: 0, y1: 0, x2: 0, y2: 4, 'class': 'ac-patline-' + dir
    }));
    defs.appendChild(sp);
  }
  makeSimPattern('acPatSimUp', 'up');
  makeSimPattern('acPatSimDown', 'down');
  makeSimPattern('acPatSimFlat', 'flat');
  svg.appendChild(defs);

  // 顶栏单独一层：悬停只改文字，不重画 K 线
  var headG = document.createElementNS(NS, 'g');
  svg.appendChild(headG);
  var plot = document.createElementNS(NS, 'g');
  svg.appendChild(plot);
  // 坐标轴拖动区（透明热区）：横轴整条底边、纵轴整条右边。
  // 放在 plot 之上才拿得到悬停光标；事件会冒泡到 svg，由 svg 上的指针处理统一分流。
  var axisG = document.createElementNS(NS, 'g');
  var hitX = el('rect', {
    'class': 'ac-axis-hit ac-axis-hit-x',
    x: PL, y: SUB_B + 1, width: PW + PR, height: H - SUB_B - 1
  });
  hitX.appendChild(el('title', {}, '左右拖动：调整横轴每格单位长度（缩放时间轴）'));
  var hitY = el('rect', {
    'class': 'ac-axis-hit ac-axis-hit-y',
    x: PL + PW + 1, y: PT, width: PR - 1, height: SUB_B - PT
  });
  hitY.appendChild(el('title', {}, '上下拖动：调整纵轴每格单位长度（缩放价格轴，拖动后转为手动刻度）'));
  axisG.appendChild(hitX);
  axisG.appendChild(hitY);
  svg.appendChild(axisG);
  // 十字光标单独一层，画在 plot 之上；pointer-events:none 让这层不挡缩放拖拽
  var hoverG = document.createElementNS(NS, 'g');
  hoverG.setAttribute('pointer-events', 'none');
  svg.appendChild(hoverG);

  function el(name, attrs, text) {
    var n = document.createElementNS(NS, name);
    for (var k in attrs) n.setAttribute(k, attrs[k]);
    if (text != null) n.textContent = text;
    return n;
  }
  function pad2(n) { return n < 10 ? '0' + n : '' + n; }
  function fmtNum(v, dec) {
    return v.toLocaleString('en-US', {
      minimumFractionDigits: dec, maximumFractionDigits: dec
    });
  }
  function money(v, dec) { return '¥' + fmtNum(v, dec || 0); }
  function fmtDate(t) {
    return new Date(BASE + t * 86400000).toISOString().slice(0, 10);
  }
  function dateParts(t) {
    var d = new Date(BASE + t * 86400000);
    return { y: d.getUTCFullYear(), m: d.getUTCMonth() + 1, d: d.getUTCDate() };
  }
  function dayNumber(y, m, d) {
    return Math.round((Date.UTC(y, m - 1, d) - BASE) / 86400000);
  }
  // 估算文本宽度：中文按 1 个字宽，ASCII 按 0.56。
  // 只是给顶栏/标签定宽，不用精确——精确要 getBBox()，那得等布局，反而会抖。
  function textW(s, fs) {
    var w = 0;
    for (var i = 0; i < s.length; i++) {
      w += s.charCodeAt(i) > 0x2e80 ? fs : fs * 0.56;
    }
    return w;
  }
  // 纵轴刻度步长：1 / 2 / 2.5 / 5 × 10^n，取最接近目标间隔的档位
  function niceStep(span, target) {
    if (!(span > 0)) return 1;
    var rough = span / Math.max(target || 5, 2);
    var mag = Math.pow(10, Math.floor(Math.log(rough) / Math.LN10));
    var norm = rough / mag;
    var cands = [1, 2, 2.5, 5, 10];
    var best = 10, bestD = Infinity;
    for (var i = 0; i < cands.length; i++) {
      var d = Math.abs(Math.log(cands[i] / norm));
      if (d < bestD) { bestD = d; best = cands[i]; }
    }
    return best * mag;
  }
  // 给定纵轴范围，挑一组整钱刻度（1/2/2.5/5 × 10ⁿ 的整数倍，4–8 条）。
  // 自动模式和手动（拖动纵轴）模式共用：手动模式不改范围，只决定刻度落在哪些整值上。
  function niceTicksIn(lo, hi) {
    var span = Math.max(hi - lo, 1e-9);
    var mag = Math.pow(10, Math.floor(Math.log(span / 5) / Math.LN10));
    var mults = [1, 2, 2.5, 5, 10, 20, 25, 50, 100];
    var step = null;
    for (var i = 0; i < mults.length; i++) {
      var st = mults[i] * mag;
      var n = Math.floor(hi / st + 1e-9) - Math.ceil(lo / st - 1e-9) + 1;
      if (n >= 4 && n <= 8) { step = st; break; }
    }
    if (step == null) step = niceStep(span, 5);
    var tLo = Math.ceil(lo / step - 1e-9) * step;
    // Math.ceil(-1e-9) 是 -0，乘出来会显示成「¥-0」，这里归零
    if (Math.abs(tLo) < step * 1e-6) tLo = 0;
    return {
      step: step, tLo: tLo,
      tHi: Math.floor(hi / step + 1e-9) * step
    };
  }
  // 自动纵轴：上下各留 5% 余量，再在余量后的范围里挑整钱刻度
  function yScale(lo, hi) {
    var span = Math.max(hi - lo, 1e-9);
    var loP = lo - span * 0.05, hiP = hi + span * 0.05;
    if (lo >= 0 && loP < 0) loP = 0;
    var t = niceTicksIn(loP, hiP);
    return { lo: loP, hi: hiP, step: t.step, tLo: t.tLo, tHi: t.tHi };
  }
  // 手动纵轴：范围由拖动纵轴决定，刻度只在范围内部取整（不撑大范围）
  function manualYScale(r) {
    var t = niceTicksIn(r.lo, r.hi);
    return { lo: r.lo, hi: r.hi, step: t.step, tLo: t.tLo, tHi: t.tHi };
  }
  function stepDecimals(step) {
    for (var d = 0; d <= 3; d++) {
      var m = Math.pow(10, d);
      if (Math.abs(Math.round(step * m) - step * m) < 1e-6) return d;
    }
    return 2;
  }

  function tx(t) { return PL + PW * (t - geom.a) / (geom.b - geom.a); }
  function vy(v) { return PT + MAIN_H * (1 - (v - geom.yLo) / (geom.yHi - geom.yLo)); }

  // ISO 周编号（跨年按周四所在年份算）
  function isoWeekInfo(iso) {
    var y = +iso.slice(0, 4), m = +iso.slice(5, 7), d = +iso.slice(8, 10);
    var dt = new Date(Date.UTC(y, m - 1, d));
    var day = dt.getUTCDay() || 7;
    dt.setUTCDate(dt.getUTCDate() + 4 - day);
    var ys = new Date(Date.UTC(dt.getUTCFullYear(), 0, 1));
    var wk = Math.ceil(((dt - ys) / 86400000 + 1) / 7);
    return { year: dt.getUTCFullYear(), week: wk };
  }

  function groupKeyOf(iso) {
    if (period === 'day') return iso;
    if (period === 'week') {
      var w = isoWeekInfo(iso);
      return w.year + '-W' + (w.week < 10 ? '0' + w.week : w.week);
    }
    if (period === 'month') return iso.slice(0, 7);
    return iso.slice(0, 4);
  }

  // 把逐日读数按周期合并成 K 线。
  // 只有每日一个总资产读数：开 = 上期收盘（首根 = 当期收盘），
  // 高/低 = 期内每日读数的最大/最小，收 = 期末读数。
  function buildCandles() {
    var groups = [], cur = null, i;
    for (i = 0; i < seriesPts.length; i++) {
      var p = seriesPts[i];
      var iso = fmtDate(p.t);
      var key = groupKeyOf(iso);
      if (!cur || cur.key !== key) {
        cur = { key: key, pts: [], firstIso: iso, lastIso: iso, simDays: 0, realDays: 0 };
        groups.push(cur);
      }
      cur.pts.push({ t: p.t, v: p.v, k: p.k });
      if (p.k === 3) cur.simDays++; else cur.realDays++;
      cur.lastIso = iso;
    }
    var out = [], prevClose = null;
    for (i = 0; i < groups.length; i++) {
      var g = groups[i];
      var firstV = g.pts[0].v, lastV = g.pts[g.pts.length - 1].v;
      var hi = -Infinity, lo = Infinity;
      for (var j = 0; j < g.pts.length; j++) {
        if (g.pts[j].v > hi) hi = g.pts[j].v;
        if (g.pts[j].v < lo) lo = g.pts[j].v;
      }
      var open = prevClose === null ? firstV : prevClose;
      if (open > hi) hi = open;
      if (open < lo) lo = open;
      var title, range = '';
      if (period === 'day') {
        title = g.lastIso;
      } else if (period === 'week') {
        var w = isoWeekInfo(g.lastIso);
        title = w.year + ' 年第 ' + w.week + ' 周';
        range = g.firstIso.slice(5) + ' ~ ' + g.lastIso.slice(5);
      } else if (period === 'month') {
        title = g.lastIso.slice(0, 7);
        range = g.firstIso.slice(5) + ' ~ ' + g.lastIso.slice(5);
      } else {
        title = g.lastIso.slice(0, 4) + ' 年';
        range = g.firstIso.slice(5) + ' ~ ' + g.lastIso.slice(5);
      }
      var allSim = g.realDays === 0 && g.simDays > 0;
      out.push({
        t: g.pts[g.pts.length - 1].t,
        v: lastV, k: allSim ? 3 : 0,
        sim: allSim, mixed: g.simDays > 0 && g.realDays > 0,
        simDays: g.simDays, realDays: g.realDays,
        o: open, h: hi, l: lo, c: lastV,
        up: lastV >= open, title: title, range: range,
        days: g.pts.length, firstIso: g.firstIso, lastIso: g.lastIso
      });
      prevClose = lastV;
    }
    return out;
  }

  // 均线按 K 线下标对齐（vals[i] 对应 candles[i]），顶栏悬停时能直接取值
  function computeMas() {
    var out = [];
    for (var d = 0; d < MA_DEFS.length; d++) {
      var def = MA_DEFS[d], vals = [], sum = 0;
      for (var i = 0; i < candles.length; i++) {
        sum += candles[i].c;
        if (i >= def.n) sum -= candles[i - def.n].c;
        vals.push(i >= def.n - 1 ? sum / def.n : null);
      }
      out.push({ n: def.n, cls: def.cls, name: def.name, vals: vals });
    }
    return out;
  }

  function medianGap() {
    if (candles.length < 2) {
      return period === 'year' ? 365 : period === 'month' ? 30 : period === 'week' ? 7 : 1;
    }
    var gs = [];
    for (var i = 1; i < candles.length; i++) gs.push(candles[i].t - candles[i - 1].t);
    gs.sort(function (p, q) { return p - q; });
    return gs[Math.floor(gs.length / 2)] || 1;
  }

  // 最多放大到几根 K 线：K 线够多时留 8 根；只有寥寥几根（月线 / 年线）时放宽到 2.5 根，
  // 否则默认视野本身就被 8 根的下限顶住，拖动坐标轴也放不大
  function minSpanFor() {
    var g = medianGap();
    return Math.max(1, g * (candles.length <= 8 ? 2.5 : 8));
  }

  function defaultView() {
    if (!candles.length) return { a: t0, b: t1 };
    var g = medianGap();
    if (candles.length === 1) {
      // 只有一根时左边多留一点看走势，右边只留半格，免得横轴标出还没发生的日期
      return { a: candles[0].t - Math.max(g * 2, 6), b: candles[0].t + g * 0.5 };
    }
    var padL = Math.max(0.75, g * 0.6);
    var padR = Math.max(0.75, g * 0.8);
    return { a: candles[0].t - padL, b: candles[candles.length - 1].t + padR };
  }

  // 横轴日期刻度：按「可见范围里每根 K 线占多少像素」逐级放宽——
  // 日线 / 周线走日历对齐（日 → 月 → 年），月线 / 年线直接标在 K 线上。
  function xTicks(a, b) {
    var out = [], i;
    xUnitTxt = '—';
    var span = b - a;
    if (span <= 0) return out;
    var pxPerDay = PW / span;
    var minPx = 72;
    var minDays = minPx / pxPerDay;

    if (period === 'month' || period === 'year') {
      var vis = [];
      for (i = 0; i < candles.length; i++) {
        if (candles[i].t >= a && candles[i].t <= b) vis.push(candles[i]);
      }
      if (!vis.length) return out;
      var gapPx = minPx;
      if (vis.length >= 2) {
        var gs = [];
        for (i = 1; i < vis.length; i++) gs.push(vis[i].t - vis[i - 1].t);
        gs.sort(function (p, q) { return p - q; });
        gapPx = gs[Math.floor(gs.length / 2)] * pxPerDay;
      }
      var k = Math.max(1, Math.ceil(minPx / Math.max(gapPx, 1)));
      xUnitTxt = period === 'month'
        ? (k === 1 ? '1月' : k + '月')
        : (k === 1 ? '1年' : k + '年');
      for (i = vis.length - 1; i >= 0; i -= k) {
        var c = vis[i];
        out.push({
          t: c.t,
          label: period === 'month' ? c.lastIso.slice(0, 7) : c.lastIso.slice(0, 4)
        });
      }
      out.reverse();
      return out;
    }

    var d0 = dateParts(a);
    var unit = '', step = 1;
    var daySteps = [1, 2, 3, 5, 7];
    var monthSteps = [1, 2, 3, 6];
    var yearSteps = [1, 2, 5, 10];
    for (i = 0; i < daySteps.length; i++) {
      if (daySteps[i] >= minDays) { unit = 'day'; step = daySteps[i]; break; }
    }
    if (!unit) {
      for (i = 0; i < monthSteps.length; i++) {
        if (monthSteps[i] * 28 >= minDays) { unit = 'month'; step = monthSteps[i]; break; }
      }
    }
    if (!unit) {
      for (i = 0; i < yearSteps.length; i++) {
        if (yearSteps[i] * 365 >= minDays) { unit = 'year'; step = yearSteps[i]; break; }
      }
    }
    if (!unit) { unit = 'year'; step = 10; }
    if (unit === 'day') xUnitTxt = step === 1 ? '1日' : step === 7 ? '1周' : step + '日';
    else if (unit === 'month') xUnitTxt = step === 1 ? '1月' : step === 3 ? '1季' : step === 6 ? '半年' : step + '月';
    else xUnitTxt = step === 1 ? '1年' : step + '年';

    if (unit === 'day') {
      var firstE = Math.ceil((a + E0) / step) * step;
      for (var e = firstE; ; e += step) {
        var tt = e - E0;
        if (tt > b) break;
        if (tt < a) continue;
        var p = dateParts(tt);
        out.push({ t: tt, label: pad2(p.m) + '-' + pad2(p.d) });
      }
    } else if (unit === 'month') {
      var mi = d0.y * 12 + (d0.m - 1);
      for (var guard = 0; guard < 600; guard++, mi++) {
        var y = Math.floor(mi / 12), m = mi % 12 + 1;
        var mt = dayNumber(y, m, 1);
        if (mt > b) break;
        if (mt < a) continue;
        if ((m - 1) % step !== 0) continue;
        out.push({ t: mt, label: y + '-' + pad2(m) });
      }
    } else {
      for (var yy = d0.y; yy <= d0.y + 200; yy++) {
        var yt = dayNumber(yy, 1, 1);
        if (yt > b) break;
        if (yt < a) continue;
        if (yy % step !== 0) continue;
        out.push({ t: yt, label: String(yy) });
      }
    }
    return out;
  }

  // 把视图夹回合法范围：
  //   最多放大到 8 根 K 线；缩小默认停在「全部 K 线刚好铺满」，
  //   从「全览」缩出去才允许回到含起点假设的全幅；
  //   向右最多留 30% 空白（看最新几根时不贴边），向左可一直拖到起点假设。
  function clampView(v) {
    var g = medianGap();
    var minSpan = minSpanFor();
    var fit = defaultView();
    var fitSpan = fit.b - fit.a;
    var fullSpan = bounds.hi - bounds.lo;
    var a = v.a, b = v.b, span = b - a;
    if (span < minSpan) {
      var c = (a + b) / 2;
      a = c - minSpan / 2;
      b = c + minSpan / 2;
      span = minSpan;
    }
    if (span >= fullSpan - 1e-9) return { a: bounds.lo, b: bounds.hi };
    var maxSpan = span > fitSpan + 1e-9 ? fullSpan : fitSpan;
    if (span > maxSpan) {
      var c2 = (a + b) / 2;
      span = maxSpan;
      a = c2 - span / 2;
      b = c2 + span / 2;
    }
    var lo = bounds.lo, maxRight = bounds.hi + span * 0.3;
    if (a < lo) { b += lo - a; a = lo; }
    if (b > maxRight) { a -= b - maxRight; b = maxRight; }
    if (a < lo) { a = lo; b = lo + span; }
    // 最新一根别贴死在右边框上：按当前蜡烛半宽留出空隙，免得实体被裁掉
    if (candles.length) {
      var lt = candles[candles.length - 1].t;
      var halfPx = Math.min(22, 0.68 * PW * g / span) / 2 + 2;
      var need = halfPx / PW * span;
      if (b > lt && b < lt + need) {
        var shift = lt + need - b;
        a += shift;
        b += shift;
      }
    }
    return { a: a, b: b };
  }

  // 缩放：clientX 为 null 时（按钮 / 键盘）锚定在可见的最后一根 K 线，
  // 这样点「+」不会把最新行情挤出视野；滚轮 / 双指则锚定在指针位置。
  function computeZoom(factor, clientX) {
    var span = view.b - view.a;
    var frac;
    if (clientX == null) {
      var anchorT = null;
      for (var i = candles.length - 1; i >= 0; i--) {
        if (candles[i].t >= view.a && candles[i].t <= view.b) { anchorT = candles[i].t; break; }
      }
      frac = anchorT == null ? 0.5 : Math.min(Math.max((anchorT - view.a) / span, 0), 1);
    } else {
      var r = svg.getBoundingClientRect();
      var px = (clientX - r.left) / r.width * W;
      frac = Math.min(Math.max((px - PL) / PW, 0), 1);
    }
    var minSpan = minSpanFor();
    var fit = defaultView();
    var fitSpan = fit.b - fit.a;
    var fullSpan = bounds.hi - bounds.lo;
    var maxSpan = span > fitSpan + 1e-9 ? fullSpan : fitSpan;
    var newSpan = Math.min(Math.max(span * factor, minSpan), maxSpan);
    var anchor = view.a + span * frac;
    return clampView({ a: anchor - newSpan * frac, b: anchor + newSpan * (1 - frac) });
  }

  var raf = window.requestAnimationFrame
    ? function (fn) { return window.requestAnimationFrame(fn); }
    : function (fn) { return setTimeout(function () { fn(Date.now()); }, 16); };
  var caf = window.cancelAnimationFrame
    ? function (id) { window.cancelAnimationFrame(id); }
    : function (id) { clearTimeout(id); };
  var animId = null;
  function stopAnim() {
    if (animId != null) { caf(animId); animId = null; }
  }
  // 按钮 / 双击 / 键盘触发的视图变化走一小段缓动，避免画面跳变
  function animateTo(target, dur) {
    stopAnim();
    var from = { a: view.a, b: view.b };
    var start = null;
    dur = dur || 200;
    function step(ts) {
      var now = ts || Date.now();
      if (start == null) start = now;
      var k = Math.min(1, (now - start) / dur);
      var e = 1 - Math.pow(1 - k, 3);
      view = { a: from.a + (target.a - from.a) * e, b: from.b + (target.b - from.b) * e };
      draw();
      animId = k < 1 ? raf(step) : null;
    }
    animId = raf(step);
  }

  function setPeriod(p) {
    if (!PERIOD_LABEL[p]) p = 'day';
    period = p;
    candles = buildCandles();
    mas = computeMas();
    meta = { hasAssume: false, hasAnchor: false, hasSim: false, realCount: 0, simCount: 0 };
    for (var i = 0; i < pts.length; i++) {
      if (pts[i].k === 1) meta.hasAssume = true;
      if (pts[i].k === 2) meta.hasAnchor = true;
      if (pts[i].k === 3) { meta.hasSim = true; meta.simCount++; }
      if (pts[i].k === 0) meta.realCount++;
    }
    var dv = defaultView();
    var firstT = candles.length ? candles[0].t : t0;
    var lastT = candles.length ? candles[candles.length - 1].t : t1;
    var padL = firstT - dv.a, padR = dv.b - lastT;
    bounds = { lo: Math.min(t0, firstT - padL), hi: Math.max(t1, lastT + padR) };
    view = clampView(dv);
    yRange = null;
    axisDrag = null;
    panY = null;
    hoverPx = null;
    hoverPy = null;
    stopAnim();
    var btns = document.querySelectorAll('#ac-period button');
    for (var j = 0; j < btns.length; j++) {
      var on = btns[j].getAttribute('data-ac-period') === p;
      btns[j].setAttribute('class', on ? 'active' : '');
      btns[j].setAttribute('aria-pressed', on ? 'true' : 'false');
    }
    draw();
  }

  function draw() {
    var a = view.a, b = view.b;
    var vis = [], visIdx = [];
    for (var ci = 0; ci < candles.length; ci++) {
      if (candles[ci].t >= a && candles[ci].t <= b) { vis.push(candles[ci]); visIdx.push(ci); }
    }
    // 窗口里一根 K 线都没有（极端缩放）时退回最近的一根，避免纵轴范围算空
    if (!vis.length && candles.length) {
      var mid = (a + b) / 2, nearest = 0, nd = Infinity;
      for (var ni = 0; ni < candles.length; ni++) {
        var dd = Math.abs(candles[ni].t - mid);
        if (dd < nd) { nd = dd; nearest = ni; }
      }
      vis.push(candles[nearest]);
      visIdx.push(nearest);
    }

    var lo = Infinity, hi = -Infinity;
    function addV(v) { if (v < lo) lo = v; if (v > hi) hi = v; }
    for (var i = 0; i < vis.length; i++) {
      addV(vis[i].o); addV(vis[i].h); addV(vis[i].l); addV(vis[i].c);
    }
    // 均线在可见窗口内的值也纳入纵轴范围
    for (var mi = 0; mi < mas.length; mi++) {
      var mv = mas[mi].vals;
      for (var mj = 0; mj < mv.length; mj++) {
        if (mv[mj] != null && candles[mj].t >= a && candles[mj].t <= b) addV(mv[mj]);
      }
    }
    // 可见的孤立记录 / 起点假设也纳入纵轴范围（模拟点已在 candles 里）
    for (var pi = 0; pi < pts.length; pi++) {
      if ((pts[pi].k === 1 || pts[pi].k === 2) && pts[pi].t >= a && pts[pi].t <= b) {
        addV(pts[pi].v);
      }
    }
    if (!isFinite(lo) || !isFinite(hi)) { lo = 0; hi = 1; }
    if (hi - lo < 1e-6) hi = lo + Math.max(1, Math.abs(lo) * 0.01);
    var ys = yRange ? manualYScale(yRange) : yScale(lo, hi);
    var step = ys.step, yLo = ys.lo, yHi = ys.hi;
    var dec = stepDecimals(step);

    geom = {
      a: a, b: b, yLo: yLo, yHi: yHi, dec: dec, period: period,
      dataLo: lo, dataHi: hi,
      lastVis: vis.length ? { cd: vis[vis.length - 1], idx: visIdx[visIdx.length - 1] } : null
    };

    while (plot.firstChild) plot.removeChild(plot.firstChild);

    var xt = xTicks(a, b);

    // 竖网格线：主图、副图分别画，不穿过中间留白
    for (var xi = 0; xi < xt.length; xi++) {
      var xx = tx(xt[xi].t);
      if (xx < PL + 0.5 || xx > PL + PW - 0.5) continue;
      plot.appendChild(el('line', {
        'class': 'ac-grid-v', x1: xx.toFixed(1), y1: PT, x2: xx.toFixed(1), y2: PT + MAIN_H
      }));
      plot.appendChild(el('line', {
        'class': 'ac-grid-v', x1: xx.toFixed(1), y1: SUB_T, x2: xx.toFixed(1), y2: SUB_B
      }));
    }

    // 横网格线 + 右侧价格刻度
    // 最新价标签要占住右轴一小格：离它太近的刻度文字让位，免得被标签压掉一半
    var lastC = candles.length ? candles[candles.length - 1] : null;
    var lastVisible = !!(lastC && lastC.t >= a && lastC.t <= b);
    var lastY = lastVisible ? vy(lastC.c) : null;
    var lastInPane = lastVisible && lastY >= PT - 0.5 && lastY <= PT + MAIN_H + 0.5;
    var lastTagY = lastInPane ? Math.min(Math.max(lastY - 8, PT), PT + MAIN_H - 16) + 8 : null;
    for (var v = ys.tLo; v <= ys.tHi + step * 1e-6; v += step) {
      var yy = vy(v);
      plot.appendChild(el('line', {
        'class': 'ac-grid', x1: PL, y1: yy.toFixed(1), x2: PL + PW, y2: yy.toFixed(1)
      }));
      if (lastTagY != null && Math.abs(yy - lastTagY) < 9.5) continue;
      plot.appendChild(el('text', {
        'class': 'ac-tick', x: PL + PW + 6, y: (yy + 3.5).toFixed(1), 'font-size': 10
      }, money(v, dec)));
    }

    // 边框：主图 + 副图
    plot.appendChild(el('rect', { 'class': 'ac-box', x: PL, y: PT, width: PW, height: MAIN_H }));
    plot.appendChild(el('rect', { 'class': 'ac-box', x: PL, y: SUB_T, width: PW, height: SUB_H }));

    // 横轴日期刻度：落在真实日期上，靠边时改对齐方向免得被裁
    for (var xj = 0; xj < xt.length; xj++) {
      var xp = tx(xt[xj].t);
      if (xp < PL + 1 || xp > PL + PW - 1) continue;
      var tw = textW(xt[xj].label, 10);
      var anchor = 'middle', lx = xp;
      if (xp - tw / 2 < PL) { anchor = 'start'; lx = Math.max(xp, PL); }
      else if (xp + tw / 2 > PL + PW) { anchor = 'end'; lx = Math.min(xp, PL + PW); }
      plot.appendChild(el('text', {
        'class': 'ac-tick', x: lx.toFixed(1), y: XLABEL_Y, 'font-size': 10, 'text-anchor': anchor
      }, xt[xj].label));
    }

    var gMain = el('g', { 'clip-path': 'url(#acClipMain)' });
    plot.appendChild(gMain);
    var gSub = el('g', { 'clip-path': 'url(#acClipSub)' });
    plot.appendChild(gSub);

    // 虚构模拟区间：底色带 + 与实测的分界线（起点 → 首条实测前一天）
    if (simPts.length && firstSimT != null) {
      var bx0 = tx(firstSimT), bx1 = tx(firstRealT);
      var bandL = Math.max(PL, bx0), bandR = Math.min(PL + PW, bx1);
      if (bandR > bandL) {
        gMain.appendChild(el('rect', {
          'class': 'ac-sim-band', x: bandL.toFixed(1), y: PT,
          width: (bandR - bandL).toFixed(1), height: MAIN_H
        }));
        gSub.appendChild(el('rect', {
          'class': 'ac-sim-band', x: bandL.toFixed(1), y: SUB_T,
          width: (bandR - bandL).toFixed(1), height: SUB_H
        }));
        var simLbl = '虚构模拟 · 无逐日记录，按复利曲线补齐';
        if (simMeta) {
          simLbl = '虚构模拟 · 无逐日记录：每月 ' + simMeta.deposit_day + ' 号存约 ' +
            money(simMeta.monthly_cny, 0) + '，余额按年化 ' +
            (simMeta.annual_rate * 100).toFixed(1) + '% 复利';
        }
        if (bandR - bandL >= textW(simLbl, 9.5) + 8) {
          gMain.appendChild(el('text', {
            'class': 'ac-sim-label', x: (bandL + 4).toFixed(1), y: (PT + 12).toFixed(1),
            'font-size': 9.5
          }, simLbl));
        } else if (bandR - bandL >= 34) {
          gMain.appendChild(el('text', {
            'class': 'ac-sim-label', x: (bandL + 4).toFixed(1), y: (PT + 12).toFixed(1),
            'font-size': 9.5
          }, '虚构模拟'));
        }
      }
      if (bx1 >= PL && bx1 <= PL + PW) {
        gMain.appendChild(el('line', {
          'class': 'ac-sim-edge', x1: bx1.toFixed(1), y1: PT,
          x2: bx1.toFixed(1), y2: PT + MAIN_H
        }));
        gSub.appendChild(el('line', {
          'class': 'ac-sim-edge', x1: bx1.toFixed(1), y1: SUB_T,
          x2: bx1.toFixed(1), y2: SUB_B
        }));
      }
    }

    // 无逐日数据的部分：起点假设 → 孤立记录 → 第一条实测，虚线相连
    // 模拟区间已经盖住的那段不再画虚线（孤立记录仍在模拟曲线上画空心圆）
    var ghostPts = [];
    for (var qi = 0; qi < pts.length; qi++) {
      var qk = pts[qi].k;
      if (qk !== 1 && qk !== 2) continue;
      if (firstSimT != null && pts[qi].t >= firstSimT) continue;
      ghostPts.push(pts[qi]);
    }
    if (realPts.length && firstSimT == null) ghostPts.push(realPts[0]);
    ghostPts.sort(function (p, q) { return p.t - q.t; });
    var gd = '', gn = 0;
    for (var gi = 0; gi < ghostPts.length; gi++) {
      if (ghostPts[gi].t > firstRealT) break;
      gd += (gn === 0 ? 'M' : 'L') + tx(ghostPts[gi].t).toFixed(1) + ',' + vy(ghostPts[gi].v).toFixed(1);
      gn++;
    }
    if (gn >= 2) gMain.appendChild(el('path', { d: gd, 'class': 'ac-ghost' }));

    // K 线宽度按可见间距自适应：放大变宽，缩小变细但不重叠
    var width;
    if (vis.length >= 2) {
      var gaps = [];
      for (var wi = 1; wi < vis.length; wi++) {
        var gp = tx(vis[wi].t) - tx(vis[wi - 1].t);
        if (gp > 0) gaps.push(gp);
      }
      gaps.sort(function (p, q) { return p - q; });
      if (!gaps.length) gaps.push(8);
      var med = gaps[Math.floor(gaps.length / 2)];
      width = Math.min(22, Math.max(1, med * 0.68));
      if (med - width < 1.5) width = Math.max(1, med - 1.5);
    } else {
      width = 18;
    }

    // K 线：红涨绿跌（A 股 K 线惯例）
    for (var di = 0; di < candles.length; di++) {
      var cd = candles[di];
      var cx = tx(cd.t);
      if (cx < PL - width || cx > PL + PW + width) continue;
      var dir = cd.c > cd.o ? 'up' : cd.c < cd.o ? 'down' : 'flat';
      var yO = vy(cd.o), yC = vy(cd.c), yH = vy(cd.h), yL = vy(cd.l);
      if (cd.h > Math.max(cd.o, cd.c) || cd.l < Math.min(cd.o, cd.c)) {
        gMain.appendChild(el('line', {
          x1: cx.toFixed(2), y1: yH.toFixed(2), x2: cx.toFixed(2), y2: yL.toFixed(2),
          'class': 'ac-wick-' + dir
        }));
      }
      var top = Math.min(yO, yC), bot = Math.max(yO, yC), bh = bot - top;
      if (bh < 1) { top = (yO + yC) / 2 - 0.5; bh = 1; }
      if (cd.sim) {
        gMain.appendChild(el('rect', {
          x: (cx - width / 2).toFixed(2), y: top.toFixed(2),
          width: width.toFixed(2), height: bh.toFixed(2),
          'class': 'ac-sim-candle ac-sim-' + dir,
          'fill': 'url(#acPatSim' + (dir === 'up' ? 'Up' : dir === 'down' ? 'Down' : 'Flat') + ')'
        }));
      } else {
        gMain.appendChild(el('rect', {
          x: (cx - width / 2).toFixed(2), y: top.toFixed(2),
          width: width.toFixed(2), height: bh.toFixed(2),
          'class': 'ac-candle-' + dir
        }));
      }
    }

    // 均线（画在 K 线之上）：模拟区间段用虚线弱化，实测段实线
    var lastSimIdx = -1;
    for (var ls = 0; ls < candles.length; ls++) if (candles[ls].sim) lastSimIdx = ls;
    for (var mk = 0; mk < mas.length; mk++) {
      var mv2 = mas[mk].vals;
      if (lastSimIdx >= 1) {
        var sd = '', sstarted = false;
        for (var sq = 0; sq <= lastSimIdx; sq++) {
          if (mv2[sq] == null) continue;
          sd += (sstarted ? 'L' : 'M') + tx(candles[sq].t).toFixed(1) + ',' + vy(mv2[sq]).toFixed(1);
          sstarted = true;
        }
        if (sd) gMain.appendChild(el('path', { d: sd, 'class': 'ac-ma ac-ma-sim ' + mas[mk].cls }));
      }
      var md = '', started = false;
      for (var mq = Math.max(0, lastSimIdx); mq < mv2.length; mq++) {
        if (mv2[mq] == null) continue;
        md += (started ? 'L' : 'M') + tx(candles[mq].t).toFixed(1) + ',' + vy(mv2[mq]).toFixed(1);
        started = true;
      }
      if (md) gMain.appendChild(el('path', { d: md, 'class': 'ac-ma ' + mas[mk].cls }));
    }

    // 副图：每根 K 线的变动额（|收 − 开|），红涨绿跌，高度按可见范围最大值归一
    var maxChg = 0;
    for (var si = 0; si < vis.length; si++) {
      var sc = Math.abs(vis[si].c - vis[si].o);
      if (sc > maxChg) maxChg = sc;
    }
    if (maxChg <= 0) maxChg = 1;
    var subInner = SUB_H - 3;
    for (var sj = 0; sj < candles.length; sj++) {
      var sb = candles[sj];
      var sx = tx(sb.t);
      if (sx < PL - width || sx > PL + PW + width) continue;
      var schg = sb.c - sb.o;
      var sdir = schg > 0 ? 'up' : schg < 0 ? 'down' : 'flat';
      var sbh = Math.max(1, Math.abs(schg) / maxChg * subInner);
      if (sb.sim) {
        gSub.appendChild(el('rect', {
          x: (sx - width / 2).toFixed(2), y: (SUB_B - sbh).toFixed(2),
          width: width.toFixed(2), height: sbh.toFixed(2),
          'class': 'ac-sim-bar ac-sim-bar-' + sdir,
          'fill': 'url(#acPatSim' + (sdir === 'up' ? 'Up' : sdir === 'down' ? 'Down' : 'Flat') + ')'
        }));
      } else {
        gSub.appendChild(el('rect', {
          x: (sx - width / 2).toFixed(2), y: (SUB_B - sbh).toFixed(2),
          width: width.toFixed(2), height: sbh.toFixed(2),
          'class': 'ac-bar-' + sdir
        }));
      }
    }
    plot.appendChild(el('text', {
      'class': 'ac-sub-label', x: PL + 4, y: SUB_T + 12, 'font-size': 9.5
    }, '变动额'));
    plot.appendChild(el('text', {
      'class': 'ac-tick', x: PL + PW + 6, y: SUB_T + 12, 'font-size': 9.5
    }, money(maxChg, dec)));

    // 孤立记录：空心圆 + 金额
    for (var ai = 0; ai < pts.length; ai++) {
      var ap = pts[ai];
      if (ap.k !== 2) continue;
      if (ap.t < a || ap.t > b) continue;
      var ax = tx(ap.t), ay = vy(ap.v);
      if (ay < PT - 2 || ay > PT + MAIN_H + 2) continue;
      plot.appendChild(el('circle', {
        cx: ax.toFixed(1), cy: ay.toFixed(1), r: 3.2, 'class': 'ac-anchor'
      }));
      var aly = ay + 16 < PT + MAIN_H - 2 ? ay + 16 : ay - 8;
      plot.appendChild(el('text', {
        'class': 'ac-tick ac-anchor-label', x: ax.toFixed(1), y: aly.toFixed(1),
        'text-anchor': 'middle', 'font-size': 9, 'data-t': ap.t
      }, money(ap.v, dec)));
    }

    // 最新价：横向虚线 + 右侧轴上的现价标签（像行情软件的现价）
    if (lastInPane) {
      var ldir = lastC.c > lastC.o ? 'up' : lastC.c < lastC.o ? 'down' : 'flat';
      plot.appendChild(el('line', {
        'class': 'ac-last-line ac-last-line-' + ldir,
        x1: PL, y1: lastY.toFixed(1), x2: PL + PW, y2: lastY.toFixed(1)
      }));
      var tagY = Math.min(Math.max(lastY - 8, PT), PT + MAIN_H - 16);
      plot.appendChild(el('rect', {
        x: PL + PW + 1, y: tagY.toFixed(1), width: PR - 2, height: 16, rx: 2,
        'class': 'ac-tag-' + ldir
      }));
      plot.appendChild(el('text', {
        'class': 'ac-tag-txt', x: (PL + PW + 1 + (PR - 2) / 2).toFixed(1),
        y: (tagY + 11.5).toFixed(1), 'text-anchor': 'middle', 'font-size': 9.5
      }, money(lastC.c, dec)));
    }

    var spanEl = document.getElementById('ac-span');
    if (spanEl) {
      // 状态栏写的是「可见 K 线的实际范围」，不是带左右留白的视野边界
      var rng = vis.length
        ? (vis.length === 1
            ? fmtDate(vis[0].t)
            : fmtDate(vis[0].t) + ' → ' + fmtDate(vis[vis.length - 1].t))
        : '—';
      var visSim = 0;
      for (var vs = 0; vs < vis.length; vs++) if (vis[vs].sim) visSim++;
      spanEl.textContent = PERIOD_LABEL[period] + ' · 可见 ' + vis.length + ' 根' +
        (visSim ? '（模拟 ' + visSim + '）' : '') + ' · 横轴 ' + xUnitTxt + '/格 · 纵轴 ' +
        money(step, dec) + '/格' + (yRange ? '（手动）' : '');
      spanEl.title = rng;
    }

    // 缩放/平移后坐标映射变了，十字光标与顶栏要按新映射重画
    drawHover();
  }

  function drawSegs(parent, y, segs, gap) {
    var x = PL;
    for (var i = 0; i < segs.length; i++) {
      var s = segs[i];
      if (i) x += gap;
      var at = { 'class': s.cls, x: x.toFixed(1), y: y, 'font-size': s.size };
      if (s.weight) at['font-weight'] = s.weight;
      parent.appendChild(el('text', at, s.text));
      x += textW(s.text, s.size);
    }
  }

  function drawLegend(parent, y) {
    var gx = PL;
    // 实测：实心色块
    parent.appendChild(el('rect', { x: gx, y: y - 8, width: 8, height: 8, 'class': 'ac-candle-up' }));
    var t1s = '实测 ' + meta.realCount + ' 天';
    parent.appendChild(el('text', { 'class': 'ac-legend', x: gx + 12, y: y, 'font-size': 9.5 }, t1s));
    gx += 12 + textW(t1s, 9.5) + 14;
    if (meta.hasSim) {
      // 虚构模拟：斜纹色块
      parent.appendChild(el('rect', {
        x: gx, y: y - 8, width: 8, height: 8, 'class': 'ac-sim-candle ac-sim-up',
        'fill': 'url(#acPatSimUp)'
      }));
      var tsim = '模拟 ' + meta.simCount + ' 天（虚构）';
      parent.appendChild(el('text', {
        'class': 'ac-legend ac-legend-sim', x: gx + 12, y: y, 'font-size': 9.5
      }, tsim));
      gx += 12 + textW(tsim, 9.5) + 14;
    }
    if (meta.hasAssume) {
      parent.appendChild(el('line', { x1: gx, y1: y - 3, x2: gx + 18, y2: y - 3, 'class': 'ac-ghost' }));
      parent.appendChild(el('text', { 'class': 'ac-legend', x: gx + 23, y: y, 'font-size': 9.5 }, '无逐日数据'));
      gx += 23 + textW('无逐日数据', 9.5) + 14;
    }
    if (meta.hasAnchor) {
      parent.appendChild(el('circle', { cx: gx + 3, cy: y - 3, r: 3, 'class': 'ac-anchor' }));
      parent.appendChild(el('text', { 'class': 'ac-legend', x: gx + 10, y: y, 'font-size': 9.5 }, '孤立记录'));
    }
  }

  function pushOhlcSegs(segs, cd) {
    segs.push({ cls: 'ac-head-item', size: 10, text: '开 ' + fmtNum(cd.o, 2) });
    segs.push({ cls: 'ac-head-item', size: 10, text: '高 ' + fmtNum(cd.h, 2) });
    segs.push({ cls: 'ac-head-item', size: 10, text: '低 ' + fmtNum(cd.l, 2) });
    segs.push({ cls: 'ac-head-item', size: 10, text: '收 ' + fmtNum(cd.c, 2) });
    var chg = cd.c - cd.o;
    var pctChg = cd.o ? chg / cd.o * 100 : 0;
    var dir = chg > 0 ? 'up' : chg < 0 ? 'down' : 'flat';
    var pctTxt = Math.abs(pctChg) < 0.005
      ? '0.00%'
      : (pctChg > 0 ? '+' : '-') + Math.abs(pctChg).toFixed(2) + '%';
    segs.push({
      cls: 'ac-head-' + dir, size: 10, weight: 600,
      text: '涨跌 ' + (chg >= 0 ? '+' : '-') + '¥' + fmtNum(Math.abs(chg), 2) +
            ' (' + pctTxt + ')'
    });
  }

  // 顶栏：第 1 行是日期/周期 + 开高低收 + 涨跌，第 2 行是均线值，第 3 行是图例。
  // 不悬停时显示视野里最后一根，悬停时切到十字光标所在的那一根。
  function renderHeader(cd, idx) {
    while (headG.firstChild) headG.removeChild(headG.firstChild);
    if (!cd) return;
    var segs = [], mx = PL, d, v, txt;
    if (cd.k === 0 || cd.k === 3) {
      segs.push({ cls: 'ac-head-title', size: 11, text: cd.title });
      if (cd.range) segs.push({ cls: 'ac-head-muted', size: 9.5, text: cd.range });
      pushOhlcSegs(segs, cd);
      if (cd.k === 3) {
        var simTxt = '虚构模拟';
        if (simMeta) {
          var isDeposit = cd.simDays === 1 &&
            (cd.c - cd.o) > simMeta.monthly_cny * 0.5;
          simTxt += isDeposit
            ? ' · 当月存入 ' + money(simMeta.monthly_cny, 0)
            : ' · 月存 ' + money(simMeta.monthly_cny, 0) + '（' +
              simMeta.deposit_day + ' 号）';
        }
        segs.push({ cls: 'ac-head-sim', size: 10, weight: 600, text: simTxt });
      } else if (cd.mixed) {
        segs.push({
          cls: 'ac-head-sim', size: 10, weight: 600,
          text: '含模拟 ' + cd.simDays + ' 天'
        });
      }
      drawSegs(headG, 15, segs, 9);
      for (d = 0; d < mas.length; d++) {
        v = idx >= 0 ? mas[d].vals[idx] : null;
        txt = mas[d].name + ' ' + (v == null ? '—' : fmtNum(v, 2));
        headG.appendChild(el('text', {
          'class': 'ac-matxt ac-ma' + mas[d].n + 't', x: mx.toFixed(1), y: 32, 'font-size': 10
        }, txt));
        mx += textW(txt, 10) + 12;
      }
    } else {
      segs.push({ cls: 'ac-head-title', size: 11, text: fmtDate(cd.t) });
      segs.push({ cls: 'ac-head-item', size: 10, text: '账面值 ' + money(cd.v, 2) });
      segs.push({
        cls: 'ac-head-muted', size: 9.5,
        text: cd.k === 1 ? '假设起点（无记录）' : '孤立记录（无逐日数据）'
      });
      drawSegs(headG, 15, segs, 9);
      for (d = 0; d < mas.length; d++) {
        txt = mas[d].name + ' —';
        headG.appendChild(el('text', {
          'class': 'ac-matxt ac-ma' + mas[d].n + 't', x: mx.toFixed(1), y: 32, 'font-size': 10
        }, txt));
        mx += textW(txt, 10) + 12;
      }
    }
    drawLegend(headG, 48);
  }

  function defaultHeader() {
    if (!geom) return;
    if (geom.lastVis) renderHeader(geom.lastVis.cd, geom.lastVis.idx);
    else renderHeader(null, -1);
  }

  // 十字光标：竖线吸附最近的可见 K 线（或可见的起点/孤立记录），横线磁吸到收盘价；
  // 右侧轴上给出该点的账面值标签，底部轴上给出日期标签。
  // 不按像素距离设阈值——放大后 K 线很稀，设阈值会出现「指着图却什么都不显示」；
  // 代价是空白处也会吸附到最近的 K 线，所以顶栏与日期标签里都写清性质。
  function drawHover() {
    while (hoverG.firstChild) hoverG.removeChild(hoverG.firstChild);

    // 每次先把所有锚点的常驻金额标签恢复显示，再决定要不要藏当前这个
    var labels = plot.querySelectorAll('.ac-anchor-label');
    for (var li = 0; li < labels.length; li++) labels[li].setAttribute('opacity', '1');

    if (!geom) return;
    if (hoverPx == null || hoverPy == null) { defaultHeader(); return; }

    var best = null, bestIdx = -1, bestD = Infinity, i;
    for (i = 0; i < candles.length; i++) {
      var cd = candles[i];
      if (cd.t < geom.a || cd.t > geom.b) continue;
      var d = Math.abs(tx(cd.t) - hoverPx);
      if (d < bestD) { bestD = d; best = cd; bestIdx = i; }
    }
    for (i = 0; i < pts.length; i++) {
      var p = pts[i];
      // 模拟点（k=3）已经做成 K 线了，这里只吸附剩下的孤立记录 / 起点假设
      if (p.k === 0 || p.k === 3 || p.t < geom.a || p.t > geom.b) continue;
      var d2 = Math.abs(tx(p.t) - hoverPx);
      if (d2 < bestD) { bestD = d2; best = p; bestIdx = -1; }
    }
    if (!best) { defaultHeader(); return; }

    var cx = tx(best.t), cy = vy(best.v);

    // 十字线磁吸到该 K 线的收盘价（账面值）：横线、圆点、右侧价格标签三者对齐，
    // 不会出现「圆点在 K 线上、横线却飘在空白处」的割裂感
    hoverG.appendChild(el('line', {
      x1: cx.toFixed(1), y1: PT, x2: cx.toFixed(1), y2: SUB_B, 'class': 'ac-hover-line'
    }));
    // 手动纵轴把价格拖出主图时，横线 / 圆点 / 价格标签都不画（竖线与底部日期照常）
    var inPane = cy >= PT - 0.5 && cy <= PT + MAIN_H + 0.5;
    if (inPane) {
      hoverG.appendChild(el('line', {
        x1: PL, y1: cy.toFixed(1), x2: PL + PW, y2: cy.toFixed(1), 'class': 'ac-hover-line'
      }));
      hoverG.appendChild(el('circle', {
        cx: cx.toFixed(1), cy: cy.toFixed(1), r: 3.6, 'class': 'ac-hover-dot'
      }));

      // 右侧轴：该 K 线的收盘价（精确到分）
      hoverG.appendChild(el('rect', {
        x: PL + PW + 1, y: (cy - 8).toFixed(1), width: PR - 2, height: 16, rx: 2,
        'class': 'ac-tag-blue'
      }));
      hoverG.appendChild(el('text', {
        'class': 'ac-tag-txt', x: (PL + PW + 1 + (PR - 2) / 2).toFixed(1),
        y: (cy + 3.5).toFixed(1), 'text-anchor': 'middle', 'font-size': 9.5
      }, money(best.v, 2)));
    }

    // 底部轴：吸附到的那根 K 线的日期 / 周期
    var dTxt = (best.k === 0 || best.k === 3) ? best.title : fmtDate(best.t);
    if (best.k === 3) dTxt += ' · 模拟';
    var dtw = textW(dTxt, 9.5) + 12;
    var dx = Math.min(Math.max(cx - dtw / 2, PL), PL + PW - dtw);
    hoverG.appendChild(el('rect', {
      x: dx.toFixed(1), y: SUB_B + 2, width: dtw.toFixed(1), height: 16, rx: 2,
      'class': 'ac-tag-blue'
    }));
    hoverG.appendChild(el('text', {
      'class': 'ac-tag-txt', x: (dx + dtw / 2).toFixed(1), y: SUB_B + 13.5,
      'text-anchor': 'middle', 'font-size': 9.5
    }, dTxt));

    // 悬停到锚点时把它那个常驻标签藏起来：顶栏里是带分的精确值
    if (best.k === 2) {
      for (var lb = 0; lb < labels.length; lb++) {
        if (+labels[lb].getAttribute('data-t') === best.t) {
          labels[lb].setAttribute('opacity', '0');
        }
      }
    }

    renderHeader(best, bestIdx);
  }

  svg.addEventListener('wheel', function (e) {
    e.preventDefault();
    stopAnim();
    var r = svg.getBoundingClientRect();
    if (Math.abs(e.deltaX) > Math.abs(e.deltaY) && e.deltaX !== 0) {
      // 触控板横向滚动 = 平移
      var dpx = e.deltaX / r.width * W;
      var dt = dpx / PW * (view.b - view.a);
      view = clampView({ a: view.a - dt, b: view.b - dt });
      draw();
      return;
    }
    var dy = e.deltaY;
    if (e.deltaMode === 1) dy *= 16;
    else if (e.deltaMode === 2) dy *= 400;
    // 连续指数缩放：触控板的小步长也顺滑，不再一格一格跳
    var factor = Math.min(Math.max(Math.exp(dy * 0.0018), 0.35), 2.8);
    view = computeZoom(factor, e.clientX);
    draw();
  }, { passive: false });

  var pointers = {};
  var lastDist = 0, lastMid = null;

  // 指针落在哪条坐标轴上：底部横轴区（含日期刻度）→ 'x'，右侧价格轴区 → 'y'，
  // 其余（绘图区）→ null，走原来的平移 / 悬停逻辑
  function axisZoneAt(clientX, clientY) {
    var r = svg.getBoundingClientRect();
    var px = (clientX - r.left) / r.width * W;
    var py = (clientY - r.top) / r.height * H;
    if (px > PL + PW + 1 && py >= PT && py <= SUB_B) return 'y';
    if (py > SUB_B) return 'x';
    return null;
  }

  svg.addEventListener('pointerdown', function (e) {
    stopAnim();
    // 一按下去就把十字光标收掉：拖拽时跟着手指跑，看着像在「选点」而不是平移
    hoverPx = null;
    hoverPy = null;
    drawHover();
    pointers[e.pointerId] = { x: e.clientX, y: e.clientY };
    var zone = axisZoneAt(e.clientX, e.clientY);
    if (zone && Object.keys(pointers).length === 1 && geom) {
      axisDrag = {
        id: e.pointerId, mode: zone, sx: e.clientX, sy: e.clientY,
        a: view.a, b: view.b, yLo: geom.yLo, yHi: geom.yHi
      };
      panY = null;
      svg.style.cursor = zone === 'x' ? 'ew-resize' : 'ns-resize';
    } else if (!zone && Object.keys(pointers).length === 1 && geom) {
      // 绘图区拖拽：先记下按下时的纵轴范围，竖向移动超过阈值再转手动平移
      panY = {
        id: e.pointerId, sy: e.clientY,
        lo: geom.yLo, hi: geom.yHi, active: false
      };
    }
    if (svg.setPointerCapture) {
      try { svg.setPointerCapture(e.pointerId); } catch (err) {}
    }
  });

  svg.addEventListener('pointermove', function (e) {
    if (!(e.pointerId in pointers)) {
      // 没按下 = 悬停：只在图表框内显示十字光标，不动 plot（不重绘整张图）
      var hr = svg.getBoundingClientRect();
      var px = (e.clientX - hr.left) / hr.width * W;
      var py = (e.clientY - hr.top) / hr.height * H;
      if (px < PL || px > PL + PW || py < PT || py > SUB_B) {
        if (hoverPx != null) { hoverPx = null; hoverPy = null; drawHover(); }
        return;
      }
      hoverPx = px;
      hoverPy = py;
      drawHover();
      return;
    }
    var prev = pointers[e.pointerId];
    pointers[e.pointerId] = { x: e.clientX, y: e.clientY };
    var ids = Object.keys(pointers);

    if (ids.length >= 2) {
      axisDrag = null;
      panY = null;
      svg.style.cursor = '';
      var p1 = pointers[ids[0]], p2 = pointers[ids[1]];
      var dist = Math.abs(p1.x - p2.x) || 1;
      var mid = (p1.x + p2.x) / 2;
      if (lastDist > 0) {
        // 双指：捏合缩放 + 同向平移
        var r0 = svg.getBoundingClientRect();
        var v2 = computeZoom(lastDist / dist, mid);
        var dpx = lastMid == null ? 0 : (mid - lastMid) / r0.width * W;
        var dt = -dpx / PW * (v2.b - v2.a);
        view = clampView({ a: v2.a + dt, b: v2.b + dt });
        draw();
      }
      lastDist = dist;
      lastMid = mid;
      return;
    }

    var r = svg.getBoundingClientRect();

    // 拖动坐标轴：调的是「每格单位长度」——横轴左右拖缩放时间轴，纵轴上下拖缩放价格轴。
    // 锚点固定在按下那一刻指针所在的位置，拖的时候那根刻度 / 那根 K 线不会跑。
    if (axisDrag && axisDrag.id === e.pointerId) {
      if (axisDrag.mode === 'x') {
        var adx = (e.clientX - axisDrag.sx) / r.width * W;
        var span0 = axisDrag.b - axisDrag.a;
        // 右拖 = 拉长横轴（每格占更多像素 → 放大），左拖 = 压缩（缩小）
        var fx = Math.exp(-adx * 0.0075);
        var px0 = (axisDrag.sx - r.left) / r.width * W;
        var frac = Math.min(Math.max((px0 - PL) / PW, 0), 1);
        var anchorT = axisDrag.a + span0 * frac;
        // 缩小的上限和滚轮一致：默认视野内最多缩回「全部 K 线刚好铺满」，
        // 只有本来就在全览（含起点假设）时才允许缩到全幅
        var fit = defaultView();
        var fitSpan = fit.b - fit.a;
        var fullSpan = bounds.hi - bounds.lo;
        var maxSpan = span0 > fitSpan + 1e-9 ? fullSpan : fitSpan;
        var ns = Math.min(Math.max(span0 * fx, minSpanFor()), maxSpan);
        view = clampView({ a: anchorT - ns * frac, b: anchorT + ns * (1 - frac) });
      } else {
        var ady = (e.clientY - axisDrag.sy) / r.height * H;
        // 下拖 = 拉长纵轴（每格占更多像素 → 放大），上拖 = 压缩（缩小）
        var fy = Math.exp(-ady * 0.0075);
        var rng = axisDrag.yHi - axisDrag.yLo;
        var py0 = (axisDrag.sy - r.top) / r.height * H;
        var yfrac = Math.min(Math.max((py0 - PT) / MAIN_H, 0), 1);
        var anchorV = axisDrag.yHi - yfrac * rng;
        var nr = Math.min(Math.max(rng * fy, 20), 1e7);
        var nHi = anchorV + yfrac * nr, nLo = nHi - nr;
        if (nLo < 0) { nLo = 0; nHi = nr; }
        yRange = { lo: nLo, hi: nHi };
      }
      draw();
      return;
    }

    // 绘图区上下拖 = 平移价格轴（不是缩放）；左右拖仍然平移时间轴，两者可同时进行。
    // 按下时快照纵轴范围，竖向位移超过 2px 才转成手动刻度，避免横向拖动时误触。
    if (panY && panY.id === e.pointerId) {
      if (!panY.active && Math.abs(e.clientY - panY.sy) > 2) panY.active = true;
      if (panY.active) {
        var rng0 = panY.hi - panY.lo;
        var dyPx = (e.clientY - panY.sy) / r.height * H;
        // 下拖 = 内容跟着往下走（可见价格区间上移），上拖反之
        var shift = dyPx / MAIN_H * rng0;
        var nLo = panY.lo + shift, nHi = panY.hi + shift;
        // 资产不会是负数：下沿不越过 0
        if (nLo < 0) { nLo = 0; nHi = rng0; }
        // 别把数据整段拖出视野：至少留 15% 的可见数据范围在窗口里
        if (geom && isFinite(geom.dataLo) && isFinite(geom.dataHi)) {
          var keep = Math.max((geom.dataHi - geom.dataLo) * 0.15, rng0 * 0.05);
          if (nLo > geom.dataHi - keep) { nLo = geom.dataHi - keep; nHi = nLo + rng0; }
          if (nHi < geom.dataLo + keep) { nHi = geom.dataLo + keep; nLo = nHi - rng0; }
          if (nLo < 0) { nLo = 0; nHi = rng0; }
        }
        yRange = { lo: nLo, hi: nHi };
      }
    }

    var dx = (e.clientX - prev.x) / r.width * W;
    var d = -dx / PW * (view.b - view.a);
    view = clampView({ a: view.a + d, b: view.b + d });
    draw();
  });

  function release(e) {
    delete pointers[e.pointerId];
    if (axisDrag && axisDrag.id === e.pointerId) {
      axisDrag = null;
      svg.style.cursor = '';
    }
    if (panY && panY.id === e.pointerId) panY = null;
    if (Object.keys(pointers).length < 2) { lastDist = 0; lastMid = null; }
  }
  svg.addEventListener('pointerup', release);
  svg.addEventListener('pointercancel', release);
  svg.addEventListener('pointerleave', function () {
    if (Object.keys(pointers).length) return;
    hoverPx = null;
    hoverPy = null;
    drawHover();
  });
  svg.addEventListener('dblclick', function () {
    yRange = null;
    animateTo(clampView(defaultView()), 220);
  });

  svg.addEventListener('keydown', function (e) {
    var k = e.key, span = view.b - view.a;
    if (k === 'ArrowLeft' || k === 'ArrowRight') {
      stopAnim();
      var d = span * 0.12 * (k === 'ArrowLeft' ? -1 : 1);
      view = clampView({ a: view.a + d, b: view.b + d });
      draw();
      e.preventDefault();
    } else if (k === '+' || k === '=') {
      animateTo(computeZoom(1 / 1.5, null), 140);
      e.preventDefault();
    } else if (k === '-' || k === '_') {
      animateTo(computeZoom(1.5, null), 140);
      e.preventDefault();
    } else if (k === 'Home') {
      yRange = null;
      animateTo(clampView(defaultView()), 220);
      e.preventDefault();
    }
  });

  var bar = document.getElementById('ac-bar');
  if (bar) {
    bar.addEventListener('click', function (e) {
      var t = e.target;
      var act = t && t.getAttribute && t.getAttribute('data-ac');
      if (act === 'in') animateTo(computeZoom(1 / 1.6, null), 180);
      else if (act === 'out') animateTo(computeZoom(1.6, null), 180);
      else if (act === 'reset') { yRange = null; animateTo(clampView(defaultView()), 220); }
      else if (act === 'all') { yRange = null; animateTo(clampView({ a: bounds.lo, b: bounds.hi }), 260); }
    });
  }

  var pbar = document.getElementById('ac-period');
  if (pbar) {
    pbar.addEventListener('click', function (e) {
      var btn = e.target;
      while (btn && btn !== pbar && !(btn.getAttribute && btn.getAttribute('data-ac-period'))) {
        btn = btn.parentNode;
      }
      if (!btn || btn === pbar) return;
      var p = btn.getAttribute('data-ac-period');
      if (p) setPeriod(p);
    });
  }

  setPeriod('day');
})();
"""


def asset_rows(assets: dict, cfg) -> list[tuple[str, float, float]]:
    rows: list[tuple[str, float, float]] = []
    total = assets.get("total_cny") or 0
    for key, label in ASSET_LABELS.items():
        item = assets.get(key)
        if not isinstance(item, dict) or item.get("value_cny") is None:
            continue
        value = float(item["value_cny"])
        # 零市值资产不列入主界面表格。
        if value <= 0:
            continue
        share = value / total * 100 if total else 0.0
        rows.append((label, value, share))
    return rows


def build_page(data: dict, cfg, history: list[dict], out_dir: Path) -> str:
    fire = data["fire"]
    assets = data["assets"]
    masked = cfg.privacy.get("mode") == "masked"

    progress = float(assets.get("progress_pct") or 0.0)
    total = assets.get("total_cny")
    target = fire.get("target_cny")
    remaining = assets.get("remaining_cny")

    as_of = data["as_of"].replace("T", " ")[:16]
    nav_date = (assets.get("sp500") or {}).get("latest_nav_date") or "—"

    goals = (data.get("goals") or {}).get("items") or []
    if goals:
        # 三级门槛并列（2026-11-05）：每个门槛一张金额卡 + 一张完成度卡。
        # 主进度那张加 ★ 标记，由 display.primary_progress 决定。
        cards = []
        for g in goals:
            star = "★ " if g.get("is_primary") else ""
            cards.append((f'{star}{g["label"]}', money(g["target_cny"], cfg)))
        cards.append(("当前资产", money(total, cfg)))
        for g in goals:
            star = "★ " if g.get("is_primary") else ""
            cards.append((f'{star}{g["label"]}完成度', pct(g["progress_pct"], 2)))
    else:
        # 旧快照没有 goals：退回单门槛展示，行为与旧版一致。
        cards = [
            ("咖啡师 FIRE 门槛", money(target, cfg)),
            ("当前资产", money(total, cfg)),
            ("距离咖啡师 FIRE 门槛", money(remaining, cfg)),
            ("咖啡师 FIRE 门槛完成度", pct(progress, 2)),
        ]
        # 出发门槛（2026-10-31）：有数据时补一张卡。
        # ⚠️ progress_low 是**比率**（0.2811），而 pct() 只负责格式化、不乘 100，
        #    与本函数里 progress 用的是 progress_pct（已是百分数）不同，必须显式 ×100。
        dep = data.get("departure")
        if dep:
            cards.insert(0, ("出发门槛", f'{money(dep["low_cny"], cfg)}–{money(dep["high_cny"], cfg)}'))
            cards.append(("出发门槛完成度", pct((dep.get("progress_low") or 0.0) * 100, 2)))
    labor = fire.get("labor_income")
    if labor:
        cards.append(("兼职净收入（月）", money(labor.get("net_monthly_cny"), cfg)))
        cards.append(("组合需覆盖（月，咖啡师 FIRE）", money(fire.get("net_monthly_expense"), cfg)))

    card_html = "".join(
        f'<div><dt>{name}</dt><dd>{value}</dd></div>' for name, value in cards
    )

    rows = asset_rows(assets, cfg)
    asset_table = "".join(
        f"<tr><td>{label}</td><td class='num'>{money(value, cfg)}</td>"
        f"<td class='num'>{pct(share)}</td></tr>"
        for label, value, share in rows
    )
    asset_table += (
        f"<tr class='total'><td>合计</td><td class='num'>{money(total, cfg)}</td>"
        f"<td class='num'>100.0%</td></tr>"
    )

    # ---- 手动维护资产明细（稳定币 / 券商理财 / 活钱 / 应急储备）
    sc = assets.get("stablecoin") or {}
    broker = assets.get("broker_wealth") or {}
    cash = assets.get("cash_cny") or {}
    emergency = assets.get("emergency_reserve") or {}
    cash_html = ""
    if sc or broker or cash or emergency:
        detail = []
        if sc:
            for h in sc.get("holdings", []):
                detail.append(
                    f"<tr><td>{h['asset']}</td><td class='num'>{h['amount']:,.0f}</td>"
                    f"<td class='num'>{money(h['value_cny'], cfg)}</td></tr>"
                )
        if broker.get("value_cny") is not None:
            detail.append(
                f"<tr><td>{broker.get('label') or '券商理财'}</td>"
                f"<td class='num'>{broker.get('annual_rate', 0) * 100:g}%</td>"
                f"<td class='num'>{money(broker['value_cny'], cfg)}</td></tr>"
            )
        if cash.get("value_cny") is not None:
            detail.append(
                f"<tr><td>人民币活钱（余额宝）</td><td class='num'>—</td>"
                f"<td class='num'>{money(cash['value_cny'], cfg)}</td></tr>"
            )
        if emergency.get("value_cny") is not None:
            detail.append(
                f"<tr><td>应急储备（支付宝小荷包）</td>"
                f"<td class='num'>¥{emergency.get('daily_yield_cny', 0):g}/天</td>"
                f"<td class='num'>{money(emergency['value_cny'], cfg)}</td></tr>"
            )
        er_cfg = cfg.get("expected_return") or {}
        sc_base = (
            float(sc["effective_rate"])
            if sc.get("effective_rate") is not None
            else float(er_cfg.get("stablecoin") or 0.0)
        ) * 100
        sc_low = (
            float(sc["effective_rate_low"])
            if sc.get("effective_rate_low") is not None
            else float(er_cfg.get("stablecoin_low") or 0.0)
        ) * 100
        sc_high = (
            float(sc["effective_rate_high"])
            if sc.get("effective_rate_high") is not None
            else float(er_cfg.get("stablecoin_high") or 0.0)
        ) * 100
        bw_base = float(er_cfg.get("broker_wealth") or 0.0) * 100
        cash_base = float(er_cfg.get("cash_cny") or 0.0) * 100
        rate_note = ""
        if sc:
            rate_note = (
                f"稳定币按 USD/CNY {sc['usd_cny']:.4f} 折算，汇率变动会改变完成度；"
                f"交易所分档年化按当前持仓加权为 {sc_base:.2f}%（区间 {sc_low:g}–{sc_high:g}%），"
                f"活动结束即为下沿。"
            )
        if broker.get("value_cny") is not None:
            rate_note += (
                f"券商理财按约定年化 {bw_base:g}% 逐日计提（本金 "
                f"{money(broker.get('principal_cny'), cfg)}，"
                f"{broker.get('accrued_days', 0)}/{broker.get('term_days', 0)} 天，"
                f"{broker.get('maturity_date') or '—'} 到期）；计提不等于到账，也不是存款。"
            )
        cash_html = f"""
      <h2>手动维护资产明细</h2>
      <table>
        <tr><th>项目</th><th class="num">数量</th><th class="num">折人民币</th></tr>
        {''.join(detail)}
      </table>
      <p class="note">{rate_note}人民币活钱按 {cash_base:g}% 保守取值。
      应急储备按每天 ¥{emergency.get('daily_yield_cny', 0):g} 自动推算余额（快照
      {emergency.get('snapshot_date') or '—'}，已累计 {emergency.get('accrued_days', 0)} 天），
      不参与加权年化。四项都计入分子，由本人手动报数。</p>
    """

    # ---- 投入与盈亏
    basis = data.get("cost_basis") or {}
    basis_html = ""
    if basis.get("total_cny") is not None:
        profit = float(basis.get("profit_cny") or 0)
        base = float(basis.get("total_cny") or 0)
        rate = profit / base * 100 if base else 0.0
        tone = "up" if profit >= 0 else "down"
        basis_html = f"""
      <h2>投入与盈亏</h2>
      <table>
        <tr><th>累计投入</th><td class="num">{money(basis.get('total_cny'), cfg)}</td></tr>
        <tr><th>当前市值</th><td class="num">{money(total, cfg)}</td></tr>
        <tr><th>累计盈亏</th><td class="num {tone}">{money(profit, cfg)}</td></tr>
        <tr><th>累计收益率</th><td class="num {tone}">{rate:+.2f}%</td></tr>
      </table>
    """

    # ---- 月开销
    plan = data.get("life_plan") or {}
    plan_html = ""
    if plan.get("groups"):
        one_off = plan.get("one_off_total")
        one_off_line = (
            f'<p class="muted">一次性落地支出 {money(one_off, cfg)}，不计入月开销。</p>'
            if one_off
            else ""
        )
        items = "".join(
            f"<tr><td>{item['label']}</td>"
            f"<td class='num'>{money(item['monthly'], cfg)}</td></tr>"
            for group in plan["groups"]
            for item in group["items"]
        )
        plan_html = f"""
      <details>
        <summary>月开销明细 · {plan.get('headline') or plan.get('profile') or ''}</summary>
        <table>
          {items}
          <tr class="total"><td>合计（{sum(len(g['items']) for g in plan['groups'])} 项）</td>
          <td class="num">{money(plan['monthly_expense'], cfg)}</td></tr>
        </table>
        {one_off_line}
      </details>
    """

    # ---- 被动收入
    pi = data.get("passive_income") or {}
    passive_html = ""
    if pi.get("hourly_cny") is not None:
        passive_html = f"""
      <h2>每小时被动收入</h2>
      <p><strong>{money(pi['hourly_cny'], cfg, decimals=2)}</strong> / 小时 ·
        {money(pi['monthly_cny'], cfg)} / 月 ·
        {money(pi['annual_cny'], cfg)} / 年</p>
      <p class="muted">按当前持仓和预期年化 {pct((pi['weighted_rate'] or 0) * 100)} 加权算出来的，
        相当于月开销的 {pct((pi.get('coverage') or 0) * 100)}。</p>
      <p class="note warn">这是「资产平均在长多快」，不是「能花多少」。
        按 {pct((pi.get('withdrawal_rate') or 0) * 100)} 提取率算，同样这笔资产每月只有
        {money(pi.get('monthly_at_withdrawal_cny'), cfg)}。</p>
    """

    fig = lambda name, alt, cap: (
        f'<figure><img src="{name}" alt="{alt}" loading="lazy">'
        f"<figcaption>{cap}</figcaption></figure>"
        if (out_dir / name).exists()
        else ""
    )

    # ---- 可缩放走势图的数据
    # 只传点位（天数 + 金额），渲染和缩放全在浏览器里做。
    # masked 模式不传：金额都不给看，更不该塞进页面源码。
    ac_base = ""
    ac_pts: list[dict] = []
    ac_sim: dict | None = None
    ac_rows = sorted(
        (r for r in history if r.get("date") and r.get("total_cny") is not None),
        key=lambda r: r["date"],
    )
    if ac_rows and not masked:
        disp = cfg.get("display") or {}
        od = str(disp.get("assets_curve_origin_date") or "").strip()
        ov = disp.get("assets_curve_origin_cny")
        real_dates = {r["date"] for r in ac_rows}
        anchors = [
            a
            for a in (disp.get("assets_curve_anchors") or [])
            if isinstance(a, dict)
            and a.get("date")
            and a.get("cny") is not None
            and a["date"] not in real_dates
        ]
        # 基准日取所有候选点里最早的一天，t 一律是「距基准日的天数」
        candidates = [r["date"] for r in ac_rows] + [a["date"] for a in anchors]
        if od and ov is not None:
            candidates.append(od)
        ac_base = min(candidates)
        base_ord = _date.fromisoformat(ac_base).toordinal()

        # k：0 = 逐日实测，1 = 起点假设，2 = 孤立记录，3 = 虚构模拟
        # 无逐日记录区间（起点 → 首条实测前一天）按「起点 0 元；从入学起每月同日存入
        # 生活费结余；余额按 fire.withdrawal_rate 年化逐日复利」虚构补齐。
        # 月存额由区间内最早的孤立记录（没有则用首条实测）反解——约 ¥1,017/月。
        sim_pts: list[dict] = []
        first_real_ord = _date.fromisoformat(ac_rows[0]["date"]).toordinal()
        sim_start_ord = (
            _date.fromisoformat(od).toordinal() if (od and ov is not None) else None
        )
        if sim_start_ord is not None and sim_start_ord < first_real_ord:
            dep_raw = str(disp.get("assets_curve_sim_deposit_start") or "").strip()
            if dep_raw:
                dep_start = _date.fromisoformat(dep_raw)
            else:
                # 默认：起点所在月份的次月 1 号
                odate = _date.fromisoformat(od)
                y, m = odate.year, odate.month + 1
                if m > 12:
                    y, m = y + 1, 1
                dep_start = _date(y, m, 1)
            dep_start_ord = dep_start.toordinal()
            dep_day = dep_start.day
            annual = float((cfg.get("fire") or {}).get("withdrawal_rate") or 0.043)
            daily = (1.0 + annual) ** (1.0 / 365.0) - 1.0

            def _sim_series(end_ord: int, deposit: float) -> list[tuple[int, float]]:
                out: list[tuple[int, float]] = []
                v = 0.0
                for d in range(sim_start_ord, end_ord + 1):
                    dt = _date.fromordinal(d)
                    if d >= dep_start_ord and dt.day == dep_day:
                        v += deposit
                    v *= 1.0 + daily
                    out.append((d, v))
                return out

            # 校准点：区间内最早的孤立记录；没有就用首条实测
            cal_ord, cal_val = first_real_ord, float(ac_rows[0]["total_cny"])
            for a in sorted(anchors, key=lambda x: x["date"]):
                ao = _date.fromisoformat(a["date"]).toordinal()
                if sim_start_ord < ao < first_real_ord:
                    cal_ord, cal_val = ao, float(a["cny"])
                    break
            unit_val = _sim_series(cal_ord, 1.0)[-1][1]
            monthly = cal_val / unit_val if unit_val > 0 else 0.0
            for d, v in _sim_series(first_real_ord - 1, monthly):
                sim_pts.append({"t": d - base_ord, "v": round(v, 2), "k": 3})
            ac_sim = {
                "monthly_cny": round(monthly, 2),
                "annual_rate": annual,
                "deposit_start": dep_start.isoformat(),
                "deposit_day": dep_day,
                "days": len(sim_pts),
            }

        if od and ov is not None and not sim_pts:
            ac_pts.append(
                {
                    "t": _date.fromisoformat(od).toordinal() - base_ord,
                    "v": round(float(ov), 2),
                    "k": 1,
                }
            )
        ac_pts.extend(sim_pts)
        for a in anchors:
            ac_pts.append(
                {
                    "t": _date.fromisoformat(a["date"]).toordinal() - base_ord,
                    "v": round(float(a["cny"]), 2),
                    "k": 2,
                }
            )
        for r in ac_rows:
            ac_pts.append(
                {
                    "t": _date.fromisoformat(r["date"]).toordinal() - base_ord,
                    "v": round(float(r["total_cny"]), 2),
                    "k": 0,
                }
            )
        ac_pts.sort(key=lambda p: p["t"])
    ac_json = json.dumps(ac_pts, ensure_ascii=False, separators=(",", ":"))
    ac_sim_json = (
        json.dumps(ac_sim, ensure_ascii=False, separators=(",", ":")) if ac_sim else "null"
    )

    # ---- 挂图（《要钱还是要生活》）：当前实际收支 + 投资收入
    wc = data.get("wall_chart") or {}
    wall_html = ""
    if wc and (cfg.get("display") or {}).get("show_wall_chart", True):
        inv = wc.get("investment_monthly_cny")
        cross = wc.get("crossover_capital_cny")
        cross_pct = wc.get("crossover_pct")
        rate = wc.get("expected_rate")
        inv_txt = money(inv, cfg) if inv is not None else "—"
        cross_txt = money(cross, cfg) if cross else "—"
        cross_pct_txt = f"{cross_pct:.1f}%" if cross_pct is not None else "—"
        rate_txt = f"{pct(rate * 100, 2)}" if rate else "—"
        wd = (data.get("passive_income") or {}).get("monthly_at_withdrawal_cny")
        wd_txt = (
            f" 按提取率口径每月只有 {money(wd, cfg)}，预期年化不等于能安全花多少。"
            if wd is not None else ""
        )
        wall_html = f"""
  <h2>挂图（当前实际收支）</h2>
  <p class="muted">月收入 {money(wc['monthly_income_cny'], cfg)} ·
    月开销 {money(wc['monthly_expense_cny'], cfg)} ·
    月盈余 {money(wc['monthly_surplus_cny'], cfg)} ·
    投资收入 {inv_txt}（预期年化 {rate_txt}）</p>
  {fig("wall_chart.svg", "挂图：当前实际收支与投资收入", "交叉点：投资收入覆盖月开销需资产 " + cross_txt + "，当前 " + cross_pct_txt + "。")}
  <p class="note">用现在真实发生的收支，不是 FIRE 后的设想；不参与任何目标计算。
    收入/开销是当前值画成水平线，投资收入线按当前预期年化折算历史资产，非实测收益。{wd_txt}</p>
"""

    # ---- 外推
    proj = data.get("projection") or {}
    proj_html = ""
    if proj.get("days_to_target") is not None:

        def _y(days):
            if days is None:
                return "—"
            return f"{days} 天" if days < 365 else f"{days / 365:.1f} 年"

        days = int(proj["days_to_target"])
        horizon = _y(days)
        scen = proj.get("scenarios") or {}
        low = scen.get("low") or {}
        high = scen.get("high") or {}
        proj_html = f"""
      <h2>外推</h2>
      <p>按「定投 + 资产增值」外推：日投 {money(proj['daily_cny'], cfg)}
        （月 {money(proj['monthly_cny'], cfg)}），叠加当前持仓按加权预期年化
        {pct(proj['weighted_rate'] * 100, 2)} 增长，
        约 <strong>{horizon}</strong> 后达到目标（{proj['eta']}）。</p>
      <p class="note">区间：悲观 {_y(low.get('days'))} · 基准 {horizon} ·
        乐观 {_y(high.get('days'))}。差距全部来自收益率假设。</p>
    """

    # ---- 毕业后 WHV 路径（不参与任何目标计算）
    whv = data.get("whv") or {}
    whv_html = ""
    if whv.get("routes"):
        wth = whv.get("thresholds") or {}
        wdep = data.get("departure")
        wplan = whv.get("plan") or {}
        summary_rows = "".join(
            f"<tr><td>{r['label']}</td><td class='num'>{r['months']} 个月</td>"
            f"<td class='num'>{money(r['total_cny'], cfg)}</td>"
            f"<td>{whv_verdict(r['total_cny'], wth, wdep, cfg)}</td></tr>"
            for r in whv.get("plan_rows") or []
        )
        detail_rows = []
        for route in whv["routes"]:
            symbol = {"australia": "A$", "newzealand": "NZ$"}.get(route["key"], "")
            for block in route["stays"]:
                for s in block["scenarios"]:
                    detail_rows.append(
                        f"<tr><td>{route['label']}</td>"
                        f"<td class='num'>{block['months']} 个月</td>"
                        f"<td>{s['label']}</td>"
                        f"<td class='num'>{symbol}{s['net_local']:,.0f}</td>"
                        f"<td class='num'>{money(s['total_cny'], cfg)}</td></tr>"
                    )
        whv_html = f"""
  <h2>毕业后：WHV 路径</h2>
  <p><strong>毕业后做什么</strong>：{str(wplan.get('intent') or '').rstrip('。')}。
    {str(wplan.get('not_this') or '').rstrip('。')}。</p>
  <p class="muted">{wplan.get('start') or '毕业后'} 起先试澳大利亚 462（抽签）与新西兰 WHV（抢名额），
    先到哪个算哪个；两条都没成 → 毕业即回国。这是攒回国 FIRE 的本金，不是 FIRE 本身。</p>
  <table>
    <tr><th>路线</th><th class="num">停留</th><th class="num">回国时本金（中性档）</th><th>对照门槛</th></tr>
    {summary_rows}
  </table>
  <details>
    <summary>四档情景明细</summary>
    <table>
      <tr><th>路线</th><th class="num">停留</th><th>档位</th>
        <th class="num">期净攒</th><th class="num">回国本金</th></tr>
      {''.join(detail_rows)}
    </table>
  </details>
  <p class="note warn">这笔钱还没挣到，所以不进分子、不进完成度、不进外推——上面所有完成度仍只算现在手里的资产。
    汇率会动、找工有淡旺季、工时受体力与签证限制，四档只给量级，不是预测。
    澳洲 462 要抽签（近年 8%–14.64%），连抽三年累计约 22%–38%，大概率抽不中，
    所以「都没成」那条分支才是基线。</p>
"""

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<meta name="description" content="FIRE 进度看板：只统计长期不动用的资产，跟着行情自动更新。">
<title>FIRE 进度 · {pct(progress, 2)}</title>
<style>{CSS}</style>
</head>
<body>
<main>
  <header class="hero">
    <p class="eyebrow">FIRE 进度</p>
    <h1 class="pct">{pct(progress, 2)}</h1>
    <div class="bar"><span style="width:{min(progress, 100):.2f}%"></span></div>
    <p class="sub">{money(total, cfg)} / {money(target, cfg)}</p>
    <p class="muted">更新于 {as_of}　·　基金净值日 {nav_date}　·　
      稳定币/活钱为手动报数快照</p>
  </header>

  <dl class="grid">{card_html}</dl>

  <h2>进度曲线</h2>
  {fig("curve.svg", "FIRE 进度曲线", "竖虚线是口径调整日，那天目标变了，所以曲线出现台阶。")}

  <h2>资产走势</h2>
  <p class="muted">日 / 周 / 月 / 年 K 线（红涨绿跌 + MA5 / MA10 / MA20 / MA30）：顶栏显示当前或十字光标所在 K 线的开高低收、涨跌与均线值，右侧是价格轴与最新价标签，下方副图是每根 K 线的变动额。2025-06-09 至首条逐日记录（2026-09-24）之间没有逐日数据：按「起点 ¥0，2025-09 入学起每月 1 号存入生活费结余约 ¥1,017，余额按年化 4.3% 逐日复利」虚构补齐（经 2026-03-20 的孤立记录校准），图上用斜纹蜡烛与底色带标为「虚构模拟」，不是真实记录。绘图区内拖拽可左右平移时间轴、上下平移价格轴（上下拖过之后纵轴转为手动刻度，点「复位」或双击回到自动）；拖动坐标轴本身则调整每格单位长度——底部横轴左右拖缩放时间轴，右侧纵轴上下拖缩放价格轴；滚轮或双指缩放；方向键平移，+ / − 缩放。</p>
  <figure class="zoom" id="ac-figure">
    <svg id="ac-svg" viewBox="0 0 680 420" tabindex="0" role="img" aria-label="资产走势 K 线（可缩放，可拖动坐标轴，方向键平移，含虚构模拟区间）"></svg>
    <div class="zoom-bar" id="ac-bar">
      <button type="button" data-ac="out" aria-label="缩小">−</button>
      <button type="button" data-ac="in" aria-label="放大">+</button>
      <button type="button" data-ac="reset">复位</button>
      <button type="button" data-ac="all">全览</button>
      <span class="span-txt" id="ac-span"></span>
    </div>
    <div class="seg-bar" id="ac-period" role="group" aria-label="K 线周期">
      <button type="button" data-ac-period="day" class="active" aria-pressed="true">日线</button>
      <button type="button" data-ac-period="week" aria-pressed="false">周线</button>
      <button type="button" data-ac-period="month" aria-pressed="false">月线</button>
      <button type="button" data-ac-period="year" aria-pressed="false">年线</button>
    </div>
    <figcaption>账面值本身，不是收益率。每根 K 线：开 = 上期收盘（首根 = 当期收盘），高 / 低 = 期内每日读数的最大 / 最小，收 = 期末读数——只有每日一个总资产读数，所以日线没有上下影线。日线一根 = 一天（实测或模拟）；周 / 月 / 年线把区间内每日读数合并成一根。下方副图柱 = 每根 K 线的变动额（|收 − 开|），红涨绿跌。斜纹蜡烛与底色带 = 虚构模拟：2025-06-09 起无逐日记录，按「起点 ¥0，2025-09 起每月 1 号存入约 ¥1,017，余额年化 4.3% 复利」补齐（经孤立记录校准），每月存款日会看到一根突增的红蜡烛，不是真实数据；空心圆是孤立记录；虚线表示没有逐日数据。绘图区内拖拽可左右平移时间轴、上下平移价格轴（上下拖后纵轴转为手动刻度，点「复位」或双击回到自动）；拖动底部横轴 / 右侧纵轴可调整每格单位长度。</figcaption>
  </figure>
  <noscript>{fig("assets.svg", "资产走势（账面值）", "账面值本身，不是收益率。")}</noscript>
  <script id="ac-data" type="application/json">{ac_json}</script>
  <script id="ac-base" type="application/json">"{ac_base}"</script>
  <script id="ac-sim" type="application/json">{ac_sim_json}</script>

  <h2>资产构成</h2>
  <table>
    <tr><th>资产</th><th class="num">市值</th><th class="num">占比</th></tr>
    {asset_table}
  </table>
  <p class="note">权益基金、稳定币与人民币活钱都计入分子。稳定币按实时汇率折算，
    汇率变动会直接改变完成度；池内互换（如稳定币买标普500）不改变进度。</p>
{cash_html}
{basis_html}
{plan_html}
{passive_html}
{wall_html}
{proj_html}
{whv_html}

  <footer>
    <p>数据源：<a href="https://github.com/{cfg.sources.sp500.repo}">基金持仓</a>、
      东方财富（纳指100 净值）。
      稳定币与人民币活钱由本人手动报数，汇率来自 open.er-api.com。</p>
    <p>个人资产记录，不构成任何投资建议。完整说明见
      <a href="https://github.com/{cfg.sources.sp500.repo.rsplit('/', 1)[0]}/FIRE-Progress">GitHub 仓库</a>。</p>
  </footer>
</main>
<script>{CHART_JS}</script>
</body>
</html>
"""


def main() -> None:
    parser = argparse.ArgumentParser(description="生成 FIRE 进度静态页")
    parser.add_argument("--out", default="site", help="输出目录")
    args = parser.parse_args()

    cfg = cfgmod.load()
    data = json.loads(cfgmod.LATEST_PATH.read_text(encoding="utf-8"))
    history = json.loads(cfgmod.HISTORY_PATH.read_text(encoding="utf-8"))

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    # 图表直接复用 update.py 生成的 SVG
    for svg in ("curve.svg", "progress.svg", "assets.svg", "wall_chart.svg"):
        src = cfgmod.REPORTS_DIR / svg
        if src.exists():
            shutil.copy2(src, out_dir / svg)

    html = build_page(data, cfg, history, out_dir)
    (out_dir / "index.html").write_text(html, encoding="utf-8")
    print(f"→ 已写出 {out_dir / 'index.html'}（{len(html):,} 字节）")


if __name__ == "__main__":
    main()
