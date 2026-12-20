"""README 自动区块里的各个小节。

每个函数只负责生成一段 markdown，不关心自己排在第几节；
顺序由 render_block() 决定。
"""

from __future__ import annotations

from .fmt import money


# ---------------------------------------------------------------- README 区块


def _warnings_block(warnings: list[str]) -> str:
    if not warnings:
        return ""
    lines = ["", "> ⚠️ **数据源告警**", ">"]
    lines += [f"> - {w}" for w in warnings]
    return "\n".join(lines) + "\n"


def _freshness(sp500: dict, stablecoin: dict | None = None) -> str:
    """数据新鲜度：持仓与稳定币都不是实时数据。"""
    parts = []
    if sp500.get("latest_nav_date"):
        parts.append(f"**基金净值日**：{sp500['latest_nav_date']}")
    if stablecoin and stablecoin.get("snapshot_date"):
        parts.append(f"**稳定币快照**：{stablecoin['snapshot_date']}（手动报数）")
    return "　|　".join(parts)


def _fulltime_block(data: dict, cfg, key: str = "fulltime", primary: bool = True) -> str:
    """阶段 A 全职情景：只做现金流展示，绝不参与 FIRE 目标。"""
    ft = data.get(key)
    if not ft:
        return ""

    out: list[str] = []
    out.append("<details>")
    prefix = "阶段 A 工作情景" if primary else "阶段 A 备选情景"
    out.append(f"<summary>{prefix} · {ft.get('label') or '全职'}</summary>")
    out.append("")
    out.append(
        f"**{money(ft['hourly_wage'], cfg, decimals=0)}/小时 × "
        f"{ft['hours_per_week']:.0f} 小时/周**，扣交通、餐食与装备后净 "
        f"**{money(ft['net_monthly_cny'], cfg)}/月**。"
        f"月开销 {money(ft.get('stage_a_monthly_expense') or ft['monthly_expense'], cfg)}，"
        f"**盈余 {money(ft['surplus_monthly_cny'], cfg)}**"
        f"（等效时薪 {money(ft['effective_hourly_cny'], cfg, decimals=2)}）。"
    )
    out.append("")

    proj = ft.get("projection")
    if proj and proj.get("eta"):
        out.append(
            f"> 盈余若并入定投（月投 {money(proj['monthly_cny'], cfg)}），"
            f"按基准年化 **{proj['weighted_rate'] * 100:.2f}%** 外推，约 "
            f"**{proj['days_to_target'] / 365:.2f} 年**后达到咖啡师 FIRE 门槛（{proj['eta']}）；"
            f"不做全职则 {data['projection']['days_to_target'] / 365:.2f} 年"
            f"（{data['projection']['eta']}）。"
        )
        out.append(">")
        out.append(
            "> ⚠️ 敏感性测算，不是承诺：假设这份工作从现在就有、盈余全部存下。"
            "全职**不改变** FIRE 目标，只影响「多久到」。"
        )
        if not primary:
            out.append(">")
            out.append("> ⚠️ 备选情景，尚未取代主口径。")
    out.append("")
    out.append("</details>")
    return "\n".join(out)


def _life_plan_block(data: dict, cfg) -> str:
    """FIRE 后月开销明细：让「目标资产」的来历可追溯。"""
    plan = data.get("life_plan")
    if not plan or not plan.get("groups"):
        return ""

    n_items = sum(len(g["items"]) for g in plan["groups"])
    out: list[str] = []

    title = plan.get("headline") or plan.get("profile") or "生活规划"
    out.append("<details>")
    out.append(f"<summary>FIRE 后月开销明细 · {title}</summary>")
    out.append("")
    out.append(f"共 **{n_items} 项**，合计 **{money(plan['monthly_expense'], cfg)}/月**。")
    out.append("")
    out.append("| 分类 | 项目 | 月支出 |")
    out.append("| --- | --- | ---: |")
    for group in plan["groups"]:
        for i, item in enumerate(group["items"]):
            name = group["group"] if i == 0 else ""
            out.append(f"| {name} | {item['label']} | {money(item['monthly'], cfg)} |")
    out.append(f"| **合计** |  | **{money(plan['monthly_expense'], cfg)}** |")
    out.append("")

    labor = plan.get("labor_income")
    if labor:
        out.append(
            f"兼职 {money(labor['hourly_wage'], cfg, decimals=0)}/小时 × 每周 "
            f"{labor['hours_per_week']:.0f} 小时：毛 {money(labor['gross_monthly_cny'], cfg)} − "
            f"交通 {money(labor['transport_cny'], cfg)} − 餐食 {money(labor['meal_cny'], cfg)} − "
            f"装备 {money(labor['gear_cny'], cfg)} = 净 **{money(labor['net_monthly_cny'], cfg)}/月**，"
            f"组合需覆盖 **{money(plan['net_monthly_expense'], cfg)}/月**。"
        )
        out.append("")

    if plan.get("one_off"):
        parts = " + ".join(f"{row['label']} {money(row['amount'], cfg)}" for row in plan["one_off"])
        extra = (
            f"，含一次性支出共 **{money(plan['target_with_one_off'], cfg)}**"
            if plan.get("target_with_one_off")
            else ""
        )
        out.append(
            f"一次性支出（不摊进月开销）：{parts} = **{money(plan['one_off_total'], cfg)}**{extra}。"
        )
        out.append("")

    if plan.get("override"):
        out.append(
            f"> ⚠️ 当前为手工覆盖值（`fire.monthly_expense`），逐项推导值为 "
            f"{money(plan.get('derived_monthly_expense'), cfg)}。"
        )
        out.append("")

    formula = (
        "`FIRE 目标 = (月开销 − 兼职净收入) × 12 ÷ 提取率`"
        if labor
        else "`FIRE 目标 = 月开销 × 12 ÷ 提取率`"
    )
    out.append(
        f"> 月开销 = 各项相加，{formula}。每项依据见 "
        "[config.yaml](config.yaml) 与 [docs/FIRE-LIFE-PLAN.md](docs/FIRE-LIFE-PLAN.md)。"
    )
    out.append("")
    out.append("</details>")
    out.append("")
    return "\n".join(out)


def _stablecoin_block(data: dict, cfg) -> str:
    """手动维护资产明细：稳定币 + 券商理财 + 人民币活钱 + 应急储备，都计入分子。"""
    assets = data.get("assets") or {}
    sc = assets.get("stablecoin")
    broker = assets.get("broker_wealth")
    cash = assets.get("cash_cny")
    emergency = assets.get("emergency_reserve")
    if not sc and not broker and not cash and not emergency:
        return ""

    out: list[str] = []
    out.append("<details>")
    out.append(
        "<summary>手动资产明细 · 稳定币、券商理财、活钱与应急储备（均计入分子）</summary>"
    )
    out.append("")
    if sc:
        out.append("| 币种 | 数量 | 折人民币 |")
        out.append("| --- | ---: | ---: |")
        for row in sc["holdings"]:
            out.append(
                f"| {row['asset']} | {row['amount']:,.2f} | {money(row['value_cny'], cfg)} |"
            )
        out.append(
            f"| **稳定币合计** | **{sc['total_units']:,.2f}** | "
            f"**{money(sc['value_cny'], cfg)}** |"
        )
        out.append("")
        out.append(
            f"按 USD/CNY = {sc['usd_cny']:.4f} 折算（USDT / USDC 按 1:1 锚定美元，未计脱锚与价差；"
            f"快照 {sc.get('snapshot_date') or '—'}）。**汇率变动会真实改变完成度。**"
        )
        out.append("")
    if broker:
        out.append(
            f"{broker['label']}：**{money(broker['value_cny'], cfg)}**"
            f"＝本金 {money(broker['principal_cny'], cfg)}"
            f"＋按约定年化 {broker['annual_rate'] * 100:g}% 计提 "
            f"{money(broker['accrued_cny'], cfg)}"
            f"（持有 {broker['accrued_days']}/{broker['term_days']} 天，"
            f"{broker.get('maturity_date') or '—'} 到期）。"
            "计提只改账面值、不代表已到账；到期自动停计并告警。"
            "⚠️ 不是存款：没有存款保险，信用风险未进模型。"
        )
        out.append("")
    if cash:
        out.append(
            f"人民币活钱（余额宝）：**{money(cash['value_cny'], cfg)}**"
            f"（快照 {cash.get('snapshot_date') or '—'}，手动报数）。"
        )
        out.append("")
    if emergency:
        out.append(
            f"应急储备（支付宝小荷包）：**{money(emergency['value_cny'], cfg)}**"
            f"＝快照 {money(emergency['base_cny'], cfg)}（{emergency.get('snapshot_date') or '—'}）"
            f"＋ ¥{emergency['daily_yield_cny']:g}/天 × {emergency['accrued_days']} 天"
            f"（已累计 {money(emergency['accrued_cny'], cfg)}）。"
            "垫付金，正常不动；取出或收益变动时改 config 快照。"
        )
        out.append("")
    er_cfg = cfg.get("expected_return") or {}
    sc_base = (
        float(sc["effective_rate"])
        if sc and sc.get("effective_rate") is not None
        else float(er_cfg.get("stablecoin") or 0.0)
    ) * 100
    sc_low = (
        float(sc["effective_rate_low"])
        if sc and sc.get("effective_rate_low") is not None
        else float(er_cfg.get("stablecoin_low") or 0.0)
    ) * 100
    sc_high = (
        float(sc["effective_rate_high"])
        if sc and sc.get("effective_rate_high") is not None
        else float(er_cfg.get("stablecoin_high") or 0.0)
    ) * 100
    cash_base = float(er_cfg.get("cash_cny") or 0.0) * 100
    cash_low = float(er_cfg.get("cash_cny_low") or 0.0) * 100
    cash_high = float(er_cfg.get("cash_cny_high") or 0.0) * 100
    bw_rate = float(er_cfg.get("broker_wealth") or 0.0) * 100
    out.append(
        f"> 预期年化：稳定币按分档利率加权 **{sc_base:.2f}%**（每币前 500u 10%、超出约 2%；"
        f"区间 {sc_low:g}–{sc_high:g}%，下沿是活动结束后的假设）；"
        f"券商理财按约定 **{bw_rate:g}%**；活钱按 **{cash_base:g}%**（{cash_low:g}–{cash_high:g}%）。"
        "应急储备不计入加权。"
    )
    out.append(">")
    sp500_day = float((cfg.get("contribution") or {}).get("sp500_cny_per_day") or 0.0)
    if sp500_day > 0:
        dca_txt = f"标普500 每日 ¥{sp500_day:g} 定投从活钱里扣"
    else:
        dca_txt = "标普500 当前无定投"
    out.append(f"> 四笔钱都计入分子；{dca_txt}，属池内划转。活钱余额不定期更新，读数可能略滞后。")
    out.append("")
    out.append("</details>")
    out.append("")
    return "\n".join(out)


def _passive_income_block(data: dict, cfg) -> str:
    """每小时被动收入 = 当前持仓 × 预期年化回报 ÷ 8760（不参与 FIRE 目标）。"""
    pi = data.get("passive_income")
    if not pi or not pi.get("assets"):
        return ""

    rows = pi["assets"]
    shown = [r for r in rows if r["value_cny"] > 0]
    hourly = pi["hourly_cny"]
    rate = pi["weighted_rate"] or 0.0

    out: list[str] = []
    out.append("### 每小时被动收入")
    out.append("")
    out.append("| 资产 | 市值 | 权重 | 预期年化 | 每小时 |")
    out.append("| --- | ---: | ---: | ---: | ---: |")
    for row in shown:
        out.append(
            f"| {row['label']} | {money(row['value_cny'], cfg)} | "
            f"{row['weight'] * 100:.1f}% | {row['rate'] * 100:.2f}% | "
            f"{money(row['hourly_cny'], cfg, decimals=3)} |"
        )
    out.append(
        f"| **合计** | **{money(pi['total_value_cny'], cfg)}** | 100.0% | "
        f"**{rate * 100:.1f}%** | **{money(hourly, cfg, decimals=3)}** |"
    )
    out.append("")
    out.append(
        f"换算：每小时 **{money(hourly, cfg, decimals=2)}** · "
        f"每天 **{money(pi['daily_cny'], cfg)}** · "
        f"每月 **{money(pi['monthly_cny'], cfg)}** · "
        f"每年 **{money(pi['annual_cny'], cfg)}**"
    )
    out.append("")
    if pi.get("coverage") is not None:
        out.append(
            f"> 相当于月开销的 **{pi['coverage'] * 100:.1f}%**"
            f"（月开销 {money(pi['monthly_expense'], cfg)}）。"
            "这是按假设算出来的数，不是承诺；假设见 `config.yaml` 的 `expected_return`，"
            "不影响 FIRE 目标。"
        )
        out.append(">")

    low_desc = "、".join(
        f"{r['label']} {r['rate_low'] * 100:.0f}%" for r in shown if r.get("rate_low") is not None
    )
    high_desc = "、".join(
        f"{r['label']} {r['rate_high'] * 100:.0f}%" for r in shown if r.get("rate_high") is not None
    )
    if pi.get("hourly_low_cny") is not None and pi.get("hourly_high_cny") is not None:
        top = max(shown, key=lambda r: r["weight"]) if shown else None
        if top and top["weight"] >= 0.8:
            why = f"区间主要受权重最大的{top['label']}影响。"
        elif top and top["key"] == "broker_wealth":
            why = "区间宽度主要来自稳定币的活动利率（结束就掉到下限），不是市场波动。"
        elif top and top["key"] == "stablecoin":
            why = "区间宽度主要来自活动利率的存废，不是市场波动。"
        else:
            why = "区间来自各资产回报率假设本身的不确定性。"
        out.append(
            f"> 区间：悲观（{low_desc}）每小时 "
            f"{money(pi['hourly_low_cny'], cfg, decimals=3)}，乐观（{high_desc}）"
            f"{money(pi['hourly_high_cny'], cfg, decimals=3)}。{why}"
        )
        out.append(">")

    out.append(
        f"> 别把 {rate * 100:.1f}% 当成能花的钱：预期回报是「平均能涨多少」，"
        f"提取率是「能安全花多少」。按 {pi['withdrawal_rate'] * 100:.1f}% 提取率，"
        f"同样资产每小时 {money(pi['hourly_at_withdrawal_cny'], cfg, decimals=3)}、"
        f"每月 {money(pi['monthly_at_withdrawal_cny'], cfg)}。差额是给波动留的。"
    )
    out.append("")
    return "\n".join(out)


def whv_verdict(total: float, th: dict, dep: dict | None, cfg) -> str:
    """把「回国本金」翻译成它站在哪条线前。README 与静态页共用。"""
    full = float(th.get("full_cny") or 0.0)
    coffee = float(th.get("coffee_cny") or 0.0)
    if full > 0 and total >= full:
        return "🎯 过完全 FIRE"
    if coffee > 0 and total >= coffee:
        gap = full - total if full > 0 else None
        return (
            f"☕ 过咖啡师 FIRE，差 {money(gap, cfg, decimals=0)} 到完全 FIRE"
            if gap is not None
            else "☕ 过咖啡师 FIRE"
        )
    if dep:
        if total >= float(dep.get("high_cny") or 0.0):
            return "过出发门槛上沿"
        if total >= float(dep.get("low_cny") or 0.0):
            return "只够出发门槛下沿"
    return "连出发门槛都不够"


def _whv_block(data: dict, cfg) -> str:
    """毕业后 WHV 路径：不参与 FIRE 计算，只回答「回国时站在哪条线前」。"""
    whv = data.get("whv")
    if not whv or not whv.get("routes"):
        return ""

    th = whv.get("thresholds") or {}
    dep = data.get("departure")
    plan = whv.get("plan") or {}
    rows = whv.get("plan_rows") or []
    best = whv.get("best") or {}

    out: list[str] = []
    out.append("### 毕业后：WHV 打工度假路径")
    out.append("")
    intent = str(plan.get("intent") or "").strip().rstrip("。")
    not_this = str(plan.get("not_this") or "").strip().rstrip("。")
    if intent:
        line = f"> **毕业后做什么**：{intent}。"
        if not_this:
            line += f"**{not_this}**。"
        out.append(line)
        out.append(">")
    start = plan.get("start") or "毕业后"
    out.append(
        f"> **{start} 起**先试澳大利亚 462（抽签）与新西兰 WHV（抢名额），"
        "先到哪个算哪个；两条都没成 → 毕业即回国，走玉溪路线图。"
    )
    out.append("")

    if rows:
        out.append("| 路线 | 停留 | 回国时本金（中性档） | 对照门槛 |")
        out.append("| --- | ---: | ---: | --- |")
        for r in rows:
            verdict = whv_verdict(r["total_cny"], th, dep, cfg)
            out.append(
                f"| {r['label']} | {r['months']} 个月 | {money(r['total_cny'], cfg)} "
                f"| {verdict} |"
            )
        out.append("")

    by_route: dict[str, list[dict]] = {}
    for r in rows:
        by_route.setdefault(r["route"], []).append(r)
    bullets: list[str] = []
    au_rows = by_route.get("australia") or []
    nz_rows = by_route.get("newzealand") or []
    if au_rows:
        r = max(au_rows, key=lambda x: x["months"])
        verdict = whv_verdict(r["total_cny"], th, dep, cfg)
        bullets.append(
            f"**澳大利亚 462 三年**：中性档回国约 **{money(r['total_cny'], cfg)}**，"
            f"{verdict}——唯一能靠一段积累期把咖啡师 FIRE 一次做完的路线。"
        )
    au_cons = next(
        (
            s
            for route in whv["routes"]
            if route["key"] == "australia"
            for block in route["stays"]
            for s in block["scenarios"]
            if s["key"] == "conservative"
        ),
        None,
    )
    if au_cons:
        verdict = whv_verdict(au_cons["total_cny"], th, dep, cfg)
        bullets.append(
            f"**下沿**：澳洲三年按「{au_cons['label']}」档只有 "
            f"**{money(au_cons['total_cny'], cfg)}**，{verdict}——中性档不是保底。"
        )
    if nz_rows:
        r = max(nz_rows, key=lambda x: x["months"])
        verdict = whv_verdict(r["total_cny"], th, dep, cfg)
        bullets.append(
            f"**新西兰 WHV 最长 {r['months']} 个月**：中性档约 **{money(r['total_cny'], cfg)}**，"
            f"{verdict}——攒的是启动金，不是一整条 FIRE。"
        )
    if best and best.get("route"):
        verdict = whv_verdict(best["total_cny"], th, dep, cfg)
        bullets.append(
            f"**上限**：{best['label']} {best['months']} 个月按「{best['scenario_label']}」档，"
            f"回国约 **{money(best['total_cny'], cfg)}**，{verdict}。参考，不当计划。"
        )
    if bullets:
        out.append("> " + bullets[0])
        for b in bullets[1:]:
            out.append(">")
            out.append("> " + b)
        out.append("")

    detail: list[str] = []
    detail.append("<details>")
    detail.append("<summary>四档情景明细（时薪 × 周工时 × 工作周数 → 净攒 → 回国本金）</summary>")
    detail.append("")
    for route in whv["routes"]:
        symbol = {"australia": "A$", "newzealand": "NZ$"}.get(route["key"], "")
        detail.append(f"**{route['label']}**　汇率 {route['fx']:.4f}（{route.get('fx_as_of') or '—'}）")
        detail.append("")
        detail.append("| 停留 | 档位 | 年毛收入 | 税 | 生活成本 | 期净攒 | 折人民币 | 回国本金 |")
        detail.append("| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |")
        for block in route["stays"]:
            for s in block["scenarios"]:
                mark = "（基准）" if s.get("is_plan") else ""
                detail.append(
                    f"| {block['months']} 个月 | {s['label']}{mark} | "
                    f"{symbol}{s['gross_local']:,.0f} | {symbol}{s['tax_local']:,.0f} | "
                    f"{symbol}{s['living_local']:,.0f} | {symbol}{s['net_local']:,.0f} | "
                    f"{money(s['net_cny'], cfg)} | {money(s['total_cny'], cfg)} |"
                )
        detail.append("")
    lost = [
        s["super_lost_cny"]
        for route in whv["routes"]
        for block in route["stays"]
        for s in block["scenarios"]
        if s.get("super_lost_cny")
    ]
    if lost:
        detail.append(
            f"> super（澳洲强制养老金）三年蒸发约 {money(min(lost), cfg)}–{money(max(lost), cfg)}，"
            "不计入净攒。一次性成本已扣：签证、机票、雅思/体检/材料、强制保险（延期费只在延期时计）。"
        )
        detail.append("")
    detail.append("</details>")
    out.extend(detail)
    out.append("")

    out.append(
        "> ⚠️ **这笔钱没有进看板**：还没挣到，不进分子、完成度与外推。"
        "上面都是估算，四档只给量级。"
    )
    out.append(">")
    out.append(
        "> ⚠️ **澳洲 462 要抽签**：2024 年 34,161 人申请 5,000 名额（14.64%），"
        "2025 年注册 13.9 万（不足 8%），连抽三年累计约 22%–38%——"
        "大概率抽不中，「都没成」才是基线。"
    )
    out.append("")
    return "\n".join(out)


def _wall_chart_block(data: dict, cfg) -> str:
    """《要钱还是要生活》挂图：当前真实收支 + 投资收入三条线（不参与目标计算）。"""
    wc = data.get("wall_chart")
    if not wc or not cfg.display.get("show_wall_chart", True):
        return ""

    sur = wc["monthly_surplus_cny"]
    inv = wc.get("investment_monthly_cny")
    rate = wc.get("expected_rate")
    cross = wc.get("crossover_capital_cny")
    pct = wc.get("crossover_pct")
    inv_txt = money(inv, cfg) if inv is not None else "—"
    rate_txt = f"{rate * 100:.2f}%" if rate else "—"
    cross_txt = money(cross, cfg) if cross else "—"
    pct_txt = f"{pct:.1f}%" if pct is not None else "—"
    pi = data.get("passive_income") or {}
    wd = pi.get("monthly_at_withdrawal_cny")
    wd_rate = pi.get("withdrawal_rate")
    wd_line = ""
    if wd is not None and wd_rate:
        wd_line = (
            f"　⚠️ 按 {wd_rate * 100:.1f}% 提取率，同样资产每月只有 {money(wd, cfg)}。"
        )

    out: list[str] = []
    out.append("### 挂图（当前实际收支）")
    out.append("")
    out.append(
        "> 《要钱还是要生活》第 5 步：月收入、月开销、投资收入三条线，"
        "投资收入追上开销处就是「交叉点」。用**现在真实发生**的收支，不参与任何目标计算。"
    )
    out.append("")
    out.append("![挂图：当前实际收支](reports/wall_chart.svg)")
    out.append("")
    out.append("| 指标 | 数值 |")
    out.append("| --- | ---: |")
    out.append(f"| 💵 月收入（生活费 + 外快） | {money(wc['monthly_income_cny'], cfg)} |")
    out.append(f"| 🧾 月开销 | {money(wc['monthly_expense_cny'], cfg)} |")
    out.append(f"| 📈 月盈余 | {money(sur, cfg)} |")
    out.append(f"| 🌱 投资收入（按预期年化 {rate_txt}） | {inv_txt} |")
    out.append("")
    if wc.get("note"):
        out.append(f"> {wc['note']}")
        out.append(">")
    out.append(
        f"> 交叉点：投资收入要覆盖 {money(wc['monthly_expense_cny'], cfg)}/月，"
        f"按 {rate_txt} 需资产 **{cross_txt}**；当前 {money(wc['current_capital_cny'], cfg)}，"
        f"约 **{pct_txt}**。投资收入线按当前预期年化折算历史资产，是反事实、不是实测收益。"
        f"{wd_line}"
    )
    out.append("")
    return "\n".join(out)
