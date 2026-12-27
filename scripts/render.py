"""README 组装：把各小节拼成自动区块，再替换进手写 README。

图表在 charts.py，小节文案在 blocks.py，这里只负责顺序和拼接。
"""

from __future__ import annotations

from datetime import date as _date

from .blocks import (
    _freshness,
    _fulltime_block,
    _life_plan_block,
    _passive_income_block,
    _stablecoin_block,
    _warnings_block,
    _wall_chart_block,
    _whv_block,
)
from .charts import (
    asset_breaks,
    assets_curve_svg,
    curve_svg,
    dual_progress_svg,
    progress_svg,
    wall_chart_svg,
)
from .fmt import money

START_MARK = "<!-- FIRE:START -->"
END_MARK = "<!-- FIRE:END -->"


def _horizon(days) -> str:
    """把天数说成人话。None 表示算不出来。"""
    if days is None:
        return "—"
    if days < 365:
        return f"约 {days} 天"
    if days < 3650:
        return f"约 {days / 365:.1f} 年"
    return "超过 10 年"


def render_block(data: dict, cfg, history: list[dict]) -> str:
    fire = data["fire"]
    assets = data["assets"]
    sp500 = assets["sp500"]
    ndx100 = assets.get("ndx100") or {}
    pct = assets["progress_pct"]
    masked = cfg.privacy.get("mode") == "masked"

    out: list[str] = []
    out.append(START_MARK)
    out.append("")

    out.append(f"**更新时间**：{data['as_of'].replace('T', ' ')}")
    out.append("")
    freshness = _freshness(sp500, assets.get("stablecoin"))
    if freshness:
        out.append(freshness)
        out.append("")

    # 进度曲线放在最上方（元信息之后、完成度条之前）：
    # 它同时回答「现在到哪了」和「是怎么走到这里的」，右端还标着当前百分比，
    # 是这一页信息量最大的一张图，值得第一眼就看到。
    # 完成度条只回答「现在到哪了」，退到它后面当补充。
    if cfg.display.get("show_curve") and history:
        out.append("### 进度曲线")
        out.append("")
        out.append("![FIRE 进度曲线](reports/curve.svg)")
        out.append("")
        out.append(
            "> 三条线分别回答：**能不能走**（出发门槛，主进度 = 医疗应急 + 空窗期月开销）、"
            "**能不能只做兼职**（咖啡师 FIRE）、**能不能完全不工作**（完全 FIRE）。"
            "每个点按 `data/history.json` 原值连线，不回填；竖虚线是目标变化日，台阶来自分母。"
        )
        out.append(">")
        out.append(
            "> ⚠️ 出发门槛不含行情；早期记录缺字段时按当前门槛折算，是反事实，不是历史实测。"
        )
        cap_note = str(cfg.display.get("capital_change_note") or "").strip()
        if cap_note:
            out.append(">")
            out.append(f"> ⚠️ {cap_note}")
        out.append("")

    if cfg.display.get("show_assets_curve", True) and history:
        rows = sorted(
            (r for r in history if r.get("total_cny") is not None),
            key=lambda r: r.get("date") or "",
        )
        out.append("### 资产走势")
        out.append("")
        out.append("![资产走势（账面值）](reports/assets.svg)")
        out.append("")
        origin_date = str(cfg.display.get("assets_curve_origin_date") or "").strip()
        origin_cny = cfg.display.get("assets_curve_origin_cny")
        has_origin = bool(origin_date) and origin_cny is not None
        anchors = [
            a
            for a in (cfg.display.get("assets_curve_anchors") or [])
            if isinstance(a, dict) and a.get("date") and a.get("cny") is not None
        ]
        if len(rows) >= 2:
            last_txt = money(rows[-1]["total_cny"], cfg, decimals=0)
            mid_txt = f"，中间 {anchors[0]['date']} 有一笔孤立记录" if anchors else ""
            if has_origin:
                out.append(
                    f"> 画的是**账面值本身**（上一张画的是资产 ÷ 门槛）。"
                    f"起点 {origin_date}（无记录）{mid_txt}，逐日实测从 "
                    f"{money(rows[0]['total_cny'], cfg, decimals=0)}（{rows[0]['date']}）"
                    f"到 {last_txt}（{rows[-1]['date']}）。"
                )
            else:
                out.append(
                    f"> 画的是**账面值本身**（上一张画的是资产 ÷ 门槛）："
                    f"从 {money(rows[0]['total_cny'], cfg, decimals=0)}（{rows[0]['date']}）"
                    f"到 {last_txt}（{rows[-1]['date']}）。"
                )
            out.append(">")
        if has_origin and rows:
            gap_days = (
                _date.fromisoformat(rows[0]["date"])
                - _date.fromisoformat(origin_date)
            ).days
            out.append(
                f"> ⚠️ {origin_date} 到 {rows[0]['date']} 之间没有逐日记账（{gap_days} 天），"
                f"起点按 {money(origin_cny, cfg, decimals=0)} 起算是**假设**：虚线、不填面积。"
                "横轴按真实时间长度画，那一段占了大半宽度，细节看上面的进度曲线。"
            )
            out.append(">")
        if anchors:
            parts = "、".join(
                f"{a['date']} {money(a['cny'], cfg, decimals=0)}" for a in anchors
            )
            out.append(
                f"> 📌 孤立记录：{parts}——确有其事，但前后没有逐日数据，图上画成空心圆。"
            )
            out.append(">")
        jumps = asset_breaks(history, cfg)
        jump_txt = "（" + "、".join(f"{d} {lb}" for d, lb in jumps) + "）" if jumps else ""
        out.append(
            "> ⚠️ 它**不是收益率曲线**：账面值上升混合了入金、口径扩大与行情，首尾不能相减算收益。"
            f"竖虚线是口径扩大或手动报数上调的日子{jump_txt}，台阶不是赚来的。"
        )
        out.append(">")
        if has_origin:
            out.append("> ⚠️ 纵轴从 0 起，纵向细节看上面的进度曲线。")
        else:
            out.append("> ⚠️ 纵轴不从 0 起（按数据范围自适应），读刻度别读斜率。")
        site_url = str(cfg.display.get("site_url") or "").strip()
        if site_url:
            out.append(">")
            out.append(
                f"> 🔍 每日走势见[网页版]({site_url})：日/周/月/年 K 线（红涨绿跌 + MA5/10/20/30），"
                "可缩放、拖拽，横纵坐标轴可拖动调整单位长度，十字光标看开高低收、涨跌与变动额；"
                "2025-06-09 起无记录段为虚构模拟（起点 ¥0，2025-09 起每月 1 号存约 ¥1,017，"
                "余额年化 4.3% 复利），图上用斜纹蜡烛与底色带单独标注。"
            )
        out.append("")

    if cfg.display.get("show_progress_bar", True):
        if data.get("goals"):
            out.append("![三级门槛进度](reports/progress.svg)")
        elif data.get("departure"):
            out.append("![双线进度](reports/progress.svg)")
        else:
            out.append("![FIRE 完成度](reports/progress.svg)")
            out.append("")
            out.append(
                "> 完成度 = 当前资产 ÷ FIRE 目标。资产随行情走，目标随口径走；"
                "月开销、提取率或兼职收入改一项，百分比就会变，未必是资产涨跌。"
            )
        out.append("")

    out.append("| 指标 | 数值 |")
    out.append("| --- | ---: |")
    dep = data.get("departure")
    goals = (data.get("goals") or {}).get("items") or []
    if goals:
        # 三级门槛并列（2026-11-05）：出发门槛 / 咖啡师 FIRE / 完全 FIRE。
        # 主进度那一行加 ★ 标记，由 display.primary_progress 决定，改配置即换。
        icon = {"departure": "🚪", "coffee_fire": "☕", "full_fire": "🎯"}
        for g in goals:
            name = g["label"] + ("（★ 主进度）" if g.get("is_primary") else "")
            out.append(
                f"| {icon.get(g['key'], '🎯')} {name} · {g['subtitle']} | "
                f"{money(g['target_cny'], cfg)} |"
            )
        if dep:
            out.append(
                f"| 🚪 出发门槛上沿（更保守） | {money(dep['high_cny'], cfg)} |"
            )
        out.append(f"| 💰 当前资产 | {money(assets['total_cny'], cfg)} |")
        for g in goals:
            name = g["label"] + "完成度" + ("（★ 主进度）" if g.get("is_primary") else "")
            out.append(f"| 📈 {name} | **{g['progress_pct']:.3f}%** |")
    else:
        # 旧快照没有 goals 时，退回单门槛展示，行为与旧版一致。
        if dep:
            out.append(
                f"| 🚪 出发门槛（能不能走） | {money(dep['low_cny'], cfg)}–{money(dep['high_cny'], cfg)} |"
            )
            out.append(f"| 🎯 咖啡师 FIRE 门槛（能不能不工作） | {money(fire['target_cny'], cfg)} |")
            out.append(f"| 📈 出发门槛完成度 | **{dep['progress_low'] * 100:.3f}%** |")
            out.append(f"| 📈 咖啡师 FIRE 门槛完成度 | **{pct:.3f}%** |")
        else:
            out.append(f"| 🎯 FIRE 目标资产 | {money(fire['target_cny'], cfg)} |")
            out.append(f"| 📈 完成度 | **{pct:.3f}%** |")
        out.append(f"| 💰 当前资产 | {money(assets['total_cny'], cfg)} |")
    labor = fire.get("labor_income")
    if labor:
        out.append(f"| ☕ 兼职净收入（月） | {money(labor['net_monthly_cny'], cfg)} |")
        out.append(f"| 🧾 组合需覆盖（月，咖啡师 FIRE） | {money(fire['net_monthly_expense'], cfg)} |")
    out.append(f"| ⏳ 距离咖啡师 FIRE 门槛 | {money(assets['remaining_cny'], cfg)} |")
    if goals:
        primary = next((g for g in goals if g.get("is_primary")), goals[0])
        out.append(f"| ⏳ 距离主进度（{primary['label']}） | {money(primary['remaining_cny'], cfg)} |")
    pi = data.get("passive_income")
    if pi:
        out.append(
            f"| ⏱️ 每小时被动收入（按预期年化） | {money(pi['hourly_cny'], cfg, decimals=2)} |"
        )
        out.append(
            f"| 📅 每月被动收入（按预期年化） | {money(pi['monthly_cny'], cfg)} |"
        )
    out.append("")
    if goals:
        out.append(
            "> 三个门槛别混：出发门槛答「能不能动身」（阶段 A 有工作）；"
            f"咖啡师 FIRE 覆盖 {money(fire['net_monthly_expense'], cfg)}/月（有兼职）；"
            f"**完全 FIRE 覆盖全额 {money(data['full_fire']['monthly_expense'], cfg)}/月（完全不工作）**。"
            "主进度由 `display.primary_progress` 一行切换。"
        )
        out.append("")

    ft_block = _fulltime_block(data, cfg)
    if ft_block:
        out.append(ft_block.strip())
        out.append("")

    if cfg.display.get("show_life_plan", True):
        plan_block = _life_plan_block(data, cfg)
        if plan_block:
            out.append(plan_block.strip())
            out.append("")

    out.append("### 资产构成")
    out.append("")
    out.append("| 资产 | 市值 | 占比 |")
    out.append("| --- | ---: | ---: |")
    total = assets["total_cny"] or 1
    sp_share = sp500["value_cny"] / total * 100 if assets["total_cny"] else 0.0
    ndx_share = ndx100.get("value_cny", 0.0) / total * 100 if assets["total_cny"] else 0.0
    stable = assets.get("stablecoin") or {}
    broker = assets.get("broker_wealth") or {}
    cash = assets.get("cash_cny") or {}
    emergency = assets.get("emergency_reserve") or {}
    stable_share = (stable.get("value_cny") or 0.0) / total * 100 if assets["total_cny"] else 0.0
    broker_share = (broker.get("value_cny") or 0.0) / total * 100 if assets["total_cny"] else 0.0
    cash_share = (cash.get("value_cny") or 0.0) / total * 100 if assets["total_cny"] else 0.0
    emergency_share = (
        (emergency.get("value_cny") or 0.0) / total * 100 if assets["total_cny"] else 0.0
    )
    out.append(f"| 标普500基金 | {money(sp500['value_cny'], cfg)} | {sp_share:.1f}% |")
    if ndx100.get("value_cny"):
        out.append(f"| 纳指100基金 | {money(ndx100['value_cny'], cfg)} | {ndx_share:.1f}% |")
    if stable.get("value_cny"):
        out.append(f"| 稳定币（USDT + USDC） | {money(stable['value_cny'], cfg)} | {stable_share:.1f}% |")
    if broker.get("value_cny"):
        out.append(
            f"| 券商理财（银河 · 金自来 364 天） | {money(broker['value_cny'], cfg)} "
            f"| {broker_share:.1f}% |"
        )
    if cash.get("value_cny"):
        out.append(f"| 人民币活钱（余额宝） | {money(cash['value_cny'], cfg)} | {cash_share:.1f}% |")
    if emergency.get("value_cny"):
        out.append(
            f"| 应急储备（支付宝小荷包） | {money(emergency['value_cny'], cfg)} "
            f"| {emergency_share:.1f}% |"
        )
    out.append(f"| **合计** | **{money(assets['total_cny'], cfg)}** | 100.0% |")
    out.append("")
    out.append(
        "> 以上各项都计入分子；稳定币按实时 USD/CNY 折算，汇率波动会改变完成度。"
        "手动资产明细见下方折叠块。"
    )
    out.append("")

    if sp500.get("funds"):
        out.append("<details>")
        out.append("<summary>标普500基金持仓明细</summary>")
        out.append("")
        out.append("| 基金 | 市值 | 累计投入 | 持有份额 | 最新净值 |")
        out.append("| --- | ---: | ---: | ---: | ---: |")
        for fund in sp500["funds"]:
            out.append(
                f"| {fund['short_name']} | {money(fund['market_value'], cfg)} | "
                f"{money(fund['invested'], cfg)} | {fund['shares']:.2f} | {fund['latest_nav']:.4f} |"
            )
        out.append("")
        out.append("</details>")
        out.append("")

    if ndx100.get("funds"):
        out.append("<details>")
        out.append(
            f"<summary>纳指100基金持仓明细（净值日 {ndx100.get('latest_nav_date') or '—'}，"
            "份额固定，已停止定投）</summary>"
        )
        out.append("")
        out.append("| 基金 | 市值 | 累计投入 | 持有份额 | 最新净值 |")
        out.append("| --- | ---: | ---: | ---: | ---: |")
        for fund in ndx100["funds"]:
            out.append(
                f"| {fund.get('short_name') or fund.get('code')} | "
                f"{money(fund['market_value'], cfg)} | "
                f"{money(fund['invested'], cfg)} | {fund['shares']:.2f} | "
                f"{fund['latest_nav']:.4f} |"
            )
        out.append("")
        out.append("</details>")
        out.append("")

    sc_block = _stablecoin_block(data, cfg)
    if sc_block:
        out.append(sc_block.strip())
        out.append("")

    basis = data.get("cost_basis") or {}
    if basis.get("total_cny") is not None:
        out.append("### 投入与盈亏")
        out.append("")
        out.append("| 指标 | 数值 |")
        out.append("| --- | ---: |")
        out.append(f"| 累计投入本金 | {money(basis['total_cny'], cfg)} |")
        out.append(f"| 当前市值 | {money(assets['total_cny'], cfg)} |")
        out.append(f"| 累计盈亏 | {money(basis['profit_cny'], cfg)} |")
        basis_total = float(basis.get("total_cny") or 0)
        profit_total = float(basis.get("profit_cny") or 0)
        rate_txt = f"{profit_total / basis_total * 100:+.2f}%" if basis_total else "—"
        out.append(f"| **累计收益率** | **{rate_txt}** |")
        out.append("")

    # 被动收入与外推都是「往前看」的内容，放在一起。
    # 被动收入在**前**：它是当前持仓的直接推论，比外推更硬；
    # 外推依赖「近期增速会延续」这个更弱的假设。
    pi_block = _passive_income_block(data, cfg)
    if pi_block:
        out.append(pi_block.strip())
        out.append("")

    # 挂图紧跟被动收入：都是「投资收入」这条线，一个是拆解假设，一个是时间轨迹。
    # 用的是当前真实收支（current_situation），与上面的 FIRE 设想严格隔离。
    wall_block = _wall_chart_block(data, cfg)
    if wall_block:
        out.append(wall_block.strip())
        out.append("")

    proj = data.get("projection")
    if proj:
        out.append("### 外推")
        out.append("")
        days = proj.get("days_to_target")
        if days is not None:
            scen = proj.get("scenarios") or {}
            low = scen.get("low") or {}
            base_sc = scen.get("base") or {}
            high = scen.get("high") or {}
            out.append(
                f"按「定投 + 资产增值」外推：日投 **{money(proj['daily_cny'], cfg)}**"
                f"（月 {money(proj['monthly_cny'], cfg)}，标普500 "
                f"{money(proj['sp500_cny_per_day'], cfg)}/天），"
                f"叠加当前持仓按加权预期年化 **{proj['weighted_rate'] * 100:.2f}%** 增长，"
                f"**{_horizon(days)}**后达到**咖啡师 FIRE 门槛**（{proj['eta']}）。"
            )
            out.append("")
            out.append(
                f"> 区间：悲观{_horizon(low.get('days'))}"
                f"（加权 {low.get('rate', 0) * 100:.2f}%）"
                f" · 基准{_horizon(base_sc.get('days'))}"
                f" · 乐观{_horizon(high.get('days'))}"
                f"（加权 {high.get('rate', 0) * 100:.2f}%）。"
            )
            out.append(">")
            er_cfg = cfg.get("expected_return") or {}
            sc_asset = (assets.get("stablecoin") or {})
            sc_base = (
                float(sc_asset["effective_rate"])
                if sc_asset.get("effective_rate") is not None
                else float(er_cfg.get("stablecoin") or 0.0)
            ) * 100
            sc_low = (
                float(sc_asset["effective_rate_low"])
                if sc_asset.get("effective_rate_low") is not None
                else float(er_cfg.get("stablecoin_low") or 0.0)
            ) * 100
            bw_base = float(er_cfg.get("broker_wealth") or 0.0) * 100
            cash_base = float(er_cfg.get("cash_cny") or 0.0) * 100
            out.append(
                "> 差距全部来自收益率假设：权益类「平均收益率」只是假设，真实路径先涨还是先跌会改变结果。"
                f"稳定币的 {sc_base:.2f}%（分档活动利率，悲观按 {sc_low:g}%）、"
                f"活钱的 {cash_base:g}%、券商理财的 {bw_base:g}% 也进了加权。"
            )
            out.append(">")
            out.append(
                "> 定投额用真实值、不用近 30 天增速（那段由行情主导，跌时会推出「永远达不到」）。"
            )
            if days >= 3650:
                out.append(">")
                out.append("> 在这个尺度上外推已无参考意义——真正决定进度的是月定投额，不是等待。")
            ft = data.get("fulltime") or {}
            ftp = ft.get("projection") or {}
            if ftp.get("days_to_target"):
                out.append(">")
                out.append(
                    f"> **阶段 A 若有全职收入**（净 {money(ft['net_monthly_cny'], cfg)}/月，"
                    f"盈余 {money(ft['surplus_monthly_cny'], cfg)} 并入定投 → 月投 "
                    f"{money(ftp['monthly_cny'], cfg)}），同一口径下 **{_horizon(ftp['days_to_target'])}**"
                    f"（{ftp['eta']}）。敏感性测算，假设这份工作从现在就有。"
                )
        else:
            out.append(f"暂不可外推：{proj.get('reason') or '数据不足'}")
        out.append("")

    # 毕业后路径排在最后：它讲的是「攒到之后怎么办」，与上面的进度、外推是两条时间线。
    # ⚠️ 它不参与任何目标计算，段内自带这句边界说明。
    whv_block = _whv_block(data, cfg)
    if whv_block:
        out.append(whv_block.strip())
        out.append("")

    warn_block = _warnings_block(data.get("warnings", []))
    if warn_block:
        out.append(warn_block.strip())
        out.append("")

    out.append(
        f"<sub>数据源："
        f"[{cfg.sources.sp500.repo}](https://github.com/{cfg.sources.sp500.repo})（标普500 持仓）、"
        f"东方财富（纳指100 净值，份额固定）· "
        f"稳定币、券商理财、活钱与应急储备由本人手动报数 · "
        f"汇率：{data['price']['fx_source']}</sub>"
    )
    out.append("")
    out.append(END_MARK)
    return "\n".join(out) + "\n"


def merge_readme(existing: str, block: str) -> str:
    """把生成区块替换进 README，保留人工撰写的内容。"""
    if START_MARK in existing and END_MARK in existing:
        head = existing.split(START_MARK)[0]
        tail = existing.split(END_MARK, 1)[1].lstrip("\n")
        return f"{head}{block}\n{tail}" if tail else f"{head}{block}"
    return existing.rstrip() + "\n\n" + block


def default_readme(
    block: str,
    cfg,
    monthly: float,
    net_monthly: float | None = None,
    departure: dict | None = None,
) -> str:
    rate = float(cfg.fire.withdrawal_rate)
    net = monthly if net_monthly is None else net_monthly
    gate_rows = ""
    if departure:
        gate_rows = (
            f"| **出发门槛**（能不能走） | **¥{departure['low_cny']:,.0f} – ¥{departure['high_cny']:,.0f}** |\n"
        )
    sp500_day = float((cfg.get("contribution") or {}).get("sp500_cny_per_day") or 0.0)
    dca_txt = f"¥{sp500_day:g}/天 定投" if sp500_day > 0 else "当前无定投"
    return f"""# FIRE-Progress

> 我的 FIRE 进度看板。标普500、纳指100、稳定币、券商理财、人民币活钱与应急储备都计入分子；
> 由 GitHub Actions 每小时更新，不需要任何密钥。口径见 [docs/DESIGN.md](docs/DESIGN.md)。

{block}## 计算口径

| 参数 | 取值 |
| --- | ---: |
{gate_rows}| 月开销 | ¥{monthly:,.0f} |
| 组合需覆盖（月开销 − 兼职净收入） | ¥{net:,.0f} |
| 提取率 | {rate * 100:.1f}% |
| **咖啡师 FIRE 门槛**（有兼职） | **¥{net * 12 / rate:,.2f}** |
| **完全 FIRE 门槛**（完全不工作） | **¥{monthly * 12 / rate:,.2f}** |

月开销由 [config.yaml](config.yaml) 的 `life_plan` 逐项推导，依据见
[docs/FIRE-LIFE-PLAN.md](docs/FIRE-LIFE-PLAN.md)。

## 数据节奏

- 标普500 净值 T+1 披露；纳指100 已停投、份额固定。
- 稳定币、券商理财、活钱与应急储备由本人手动报数；券商理财按日计提，活钱会因日常花销与
  {dca_txt}小幅变化。

---

*本仓库为个人资产记录，不构成任何投资建议。数据为个人口径，可能与实际存在偏差。*
"""
