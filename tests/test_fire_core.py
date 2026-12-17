"""FIRE 分子口径的回归测试。

钉住几条容易被改坏、且改坏了看板上完全看不出来的口径：

  1. **分子只由五项资产构成**：标普500基金 + 纳指100基金 + 稳定币 + 人民币活钱
     + 应急储备。如果哪天有人又加回一项资产，这条会立刻失败，提醒他重新确认口径，
     而不是让看板悄悄改变含义。
  2. **资产变化绝不影响 FIRE 目标**（分母）。目标是「组合需覆盖 × 12 ÷ 提取率」
     （组合需覆盖 = 月开销 − 兼职净收入，见 fire.labor_income），
     与持有多少资产无关。加一项资产让目标跟着变，是口径错误里最隐蔽的一种。
  3. 不传可选资产时按 0 处理，绝不影响既有调用点与历史快照。

运行：python tests/test_fire_core.py
"""

import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import config as cfgmod  # noqa: E402
from scripts import fire as firemod  # noqa: E402
from scripts import lifeplan as lifeplan_mod  # noqa: E402

cfg = cfgmod.load()
MONTHLY, PLAN = lifeplan_mod.resolve_monthly(cfg)
NET_MONTHLY = PLAN["net_monthly_expense"]
TARGET = NET_MONTHLY * 12 / float(cfg.fire.withdrawal_rate)
RATE = float(cfg.fire.withdrawal_rate)

failures: list[str] = []


def ok(label: str, cond: bool, extra: str = "") -> None:
    if cond:
        print(f"  ok   {label}")
    else:
        print(f"  FAIL {label}" + (f" -- {extra}" if extra else ""))
        failures.append(label)


PRICE = {"usd_cny": 6.7}
SP500 = {
    "available": True,
    "market_value": 600.0,
    "invested": 600.0,
    "profit": 0.0,
    "funds": [],
    "warnings": [],
}

NDX = {
    "available": True,
    "market_value": 4425.42,
    "invested": 4177.22,
    "profit": 248.20,
    "return_rate": 0.059414,
    "latest_nav_date": "2026-10-23",
    "funds": [],
    "warnings": [],
}

print("分子 = 标普500基金 + 纳指100基金 + 稳定币 + 人民币活钱")
data = firemod.compute(cfg, price=PRICE, sp500=SP500, ndx100=NDX, history=[])
ok(
    "分子 == 标普500 + 纳指100（未传手动资产时）",
    abs(data["assets"]["total_cny"] - (600.0 + 4425.42)) < 0.01,
    f'{data["assets"]["total_cny"]} vs 5025.42',
)
ok(
    "assets 里**没有** emergency（应急金已移除）",
    "emergency" not in data["assets"],
    str(sorted(data["assets"].keys())),
)
ok("不传手动资产时只有两个有值的资产块",
   sorted(k for k in ("sp500", "ndx100", "stablecoin", "cash_cny", "emergency")
          if isinstance(data["assets"].get(k), dict))
   == ["ndx100", "sp500"])

# 不传纳指时必须与加入前完全一致——旧调用点、mock 数据、历史快照都靠这条
legacy = firemod.compute(cfg, price=PRICE, sp500=SP500, history=[])
ok(
    "不传 ndx100 时分子只剩标普500（向后兼容）",
    abs(legacy["assets"]["total_cny"] - 600.0) < 0.01,
    f'{legacy["assets"]["total_cny"]} vs 600.0',
)
ok(
    "但传了 ndx100 就必须算进分子",
    data["assets"]["total_cny"] - legacy["assets"]["total_cny"] > 4425.41,
    f'{data["assets"]["total_cny"]} vs {legacy["assets"]["total_cny"]}',
)

print()
print("FIRE 目标只由净月开销与提取率决定，与资产无关")
ok(
    "目标 == 组合需覆盖 × 12 ÷ 提取率",
    abs(data["fire"]["target_cny"] - TARGET) < 0.01,
    f'{data["fire"]["target_cny"]} vs {TARGET}',
)
ok(
    "fire.net_monthly_expense == 月开销 − 兼职净收入",
    abs(
        data["fire"]["net_monthly_expense"]
        - (MONTHLY - (data["fire"].get("labor_income") or {}).get("net_monthly_cny", 0.0))
    )
    < 0.01,
)
ok("兼职收入确实降低了目标", data["fire"]["target_cny"] < MONTHLY * 12 / RATE)
# 把资产翻 100 倍，目标必须一动不动
rich = firemod.compute(
    cfg,
    price=PRICE,
    sp500={**SP500, "market_value": 60_000.0, "invested": 60_000.0},
    history=[],
)
ok(
    "资产放大 100 倍 -> 目标不变",
    rich["fire"]["target_cny"] == data["fire"]["target_cny"],
    f'{rich["fire"]["target_cny"]} vs {data["fire"]["target_cny"]}',
)
ok("资产放大 100 倍 -> 完成度上升", rich["assets"]["progress_pct"] > data["assets"]["progress_pct"])
ok("完成度 = 当前资产 ÷ 目标", abs(data["assets"]["progress"] - data["assets"]["total_cny"] / TARGET) < 1e-12)
ok("距离目标 = max(目标 − 当前资产, 0)", abs(data["assets"]["remaining_cny"] - (TARGET - data["assets"]["total_cny"])) < 0.01)

print()
print("本金与盈亏：只统计当前仍持有的类别")
ok("总本金 = 标普500 + 纳指100",
   abs(data["cost_basis"]["total_cny"] - (600.0 + 4177.22)) < 0.01)
ok("盈亏 = 市值 − 本金",
   abs(data["cost_basis"]["profit_cny"] - (data["assets"]["total_cny"] - data["cost_basis"]["total_cny"])) < 0.01)

print()
print("定投额 + 资产增值外推")
FX = 6.680538
CONTRIB = cfg.get("contribution")
ER = cfg.get("expected_return")
ASSETS = {"sp500": 900.0, "ndx100": 4_500.0, "stablecoin": 13_811.08, "cash_cny": 5_959.74}
SP_DAY = float(CONTRIB["sp500_cny_per_day"])
NDX_DAY = float(CONTRIB["ndx100_cny_per_day"])
proj = firemod.projection(185_828.10, FX, CONTRIB, ASSETS, ER)
ok(
    "日定投合计 = 标普500 + 纳指100",
    abs(proj["daily_cny"] - (SP_DAY + NDX_DAY)) < 0.01,
    str(proj["daily_cny"]),
)
TD = int(CONTRIB.get("trading_days_per_month") or 22)
ok(
    f"月定投额 = 日定投额 × 每月 {TD} 个交易日（容差 0.5，日额已四舍五入到分）",
    abs(proj["monthly_cny"] - proj["daily_cny"] * TD) < 0.5,
    f'{proj["monthly_cny"]} vs {proj["daily_cny"] * TD:.2f}',
)
_w = {k: v / sum(ASSETS.values()) for k, v in ASSETS.items()}
_expect_rate = sum(_w[k] * float(ER[k]) for k in ASSETS)
ok(
    "加权预期年化按当前市值权重（与被动收入同口径）",
    abs(proj["weighted_rate"] - _expect_rate) < 1e-4,
    f'{proj["weighted_rate"]} vs {_expect_rate:.4f}',
)
ok(
    "三档收益率单调：悲观 ≤ 基准 ≤ 乐观",
    proj["scenarios"]["low"]["rate"]
    <= proj["scenarios"]["base"]["rate"]
    <= proj["scenarios"]["high"]["rate"],
    str({k: v["rate"] for k, v in proj["scenarios"].items()}),
)
only_dca = firemod.projection(185_828.10, FX, CONTRIB)
# projection() 内部用未四舍五入的日均定投额求解（日投 × 交易日数 × 12 ÷ 365），
# daily_cny 展示值则保留到分，两者在整数天上可能差 1。
# 用未取整的日额做基准，钉住「退化成纯定投」这个性质。
_daily_raw = SP_DAY + NDX_DAY
_daily_eff = _daily_raw * TD * 12 / 365
ok(
    "不给资产时退化为纯定投（天数 = 剩余 ÷ 日均定投，日投按交易日摊到自然日）",
    only_dca["days_to_target"] == int(185_828.10 / _daily_eff),
    f'{only_dca["days_to_target"]} vs {int(185_828.10 / _daily_eff)}',
)
ok(
    "计入资产增值后，天数比纯定投更短",
    proj["days_to_target"] < only_dca["days_to_target"],
    f'{proj["days_to_target"]} vs {only_dca["days_to_target"]}',
)
ok(
    "外推结果不再带历史增速字段",
    "window_days" not in proj and "daily_gain_cny" not in proj,
    str(sorted(proj)),
)
zero = firemod.projection(100_000.0, FX, {"sp500_cny_per_day": 0, "ndx100_cny_per_day": 0})
ok(
    "定投额为 0 时给出原因，不做除零",
    zero["days_to_target"] is None and bool(zero["reason"]),
    str(zero),
)
ok("已达标（剩余 ≤ 0）返回 None", firemod.projection(0, FX, CONTRIB) is None)
ok(
    "compute() 里的外推用的是配置中的定投额与预期回报",
    abs(data["projection"]["daily_cny"] - (SP_DAY + NDX_DAY)) < 0.01
    and data["projection"]["weighted_rate"] > 0,
    str(data["projection"].get("weighted_rate")),
)
# 每月储蓄 ¥2,000 里，只有定投那部分进分子；差额转现金缓冲，
# 既不进资产构成也不进外推。写死这条边界，避免以后有人把两者合并。
monthly_saving = float((cfg.get("timeline") or {}).get("monthly_contribution") or 0)
ok(
    "储蓄能力不低于定投额（现金缓冲非负），外推分子仍只算定投额",
    monthly_saving >= data["projection"]["monthly_cny"],
    f'储蓄 ¥{monthly_saving:,.0f} vs 定投 ¥{data["projection"]["monthly_cny"]:,.2f}',
)

print()
print("手动资产：稳定币与活钱计入分子")
PRICE_MANUAL = {"usd_cny": 6.685071}
base = firemod.compute(cfg, price=PRICE_MANUAL, sp500=SP500,
                       ndx100=NDX, history=[])
ok(
    "不传手动资产时分子只剩标普500 + 纳指100（向后兼容）",
    abs(base["assets"]["total_cny"] - (600.0 + 4425.42)) < 0.01,
    str(base["assets"]["total_cny"]),
)

# ⚠️ 必须钉住 today：券商理财与应急储备都是「快照/起息 + 按天计提」，
#    不钉日期，断言就会随真实时间每天漂移。2026-12-08 就是这样红了一次——
#    起息日当天 accrued_days=0 通过，第二天起累计 1 天，断言永久失败。
#    所有 manual_assets 调用都显式传 today，由 tests/test_time_independence.py 守着。
_bw_spec = cfg.get("broker_wealth") or {}
_bw_start = date.fromisoformat(str(_bw_spec.get("start_date")))
_bw_principal = float(_bw_spec.get("principal_cny") or 0.0)
_bw_rate = float(_bw_spec.get("annual_rate") or 0.0)
_bw_term = int(_bw_spec.get("term_days") or 0)

sc, broker, cash, em = firemod.manual_assets(cfg, PRICE_MANUAL, today=_bw_start)
ok("稳定币明细由配置生成", isinstance(sc, dict) and bool(sc.get("holdings")), str(sc))
# 余额由本人不定期手动报数，别把某个具体金额钉死在测试里（每报一次数就要改测试）。
# 断言「取的是配置里的数」才是这段的本意。
_expected_cash = float((cfg.get("cash_cny") or {}).get("balance_cny") or 0.0)
ok(
    "活钱明细由配置生成",
    isinstance(cash, dict) and abs((cash.get("value_cny") or 0.0) - _expected_cash) < 0.01,
    f'{cash} vs 配置 ¥{_expected_cash:,.2f}',
)
if sc:
    ok("稳定币按实时汇率折人民币",
       abs(sc["value_cny"] - sc["total_units"] * 6.685071) < 0.01,
       f'{sc["value_cny"]} vs {sc["total_units"] * 6.685071:.2f}')
    ok("稳定币明确标记为计入分子", sc.get("included_in_assets") is True)

with_manual = firemod.compute(cfg, price=PRICE_MANUAL, sp500=SP500,
                              ndx100=NDX, stablecoin=sc, cash_cny=cash, history=[])
expect_total = 600.0 + 4425.42 + sc["value_cny"] + cash["value_cny"]
ok("两项手动资产都计入分子",
   abs(with_manual["assets"]["total_cny"] - expect_total) < 0.01,
   f'{with_manual["assets"]["total_cny"]} vs {expect_total:.2f}')
ok("加入资产不改变 FIRE 目标（钉死的不变量）",
   abs(with_manual["fire"]["target_cny"] - TARGET) < 0.01,
   f'{with_manual["fire"]["target_cny"]} vs {TARGET}')
ok("完成度随分子上升",
   with_manual["assets"]["progress_pct"] > base["assets"]["progress_pct"])
pi = with_manual["passive_income"]
ok("被动收入把四项资产都纳入加权，权重和为 1",
   len(pi["assets"]) == 4 and abs(sum(r["weight"] for r in pi["assets"]) - 1.0) < 1e-9,
   str([(r["key"], round(r["weight"], 4)) for r in pi["assets"]]))
ok("被动收入市值之和 == 总资产",
   abs(sum(r["value_cny"] for r in pi["assets"]) - with_manual["assets"]["total_cny"]) < 0.02,
   str(pi["weighted_rate"]))
ok("稳定币年化按分档利率加权（不是配置里的固定值）、下沿 2% 进入加权区间",
   sc.get("effective_rate") is not None
   and abs(cfg.expected_return.stablecoin_low - 0.02) < 1e-9
   and any(r["key"] == "stablecoin"
           and abs(r["rate"] - sc["effective_rate"]) < 1e-9
           and abs(r["rate_low"] - 0.02) < 1e-9
           for r in pi["assets"]),
   str([(r["key"], r["rate"], r["rate_low"]) for r in pi["assets"] if r["key"] == "stablecoin"]))
ok("活钱年化 1% 进入加权",
   any(r["key"] == "cash_cny" and r["rate"] == 0.01 for r in pi["assets"]))
ok("外推权重覆盖四项资产",
   set(with_manual["projection"]["weights"]) == {"sp500", "ndx100", "stablecoin", "cash_cny"},
   str(with_manual["projection"]["weights"]))
ok("累计本金是当前持有类别之和",
   abs(with_manual["cost_basis"]["total_cny"]
       - (600.0 + 4177.22 + sc["value_cny"] + cash["value_cny"])) < 0.01,
   str(with_manual["cost_basis"]["total_cny"]))

print()
print("应急储备：从活钱里拎出单列，按每日固定收益自动推算")
_em_spec = cfg.get("emergency_reserve") or {}
_em_snap = date.fromisoformat(str(_em_spec.get("snapshot_date")))
_em_base = float(_em_spec.get("balance_cny") or 0.0)
_em_daily = float(_em_spec.get("daily_yield_cny") or 0.0)
ok("应急储备由配置生成", isinstance(em, dict) and em.get("label"), str(em))
ok("明确标记为计入分子", isinstance(em, dict) and em.get("included_in_assets") is True)

_, _, _, em0 = firemod.manual_assets(cfg, PRICE_MANUAL, today=_em_snap)
ok("快照当天 == 配置余额（累计 0 天）",
   em0["accrued_days"] == 0 and abs(em0["value_cny"] - _em_base) < 0.01,
   str(em0))

_, _, _, em30 = firemod.manual_assets(
    cfg, PRICE_MANUAL, today=_em_snap + timedelta(days=30)
)
ok("30 天后 == 余额 + 30 × 日收益",
   abs(em30["value_cny"] - (_em_base + _em_daily * 30)) < 0.01,
   f'{em30["value_cny"]} vs {_em_base + _em_daily * 30:.2f}')
ok("累计额与天数对得上",
   em30["accrued_days"] == 30 and abs(em30["accrued_cny"] - _em_daily * 30) < 0.01)

_, _, _, em_past = firemod.manual_assets(
    cfg, PRICE_MANUAL, today=_em_snap - timedelta(days=5)
)
ok("快照写在未来时不反向扣钱（按 0 天算）",
   em_past["value_cny"] == _em_base and em_past["accrued_days"] == 0,
   str(em_past["value_cny"]))

with_em = firemod.compute(
    cfg, price=PRICE_MANUAL, sp500=SP500, ndx100=NDX,
    stablecoin=sc, cash_cny=cash, emergency_reserve=em0, history=[],
)
ok("应急储备计入分子",
   abs(with_em["assets"]["total_cny"] - (expect_total + _em_base)) < 0.01,
   f'{with_em["assets"]["total_cny"]} vs {expect_total + _em_base:.2f}')
ok("加应急储备不改变 FIRE 目标（钉死的不变量）",
   abs(with_em["fire"]["target_cny"] - TARGET) < 0.01)
ok("应急储备不参与被动收入加权（仍是四项投资资产）",
   len(with_em["passive_income"]["assets"]) == 4,
   str([r["key"] for r in with_em["passive_income"]["assets"]]))
ok("应急储备不进外推权重",
   "emergency_reserve" not in with_em["projection"]["weights"])
ok("累计本金含应急储备",
   abs(with_em["cost_basis"]["total_cny"]
       - (600.0 + 4177.22 + sc["value_cny"] + cash["value_cny"] + _em_base)) < 0.01,
   str(with_em["cost_basis"]["total_cny"]))
ok("资产占比五项合计为 1",
   abs(sum(with_em["allocation"][k] for k in (
       "sp500_pct", "ndx100_pct", "stablecoin_pct", "broker_pct",
       "cash_pct", "emergency_pct"
   )) - 1.0) < 1e-3,
   str(with_em["allocation"]))

print()
print("券商理财：本金 + 按约定年化逐日计提，到期停止计提")
ok("券商理财由配置生成", isinstance(broker, dict) and broker.get("label"), str(broker))
ok("起息当天 == 本金（累计 0 天）",
   broker["accrued_days"] == 0 and abs(broker["value_cny"] - _bw_principal) < 0.01,
   str(broker["value_cny"]))
ok("明确标记为计入分子", broker.get("included_in_assets") is True)
ok("到期日 = 起息日 + 期限",
   broker.get("maturity_date") == (_bw_start + timedelta(days=_bw_term)).isoformat(),
   str(broker.get("maturity_date")))

_, bw30, _, _ = firemod.manual_assets(cfg, PRICE_MANUAL, today=_bw_start + timedelta(days=30))
ok("30 天后 == 本金 + 本金 × 年化 × 30/365",
   abs(bw30["value_cny"] - (_bw_principal * (1 + _bw_rate * 30 / 365))) < 0.01,
   f'{bw30["value_cny"]} vs {_bw_principal * (1 + _bw_rate * 30 / 365):.2f}')

_, bw_late, _, _ = firemod.manual_assets(
    cfg, PRICE_MANUAL, today=_bw_start + timedelta(days=_bw_term + 90)
)
ok("到期后停止计提（不再替已到期的钱生息）",
   bw_late["matured"] is True
   and bw_late["accrued_days"] == _bw_term
   and abs(bw_late["value_cny"] - _bw_principal * (1 + _bw_rate * _bw_term / 365)) < 0.01,
   f'{bw_late["value_cny"]} / {bw_late["accrued_days"]} 天 / matured={bw_late["matured"]}')

with_bw = firemod.compute(
    cfg, price=PRICE_MANUAL, sp500=SP500, ndx100=NDX,
    stablecoin=sc, broker_wealth=broker, cash_cny=cash, emergency_reserve=em0, history=[],
)
ok("券商理财计入分子",
   abs(with_bw["assets"]["total_cny"] - (expect_total + _em_base + broker["value_cny"])) < 0.01,
   f'{with_bw["assets"]["total_cny"]} vs {expect_total + _em_base + broker["value_cny"]:.2f}')
ok("加券商理财不改变 FIRE 目标（钉死的不变量）",
   abs(with_bw["fire"]["target_cny"] - TARGET) < 0.01)
ok("券商理财按本金计入成本，计提利息算浮盈",
   abs(with_bw["cost_basis"]["total_cny"]
       - (600.0 + 4177.22 + sc["value_cny"] + _bw_principal + cash["value_cny"] + _em_base)) < 0.01,
   str(with_bw["cost_basis"]["total_cny"]))
ok("券商理财 4% 进入被动收入加权（三档同值）",
   any(r["key"] == "broker_wealth" and r["rate"] == 0.04 and r["rate_low"] == 0.04
       and r["rate_high"] == 0.04 for r in with_bw["passive_income"]["assets"]),
   str([(r["key"], r["rate"], r["rate_low"], r["rate_high"])
        for r in with_bw["passive_income"]["assets"]]))
ok("券商理财进入外推权重",
   "broker_wealth" in (with_bw["projection"] or {}).get("weights", {}),
   str((with_bw["projection"] or {}).get("weights")))
ok("资产占比六项合计为 1",
   abs(sum(with_bw["allocation"][k] for k in (
       "sp500_pct", "ndx100_pct", "stablecoin_pct", "broker_pct",
       "cash_pct", "emergency_pct"
   )) - 1.0) < 1e-3,
   str(with_bw["allocation"]))

print()
print("稳定币分档利率：每个币种各自从第一档算起")
from scripts.fire import _blended_yield  # noqa: E402

_tiers = [{"up_to_units": 500, "rate": 0.10}, {"up_to_units": None, "rate": 0.02}]
ok("全部在高息档内 -> 加权 == 最高档",
   abs(_blended_yield([{"amount": 300}, {"amount": 200}], _tiers)[0] - 0.10) < 1e-12,
   str(_blended_yield([{"amount": 300}, {"amount": 200}], _tiers)))
ok("超出部分按下一档算（每币独立：600 的 500 走 10%、100 走 2%；400 全走 10%）",
   abs(_blended_yield([{"amount": 600}, {"amount": 400}], _tiers)[0] - 0.092) < 1e-12,
   str(_blended_yield([{"amount": 600}, {"amount": 400}], _tiers)))
ok("下沿/上沿取最低/最高档利率",
   abs(_blended_yield([{"amount": 600}], _tiers)[1] - 0.02) < 1e-12
   and abs(_blended_yield([{"amount": 600}], _tiers)[2] - 0.10) < 1e-12)
_raised = False
try:
    _blended_yield([{"amount": 900}], [{"up_to_units": 500, "rate": 0.10}])
except ValueError:
    _raised = True
ok("最后一档缺 up_to_units: null 时直接报错（不静默按 0% 算）", _raised)

print()
if failures:
    print(f"失败 {len(failures)} 项：")
    for f in failures:
        print(f"  - {f}")
    sys.exit(1)
print(f"全部通过（提取率 {RATE * 100:.1f}%，FIRE 目标 ¥{TARGET:,.2f}）")
