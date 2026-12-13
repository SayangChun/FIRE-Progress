"""WHV（打工度假）路径估算的回归测试。

钉住几条「改坏了看板上完全看不出来」的口径：

  1. **它不参与 FIRE 计算**：这笔钱还没挣到，不能进分子、不能进完成度、
     不能进外推。最直接的证据是「加资产只平移结果、不改门槛」。
  2. **两国税率各按各的规则算**：澳洲 WHM 是 45k 内 15%、超出 30%（不是累进），
     新西兰是三级累进。混成一套会把其中一国的净攒算错几万。
  3. **延期费只在真延期时才扣**：新西兰 12 个月那档先扣 NZD 800 延期费，
     会把 12 个月算低、让两档之间的差失真。
  4. **门槛缺失不能当 0**：当成 0 会让任何本金都「达标」，结论彻底反过来。
  5. 两个国家是**并列备选**，不是先后——所以两条路线都要算出来，不许只留一条。

运行：python tests/test_whv.py
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import config as cfgmod  # noqa: E402
from scripts import whv as whvmod  # noqa: E402
from scripts.blocks import whv_verdict  # noqa: E402

cfg = cfgmod.load()

# 测试基准：2026-12-07 的真实总资产。改这个数要连带改下面钉死的金额。
ASSETS = 29274.96
# 三个门槛（与 fire.py 算出来的当前值一致）
COFFEE = 111627.91
FULL = 400465.12
DEPARTURE = {"low_cny": 54305.0, "high_cny": 108610.0}
TH = {"coffee_cny": COFFEE, "full_cny": FULL}

failures: list[str] = []


def ok(label: str, cond: bool, extra: str = "") -> None:
    if cond:
        print(f"  ok   {label}")
    else:
        print(f"  FAIL {label}" + (f" -- {extra}" if extra else ""))
        failures.append(label)


def rows_of(est: dict, route_key: str, months: int) -> list[dict]:
    route = next(r for r in est["routes"] if r["key"] == route_key)
    block = next(b for b in route["stays"] if b["months"] == months)
    return block["scenarios"]


print("两国税率各按各的规则算")
# 澳洲 WHM：45,000 以内一律 15%，不是累进
ok(
    "澳洲 43,092 全在低档 -> 15% = 6,463.80",
    abs(whvmod._tax_au(43092, cfg["whv"]["tax"]) - 6463.8) < 0.01,
    str(whvmod._tax_au(43092, cfg["whv"]["tax"])),
)
ok(
    "澳洲 73,440 -> 45,000×15% + 28,440×30% = 15,282.00",
    abs(whvmod._tax_au(73440, cfg["whv"]["tax"]) - 15282.0) < 0.01,
    str(whvmod._tax_au(73440, cfg["whv"]["tax"])),
)
# 新西兰三级累进
ok(
    "新西兰 41,400 -> 15,600×10.5% + 25,800×17.5% = 6,153.00",
    abs(whvmod._tax_nz(41400, cfg["nz_whv"]["tax"]) - 6153.0) < 0.01,
    str(whvmod._tax_nz(41400, cfg["nz_whv"]["tax"])),
)
ok(
    "新西兰 60,000 -> 1,638 + 6,632.5 + 1,950 = 10,220.50（跨到第三档）",
    abs(whvmod._tax_nz(60000, cfg["nz_whv"]["tax"]) - 10220.5) < 0.01,
    str(whvmod._tax_nz(60000, cfg["nz_whv"]["tax"])),
)
ok(
    "澳洲低档税率高于新西兰第一档（15% vs 10.5%），两国不能共用一套",
    whvmod._tax_au(10000, cfg["whv"]["tax"]) > whvmod._tax_nz(10000, cfg["nz_whv"]["tax"]),
)

print()
print("一次性成本：延期费只在真延期时才扣")
ok(
    "新西兰 12 个月 = 签证 1,825 + 保险 3,000 + 机票 8,000 = 12,825（不含延期费）",
    abs(whvmod._one_off(cfg["nz_whv"], 12) - 12825.0) < 0.01,
    str(whvmod._one_off(cfg["nz_whv"], 12)),
)
ok(
    "新西兰 15 个月 = 12,825 + 延期 2,920 = 15,745",
    abs(whvmod._one_off(cfg["nz_whv"], 15) - 15745.0) < 0.01,
    str(whvmod._one_off(cfg["nz_whv"], 15)),
)
ok(
    "澳洲三年 = 签证 12,581 + 机票 10,000 + 考试 3,000 = 25,581",
    abs(whvmod._one_off(cfg["whv"], 36) - 25581.0) < 0.01,
    str(whvmod._one_off(cfg["whv"], 36)),
)

print()
print("单档算式：净攒 = 毛 − 税 − 生活×52，回国本金 = 净攒×汇率 − 一次性 + 当前资产")
est = whvmod.estimate(cfg, ASSETS, TH)
au_neutral = next(s for s in rows_of(est, "australia", 36) if s["key"] == "neutral")
_au = cfg["whv"]["income_scenarios"]["neutral"]
_gross = _au["hourly_aud"] * _au["hours_per_week"] * _au["work_weeks"]
_tax = whvmod._tax_au(_gross, cfg["whv"]["tax"])
_living = _au["weekly_living_aud"] * 52
_net = (_gross - _tax - _living) * 3
_expect = _net * cfg["whv"]["fx_aud_cny"] - 25581.0 + ASSETS
ok(
    f"澳洲中性档年毛 = {_gross:,.0f}",
    abs(au_neutral["gross_local"] - _gross) < 0.01,
    str(au_neutral["gross_local"]),
)
ok(
    f"澳洲中性档期净攒（36 个月）= A${_net:,.0f}",
    abs(au_neutral["net_local"] - _net) < 0.01,
    str(au_neutral["net_local"]),
)
ok(
    f"澳洲中性档回国本金 = ¥{_expect:,.2f}",
    abs(au_neutral["total_cny"] - _expect) < 0.01,
    str(au_neutral["total_cny"]),
)

print()
print("结论数字（写死在测试里：改了假设就必须同步文档）")
ok(
    "澳洲三年中性档 = ¥214,050.74 -> 过咖啡师 FIRE",
    abs(au_neutral["total_cny"] - 214050.74) < 0.02 and au_neutral["reaches"] == "coffee",
    f"{au_neutral['total_cny']} / {au_neutral['reaches']}",
)
au_cons = next(s for s in rows_of(est, "australia", 36) if s["key"] == "conservative")
ok(
    "澳洲三年保守档 = ¥138,454.56 -> 已过咖啡师线（玉溪门槛降低）",
    abs(au_cons["total_cny"] - 138454.56) < 0.02 and au_cons["reaches"] == "coffee",
    f"{au_cons['total_cny']} / {au_cons['reaches']}",
)
au_opt = next(s for s in rows_of(est, "australia", 36) if s["key"] == "optimistic")
ok(
    "澳洲三年乐观档 = ¥457,334.82 -> 过完全 FIRE（上限要三件事同时好）",
    abs(au_opt["total_cny"] - 457334.82) < 0.02 and au_opt["reaches"] == "full",
    f"{au_opt['total_cny']} / {au_opt['reaches']}",
)
nz12 = next(s for s in rows_of(est, "newzealand", 12) if s["key"] == "neutral")
nz15 = next(s for s in rows_of(est, "newzealand", 15) if s["key"] == "neutral")
ok(
    "新西兰 12 个月中性档 = ¥63,487.51 -> 不达咖啡师线",
    abs(nz12["total_cny"] - 63487.51) < 0.02 and nz12["reaches"] is None,
    f"{nz12['total_cny']} / {nz12['reaches']}",
)
ok(
    "新西兰 15 个月中性档 = ¥72,326.90 -> 仍不达咖啡师线",
    abs(nz15["total_cny"] - 72326.9) < 0.02 and nz15["reaches"] is None,
    f"{nz15['total_cny']} / {nz15['reaches']}",
)
ok(
    "新西兰最长 15 个月只够出发门槛下沿（够 ¥54,305、不够 ¥108,610）",
    whv_verdict(nz15["total_cny"], TH, DEPARTURE, cfg) == "只够出发门槛下沿",
    whv_verdict(nz15["total_cny"], TH, DEPARTURE, cfg),
)

print()
print("⚠️ 不参与 FIRE 计算：加资产只平移，不改门槛")
est2 = whvmod.estimate(cfg, ASSETS + 10000, TH)
_shifts = []
for route in est["routes"]:
    for block in route["stays"]:
        for s in block["scenarios"]:
            s2 = next(
                x
                for r2 in est2["routes"]
                if r2["key"] == route["key"]
                for b2 in r2["stays"]
                if b2["months"] == block["months"]
                for x in b2["scenarios"]
                if x["key"] == s["key"]
            )
            _shifts.append(round(s2["total_cny"] - s["total_cny"], 2))
ok(
    "资产 +¥10,000 -> 每一档回国本金都正好 +¥10,000（平移，不是放大）",
    all(abs(d - 10000.0) < 0.02 for d in _shifts),
    str(sorted(set(_shifts))),
)
ok(
    "门槛不随资产变化（分子改不了分母）",
    est2["thresholds"] == est["thresholds"],
    f"{est['thresholds']} vs {est2['thresholds']}",
)
ok(
    "门槛就是 fire 的两个值，没有在 whv 里另算一套",
    est["thresholds"]["coffee_cny"] == round(COFFEE, 2)
    and est["thresholds"]["full_cny"] == round(FULL, 2),
    str(est["thresholds"]),
)

print()
print("门槛缺失不能当 0")
est_none = whvmod.estimate(cfg, ASSETS, {"coffee_cny": None, "full_cny": None})
_all_none = all(
    s["reaches"] is None
    for route in est_none["routes"]
    for block in route["stays"]
    for s in block["scenarios"]
)
ok("两条门槛都缺 -> 所有档 reaches 均为 None（不会误判成达标）", _all_none)
est_low = whvmod.estimate(cfg, ASSETS, {"coffee_cny": 1.0, "full_cny": 2.0})
_all_full = all(
    s["reaches"] == "full"
    for route in est_low["routes"]
    for block in route["stays"]
    for s in block["scenarios"]
)
ok("门槛设得极低 -> 全部 full（判定方向没反）", _all_full)

print()
print("两条路线并列：都算出来，不排序、不互斥")
ok(
    "两条路线都在（澳洲 + 新西兰）",
    [r["key"] for r in est["routes"]] == ["australia", "newzealand"],
    str([r["key"] for r in est["routes"]]),
)
ok(
    "澳洲只有 36 个月一档（462 最多三次、每次 12 个月）",
    [b["months"] for b in est["routes"][0]["stays"]] == [36],
    str([b["months"] for b in est["routes"][0]["stays"]]),
)
ok(
    "新西兰有 12 / 15 两档（首签 + 做满季节工延期）",
    [b["months"] for b in est["routes"][1]["stays"]] == [12, 15],
    str([b["months"] for b in est["routes"][1]["stays"]]),
)
ok(
    "澳洲四档情景齐全",
    [s["key"] for s in rows_of(est, "australia", 36)]
    == ["conservative", "neutral", "smooth", "optimistic"],
    str([s["key"] for s in rows_of(est, "australia", 36)]),
)
ok(
    "新西兰只有三档（配置里没有 optimistic 就跳过，不凭空补一档）",
    [s["key"] for s in rows_of(est, "newzealand", 12)]
    == ["conservative", "neutral", "smooth"],
    str([s["key"] for s in rows_of(est, "newzealand", 12)]),
)
ok(
    "每条路线每档停留只标一个基准档（中性）",
    all(
        sum(1 for s in block["scenarios"] if s["is_plan"]) == 1
        for route in est["routes"]
        for block in route["stays"]
    ),
)
ok(
    "plan_rows 覆盖每条路线的每档停留",
    len(est["plan_rows"]) == 3,
    str([(r["route"], r["months"]) for r in est["plan_rows"]]),
)
ok(
    "best 取所有档里最大的那个",
    est["best"]["total_cny"]
    == max(
        s["total_cny"]
        for route in est["routes"]
        for block in route["stays"]
        for s in block["scenarios"]
    ),
    str(est["best"]["total_cny"]),
)

print()
print("super 蒸发单独算，不混进净攒")
ok(
    "澳洲三年蒸发 ¥3.6–7.3 万量级",
    all(
        30000 < s["super_lost_cny"] < 80000
        for s in rows_of(est, "australia", 36)
    ),
    str([s["super_lost_cny"] for s in rows_of(est, "australia", 36)]),
)
ok(
    "super 蒸发不影响回国本金（它是没到手的钱，不是成本）",
    abs(
        au_neutral["total_cny"]
        - (au_neutral["net_cny"] - 25581.0 + ASSETS)
    )
    < 0.02,
    str(au_neutral["total_cny"]),
)
ok(
    "新西兰没有 super 假设 -> 蒸发为 0（不套澳洲规则）",
    all(s["super_lost_cny"] == 0 for s in rows_of(est, "newzealand", 12)),
)

print()
print("配置开关：关掉就整段不显示，不猜默认值")
_cfg_off = {**cfg, "whv": {**cfg["whv"], "enabled": False}, "nz_whv": {**cfg["nz_whv"], "enabled": False}}
ok("两条都关 -> estimate 返回 None", whvmod.estimate(_cfg_off, ASSETS, TH) is None)
_cfg_au_off = {**cfg, "whv": {**cfg["whv"], "enabled": False}}
_est_au_off = whvmod.estimate(_cfg_au_off, ASSETS, TH)
ok(
    "只关澳洲 -> 只剩新西兰（不报错）",
    [r["key"] for r in _est_au_off["routes"]] == ["newzealand"],
    str([r["key"] for r in _est_au_off["routes"]]),
)
_cfg_fx0 = {**cfg, "whv": {**cfg["whv"], "fx_aud_cny": 0}}
_est_fx0 = whvmod.estimate(_cfg_fx0, ASSETS, TH)
ok(
    "汇率为 0 -> 该路线跳过（不按 0 折成 0 元）",
    [r["key"] for r in _est_fx0["routes"]] == ["newzealand"],
    str([r["key"] for r in _est_fx0["routes"]]),
)

print()
print("渲染边界：段内必须自带「不进看板」这句")
from scripts.blocks import _whv_block  # noqa: E402

_block = _whv_block({"whv": est, "departure": DEPARTURE}, cfg)
ok("有数据时出段落", "WHV" in _block)
ok("段落里写明这笔钱不进分子/完成度/外推", "没有进看板" in _block)
ok("段落里写明澳洲要抽签、大概率抽不中", "抽签" in _block and "22%–38%" in _block)
ok("没有 whv 数据时返回空串（旧快照不会崩）", _whv_block({}, cfg) == "")

print()
if failures:
    print(f"失败 {len(failures)} 项：")
    for f in failures:
        print(f"  - {f}")
    sys.exit(1)
print(
    f"全部通过（澳洲三年中性档 ¥{au_neutral['total_cny']:,.2f}，"
    f"新西兰 15 个月 ¥{nz15['total_cny']:,.2f}）"
)
