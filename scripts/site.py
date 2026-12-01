"""把最新数据渲染成一个可以直接看的静态页（GitHub Pages 用）。

和 README 的关系：README 是给 GitHub 上的读者看的，这个页面是给手机浏览器看的。
两者共用 data/latest.json，所以数字不会打架；图表直接复用 reports/ 下的三个 SVG。

用法：
    python scripts/site.py                  # 输出到 site/
    python scripts/site.py --out /tmp/site   # 输出到别处（CI 用）
"""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

from . import config as cfgmod
from .fmt import money

# 资产顺序固定，避免 dict 顺序变化导致页面上下跳
ASSET_LABELS = {
    "sp500": "标普500基金",
    "ndx100": "纳指100基金",
    "stablecoin": "稳定币",
    "cash_cny": "人民币活钱",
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
.grid div { background: var(--bg); padding: 12px 14px; }
.grid dt { font-size: 0.76rem; color: var(--muted); margin: 0 0 2px; }
.grid dd { margin: 0; font-size: 1.02rem; font-weight: 600; }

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
"""


def pct(value: float, decimals: int = 1) -> str:
    return f"{value:.{decimals}f}%"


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

    # ---- 手动维护资产明细（稳定币 / 活钱）
    sc = assets.get("stablecoin") or {}
    cash = assets.get("cash_cny") or {}
    cash_html = ""
    if sc or cash:
        detail = []
        if sc:
            for h in sc.get("holdings", []):
                detail.append(
                    f"<tr><td>{h['asset']}</td><td class='num'>{h['amount']:,.0f}</td>"
                    f"<td class='num'>{money(h['value_cny'], cfg)}</td></tr>"
                )
        if cash.get("value_cny") is not None:
            detail.append(
                f"<tr><td>人民币活钱（余额宝）</td><td class='num'>—</td>"
                f"<td class='num'>{money(cash['value_cny'], cfg)}</td></tr>"
            )
        er_cfg = cfg.get("expected_return") or {}
        sc_base = float(er_cfg.get("stablecoin") or 0.0) * 100
        sc_low = float(er_cfg.get("stablecoin_low") or 0.0) * 100
        sc_high = float(er_cfg.get("stablecoin_high") or 0.0) * 100
        cash_base = float(er_cfg.get("cash_cny") or 0.0) * 100
        rate_note = ""
        if sc:
            rate_note = (
                f"稳定币按 USD/CNY {sc['usd_cny']:.4f} 折算，汇率变动会改变完成度；"
                f"交易所限额活动年化按 {sc_base:g}% 记（区间 {sc_low:g}–{sc_high:g}%），活动结束即为下沿。"
            )
        cash_html = f"""
      <h2>手动维护资产明细</h2>
      <table>
        <tr><th>项目</th><th class="num">数量</th><th class="num">折人民币</th></tr>
        {''.join(detail)}
      </table>
      <p class="note">{rate_note}人民币活钱按 {cash_base:g}% 保守取值。两项都计入分子，由本人手动报数。</p>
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
  {fig("assets.svg", "资产走势（账面值）", "账面值本身，不是收益率。左侧虚线是无记录期：按假设起算、时间轴已压缩。竖虚线是口径扩大或手动报数上调日。")}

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

  <footer>
    <p>数据源：<a href="https://github.com/{cfg.sources.sp500.repo}">基金持仓</a>、
      东方财富（纳指100 净值）。
      稳定币与人民币活钱由本人手动报数，汇率来自 open.er-api.com。</p>
    <p>个人资产记录，不构成任何投资建议。完整说明见
      <a href="https://github.com/{cfg.sources.sp500.repo.rsplit('/', 1)[0]}/FIRE-Progress">GitHub 仓库</a>。</p>
  </footer>
</main>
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
