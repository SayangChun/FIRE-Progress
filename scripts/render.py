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
            "> 三条线回答三个问题：**出发门槛**（能不能走，主进度）= 医疗应急 + 空窗期月开销；"
            "**咖啡师 FIRE**（有兼职）= (月开销 − 兼职净收入) × 12 ÷ 提取率；"
            "**完全 FIRE**（完全不工作）= 月开销 × 12 ÷ 提取率。别把它们混成一个百分比。"
        )
        out.append(">")
        out.append(
            "> 每个点是当天的完成度原值，按 `data/history.json` 连线，不回填、不重算。"
            "竖虚线是口径调整日——那天目标变了，所以出现台阶。"
        )
        out.append(">")
        out.append(
            "> ⚠️ 出发门槛不含行情，只由医疗应急、空窗期月开销决定；"
            "没有对应字段的早期记录按当前门槛折算，是**反事实**，不是历史实测。"
        )
        cap_note = str(cfg.display.get("capital_change_note") or "").strip()
        if cap_note:
            out.append(">")
            out.append(f"> ⚠️ {cap_note}")
        out.append("")

    # 资产走势紧跟进度曲线：两张图讲同一件事的两个尺度——
    # 上一张是「资产 ÷ 门槛」的百分比，这一张是「账面值本身」的金额。
    # 百分比被门槛拉平了起伏，金额才看得出入金、回撤和口径台阶。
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
                    f"> 上面那张画的是「资产 ÷ 门槛」，这张画的是**账面值本身**。"
                    f"起点 {origin_date}（无记录）{mid_txt}，逐日实测从 "
                    f"{money(rows[0]['total_cny'], cfg, decimals=0)}（{rows[0]['date']}）"
                    f"到 {last_txt}（{rows[-1]['date']}）。"
                )
            else:
                out.append(
                    f"> 上面那张画的是「资产 ÷ 门槛」，这张画的是**账面值本身**："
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
                f"> ⚠️ **{origin_date} 到 {rows[0]['date']} 之间没有逐日记账**，"
                f"起点按 {money(origin_cny, cfg, decimals=0)} 起算是**假设不是实测**："
                "画成虚线、不填面积。直线不代表匀速增长，只是没有别的信息。"
            )
            out.append(">")
            out.append(
                f"> ⚠️ 横轴**按真实时间长度**画（一天就是一像素），"
                f"那 {gap_days} 天占了大半宽度，{len(rows)} 天实测缩成右边一条窄带——"
                "曲线形态看不清是正常的，细节请看上面的进度曲线。"
            )
            out.append(">")
        if anchors:
            parts = "、".join(
                f"{a['date']} {money(a['cny'], cfg, decimals=0)}" for a in anchors
            )
            out.append(
                f"> 📌 **中间有孤立记录**：{parts}。"
                "这些日子确实记过一笔，但前后没有逐日数据，所以图上是个**空心圆**——"
                "它在开头那段虚线中间钉了一个真实的转折点。"
                "比纯假设接近事实，但仍然不是连续曲线。"
            )
            out.append(">")
        jumps = asset_breaks(history, cfg)
        jump_txt = "（" + "、".join(f"{d} {lb}" for d, lb in jumps) + "）" if jumps else ""
        out.append(
            "> ⚠️ 它**不是收益率曲线**。账面值的上升同时来自**入金、口径扩大、行情**三件事，"
            "这张图没有把它们拆开——所以首尾两点不能拿来算收益。"
            f"竖虚线是口径扩大或手动报数上调的日子{jump_txt}，那些台阶不是赚来的。"
        )
        out.append(">")
        if has_origin:
            out.append(
                "> ⚠️ 纵轴**从 0 起**（资产不会是负数），所以整体走势比上一张平；"
                "纵向细节看上面的进度曲线。"
            )
        else:
            out.append(
                "> ⚠️ 纵轴**不从 0 起**（按数据范围自适应），波动看起来会比实际剧烈；读刻度，别读斜率。"
            )
        site_url = str(cfg.display.get("site_url") or "").strip()
        if site_url:
            out.append(">")
            out.append(
                f"> 🔍 **想看每天的具体走势？** 这张图在 [网页版]({site_url}) 里可以"
                "滚轮 / 双指缩放、拖拽平移、双击复位，**鼠标停在图上就显示那一点的日期与总资产**"
                "——README 里的 SVG 是静态图，GitHub 会剥离脚本，这些只能在网页上做。"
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
            "> **三个门槛别混成一个百分比。** 出发门槛答「能不能动身」（阶段 A 有工作，"
            "只需医疗应急 + 空窗期月开销）；咖啡师 FIRE 答「能不能只做兼职」"
            f"（资产覆盖 {money(fire['net_monthly_expense'], cfg)}/月）；"
            "**完全 FIRE 答「能不能完全不工作」"
            f"（资产覆盖全额 {money(data['full_fire']['monthly_expense'], cfg)}/月，"
            "不依赖任何劳动收入）**。"
            "主进度由 `display.primary_progress` 指定，改一行即可切换。"
        )
        out.append("")

    ft_block = _fulltime_block(data, cfg)
    if ft_block:
        out.append(ft_block.strip())
        out.append("")

    ft_block_mdj = _fulltime_block(data, cfg, key="fulltime_mudanjiang", primary=False)
    if ft_block_mdj:
        out.append(ft_block_mdj.strip())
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
        "> 计入分子的是上面这几项：权益基金、稳定币、券商理财、人民币活钱与应急储备。"
        "稳定币按实时 USD/CNY 折算，"
        "所以汇率波动会真实改变完成度；四项手动资产的明细见下方折叠块。"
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
                "> 这不再是线性外推：定投按天累加，已有持仓按年化复利。差距全部来自收益率假设——"
                "权益类资产的「平均收益率」只是假设，真实路径先涨还是先跌会改变结果，上沿只能当参考。"
                f"稳定币的 {sc_base:.2f}%（按分档利率与当前持仓加权）与活钱的 {cash_base:g}%、"
                f"券商理财的 {bw_base:g}% 也都进了加权年化："
                f"稳定币那部分是限额活动利率，悲观档按 {sc_low:g}% 记，所以区间下沿明显更慢。"
            )
            out.append(">")
            out.append(
                "> 定投额用真实值、不用近 30 天增速：那段增速由行情主导，"
                "涨得快不等于进度快，跌的时候还会被推成「永远达不到」。"
            )
            if days >= 3650:
                out.append(">")
                out.append("> 在这个尺度上外推结果已无参考意义——真正决定进度的是月定投额，不是等待。")
            # 全职情景的第二条外推。口径与上面完全一致，只换了定投额，
            # 所以两条可以直接比。细节在「阶段 A 工作情景」那个折叠块里。
            ft = data.get("fulltime") or {}
            ftp = ft.get("projection") or {}
            if ftp.get("days_to_target"):
                out.append(">")
                out.append(
                    f"> **阶段 A 若有全职收入**（净 {money(ft['net_monthly_cny'], cfg)}/月，"
                    f"盈余 {money(ft['surplus_monthly_cny'], cfg)} 并入定投 → 月投 "
                    f"{money(ftp['monthly_cny'], cfg)}），同一口径下 **{_horizon(ftp['days_to_target'])}**"
                    f"（{ftp['eta']}）。这是敏感性测算，不是承诺——它假设这份工作从现在就有。"
                )
                ftm = data.get("fulltime_mudanjiang") or {}
                ftmp = ftm.get("projection") or {}
                if ftmp.get("days_to_target"):
                    out.append(">")
                    out.append(
                        f"> **备选情景：轻松工作（对照城市）**（净 {money(ftm['net_monthly_cny'], cfg)}/月，"
                        f"盈余 {money(ftm['surplus_monthly_cny'], cfg)} 并入定投 → 月投 "
                        f"{money(ftmp['monthly_cny'], cfg)}），同一口径下 **{_horizon(ftmp['days_to_target'])}**"
                        f"（{ftmp['eta']}）。工资取 {money(ftm['hourly_wage'], cfg, decimals=0)}/h 保守占位，按实际岗位改。"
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
    # 组合需覆盖 = 月开销 − 兼职净收入。没传就退回全部月开销，与旧口径一致。
    net = monthly if net_monthly is None else net_monthly
    # 出发门槛是 2026-10-31 新增的第二条线；缺数据时不写这一行，行为与旧版一致。
    gate_rows = ""
    gate_note = ""
    if departure:
        gate_rows = (
            f"| **出发门槛**（能不能走） | **¥{departure['low_cny']:,.0f} – ¥{departure['high_cny']:,.0f}** |\n"
        )
        gate_note = (
            "\n出发门槛 = 医疗专项应急金 + 空窗期月开销（**不含**搬家/押金等一次性支出）。"
            "阶段 A 有工作、有现金流，出发不需要资产覆盖生活费。\n"
        )
    return f"""# FIRE-Progress

> 我的 FIRE 进度看板。计入分子的资产：标普500基金、纳指100基金、稳定币、券商理财、
> 人民币活钱与应急储备。标普500 持仓来自公开仓库，纳指100 净值来自东方财富的公开接口，
> 稳定币、券商理财、活钱与应急储备由本人手动报数，稳定币按实时汇率折算。
> 由 GitHub Actions 每小时更新，不需要任何密钥。

{block}
## 计算口径

| 参数 | 取值 |
| --- | ---: |
{gate_rows}| 月开销 | ¥{monthly:,.0f} |
| 组合需覆盖（月开销 − 兼职净收入） | ¥{net:,.0f} |
| 提取率 | {rate * 100:.1f}% |
| **咖啡师 FIRE 门槛**（有兼职） | **¥{net * 12 / rate:,.2f}** |
| **完全 FIRE 门槛**（完全不工作） | **¥{monthly * 12 / rate:,.2f}** |

公式：`咖啡师 FIRE = (月开销 − 兼职净收入) × 12 ÷ 提取率`；
`完全 FIRE = 月开销 × 12 ÷ 提取率`，不扣任何劳动收入。
**「不工作」不能含糊地套在第一行的数字上，那一行是有兼职的口径**——
两条门槛并列，谁都不许混。
{gate_note}
月开销由 [config.yaml](config.yaml) 的 `life_plan` 逐项推导，依据见
[docs/FIRE-LIFE-PLAN.md](docs/FIRE-LIFE-PLAN.md)。

## 计入范围

- ✅ [sp500-dca](https://github.com/{cfg.sources.sp500.repo}) 仓库中的标普500基金市值
- ✅ 纳指100 场外基金（份额写在 `config.yaml`）
- ✅ 稳定币（USDT / USDC，按实时 USD/CNY 折算）
- ✅ 人民币活钱（余额宝，手动报数）
- ❌ 其他一切未列出的资产

纳入标准是「属于这个资产池」，不是「能不能变现」。上面几项都计入分子，
所以它们之间的划转不产生进度变化；只有外部资金进出、行情和汇率才会改变完成度。

| 情形 | 进度 | 是否真实 |
| --- | --- | --- |
| 工资入金 / 外部买入 | ↑ | 真实增长 |
| 池内互换（稳定币买标普500） | → 不变 | 正常 |
| 把钱花掉 / 转出池外 | ↓ | 真实减少 |
| 人民币升值（稳定币折人民币变少） | ↓ | 真实：以人民币计的购买力变了 |

> 稳定币按实时汇率折算，所以汇率波动会直接反映在进度上；
> 这不是数据错误，是本看板以人民币计价的结果。

## 数据节奏

- **标普500基金**：QDII 净值通常 T+1 晚间披露，周末和节假日没有净值，
  看板可能连续 2~3 天没有新提交，属正常。
- **稳定币 / 券商理财 / 人民币活钱**：由本人手动报数，不是实时余额；活钱会因日常花销与
  ¥20/天 定投小幅变化，不定期更新。券商理财按约定年化逐日计提，到期停止计提并告警。

---

*本仓库为个人资产记录，不构成任何投资建议。数据为个人口径，可能与实际存在偏差。*
"""
