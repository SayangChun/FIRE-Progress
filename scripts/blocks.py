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
    """数据新鲜度：明确告诉读者「持仓和稳定币都不是实时数据」。

    稳定币改由下面的「稳定币明细」自己标快照日期。
    """
    parts = []
    if sp500.get("latest_nav_date"):
        parts.append(f"**基金净值日**：{sp500['latest_nav_date']}")
    if stablecoin and stablecoin.get("snapshot_date"):
        parts.append(f"**稳定币快照**：{stablecoin['snapshot_date']}（手动报数）")
    return "　|　".join(parts)


def _fulltime_block(data: dict, cfg, key: str = "fulltime", primary: bool = True) -> str:
    """全职情景：阶段 A 的现金流。

    ⚠️ 这一节不参与 FIRE 目标。全职净收入大于月开销，代进
    (月开销 − 净收入) × 12 ÷ 提取率 会得到负数——负数不是「超额完成」，
    是那个公式在这里没有答案。所以只展示：净收入、月盈余、达标会提前多久。

    变体不存在时返回空串，调用方跳过。
    """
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
        f"{ft['hours_per_week']:.0f} 小时/周 = 毛收入 {money(ft['gross_monthly_cny'], cfg)}/月**，"
        f"扣交通 {money(ft['transport_cny'], cfg)}、餐食 {money(ft['meal_cny'], cfg)}、"
        f"装备 {money(ft['gear_cny'], cfg)}，净 **{money(ft['net_monthly_cny'], cfg)}/月**。"
        f"月开销 {money(ft.get('stage_a_monthly_expense') or ft['monthly_expense'], cfg)}，"
        f"**盈余 {money(ft['surplus_monthly_cny'], cfg)}**"
        f"（等效时薪 {money(ft['effective_hourly_cny'], cfg, decimals=2)}，"
        f"每月占用 {ft['occupied_hours_per_month']:.0f} 小时）。"
    )
    out.append("")

    proj = ft.get("projection")
    if proj and proj.get("eta"):
        out.append(
            f"> 盈余若从现在起并入定投（月投 {money(proj['monthly_cny'], cfg)}），"
            f"按基准年化 **{proj['weighted_rate'] * 100:.2f}%** 外推，约 "
            f"**{proj['days_to_target'] / 365:.2f} 年**后达到咖啡师 FIRE 门槛（{proj['eta']}）；"
            f"不做全职则 {data['projection']['days_to_target'] / 365:.2f} 年"
            f"（{data['projection']['eta']}）。"
        )
        out.append(">")
        out.append(
            "> ⚠️ 敏感性测算，不是承诺：假设这份工作今天就有、盈余全部存下"
            "（实际要到 2029-06 毕业才可能开始）。全职**不改变** FIRE 目标，只影响「多久到」。"
        )
        if not primary:
            out.append(">")
            out.append("> ⚠️ 这是备选情景，尚未取代主口径；工资取轻松岗的保守占位，按实际岗位改。")
    out.append("")
    out.append("</details>")
    return "\n".join(out)


def _life_plan_block(data: dict, cfg) -> str:
    """FIRE 后月开销明细：让「目标资产」的来历可追溯。

    一张表列完 17 项，分类只在每类第一行出现，不再分四张小表——
    同样的信息，行数少一半。
    金额不做隐私遮蔽：这是未来生活预算，不是持仓金额。
    """
    plan = data.get("life_plan")
    if not plan or not plan.get("groups"):
        return ""

    total = plan["monthly_expense"] or 1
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
        "> 只扣上班多出来的开销：餐食算的是「在外面吃比在家做贵多少」，"
        "家里那顿已经算在食品里，全额扣等于把生活费算两遍。"
    )
    out.append(">")
    out.append(
        f"> 月开销 = 各项相加，{formula}。每项依据见 "
        "[config.yaml](config.yaml) 与 [docs/FIRE-LIFE-PLAN.md](docs/FIRE-LIFE-PLAN.md)。"
    )
    out.append("")
    out.append("</details>")
    out.append("")
    return "\n".join(out)


def _stablecoin_block(data: dict, cfg) -> str:
    """手动维护资产明细：稳定币（USD 计价）+ 券商理财 + 人民币活钱 + 应急储备，都计入分子。

    边界必须跟着数字一起出现：
      1. 稳定币以美元计价，按实时汇率折人民币——汇率波动会真实改变完成度；
      2. 活动年化不是长期保证收益，基准按分档利率与当前持仓加权算出，
         下沿是活动结束后的保守假设；
      3. 券商理财按约定年化逐日计提，**计提不等于到账**，且不是存款、没有存款保险；
      4. 四项都由本人手动报数，不是实时余额；应急储备与券商理财按日推算。
    """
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
        "<summary>手动维护资产明细 · 稳定币、券商理财、活钱与应急储备（均计入分子）</summary>"
    )
    out.append("")
    if sc:
        out.append("| 币种 | 数量 | 折人民币 |")
        out.append("| --- | ---: | ---: |")
        for row in sc["holdings"]:
            # 数量保留 2 位小数：手动报数可能带零头（如 503.42 / 502.07），
            # 取整到个位会把「502.07 显示成 502」，账面就不是实际持仓了。
            out.append(
                f"| {row['asset']} | {row['amount']:,.2f} | {money(row['value_cny'], cfg)} |"
            )
        out.append(
            f"| **稳定币合计** | **{sc['total_units']:,.2f}** | "
            f"**{money(sc['value_cny'], cfg)}** |"
        )
        out.append("")
        out.append(
            f"按 USD/CNY = {sc['usd_cny']:.4f} 折算（USDT / USDC 按 1:1 锚定美元，"
            f"未计脱锚与买卖价差；快照 {sc.get('snapshot_date') or '—'}，手动报数）。"
            "**汇率变动会真实改变完成度**，这是它和其他资产最大的不同。"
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
        )
        out.append("")
        out.append(
            "> 券商理财按日计提利息，比「到期才跳一笔」更接近事实；但**计提只改账面值、"
            "不代表已到账**，提前赎回可能拿不到全部利息。到期后计提自动停止并触发告警。"
            "⚠️ 它不是存款：没有存款保险，兑付取决于发行方，信用风险没有进模型。"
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
        )
        out.append("")
        out.append(
            "> 应急储备是垫付用的底钱，正常情况下不动；它原本混在人民币活钱里，"
            "2026-12-03 起单列。余额按每日 ¥0.2 自动推算，所以不用每天改；"
            "取出或小荷包收益变动时须改 config 的快照。"
        )
        out.append("")
    er_cfg = cfg.get("expected_return") or {}
    # 稳定币的基准年化由分档利率按当前持仓加权算出（见 fire._blended_yield），
    # 配置里的值只是没配档位时的兜底——所以优先读 data 里的实际值。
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
        f"> 稳定币放在交易所活期理财，按分档利率**按当前持仓加权**算，"
        f"实际年化 **{sc_base:.2f}%**，区间 {sc_low:g}–{sc_high:g}%："
        "每个币种前 500u 走 10% 固定年化、超出部分约 2%，"
        f"所以持仓一旦跨过 500u/币，混合年化会往下走；"
        f"下沿 {sc_low:g}% 是活动结束后的保守假设。"
        f"券商理财按约定年化 **{bw_rate:g}%** 计提（合同条款，不是市场假设）。"
        f"人民币活钱按 **{cash_base:g}%** 保守取值（区间 {cash_low:g}–{cash_high:g}%）。"
    )
    out.append(">")
    out.append(
        "> 四笔钱都**计入分子**：已进上面的资产构成表、三个门槛、完成度与达成年限外推。"
        "稳定币、券商理财与活钱还参与「每小时被动收入」的加权年化；应急储备不参与——"
        "它是垫付金，不按投资收益率假设去推算收益，只按每天 ¥0.2 的实际利息增长。"
        "它们可随时变现（券商理财须等到期），用于在标普500 显著回撤时场内加仓或"
        "场外申购额度放开时大额申购；真买入标普500 时只是分子内部换形式，进度不会因此跳升。"
    )
    out.append(">")
    sp500_day = float((cfg.get("contribution") or {}).get("sp500_cny_per_day") or 0.0)
    if sp500_day > 0:
        dca_txt = f"标普500 每日 ¥{sp500_day:g} 定投从人民币活钱里扣"
    else:
        dca_txt = "标普500 当前无定投，定投额见 `contribution`"
    out.append(
        f"> {dca_txt}，属分子内部划转；"
        "活钱余额由本人不定期更新，所以短期看板读数会略滞后于实际扣款。"
    )
    notes = [
        sc.get("note") if sc else None,
        broker.get("note") if broker else None,
        cash.get("note") if cash else None,
    ]
    for n in notes:
        if n:
            out.append(">")
            out.append(f"> {n}")
    out.append("")
    out.append("</details>")
    out.append("")
    return "\n".join(out)


def _passive_income_block(data: dict, cfg) -> str:
    """每小时被动收入 = 当前持仓 × 预期年化回报 ÷ 8760。

    这一节的重点不是那个数字，而是它的边界，两句话必须跟着数字一起出现：
      1. 它是**假设**推出来的——换一组假设，加权年化会明显变化；
      2. 它和提取率**不是一回事**——预期回报是「平均能涨多少」，
         提取率是「能安全花多少」，把前者当后者用会在第一个熊市击穿本金。
    否则读者只会记住那个偏大的数。
    """
    pi = data.get("passive_income")
    if not pi or not pi.get("assets"):
        return ""

    rows = pi["assets"]
    # 清仓后主界面不列出零市值资产：口径不变（JSON 里仍保留该块），只是不展示。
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
            f"> 按当前持仓，这笔被动收入相当于月开销的 **{pi['coverage'] * 100:.1f}%**"
            f"（月开销 {money(pi['monthly_expense'], cfg)}）。"
        )
        out.append(">")

    out.append(
        "> 这是按假设算出来的数，不是承诺。"
        f"加权年化 {rate * 100:.1f}% 由各资产按市值加权得到，假设写在 "
        "`config.yaml` 的 `expected_return` 段，改它不影响 FIRE 目标。"
    )
    out.append(">")

    low_desc = "、".join(
        f"{r['label']} {r['rate_low'] * 100:.0f}%" for r in shown if r.get("rate_low") is not None
    )
    high_desc = "、".join(
        f"{r['label']} {r['rate_high'] * 100:.0f}%" for r in shown if r.get("rate_high") is not None
    )
    if pi.get("hourly_low_cny") is not None and pi.get("hourly_high_cny") is not None:
        # 权重要现算，不能写死——仓位结构一变，这句解释就跟着错。
        top = max(shown, key=lambda r: r["weight"]) if shown else None
        if top and top["weight"] >= 0.8:
            why = (
                f"因为 **{top['weight'] * 100:.0f}% 的仓位压在{top['label']}上**，"
                "这个数字的软肋是权重，不是回报率。"
            )
        elif top and top["key"] == "broker_wealth":
            sc_row = next((r for r in shown if r["key"] == "stablecoin"), None)
            sc_txt = (
                f"稳定币那 {sc_row['weight'] * 100:.0f}% 的活动利率（{sc_row['rate'] * 100:.2f}%）"
                f"一旦结束就掉到 {sc_row['rate_low'] * 100:g}%"
                if sc_row and sc_row.get("rate_low") is not None
                else "稳定币那部分的活动利率一旦结束就会掉下来"
            )
            why = (
                f"因为 **{top['weight'] * 100:.0f}% 的仓位压在{top['label']}上**，"
                f"它的 {top['rate'] * 100:g}% 是合同条款、三档同值，本身不会摆；"
                f"区间宽度主要来自{sc_txt}——那不是市场波动，是活动存废。"
            )
        elif top and top["key"] == "stablecoin":
            er_cfg = cfg.get("expected_return") or {}
            sc_base = float(er_cfg.get("stablecoin") or 0.0) * 100
            sc_low = float(er_cfg.get("stablecoin_low") or 0.0) * 100
            sc_high = float(er_cfg.get("stablecoin_high") or 0.0) * 100
            why = (
                f"因为 **{sc_base:g}% 是交易所限额活动的活期理财利率**，只覆盖限额内部分："
                f"悲观档把它换成活动结束后按 {sc_low:g}% 的保守假设，"
                f"乐观档仍按 {sc_high:g}% 封顶。区间宽度主要来自活动利率的存废，不是市场波动。"
            )
        else:
            why = (
                "因为各资产的回报率假设本身就宽：权益类没有可锚定的现金流，"
                "长期回报率只能给一个区间，不是能算出来的数。"
            )
        out.append(
            f"> 区间来自各资产自己的假设：悲观（{low_desc}）每小时 "
            f"{money(pi['hourly_low_cny'], cfg, decimals=3)}，乐观（{high_desc}）"
            f"{money(pi['hourly_high_cny'], cfg, decimals=3)}。{why}"
        )
        out.append(">")

    out.append(
        f"> 也别把 {rate * 100:.1f}% 当成能花的钱。预期回报是「平均能涨多少」，"
        f"提取率是「能安全花多少」：按 {pi['withdrawal_rate'] * 100:.1f}% 提取率算，"
        f"同样这笔资产每小时 {money(pi['hourly_at_withdrawal_cny'], cfg, decimals=3)}、"
        f"每月 {money(pi['monthly_at_withdrawal_cny'], cfg)}。"
    )
    out.append(">")
    out.append(
        "> 差额是给波动留的：平均回报为正，但路径上先腰斩一次，"
        "按平均回报安排支出就会在中途卖掉筹码。权益类单年大幅回撤并不罕见，两个数要一起看。"
    )
    out.append("")
    return "\n".join(out)


def whv_verdict(total: float, th: dict, dep: dict | None, cfg) -> str:
    """把「回国本金」翻译成它站在哪条线前。

    README 与静态页共用同一个判定，避免两处对同一个数给出不同结论。
    """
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
    """毕业后 WHV 路径：海外积累期能攒多少，回国时够不够门槛。

    ⚠️ 这一节**不参与 FIRE 计算**：那笔钱还没挣到，不进分子、不进完成度、
       不进外推。它只回答「毕业后这几年值不值」和「回国时站在哪条线前」。

    两个国家是**并列备选**，不是先后——所以表里并列摆着，不排先后顺序。
    """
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

    # 结论按路线分组说，避免把两条路线混成一个数字。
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
            f"{verdict}——"
            "这是唯一能靠一段积累期把咖啡师 FIRE 一次做完的路线。"
        )
    # 下沿单独说一句：只讲中性档会让读者把它当保底，最差那一档才是「能不能接受」的分界。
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
            f"**{money(au_cons['total_cny'], cfg)}**，{verdict}——"
            "农场计件遇上淡季就是这个量级，中性档不是保底。"
        )
    if nz_rows:
        r = max(nz_rows, key=lambda x: x["months"])
        verdict = whv_verdict(r["total_cny"], th, dep, cfg)
        bullets.append(
            f"**新西兰 WHV 最长 {r['months']} 个月**：中性档约 **{money(r['total_cny'], cfg)}**，"
            f"{verdict}——"
            "它攒的是一笔启动金，不是一整条 FIRE；回国后仍要靠工作接上。"
        )
    if best and best.get("route"):
        verdict = whv_verdict(best["total_cny"], th, dep, cfg)
        bullets.append(
            f"**上限**：{best['label']} {best['months']} 个月按「{best['scenario_label']}」档，"
            f"回国约 **{money(best['total_cny'], cfg)}**，{verdict}。"
            "那要同时满足时薪、工时、周数都往好里走，当参考、不当计划。"
        )
    if bullets:
        out.append("> " + bullets[0])
        for b in bullets[1:]:
            out.append(">")
            out.append("> " + b)
        out.append("")

    # 四档明细折叠：数字要可追溯，但不占版面。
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
            f"> super（澳洲雇主强制养老金）三年蒸发约 "
            f"{money(min(lost), cfg)}–{money(max(lost), cfg)}："
            "雇主缴的 11.5% 不在到手工资里，离境经 DASP 只能拿回约 35%。"
            "这笔钱不算进上面的净攒，否则会把到手钱算多。"
        )
        detail.append(">")
    detail.append(
        "> 一次性成本已扣：签证、往返机票、雅思/体检/材料、强制保险，"
        "延期费只在真的延到 15 个月时才计。不含 super。"
    )
    detail.append("")
    detail.append("</details>")
    out.extend(detail)
    out.append("")

    out.append(
        "> ⚠️ **这笔钱没有进看板。** 它是「毕业后可能挣到」的钱，还没挣到，"
        "所以不进分子、不进完成度、不进外推——看板上的完成度仍然只算现在手里的资产。"
        "上面所有数字都是估算：汇率会动、找工有淡旺季、工时受体力与签证限制，"
        "四档的意义是给出量级，不是预测。"
    )
    out.append(">")
    out.append(
        "> ⚠️ **澳洲 462 要抽签**：2024 年 34,161 人申请 5,000 名额（14.64%），"
        "2025 年注册 13.9 万（不足 8%），连抽三年累计约 22%–38%——"
        "大概率抽不中，所以「都没成」那条分支才是基线，不是意外。"
    )
    out.append("")
    return "\n".join(out)


def _wall_chart_block(data: dict, cfg) -> str:
    """《要钱还是要生活》挂图：当前真实收支 + 投资收入三条线。

    ⚠️ 与 FIRE 口径隔离：数字来自 current_situation（现在），
    不是 life_plan（FIRE 后的设想）。不参与任何目标计算。
    """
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
            "　⚠️ 预期年化是「平均能涨多少」，不是「能安全花多少」："
            f"按 {wd_rate * 100:.1f}% 提取率，同样资产每月只有 {money(wd, cfg)}。"
        )

    out: list[str] = []
    out.append("### 挂图（当前实际收支）")
    out.append("")
    out.append(
        "> 《要钱还是要生活》第 5 步：把钱画在墙上——月收入、月开销、投资收入三条线，"
        "投资收入追上开销的地方就是「交叉点」。这里用**现在真实发生**的收支，"
        "不是上面 FIRE 后的设想生活；这一节不参与任何目标计算。"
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
        f"约 **{pct_txt}**。图中收入/开销是当前值画成水平线；"
        "投资收入线由历史资产按当前预期年化折算，是反事实、不是历史实测收益。"
        f"{wd_line}"
    )
    out.append("")
    return "\n".join(out)
