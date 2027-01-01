"""静态页（GitHub Pages）的冒烟测试。

页面是给别人看的，错了不会有人报错——所以钉住这几条：

  1. 资产是**遍历出来的**，不是硬编码两项。2026-10-27 加了纳指100，
     如果页面只画基金，数字加起来会不等于合计，看着像 bug。
  2. `privacy.mode: masked` 时页面上不能出现任何金额。
  3. 不能漏出 Python 的 None / nan ——那说明某个字段缺了，取数没兜底。
  4. 进度条宽度必须和 progress_pct 一致，否则页面自相矛盾。

运行：python tests/test_site.py
"""

import json
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import site  # noqa: E402


def fake_data() -> dict:
    return {
        "as_of": "2026-10-28T11:44:11+08:00",
        "fire": {
            "monthly_expense": 1371.0,
            "net_monthly_expense": 648.0,
            "target_cny": 180837.21,
            "withdrawal_rate": 0.043,
            "labor_income": {"net_monthly_cny": 723.0},
        },
        "assets": {
            "total_cny": 20125.39,
            "progress_pct": 11.1274,
            "remaining_cny": -160711.82,
            "stablecoin": {"value_cny": 14780.99, "usd_cny": 6.6849},
            "sp500": {"value_cny": 873.12, "latest_nav_date": "2026-10-26"},
            "ndx100": {"value_cny": 4471.28},
        },
        "cost_basis": {"total_cny": 17720.05, "profit_cny": 2405.34},
        "passive_income": {
            "hourly_cny": 0.239,
            "monthly_cny": 174.53,
            "annual_cny": 2094.39,
            "weighted_rate": 0.1041,
            "coverage": 0.1195,
            "withdrawal_rate": 0.043,
            "monthly_at_withdrawal_cny": 72.12,
        },
        "projection": {
            "days_to_target": 1476,
            "eta": "2030-11-13",
            "sp500_cny_per_day": 20.0,
            "daily_cny": 86.14,
            "monthly_cny": 2584.2,
            "weighted_rate": 0.1037,
            "scenarios": {
                "low": {"rate": 0.0081, "days": 1877},
                "base": {"rate": 0.1037, "days": 1476},
                "high": {"rate": 0.2066, "days": 1233},
            },
        },
        "life_plan": {
            "headline": "玉溪 · 单人 · 租房 · 极简（当前基准方案）",
            "monthly_expense": 1371.0,
            "one_off_total": 1000.0,
            "groups": [
                {"group": "住房", "subtotal": 500.0,
                 "items": [{"label": "房租", "monthly": 500.0}]},
            ],
        },
        "price": {"fx_source": "open.er-api.com"},
    }


class FakeCfg(dict):
    def __getattr__(self, item):
        value = self[item]
        return FakeCfg(value) if isinstance(value, dict) else value


def make_cfg(masked: bool = False) -> FakeCfg:
    return FakeCfg({
        "fire": {"currency_symbol": "¥"},
        "privacy": {"mode": "masked" if masked else "full"},
        "sources": {"sp500": {"repo": "SayangChun/sp500-dca"}},
    })


def render(masked: bool = False) -> str:
    with tempfile.TemporaryDirectory() as tmp:
        return site.build_page(fake_data(), make_cfg(masked), [], Path(tmp))


html = render()

# 1. 三种资产都在，且合计与分项对得上
for label in ("稳定币", "标普500基金", "纳指100基金"):
    assert label in html, f"页面缺资产：{label}"
assert "¥20,125.39" in html, "合计没出现"
assert html.count("¥14,780.99") >= 1 and html.count("¥4,471.28") >= 1

# 2. 完成度与进度条一致
assert "11.13%" in html
assert 'style="width:11.13%"' in html, "进度条宽度与完成度不一致"

# 3. 关键数字齐全
for token in ("¥180,837.21", "¥-160,711.82", "¥723.00", "¥648.00", "¥1,000.00"):
    assert token in html, f"页面缺数字：{token}"

# 4. 没有漏出 Python 的占位值
for bad in (">None<", ">nan<", "None 天"):
    assert bad not in html, f"页面漏出了 {bad}"

# 5. masked 模式下不出现金额
masked_html = render(masked=True)
assert "¥20,125.39" not in masked_html, "masked 模式仍在显示金额"
assert "已隐藏" in masked_html

# 6. 资产走势图可缩放：点位要内嵌成 JSON，起点锚也要带上。
#    README 里的 SVG 是静态图，缩放只能靠这个页面，数据漏了图就空着。
zoom_cfg = FakeCfg({
    "fire": {"currency_symbol": "¥"},
    "privacy": {"mode": "full"},
    "sources": {"sp500": {"repo": "SayangChun/sp500-dca"}},
    "display": {
        "assets_curve_origin_date": "2025-06-09",
        "assets_curve_origin_cny": 0,
    },
})
zoom_hist = [
    {"date": "2026-09-24", "total_cny": 13535.02},
    {"date": "2026-09-25", "total_cny": 13745.0},
]
with tempfile.TemporaryDirectory() as tmp:
    zoom_html = site.build_page(fake_data(), zoom_cfg, zoom_hist, Path(tmp))
assert 'id="ac-svg"' in zoom_html, "页面缺可缩放图容器"
assert 'id="ac-data"' in zoom_html, "页面没内嵌走势数据"
assert '"t":0,"v":0.0' in zoom_html, "起点锚没进数据"
assert '"t":472' in zoom_html, "2026-09-24 距起点应为 472 天"
assert 'id="ac-bar"' in zoom_html, "缺缩放按钮栏"

# 没有历史数据时不能崩，也不能留个空图框
empty_html = render()
assert 'id="ac-svg"' in empty_html, "空历史时容器仍应在（由 JS 自行隐藏）"

# 7. 孤立记录（有记录但没逐日数据）也要进内嵌数据，标成 k=2
zoom_cfg_anchor = FakeCfg({
    "fire": {"currency_symbol": "¥"},
    "privacy": {"mode": "full"},
    "sources": {"sp500": {"repo": "SayangChun/sp500-dca"}},
    "display": {
        "assets_curve_origin_date": "2025-06-09",
        "assets_curve_origin_cny": 0,
        "assets_curve_anchors": [{"date": "2026-03-20", "cny": 7206.83}],
    },
})
with tempfile.TemporaryDirectory() as tmp:
    anchor_html = site.build_page(fake_data(), zoom_cfg_anchor, zoom_hist, Path(tmp))
assert '"v":7206.83,"k":2' in anchor_html, "孤立记录没进数据"
assert '"t":284' in anchor_html, "2026-03-20 距起点应为 284 天"
assert '"k":0' in anchor_html, "逐日记录应标成 k=0"


def ac_points(html_text: str) -> list[dict]:
    m = re.search(
        r'<script id="ac-data" type="application/json">(.*?)</script>',
        html_text, re.S,
    )
    return json.loads(m.group(1))


def ac_sim_meta(html_text: str) -> dict:
    m = re.search(
        r'<script id="ac-sim" type="application/json">(.*?)</script>',
        html_text, re.S,
    )
    return json.loads(m.group(1))


# 7.1 无逐日记录段（2025-06-09 → 首条实测前一天）按复利曲线虚构补齐，标成 k=3；
#     有模拟段时不再画 k=1 起点假设虚线，孤立记录仍保留 k=2 空心圆。
pts = ac_points(anchor_html)
sim = [p for p in pts if p["k"] == 3]
real = [p for p in pts if p["k"] == 0]
anchors = [p for p in pts if p["k"] == 2]
assert not any(p["k"] == 1 for p in pts), "有虚构模拟段时不应再有起点假设点"
assert len(sim) == 472, f"模拟段应覆盖 472 天，实际 {len(sim)}"
assert sim[0]["t"] == 0 and sim[-1]["t"] == 471, "模拟段应覆盖 2025-06-09 → 2026-09-23"
assert sim[0]["v"] == 0.0, "模拟起点应为 ¥0"
assert [p for p in sim if p["t"] == 284][0]["v"] == 7206.83, "模拟曲线应经过孤立记录 ¥7,206.83"
assert len(anchors) == 1 and anchors[0]["t"] == 284 and anchors[0]["v"] == 7206.83
assert real[0]["t"] == 472 and real[0]["v"] == 13535.02
meta = ac_sim_meta(anchor_html)
assert meta["days"] == 472 and meta["deposit_day"] == 1
assert abs(meta["annual_rate"] - 0.043) < 1e-9, "模拟应按 4.3% 年化复利"

# 8. 悬停十字光标：鼠标停在图上要能读出那一点的日期与精确到分的资产，
#    顶栏跟着切到那一根的开高低收、涨跌与均线值。
#    只做在网页版——README 里的 SVG 会被 GitHub 剥掉脚本，做不到。
for token in (
    "ac-hover-line", "ac-hover-dot", "ac-tag-blue", "ac-tag-txt",
    "ac-head-title", "ac-head-item", "ac-head-up", "ac-head-down",
    "drawHover", "renderHeader", "pointerleave", "ac-anchor-label",
):
    assert token in zoom_html, f"悬停提示缺 {token}"
for kind in ("假设起点", "孤立记录", "实测 "):
    assert kind in zoom_html, f"顶栏缺点位性质：{kind}"
assert "money(cd.v, 2)" in zoom_html, "孤立记录/起点在顶栏应精确到分"
assert "fmtNum(cd.o, 2)" in zoom_html and "fmtNum(cd.c, 2)" in zoom_html, "开高低收应保留两位小数"

# 9. 资产走势图是行情软件样式的 K 线：
#    日/周/月/年周期切换 + MA5/10/20/30 均线 + 红涨绿跌 + 右侧价格轴 + 最新价标签 +
#    下方变动额副图 + 十字光标 + 缩放/平移/键盘操作 + 拖动坐标轴调整每格单位长度。
#    页面必须带齐这些控件与函数。
for token in (
    "ac-period", "日线", "周线", "月线", "年线",
    "ac-candle-up", "ac-candle-down", "ac-wick-up", "ac-wick-down",
    "ac-bar-up", "ac-bar-down", "变动额",
    "ac-last-line", "ac-tag-up", "ac-tag-down",
    "MA5", "MA10", "MA20", "MA30", "ac-ma5", "ac-ma30",
    "isoWeekInfo", "buildCandles", "computeMas", "setPeriod",
    "xTicks", "yScale", "niceStep", "clampView", "computeZoom", "animateTo",
    "开 ", "高 ", "低 ", "收 ", "涨跌 ",
    'tabindex="0"', 'viewBox="0 0 680 420"',
    # 坐标轴拖动缩放（横轴左右拖 / 纵轴上下拖，调每格单位长度）
    "ac-axis-hit-x", "ac-axis-hit-y", "axisZoneAt", "axisDrag",
    "manualYScale", "niceTicksIn", "minSpanFor", "xUnitTxt", "yRange",
    "调整横轴每格单位长度", "调整纵轴每格单位长度",
    "横轴 ", "/格 · 纵轴 ", "（手动）",
    # 绘图区上下拖拽平移价格轴（panY 快照 + dataLo/dataHi 夹取）
    "panY", "dataLo", "dataHi", "绘图区内拖拽可左右平移时间轴、上下平移价格轴",
    "touch-action: none",
):
    assert token in zoom_html, f"K 线缺 {token}"
for ctl in ('data-ac-period="day"', 'data-ac-period="week"',
            'data-ac-period="month"', 'data-ac-period="year"',
            'data-ac="in"', 'data-ac="out"', 'data-ac="reset"', 'data-ac="all"'):
    assert ctl in zoom_html, f"K 线缺控件 {ctl}"
# 红涨绿跌：涨用红（--k-up）、跌用绿（--k-down），与页面盈亏配色分开
assert "--k-up: #dc2626" in zoom_html and "--k-down: #16a34a" in zoom_html, "K 线红涨绿跌配色缺失"
# 纵轴拖动方向：上拖放大（fy < 1，可见金额区间变窄）、下拖缩小（fy > 1）
assert "var fy = Math.exp(ady * 0.0075);" in zoom_html, "纵轴上拖应放大、下拖应缩小"
assert "Math.exp(-ady" not in zoom_html, "纵轴拖动方向不应再是反的"

# 10. 虚构模拟段（2025-06-09 → 首条逐日记录）：
#     起点 ¥0，2025-09 入学起每月 1 号存入生活费结余（约 ¥1,017），余额按 4.3% 年化逐日复利；
#     月存额由孤立记录反解；图上用斜纹蜡烛 + 底色带 + 图例 + 顶栏标签标成「虚构模拟」。
sim_cfg = FakeCfg({
    "fire": {"currency_symbol": "¥", "withdrawal_rate": 0.043},
    "privacy": {"mode": "full"},
    "sources": {"sp500": {"repo": "SayangChun/sp500-dca"}},
    "display": {
        "assets_curve_origin_date": "2025-06-09",
        "assets_curve_origin_cny": 0,
        "assets_curve_anchors": [{"date": "2026-03-20", "cny": 7206.83}],
        "assets_curve_sim_deposit_start": "2025-09-01",
    },
})
with tempfile.TemporaryDirectory() as tmp:
    sim_html = site.build_page(fake_data(), sim_cfg, zoom_hist, Path(tmp))
meta = ac_sim_meta(sim_html)
assert meta["monthly_cny"] == 1016.56, f"月存额应由孤立记录反解为 ¥1,016.56，实际 {meta}"
assert meta["deposit_start"] == "2025-09-01" and meta["deposit_day"] == 1
sim = [p for p in ac_points(sim_html) if p["k"] == 3]
by_t = {p["t"]: p["v"] for p in sim}
assert len(sim) == 472
# 2025-09-01 是 t=84：之前 0 元（暑假），当天跳到约 ¥1,017（每月突增日）
assert by_t[83] == 0.0 and by_t[84] == 1016.68, (by_t[83], by_t[84])
assert by_t[284] == 7206.83, "2026-03-20 应正好落在孤立记录上"
jumps = [t for t in range(1, 472) if by_t[t] - by_t[t - 1] > 900]
assert len(jumps) == 13, f"2025-09 到 2026-09 应有 13 次月度突增，实际 {jumps}"
assert jumps[0] == 84
# 非突增日只涨复利：4.3% 年化 → 0.011535%/天
for t in range(1, 472):
    if t in jumps or by_t[t - 1] <= 0:
        continue
    ratio = by_t[t] / by_t[t - 1]
    assert abs(ratio - 1.00011535) < 5e-5, (t, ratio)
for token in (
    "ac-sim-band", "ac-sim-edge", "ac-sim-label", "ac-sim-candle", "ac-sim-bar",
    "acPatSimUp", "acPatSimDown", "ac-ma-sim", "ac-head-sim", "ac-legend-sim",
    "simMeta", "firstSimT", "seriesPts", "simDays",
    "虚构模拟", "模拟 ", "（虚构）", "月存 ", "当月存入", "含模拟 ",
):
    assert token in sim_html, f"虚构模拟段缺 {token}"

print("静态页冒烟测试通过（资产遍历 / 进度条一致 / 隐私遮蔽 / 无 None / 十字光标 / K 线周期均线副图 / 虚构模拟段）")
