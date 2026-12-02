"""资产走势图的回归测试。

这张图的全部风险都在「读者会把账面值当成收益率」：
入金、口径扩大、行情三件事混在一条线上，如果口径扩大的台阶不标出来，
两个月从 ¥13,535 到 ¥29,030 会被读成「涨了 114%」。

所以钉死这几条：

  1. `render` 要暴露 `assets_curve_svg`——少 re-export 一个函数，
     CI 会在 `--mock` 那步整条挂掉（单测直接 import charts 抓不到）。
  2. 口径扩大必须被识别：新资产项纳入分子那天，金额要能解释总资产的跳幅。
  3. 字段首次出现 ≠ 当天纳入。2026-11-13 稳定币字段和活钱字段同一天首现，
     但总资产只涨了约 ¥5,960（稳定币早就在分子里），只能标活钱那一项。
  4. 手动报数上调要单独标出来——那不是行情赚的。
  5. 空历史 / 单点历史不能崩。

运行：python tests/test_assets_curve.py
"""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import charts  # noqa: E402
from scripts import config as cfgmod  # noqa: E402
from scripts import render as rendermod  # noqa: E402

cfg = cfgmod.load()
failures: list[str] = []


def ok(name: str, cond: bool, detail: str = "") -> None:
    if cond:
        print(f"  ✓ {name}")
    else:
        failures.append(f"{name}　{detail}")
        print(f"  ✗ {name}　{detail}")


print("render 出口")
for _fn in ("assets_curve_svg",):
    ok(f"render 暴露 {_fn}", hasattr(rendermod, _fn))

# ---------------------------------------------------------------- 跳变识别
#
# 构造一段小历史，把三种情形放进同一条线：
#   index 2  纳指100 首次出现，跳幅 ¥4,800 与之吻合 → 口径扩大
#   index 3  稳定币 + 活钱字段同一天首现，但跳幅为 0 → 不该标
#   index 4  活钱从 ¥200 报到 ¥1,200 → 手动报数上调
HIST = [
    {"date": "2026-01-01", "total_cny": 10000.0, "sp500_cny": 1000.0},
    {"date": "2026-01-02", "total_cny": 10200.0, "sp500_cny": 1000.0},
    {
        "date": "2026-01-03",
        "total_cny": 15000.0,
        "sp500_cny": 1000.0,
        "ndx100_cny": 4800.0,
    },
    {
        "date": "2026-01-04",
        "total_cny": 15000.0,
        "sp500_cny": 1000.0,
        "ndx100_cny": 4800.0,
        "stablecoin_cny": 9000.0,
        "cash_cny": 200.0,
    },
    {
        "date": "2026-01-05",
        "total_cny": 16000.0,
        "sp500_cny": 1000.0,
        "ndx100_cny": 4800.0,
        "stablecoin_cny": 9000.0,
        "cash_cny": 1200.0,
    },
]

print("\n口径跳变识别")
breaks = charts._asset_breaks(HIST)
labels = {i: label for i, label in breaks}
ok("只标 2 处", len(breaks) == 2, str(breaks))
ok("index 2 判为「纳指纳入」", labels.get(2) == "纳指纳入", str(labels))
ok("index 3 字段首现但无跳幅 -> 不标", 3 not in labels, str(labels))
ok("index 4 判为「活钱上调」", labels.get(4) == "活钱上调", str(labels))

print("\n真实历史")
history = json.loads(cfgmod.HISTORY_PATH.read_text(encoding="utf-8"))
real_breaks = charts._asset_breaks(
    sorted(
        [r for r in history if r.get("date") and r.get("total_cny") is not None],
        key=lambda r: r["date"],
    )
)
ok(
    "真实历史里没有「稳定币纳入」的误标",
    all(label != "稳定币纳入" for _, label in real_breaks),
    str(real_breaks),
)

print("\n渲染")
svg = charts.assets_curve_svg(HIST, cfg)
ok("输出 SVG", svg.startswith("<svg") and svg.rstrip().endswith("</svg>"))
ok("标出纳指纳入", "纳指纳入" in svg)
ok("标出活钱上调", "活钱上调" in svg)
ok("不含稳定币纳入", "稳定币纳入" not in svg)
ok("含终点金额", "¥16,000" in svg)
ok("图注说明不是收益率", "不是收益率" in svg)

# 起点锚：高考结束那天没有记账，按 0 元起算。
# 这一段必须是虚线、不填面积、写明是假设，否则会被读成真实增长。
ORIGIN = cfgmod.Config(
    {
        **cfg,
        "display": {
            **cfg.display,
            "assets_curve_origin_date": "2025-06-09",
            "assets_curve_origin_cny": 0,
            # 必须清空：cfg 来自真实 config.yaml，那里现在带着 2026-03-20 的孤立记录，
            # 不清空会把测试数据的时间跨度拉到 284 天，比例断言全乱
            "assets_curve_anchors": [],
        },
    }
)
anchor_svg = charts.assets_curve_svg(HIST, ORIGIN)
ok("起点日期出现在图上", "2025-06-09" in anchor_svg)
ok("无记录期画成虚线", 'class="ghost"' in anchor_svg)
ok("图例写明「无逐日数据」", "无逐日数据" in anchor_svg)
ok("图注写明起点是假设", "是假设不是实测" in anchor_svg)
ok("不画断轴（横轴按真实长度，不压缩）", "axis-break" not in anchor_svg)

# 横轴必须按真实天数比例：无记录期占的天数 / 全程天数。
# 谁把无记录期压窄了，这条就红。
from datetime import date as _date  # noqa: E402

ghost_d = re.search(r'<path d="([^"]+)" class="ghost"', anchor_svg).group(1)
ghost_xs = [float(v) for v in re.findall(r"[ML]([\d.]+),", ghost_d)]
grid_line = re.search(
    r'<line class="grid" x1="([\d.]+)" y1="[\d.]+" x2="([\d.]+)"', anchor_svg
)
x_left, x_right = float(grid_line.group(1)), float(grid_line.group(2))
ratio = (ghost_xs[-1] - x_left) / (x_right - x_left)
expect = (_date(2026, 1, 1) - _date(2025, 6, 9)).days / (
    _date(2026, 1, 5) - _date(2025, 6, 9)
).days
ok(
    "横轴按真实天数比例（不压缩无记录期）",
    abs(ratio - expect) < 0.01,
    f"{ratio:.3f} vs {expect:.3f}",
)
# 面积只能覆盖实测段：假设段也填色的话，整条线看起来就都像实测了。
area = anchor_svg[anchor_svg.find('<path d="M') :]
area = area[area.find('fill="url(#acFill)"') - 200 :][:200]
ok(
    "面积从实测段起点开始，不覆盖假设段",
    'class="ghost"' in anchor_svg and "L62.0,286.0" not in area,
    area[:60],
)

no_origin = cfgmod.Config(
    {
        **cfg,
        "display": {
            **cfg.display,
            "assets_curve_origin_date": "",
            "assets_curve_anchors": [],
        },
    }
)
plain = charts.assets_curve_svg(HIST, no_origin)
ok("关掉起点锚后不再画虚线", 'class="ghost"' not in plain)
ok("关掉起点锚后不再有图例", "无记录期" not in plain)

# 孤立记录：确有其事，但前后没有逐日数据。
# 它必须画成空心圆、金额露出来，并且把开头那段空白劈成两截虚线——
# 如果被当成普通实测点连成实线，就等于伪造了中间的每日数据。
ANCHORED = cfgmod.Config(
    {
        **cfg,
        "display": {
            **cfg.display,
            "assets_curve_origin_date": "2025-06-09",
            "assets_curve_origin_cny": 0,
            "assets_curve_anchors": [{"date": "2025-09-01", "cny": 3000}],
        },
    }
)
anchored_svg = charts.assets_curve_svg(HIST, ANCHORED)
ok("孤立记录画成空心圆", 'class="dot-anchor"' in anchored_svg)
ok("孤立记录金额出现", "¥3,000" in anchored_svg)
ok("图例含「孤立记录 1 个」", "孤立记录 1 个" in anchored_svg)
ok("图注写明孤立记录", "孤立记录：2025-09-01" in anchored_svg)
ok(
    "非实测段合并成一条虚线（不是两段断开）",
    anchored_svg.count('class="ghost"') == 1,
    str(anchored_svg.count('class="ghost"')),
)
ghost_d2 = re.search(r'<path d="([^"]+)" class="ghost"', anchored_svg).group(1)
ok(
    "虚线确实经过锚点（3 个顶点）",
    ghost_d2.count("L") == 2,
    ghost_d2[:80],
)

DUP = cfgmod.Config(
    {
        **cfg,
        "display": {
            **cfg.display,
            "assets_curve_origin_date": "",
            "assets_curve_anchors": [{"date": "2026-01-02", "cny": 9999}],
        },
    }
)
ok(
    "与逐日记录同一天的锚点被忽略",
    "¥9,999" not in charts.assets_curve_svg(HIST, DUP),
)

ok("空历史不崩", "<svg" in charts.assets_curve_svg([], cfg))
ok("单点历史不崩", "<svg" in charts.assets_curve_svg(HIST[:1], cfg))
ok(
    "乱序历史自动排序",
    charts.assets_curve_svg(list(reversed(HIST)), cfg)
    == charts.assets_curve_svg(HIST, cfg),
)

print()
if failures:
    print(f"失败 {len(failures)} 项：")
    for f in failures:
        print(f"  - {f}")
    sys.exit(1)
print(f"全部通过（真实历史 {len(history)} 个点，跳变 {len(real_breaks)} 处）")
