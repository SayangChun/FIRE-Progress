"""WHV（打工度假签证）路径估算。

回答一个问题：**毕业后去打工度假，回国时手里有多少钱。**

⚠️ 不参与 FIRE 门槛。三个门槛（出发 / 咖啡师 / 完全）仍按回国后的牡丹江口径，
   本模块只把「海外积累期」单独算清楚，输出「回国时的本金」，再拿它去对照门槛。
   这笔钱还没挣到，所以不进 `total_cny`、不进完成度、不进外推。

⚠️ 两个国家是**并列备选**，不是先后：澳洲 462 要抽签（每年 6 月，8%–14.64%），
   新西兰 1000 名额先到先得（每年 7 月初，约 5%–10%）。先到哪个算哪个。

口径（全部来自 config.yaml，代码不硬编码）：

    年毛收入 = 时薪 × 周工时 × 工作周数
    年税后   = 年毛收入 − 所得税（澳洲 WHM：45k 内 15%、超出 30%；新西兰三级累进）
    年净攒   = 年税后 − 周生活成本 × 52
    期净攒   = 年净攒 × 停留月数 ÷ 12
    回国本金 = 期净攒 × 汇率 − 一次性成本（签证/机票/考试/保险）+ 当前资产

⚠️ 不含 super：雇主缴的 11.5% 不在到手工资里，离境经 DASP 只能拿回约 35%，
   蒸发的那部分单独算一行（`super_lost_cny`），不混进净攒——否则会把到手钱算多。

⚠️ 全部是估算，不是承诺：汇率会动、找工有淡旺季、工时受体力与签证限制。
   四档情景的意义是给出量级区间，不是预测。
"""

from __future__ import annotations

# 四档情景的固定顺序：从保守到乐观。config 里缺哪档就跳过哪档。
_SCENARIO_KEYS = ("conservative", "neutral", "smooth", "optimistic")
# 规划基准档：README 与文档里「按中性档」指的就是它。
PLAN_SCENARIO = "neutral"


def _tax_au(gross: float, spec: dict) -> float:
    """澳洲 WHM 税率：45,000 以内 15%，超出部分 30%（超出部分的 6,750 是低档已缴额）。"""
    low = float(spec.get("whm_rate_low") or 0.15)
    threshold = float(spec.get("whm_rate_low_threshold_aud") or 45_000)
    high = float(spec.get("whm_rate_high") or 0.30)
    if gross <= threshold:
        return gross * low
    return threshold * low + (gross - threshold) * high


def _tax_nz(gross: float, spec: dict) -> float:
    """新西兰三级累进：15,600 内 10.5%、到 53,500 为 17.5%、再往上 30%。"""
    tax = 0.0
    prev = 0.0
    for key in ("bracket_1", "bracket_2", "bracket_3"):
        bracket = spec.get(key) or {}
        up = float(bracket.get("up_to_nzd") or 0.0)
        rate = float(bracket.get("rate") or 0.0)
        if up <= prev:
            continue
        tax += max(min(gross, up) - prev, 0.0) * rate
        prev = up
        if gross <= up:
            break
    return tax


def _one_off(spec: dict, months: int) -> float:
    """一次性成本合计（人民币）。

    `extension` 只在真的延长期限时才计入——没延到 15 个月却先扣延期费，
    会把 12 个月那档算低。
    """
    costs = spec.get("one_off_cny") or {}
    first = int((spec.get("visa") or {}).get("first_stay_months") or 0)
    total = sum(float(v or 0) for k, v in costs.items() if k != "extension")
    if first and months > first:
        total += float(costs.get("extension") or 0)
    return total


def _scenarios(
    spec: dict,
    *,
    months: int,
    fx: float,
    assets_cny: float,
    one_off_cny: float,
    unit: str,
    tax_spec: dict,
    tax_fn,
    thresholds: dict,
) -> list[dict]:
    rows: list[dict] = []
    income = spec.get("income_scenarios") or {}
    super_spec = spec.get("super") or {}
    employer_rate = float(super_spec.get("employer_rate") or 0.0)
    withhold = float(super_spec.get("dasp_withhold_rate") or 0.0)
    years = months / 12.0

    for key in _SCENARIO_KEYS:
        item = income.get(key)
        if not item:
            continue
        hourly = float(item.get(f"hourly_{unit}") or 0.0)
        hours = float(item.get("hours_per_week") or 0.0)
        weeks = float(item.get("work_weeks") or 0.0)
        living_weekly = float(item.get(f"weekly_living_{unit}") or 0.0)

        gross = hourly * hours * weeks
        tax = tax_fn(gross, tax_spec)
        living = living_weekly * 52
        annual_net = gross - tax - living
        net_local = annual_net * years
        net_cny = net_local * fx
        total_cny = net_cny - one_off_cny + assets_cny

        # super 蒸发：雇主缴的部分不在到手工资里，离境只能拿回约 35%
        super_lost = gross * years * employer_rate * withhold * fx

        # 门槛缺失时不能当成 0——那会让任何本金都「达标」，把结论彻底反过来。
        # 缺哪条就跳过哪条，两条都缺则 reaches 为 None（渲染层据此只说金额）。
        full = float(thresholds.get("full_cny") or 0.0)
        coffee = float(thresholds.get("coffee_cny") or 0.0)
        if full > 0 and total_cny >= full:
            reaches = "full"
        elif coffee > 0 and total_cny >= coffee:
            reaches = "coffee"
        else:
            reaches = None

        rows.append(
            {
                "key": key,
                "label": str(item.get("label") or key),
                "hourly": hourly,
                "hours_per_week": hours,
                "work_weeks": weeks,
                "gross_local": round(gross, 2),
                "tax_local": round(tax, 2),
                "living_local": round(living, 2),
                "annual_net_local": round(annual_net, 2),
                "net_local": round(net_local, 2),
                "net_cny": round(net_cny, 2),
                "total_cny": round(total_cny, 2),
                "super_lost_cny": round(super_lost, 2),
                "reaches": reaches,
                "is_plan": key == PLAN_SCENARIO,
            }
        )
    return rows


def _route(
    spec: dict,
    *,
    key: str,
    label: str,
    stays: list[int],
    fx_key: str,
    unit: str,
    tax_fn,
    assets_cny: float,
    thresholds: dict,
) -> dict | None:
    fx = float(spec.get(fx_key) or 0.0)
    if not spec.get("enabled", False) or fx <= 0:
        return None

    tax_spec = spec.get("tax") or {}
    blocks = []
    for months in stays:
        one_off = _one_off(spec, months)
        blocks.append(
            {
                "months": months,
                "one_off_cny": round(one_off, 2),
                "scenarios": _scenarios(
                    spec,
                    months=months,
                    fx=fx,
                    assets_cny=assets_cny,
                    one_off_cny=one_off,
                    unit=unit,
                    tax_spec=tax_spec,
                    tax_fn=tax_fn,
                    thresholds=thresholds,
                ),
            }
        )
    return {
        "key": key,
        "label": label,
        "fx": fx,
        "fx_as_of": spec.get("fx_as_of"),
        "fx_key": fx_key,
        "stays": blocks,
    }


def estimate(cfg, assets_cny: float, thresholds: dict) -> dict | None:
    """算两条 WHV 路线回国时的本金，并对照两个不工作门槛。

    `thresholds` 由调用方传入（`fire.target_cny` 与 `full_fire_target_cny`），
    避免本模块反向依赖 fire.py——门槛的口径只在一个地方定义。

    两条路线都没启用时返回 None，渲染层据此整段不显示（不猜默认值）。
    """
    routes = []
    au = _route(
        cfg.get("whv") or {},
        key="australia",
        label="澳大利亚 462（抽签）",
        stays=[36],
        fx_key="fx_aud_cny",
        unit="aud",
        tax_fn=_tax_au,
        assets_cny=assets_cny,
        thresholds=thresholds,
    )
    if au:
        routes.append(au)

    nz_spec = cfg.get("nz_whv") or {}
    nz_visa = nz_spec.get("visa") or {}
    nz_stays = sorted(
        {
            int(nz_visa.get("first_stay_months") or 12),
            int(nz_visa.get("can_extend_to_months") or 12),
        }
    )
    nz = _route(
        nz_spec,
        key="newzealand",
        label="新西兰 WHV（抢名额）",
        stays=nz_stays,
        fx_key="fx_nzd_cny",
        unit="nzd",
        tax_fn=_tax_nz,
        assets_cny=assets_cny,
        thresholds=thresholds,
    )
    if nz:
        routes.append(nz)

    if not routes:
        return None

    # 规划基准：每条路线取「中性档」那一行，用来回答「大概率落在哪」。
    plan_rows = []
    for route in routes:
        for block in route["stays"]:
            row = next((r for r in block["scenarios"] if r["key"] == PLAN_SCENARIO), None)
            if row:
                plan_rows.append(
                    {
                        "route": route["key"],
                        "label": route["label"],
                        "months": block["months"],
                        "total_cny": row["total_cny"],
                        "reaches": row["reaches"],
                    }
                )

    # 最好的一档：用来回答「上限在哪」。
    best = None
    for route in routes:
        for block in route["stays"]:
            for row in block["scenarios"]:
                if best is None or row["total_cny"] > best["total_cny"]:
                    best = {
                        "route": route["key"],
                        "label": route["label"],
                        "months": block["months"],
                        "scenario": row["key"],
                        "scenario_label": row["label"],
                        "total_cny": row["total_cny"],
                        "reaches": row["reaches"],
                    }

    return {
        "assets_cny": round(assets_cny, 2),
        "thresholds": {
            "coffee_cny": round(float(thresholds.get("coffee_cny") or 0.0), 2),
            "full_cny": round(float(thresholds.get("full_cny") or 0.0), 2),
        },
        "plan": cfg.get("post_graduation") or {},
        "plan_scenario": PLAN_SCENARIO,
        "routes": routes,
        "plan_rows": plan_rows,
        "best": best,
    }
