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

/* ---- 可缩放的资产走势 K 线图 ----
   README 里的 SVG 是静态图，GitHub 会剥离脚本；只有这个页面能交互。
   横向拖拽用 pan-y 放行：手指竖着划仍然滚页面，横着划才平移图表。 */
.zoom {
  margin: 12px 0 0;
  touch-action: pan-y;
}
.zoom svg {
  width: 100%;
  height: auto;
  display: block;
  touch-action: pan-y;
  cursor: grab;
  user-select: none;
}
.zoom svg:active { cursor: grabbing; }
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
.ac-grid { stroke: var(--line); stroke-width: 1; stroke-dasharray: 3 4; }
.ac-tick {
  fill: var(--muted);
  font-family: ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif;
}
/* K 线：红涨绿跌（A 股惯例），与页面盈亏的绿盈红亏刻意分开 */
.ac-candle-up { fill: var(--k-up); }
.ac-candle-down { fill: var(--k-down); }
.ac-wick-up { stroke: var(--k-up); stroke-width: 1; }
.ac-wick-down { stroke: var(--k-down); stroke-width: 1; }
/* 均线 MA5 / MA10 / MA20 / MA30 */
.ac-ma { fill: none; stroke-width: 1.3; stroke-linejoin: round; stroke-linecap: round; }
.ac-ma5 { stroke: #8b949e; }
.ac-ma10 { stroke: #f59e0b; }
.ac-ma20 { stroke: #d946ef; }
.ac-ma30 { stroke: #22c55e; }
.ac-ghost {
  fill: none;
  stroke: #2563eb;
  stroke-width: 1.6;
  stroke-dasharray: 5 4;
  opacity: 0.5;
}
.ac-anchor { fill: none; stroke: #2563eb; stroke-width: 2; }
.ac-end-dot { fill: var(--fg); opacity: 0.65; }
.ac-end {
  fill: var(--fg);
  font-family: ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif;
}
/* 悬停提示：十字线吸附最近的 K 线，显示日期、开高低收、涨跌与性质。
   气泡用 --bg-soft 填充 + --line 描边，两种主题下都读得清；
   金额用 tabular 数字风格对齐，避免 ¥1 和 ¥7 宽度不同导致气泡抖动。 */
.ac-hover-line {
  stroke: var(--muted);
  stroke-width: 1;
  stroke-dasharray: 3 3;
  opacity: 0.55;
}
.ac-hover-dot {
  fill: var(--bg);
  stroke: #2563eb;
  stroke-width: 2;
}
.ac-tip-bg {
  fill: var(--bg-soft);
  stroke: var(--line);
  stroke-width: 1;
  /* 浅色主题下 --bg-soft 与页面底色只差一点，靠阴影把边界撑出来 */
  filter: drop-shadow(0 2px 5px rgba(15, 23, 42, 0.18));
}
.ac-tip-date, .ac-tip-kind, .ac-tip-val {
  font-family: ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif;
  font-variant-numeric: tabular-nums;
}
.ac-tip-date { fill: var(--muted); }
.ac-tip-val { fill: var(--fg); }
.ac-tip-kind { fill: var(--muted); }
@media (prefers-color-scheme: dark) {
  .ac-ghost { stroke: #60a5fa; }
  .ac-anchor { stroke: #60a5fa; }
  .ac-hover-dot { stroke: #60a5fa; }
  .ac-tip-bg { filter: drop-shadow(0 2px 6px rgba(0, 0, 0, 0.6)); }
}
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

  var NS = 'http://www.w3.org/2000/svg';
  var W = 680, H = 340, PL = 62, PR = 80, PT = 60, PB = 34;
  var PW = W - PL - PR, PH = H - PT - PB;
  var t0 = pts[0].t, t1 = pts[pts.length - 1].t;

  // 只有逐日实测（k=0）才画 K 线；k=1 起点假设、k=2 孤立记录仍画虚线/空心圆
  var realPts = [];
  for (var r0 = 0; r0 < pts.length; r0++) if (pts[r0].k === 0) realPts.push(pts[r0]);
  var firstRealT = realPts.length ? realPts[0].t : t0;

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

  var plot = document.createElementNS(NS, 'g');
  svg.appendChild(plot);
  // 悬停提示单独一层，画在 plot 之上。
  // 分成两层是因为拖拽平移每帧都会清空重画 plot，
  // 提示框跟着一起重画会闪；而且 pointer-events:none 让这层不挡缩放拖拽。
  var hoverG = document.createElementNS(NS, 'g');
  hoverG.setAttribute('pointer-events', 'none');
  svg.appendChild(hoverG);

  // K 线与均线裁剪在绘图区内，放大/平移时不会画到坐标轴外面
  var defs = document.createElementNS(NS, 'defs');
  var clip = document.createElementNS(NS, 'clipPath');
  clip.setAttribute('id', 'acClip');
  var clipRect = document.createElementNS(NS, 'rect');
  clipRect.setAttribute('x', PL);
  clipRect.setAttribute('y', PT);
  clipRect.setAttribute('width', PW);
  clipRect.setAttribute('height', PH);
  clip.appendChild(clipRect);
  defs.appendChild(clip);
  svg.insertBefore(defs, plot);

  var geom = null;    // draw() 算完坐标映射后写进来，drawHover() 读
  var hoverX = null;  // 鼠标在 viewBox 坐标系下的 x；null = 不显示提示

  function el(name, attrs, text) {
    var n = document.createElementNS(NS, name);
    for (var k in attrs) n.setAttribute(k, attrs[k]);
    if (text != null) n.textContent = text;
    return n;
  }
  function fmtNum(v, dec) {
    return v.toLocaleString('en-US', {
      minimumFractionDigits: dec, maximumFractionDigits: dec
    });
  }
  function money(v, dec) { return '¥' + fmtNum(v, dec || 0); }
  function fmtDate(t) {
    return new Date(BASE + t * 86400000).toISOString().slice(0, 10);
  }
  // 估算文本宽度：中文按 1 个字宽，ASCII 按 0.56。
  // 只是给图例/气泡定宽，不用精确——精确要 getBBox()，那得等布局，反而会抖。
  function textW(s, fs) {
    var w = 0;
    for (var i = 0; i < s.length; i++) {
      w += s.charCodeAt(i) > 0x2e80 ? fs : fs * 0.56;
    }
    return w;
  }
  function niceStep(span) {
    var rough = span / 4;
    var mag = Math.pow(10, Math.floor(Math.log(rough) / Math.LN10));
    var cands = [1, 2, 2.5, 5, 10];
    for (var i = 0; i < cands.length; i++) {
      var s = cands[i] * mag;
      var n = Math.ceil(span / s);
      if (n >= 3 && n <= 6) return s;
    }
    return 10 * mag;
  }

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
    for (i = 0; i < realPts.length; i++) {
      var p = realPts[i];
      var iso = fmtDate(p.t);
      var key = groupKeyOf(iso);
      if (!cur || cur.key !== key) {
        cur = { key: key, pts: [], firstIso: iso, lastIso: iso };
        groups.push(cur);
      }
      cur.pts.push({ t: p.t, v: p.v });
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
      out.push({
        t: g.pts[g.pts.length - 1].t,
        v: lastV, k: 0, o: open, h: hi, l: lo, c: lastV,
        up: lastV >= open, title: title, range: range,
        days: g.pts.length, firstIso: g.firstIso, lastIso: g.lastIso
      });
      prevClose = lastV;
    }
    return out;
  }

  function computeMas() {
    var out = [];
    for (var d = 0; d < MA_DEFS.length; d++) {
      var def = MA_DEFS[d], arr = [];
      for (var i = def.n - 1; i < candles.length; i++) {
        var s = 0;
        for (var j = i - def.n + 1; j <= i; j++) s += candles[j].c;
        arr.push({ t: candles[i].t, v: s / def.n });
      }
      out.push({ n: def.n, cls: def.cls, name: def.name, pts: arr });
    }
    return out;
  }

  function defaultView() {
    if (!candles.length) return { a: t0, b: t1 };
    var a, b;
    if (candles.length === 1) {
      // 只有一根时左右留白不对称：左边多留一点看走势，右边只留几天，
      // 免得横轴标出还没发生的日期
      var lp = period === 'year' ? 60 : (period === 'month' ? 18 : 6);
      a = candles[0].t - lp;
      b = candles[0].t + 4;
    } else {
      var gaps = [];
      for (var i = 1; i < candles.length; i++) gaps.push(candles[i].t - candles[i - 1].t);
      gaps.sort(function (p, q) { return p - q; });
      var gap = gaps[Math.floor(gaps.length / 2)] || 1;
      var padL = Math.max(0.75, gap * 0.6);
      var padR = Math.max(0.75, gap * 0.18);
      a = candles[0].t - padL;
      b = candles[candles.length - 1].t + padR;
    }
    return { a: a, b: b };
  }

  function updateBounds() {
    var dv = defaultView();
    var firstT = candles.length ? candles[0].t : t0;
    var lastT = candles.length ? candles[candles.length - 1].t : t1;
    var padL = firstT - dv.a, padR = dv.b - lastT;
    bounds = {
      lo: Math.min(t0, firstT - padL),
      hi: Math.max(t1, lastT + padR)
    };
    if (dv.a < bounds.lo) dv.a = bounds.lo;
    if (dv.b > bounds.hi) dv.b = bounds.hi;
    view = dv;
  }

  function setPeriod(p) {
    if (!PERIOD_LABEL[p]) p = 'day';
    period = p;
    candles = buildCandles();
    mas = computeMas();
    updateBounds();
    hoverX = null;
    var btns = document.querySelectorAll('#ac-period button');
    for (var i = 0; i < btns.length; i++) {
      var on = btns[i].getAttribute('data-ac-period') === p;
      btns[i].setAttribute('class', on ? 'active' : '');
      btns[i].setAttribute('aria-pressed', on ? 'true' : 'false');
    }
    draw();
  }

  function draw() {
    var a = view.a, b = view.b;
    var vis = [];
    for (var ci = 0; ci < candles.length; ci++) {
      if (candles[ci].t >= a && candles[ci].t <= b) vis.push(candles[ci]);
    }
    // 窗口里一根 K 线都没有（极端缩放）时退回最近的一根，避免纵轴范围算空
    if (!vis.length && candles.length) {
      var nearest = candles[0], nd = Infinity;
      for (var ni = 0; ni < candles.length; ni++) {
        var dd = Math.abs(candles[ni].t - (a + b) / 2);
        if (dd < nd) { nd = dd; nearest = candles[ni]; }
      }
      vis.push(nearest);
    }

    var lo = Infinity, hi = -Infinity;
    function addV(v) { if (v < lo) lo = v; if (v > hi) hi = v; }
    for (var i = 0; i < vis.length; i++) {
      addV(vis[i].o); addV(vis[i].h); addV(vis[i].l); addV(vis[i].c);
    }
    // 均线在可见窗口内的值也纳入纵轴范围
    for (var mi = 0; mi < mas.length; mi++) {
      var mp = mas[mi].pts;
      for (var mj = 0; mj < mp.length; mj++) {
        if (mp[mj].t >= a && mp[mj].t <= b) addV(mp[mj].v);
      }
    }
    // 可见的孤立记录 / 起点假设也纳入纵轴范围
    for (var pi = 0; pi < pts.length; pi++) {
      if (pts[pi].k !== 0 && pts[pi].t >= a && pts[pi].t <= b) addV(pts[pi].v);
    }
    if (!isFinite(lo) || !isFinite(hi)) { lo = 0; hi = 1; }
    var span = Math.max(hi - lo, 1);
    var loP = Math.max(lo - span * 0.12, 0);
    var hiP = hi + span * 0.14;
    var step = niceStep(hiP - loP);
    var yLo = Math.floor(loP / step) * step;
    var yHi = Math.ceil(hiP / step) * step;
    if (yHi - yLo < step) yHi = yLo + step;
    var dec = step < 1 ? 2 : 0;

    function X(t) { return PL + PW * (t - a) / (b - a); }
    function Y(v) { return PT + PH * (1 - (v - yLo) / (yHi - yLo)); }

    while (plot.firstChild) plot.removeChild(plot.firstChild);

    // 图例第 1 行：均线名称 + 可见范围内最后一根的均线值
    var lgx = PL;
    for (var lg = 0; lg < mas.length; lg++) {
      var mpts = mas[lg].pts, lastVal = null;
      for (var lv = 0; lv < mpts.length; lv++) {
        if (mpts[lv].t >= a && mpts[lv].t <= b) lastVal = mpts[lv].v;
      }
      plot.appendChild(el('line', {
        x1: lgx, y1: 14, x2: lgx + 14, y2: 14,
        'class': 'ac-ma ' + mas[lg].cls
      }));
      var ltxt = mas[lg].name + ' ' + (lastVal == null ? '—' : fmtNum(lastVal, 0));
      plot.appendChild(el('text', {
        'class': 'ac-tick', x: lgx + 18, y: 18, 'font-size': 10
      }, ltxt));
      lgx += 18 + textW(ltxt, 10) + 12;
    }

    // 图例第 2 行：有虚线/孤立记录时才出现，说明符号含义
    var hasGhost = false, hasAnchor = false, realCount = 0;
    for (var g = 0; g < pts.length; g++) {
      if (pts[g].k !== 0) hasGhost = true;
      if (pts[g].k === 2) hasAnchor = true;
      if (pts[g].k === 0) realCount++;
    }
    if (hasGhost) {
      var gy = 35, gx = PL;
      plot.appendChild(el('rect', {
        x: gx, y: gy - 8, width: 7, height: 8, 'class': 'ac-candle-up'
      }));
      var txt1 = '实测 ' + realCount + ' 天';
      plot.appendChild(el('text', {
        'class': 'ac-tick', x: gx + 11, y: gy, 'font-size': 10
      }, txt1));
      gx += 11 + textW(txt1, 10) + 16;
      plot.appendChild(el('line', {
        x1: gx, y1: gy - 3, x2: gx + 20, y2: gy - 3, 'class': 'ac-ghost'
      }));
      plot.appendChild(el('text', {
        'class': 'ac-tick', x: gx + 25, y: gy, 'font-size': 10
      }, '无逐日数据'));
      gx += 25 + textW('无逐日数据', 10) + 16;
      if (hasAnchor) {
        plot.appendChild(el('circle', { cx: gx + 3, cy: gy - 3, r: 3, 'class': 'ac-anchor' }));
        plot.appendChild(el('text', {
          'class': 'ac-tick', x: gx + 10, y: gy, 'font-size': 10
        }, '孤立记录'));
      }
    }

    for (var v = yLo; v <= yHi + step * 1e-6; v += step) {
      var y = Y(v);
      plot.appendChild(el('line', { 'class': 'ac-grid', x1: PL, y1: y, x2: PL + PW, y2: y }));
      plot.appendChild(el('text', {
        'class': 'ac-tick', x: PL - 8, y: y + 3.5,
        'text-anchor': 'end', 'font-size': 10
      }, money(v, dec)));
    }

    var gClip = el('g', { 'clip-path': 'url(#acClip)' });
    plot.appendChild(gClip);

    // 无逐日数据的部分：起点假设 → 孤立记录 → 第一条实测，虚线相连
    var ghostPts = [];
    for (var qi = 0; qi < pts.length; qi++) if (pts[qi].k !== 0) ghostPts.push(pts[qi]);
    if (realPts.length) ghostPts.push(realPts[0]);
    ghostPts.sort(function (p, q) { return p.t - q.t; });
    var gd = '', gn = 0;
    for (var gi = 0; gi < ghostPts.length; gi++) {
      if (ghostPts[gi].t > firstRealT) break;
      gd += (gn === 0 ? 'M' : 'L') + X(ghostPts[gi].t).toFixed(1) + ',' + Y(ghostPts[gi].v).toFixed(1);
      gn++;
    }
    if (gn >= 2) gClip.appendChild(el('path', { d: gd, 'class': 'ac-ghost' }));

    // 蜡烛宽度按可见 K 线的间距自适应：放大变宽，缩小变细但不重叠
    var width;
    if (vis.length >= 2) {
      var gaps = [];
      for (var wi = 1; wi < vis.length; wi++) {
        var gp = X(vis[wi].t) - X(vis[wi - 1].t);
        if (gp > 0) gaps.push(gp);
      }
      gaps.sort(function (p, q) { return p - q; });
      if (!gaps.length) gaps.push(8);
      var med = gaps[Math.floor(gaps.length / 2)];
      width = Math.min(Math.max(med * 0.62, 0.8), 26, Math.max(gaps[0] * 0.8, 0.8));
    } else {
      width = 18;
    }

    // K 线：红涨绿跌（A 股 K 线惯例）
    for (var di = 0; di < candles.length; di++) {
      var cd = candles[di];
      var cx = X(cd.t);
      if (cx < PL - width || cx > PL + PW + width) continue;
      var upCls = cd.up ? 'up' : 'down';
      var yO = Y(cd.o), yC = Y(cd.c), yH = Y(cd.h), yL = Y(cd.l);
      if (cd.h > Math.max(cd.o, cd.c) || cd.l < Math.min(cd.o, cd.c)) {
        gClip.appendChild(el('line', {
          x1: cx.toFixed(2), y1: yH.toFixed(2), x2: cx.toFixed(2), y2: yL.toFixed(2),
          'class': 'ac-wick-' + upCls
        }));
      }
      var top = Math.min(yO, yC), bot = Math.max(yO, yC), bh = bot - top;
      if (bh < 1) { top = (yO + yC) / 2 - 0.5; bh = 1; }
      gClip.appendChild(el('rect', {
        x: (cx - width / 2).toFixed(2), y: top.toFixed(2),
        width: width.toFixed(2), height: bh.toFixed(2),
        'class': 'ac-candle-' + upCls
      }));
    }

    // 均线（画在 K 线之上）
    for (var mk = 0; mk < mas.length; mk++) {
      var mp2 = mas[mk].pts;
      if (!mp2.length) continue;
      var md = '';
      for (var mq = 0; mq < mp2.length; mq++) {
        md += (mq === 0 ? 'M' : 'L') + X(mp2[mq].t).toFixed(1) + ',' + Y(mp2[mq].v).toFixed(1);
      }
      gClip.appendChild(el('path', { d: md, 'class': 'ac-ma ' + mas[mk].cls }));
    }

    // 孤立记录：空心圆 + 金额
    for (var ai = 0; ai < pts.length; ai++) {
      var ap = pts[ai];
      if (ap.k !== 2) continue;
      if (ap.t < a || ap.t > b) continue;
      var ax = X(ap.t), ay = Y(ap.v);
      plot.appendChild(el('circle', { cx: ax, cy: ay, r: 3.2, 'class': 'ac-anchor' }));
      var aly = ay + 16 < PT + PH - 2 ? ay + 16 : ay - 8;
      plot.appendChild(el('text', {
        'class': 'ac-tick ac-anchor-label', x: ax, y: aly, 'text-anchor': 'middle',
        'font-size': 9, 'data-t': ap.t
      }, money(ap.v, dec)));
    }

    // 最后一根 K 线的收盘价标注
    if (candles.length) {
      var lastC = candles[candles.length - 1];
      if (lastC.t >= a && lastC.t <= b) {
        var lx = X(lastC.t), ly = Y(lastC.c);
        plot.appendChild(el('circle', { cx: lx, cy: ly, r: 2.8, 'class': 'ac-end-dot' }));
        var endTxt = money(lastC.c, dec);
        var etw = textW(endTxt, 11.5);
        var eoff = Math.max(9, width / 2 + 5);
        var ex = lx + eoff, ea = 'start';
        if (ex + etw > W - 4) { ex = lx - eoff; ea = 'end'; }
        plot.appendChild(el('text', {
          'class': 'ac-end', x: ex, y: ly + 4,
          'font-size': 11.5, 'font-weight': 600, 'text-anchor': ea
        }, endTxt));
      }
    }

    var n = 4;
    for (var q = 0; q < n; q++) {
      var t = a + (b - a) * q / (n - 1);
      plot.appendChild(el('text', {
        'class': 'ac-tick', x: X(t), y: H - 12, 'font-size': 10,
        'text-anchor': q === 0 ? 'start' : (q === n - 1 ? 'end' : 'middle')
      }, fmtDate(t)));
    }

    var spanEl = document.getElementById('ac-span');
    if (spanEl) {
      spanEl.textContent = PERIOD_LABEL[period] + ' · ' + Math.round(b - a) + ' 天';
      spanEl.title = fmtDate(a) + ' → ' + fmtDate(b);
    }

    // 缩放/平移后坐标映射变了，提示框要按新映射重画一遍，
    // 否则它会停在旧位置上指着别的点。
    geom = { a: a, b: b, yLo: yLo, yHi: yHi, period: period };
    drawHover();
  }

  // 悬停提示：吸附最近的可见 K 线（或可见的起点/孤立记录）。
  // 不按像素距离设阈值——放大后 K 线很稀，设阈值会出现「指着图却什么都不显示」；
  // 代价是空白处也会吸附到最近的 K 线，所以气泡里必须写清性质
  // （假设起点 / 孤立记录 / 逐日实测 / 周线 / 月线 / 年线）。
  function drawHover() {
    while (hoverG.firstChild) hoverG.removeChild(hoverG.firstChild);

    // 每次先把所有锚点的常驻金额标签恢复显示，再决定要不要藏当前这个——
    // 不清空的话，鼠标移走后标签会一直消失。
    var labels = plot.querySelectorAll('.ac-anchor-label');
    for (var li = 0; li < labels.length; li++) labels[li].setAttribute('opacity', '1');

    if (hoverX == null || !geom) return;

    var a = geom.a, b = geom.b;
    function X(t) { return PL + PW * (t - a) / (b - a); }
    function Y(v) { return PT + PH * (1 - (v - geom.yLo) / (geom.yHi - geom.yLo)); }

    var best = null, bestD = Infinity, i;
    for (i = 0; i < candles.length; i++) {
      var cd = candles[i];
      if (cd.t < a || cd.t > b) continue;
      var d = Math.abs(X(cd.t) - hoverX);
      if (d < bestD) { bestD = d; best = cd; }
    }
    for (i = 0; i < pts.length; i++) {
      var p = pts[i];
      if (p.k === 0 || p.t < a || p.t > b) continue;
      var d2 = Math.abs(X(p.t) - hoverX);
      if (d2 < bestD) { bestD = d2; best = p; }
    }
    if (!best) return;

    var cx = X(best.t), cy = Y(best.v);
    hoverG.appendChild(el('line', {
      x1: cx, y1: PT, x2: cx, y2: PT + PH, 'class': 'ac-hover-line'
    }));
    hoverG.appendChild(el('line', {
      x1: PL, y1: cy, x2: PL + PW, y2: cy, 'class': 'ac-hover-line'
    }));
    hoverG.appendChild(el('circle', {
      cx: cx, cy: cy, r: 4.2, 'class': 'ac-hover-dot'
    }));

    var kindTxt = best.k === 1 ? '假设起点（无记录）'
                : best.k === 2 ? '孤立记录'
                : (geom.period === 'day' ? '逐日实测' : PERIOD_LABEL[geom.period]);
    var dTxt = best.k === 0 ? best.title : fmtDate(best.t);
    var vTxt = money(best.v, 2);

    var lines = [
      { cls: 'ac-tip-date', size: 10, text: dTxt },
      { cls: 'ac-tip-val', size: 12.5, weight: 600, text: vTxt }
    ];
    if (best.k === 0) {
      lines.push({
        cls: 'ac-tip-kind', size: 9.5,
        text: '开 ' + fmtNum(best.o, 2) + '  高 ' + fmtNum(best.h, 2) + '  低 ' + fmtNum(best.l, 2)
      });
      var chg = best.c - best.o;
      var pctChg = best.o ? chg / best.o * 100 : 0;
      var kt = kindTxt + (best.range ? '（' + best.range + '）' : '');
      lines.push({
        cls: 'ac-tip-kind', size: 9.5,
        text: '涨跌 ' + (chg >= 0 ? '+' : '-') + '¥' + fmtNum(Math.abs(chg), 2) +
              '（' + (pctChg >= 0 ? '+' : '') + pctChg.toFixed(2) + '%）· ' + kt
      });
    } else {
      lines.push({ cls: 'ac-tip-kind', size: 9.5, text: kindTxt });
    }

    var padX = 9, padY = 7, lh = 15;
    var maxW = 0;
    for (i = 0; i < lines.length; i++) {
      var lw = textW(lines[i].text, lines[i].size);
      if (lw > maxW) maxW = lw;
    }
    var bw = Math.max(maxW + padX * 2, 84);
    var bh = lines.length * lh + padY * 2 - 4;

    // 默认放点的右上方：右边避开竖直参考线，上边避开锚点下方那个常驻金额标签。
    var bx = cx + 13, by = cy - bh - 11;
    if (bx + bw > W - 6) bx = cx - 13 - bw;
    if (bx < 6) bx = 6;
    if (by < 4) by = cy + 13;
    if (by + bh > H - 18) by = H - 18 - bh;

    // 悬停到锚点时把它那个常驻标签藏起来：气泡里是带分的精确值，
    // 两个 ¥7,20x 挨在一起只会让人分不清哪个是哪个。
    if (best.k === 2) {
      for (var lb = 0; lb < labels.length; lb++) {
        if (+labels[lb].getAttribute('data-t') === best.t) {
          labels[lb].setAttribute('opacity', '0');
        }
      }
    }

    hoverG.appendChild(el('rect', {
      x: bx, y: by, width: bw, height: bh, rx: 5, 'class': 'ac-tip-bg'
    }));
    var ty = by + padY + 9;
    for (i = 0; i < lines.length; i++) {
      var at = { 'class': lines[i].cls, x: bx + padX, y: ty, 'font-size': lines[i].size };
      if (lines[i].weight) at['font-weight'] = lines[i].weight;
      hoverG.appendChild(el('text', at, lines[i].text));
      ty += lh;
    }
  }

  function clamp() {
    var minSpan = 3, span = view.b - view.a;
    if (span < minSpan) {
      var c = (view.a + view.b) / 2;
      view.a = c - minSpan / 2;
      view.b = c + minSpan / 2;
      span = minSpan;
    }
    var full = bounds.hi - bounds.lo;
    if (span >= full) { view.a = bounds.lo; view.b = bounds.hi; return; }
    if (view.a < bounds.lo) { view.b += bounds.lo - view.a; view.a = bounds.lo; }
    if (view.b > bounds.hi) { view.a -= view.b - bounds.hi; view.b = bounds.hi; }
  }

  function zoomAt(factor, clientX) {
    var r = svg.getBoundingClientRect();
    var px = ((clientX == null ? (r.left + r.width / 2) : clientX) - r.left) / r.width * W;
    var frac = Math.min(Math.max((px - PL) / PW, 0), 1);
    var anchor = view.a + (view.b - view.a) * frac;
    view.a = anchor - (anchor - view.a) * factor;
    view.b = anchor + (view.b - anchor) * factor;
    clamp();
    draw();
  }

  svg.addEventListener('wheel', function (e) {
    e.preventDefault();
    zoomAt(e.deltaY > 0 ? 1.3 : 1 / 1.3, e.clientX);
  }, { passive: false });

  var pointers = {};
  var lastDist = 0;

  svg.addEventListener('pointerdown', function (e) {
    // 一按下去就把提示收掉：拖拽时气泡跟着手指跑，看着像在「选点」而不是平移。
    // 放在 setPointerCapture 之前——那一步在个别情况下会抛异常，
    // 放后面的话提示就收不掉了。
    hoverX = null;
    drawHover();
    pointers[e.pointerId] = e.clientX;
    if (svg.setPointerCapture) {
      try { svg.setPointerCapture(e.pointerId); } catch (err) {}
    }
  });

  svg.addEventListener('pointermove', function (e) {
    if (!(e.pointerId in pointers)) {
      // 没按下 = 悬停，只更新提示层，不动 plot（不重绘整张图）
      var hr = svg.getBoundingClientRect();
      hoverX = (e.clientX - hr.left) / hr.width * W;
      drawHover();
      return;
    }
    var prev = pointers[e.pointerId];
    pointers[e.pointerId] = e.clientX;
    var ids = Object.keys(pointers);

    if (ids.length >= 2) {
      var xs = ids.map(function (id) { return pointers[id]; }).sort(function (p, q) { return p - q; });
      var dist = xs[xs.length - 1] - xs[0];
      if (lastDist > 0 && dist > 0) {
        var mid = (xs[0] + xs[xs.length - 1]) / 2;
        zoomAt(lastDist / dist, mid);
      }
      lastDist = dist;
      return;
    }

    var r = svg.getBoundingClientRect();
    var dx = (e.clientX - prev) / r.width * W;
    var dt = -dx / PW * (view.b - view.a);
    view.a += dt;
    view.b += dt;
    clamp();
    draw();
  });

  function release(e) {
    delete pointers[e.pointerId];
    if (Object.keys(pointers).length < 2) lastDist = 0;
  }
  svg.addEventListener('pointerup', release);
  svg.addEventListener('pointercancel', release);
  svg.addEventListener('pointerleave', function () {
    if (Object.keys(pointers).length) return;
    hoverX = null;
    drawHover();
  });
  svg.addEventListener('dblclick', function () {
    view = defaultView();
    clamp();
    draw();
  });

  var bar = document.getElementById('ac-bar');
  if (bar) {
    bar.addEventListener('click', function (e) {
      var act = e.target && e.target.getAttribute('data-ac');
      if (act === 'in') zoomAt(1 / 1.6, null);
      else if (act === 'out') zoomAt(1.6, null);
      else if (act === 'reset') { view = defaultView(); clamp(); draw(); }
      else if (act === 'all') { view = { a: t0, b: t1 }; clamp(); draw(); }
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

        # k：0 = 逐日实测，1 = 起点假设，2 = 孤立记录
        if od and ov is not None:
            ac_pts.append(
                {
                    "t": _date.fromisoformat(od).toordinal() - base_ord,
                    "v": round(float(ov), 2),
                    "k": 1,
                }
            )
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
  <p class="muted">日 / 周 / 月 / 年 K 线：红涨绿跌，叠加 MA5 / MA10 / MA20 / MA30 均线。滚轮或双指缩放、拖拽平移、双击复位；纵轴随可见范围自适应——放大之后，每天的涨跌才看得清。</p>
  <figure class="zoom" id="ac-figure">
    <svg id="ac-svg" viewBox="0 0 680 340" role="img" aria-label="资产走势 K 线（可缩放）"></svg>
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
    <figcaption>账面值本身，不是收益率。每根 K 线：开 = 上期收盘（首根 = 当期收盘），高 / 低 = 期内每日读数的最大 / 最小，收 = 期末读数——只有每日一个总资产读数，所以日线没有上下影线。日线一根 = 一天实测；周 / 月 / 年线把区间内每日读数合并成一根。虚线表示没有逐日数据，空心圆是孤立记录。</figcaption>
  </figure>
  <noscript>{fig("assets.svg", "资产走势（账面值）", "账面值本身，不是收益率。")}</noscript>
  <script id="ac-data" type="application/json">{ac_json}</script>
  <script id="ac-base" type="application/json">"{ac_base}"</script>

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
