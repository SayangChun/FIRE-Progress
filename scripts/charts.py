"""图表渲染：进度条、进度曲线。

所有输出都是纯字符串拼接，不依赖绘图库——CI 里少一个依赖就少一个故障点。
"""

from __future__ import annotations

import math
from datetime import date as _date

from .fmt import money


# ---------------------------------------------------------------- 进度条 SVG
#
# 为什么不用「█░▎」拼文本进度条：
# 这些块字符（U+2588 全块 / U+2591 浅阴影 / U+258E 左四分之一块）在
# Unicode 里的 East Asian Width 是 Ambiguous —— 中文环境下会被渲染成
# 全角（2 倍宽），英文环境下是半角；一旦两端 fallback 到不同字体，
# 整条进度条就会宽度错乱、看起来「不对」，且不同平台表现不一致。
# SVG 按坐标绘制，与字体无关，跨平台完全一致。
#
# 同理不再使用 shields.io 徽章：它是不可控的外部服务，大陆网络下
# 时通时不通（本地实测直连与代理均不可达），且 label 含中文时若不
# URL 编码会直接返回「404 badge not found」。进度标识改为自绘。


def progress_svg(data: dict, cfg) -> str:
    """自绘 FIRE 完成度进度条。"""
    assets = data["assets"]
    fire = data["fire"]

    ratio = max(min(float(assets.get("progress") or 0.0), 1.0), 0.0)
    pct = ratio * 100

    width, height = 680, 92
    track_y, track_h = 40, 14
    track_r = track_h / 2

    # 极小进度也留 1px，避免「有资产却完全看不见」
    fill_w = max(width * ratio, 1.0) if ratio > 0 else 0.0
    fill_r = min(track_r, fill_w / 2) if fill_w else 0.0

    current = money(assets.get("total_cny"), cfg)
    target = money(fire.get("target_cny"), cfg)
    remaining = money(assets.get("remaining_cny"), cfg)

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" role="img" aria-label="FIRE 完成度 {pct:.3f}%">
  <title>FIRE 完成度 {pct:.3f}%</title>
  <desc>当前资产 {current}，FIRE 目标 {target}，完成度 {pct:.3f}%，距离目标还差 {remaining}。</desc>
  <style>
    .fg {{ fill: #1f2328; font-family: ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif; }}
    .fg-muted {{ fill: #57606a; font-family: ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif; }}
    .track {{ fill: #e7ebef; }}
    .fill {{ fill: #d97706; }}
    @media (prefers-color-scheme: dark) {{
      .fg {{ fill: #e6edf3; }}
      .fg-muted {{ fill: #8b949e; }}
      .track {{ fill: #21262d; }}
      .fill {{ fill: #f0b429; }}
    }}
  </style>
  <text class="fg-muted" x="0" y="18" font-size="12">FIRE 完成度</text>
  <text class="fg" x="{width}" y="20" text-anchor="end" font-size="19" font-weight="600">{pct:.3f}%</text>
  <rect class="track" x="0" y="{track_y}" width="{width}" height="{track_h}" rx="{track_r}"/>
  <rect class="fill" x="0" y="{track_y}" width="{fill_w:.1f}" height="{track_h}" rx="{fill_r:.1f}"/>
  <text class="fg-muted" x="0" y="82" font-size="11">已积累 {current}</text>
  <text class="fg-muted" x="{width}" y="82" text-anchor="end" font-size="11">目标 {target} · 还差 {remaining}</text>
</svg>
"""


# ---------------------------------------------------------------- 双线进度条


def dual_progress_svg(data: dict, cfg) -> str | None:
    """三级门槛进度条：出发门槛 / 咖啡师 FIRE / 完全 FIRE。

    为什么是三条（2026-11-05）
    --------------------------
    原来第二条叫「不工作门槛」，但它算的是 (月开销 − 兼职净收入) × 12 ÷ 提取率，
    **并不是完全不工作**——仍假设每周做 3 天兼职。名实不符，容易误读。

    现在并列三条，各自回答一个明确的问题：
      1. 出发门槛   ¥54,113  能不能动身（阶段 A 有工作，只需医疗应急+空窗）
      2. 咖啡师 FIRE ¥180,837 能不能只靠兼职 + 资产（有兼职）
      3. 完全 FIRE   ¥382,605 能不能完全不工作（不依赖任何劳动收入）

    哪条排在第一行、被标成「主进度」，由 display.primary_progress 决定；
    三条的金额和完成度一律照常计算，不随主进度开关变化。
    """
    goals = data.get("goals")
    items = (goals or {}).get("items") or []
    if not items:
        return None

    cur = float(data["assets"].get("total_cny") or 0.0)
    # 颜色按门槛固定，不随排序漂移：出发=蓝，咖啡师=橙，完全 FIRE=紫。
    palette = {
        "departure": ("fill-a", "#2563eb", "#60a5fa"),
        "coffee_fire": ("fill-b", "#d97706", "#f0b429"),
        "full_fire": ("fill-c", "#7c3aed", "#a78bfa"),
    }

    width = 680
    height = 8 + len(items) * 62 + 6
    track_h = 10
    parts: list[str] = []
    for i, g in enumerate(items):
        top = 8 + i * 62
        ratio = max(min(float(g["progress"]), 1.0), 0.0)
        target = float(g["target_cny"])
        pct = ratio * 100
        fill_w = max(width * ratio, 1.0) if ratio > 0 else 0.0
        fill_r = min(track_h / 2, fill_w / 2) if fill_w else 0.0
        remain = max(target - cur, 0.0)
        cls = palette.get(g["key"], palette["departure"])[0]
        badge = " · 主进度" if g.get("is_primary") else ""
        sub = g.get("subtitle") or ""
        parts.append(
            f'  <text class="fg-muted" x="0" y="{top + 12}" font-size="12">{g["label"]}{badge}</text>\n'
            f'  <text class="fg" x="{width}" y="{top + 14}" text-anchor="end" font-size="18" font-weight="600">{pct:.1f}%</text>\n'
            f'  <rect class="track" x="0" y="{top + 24}" width="{width}" height="{track_h}" rx="{track_h / 2}"/>\n'
            f'  <rect class="{cls}" x="0" y="{top + 24}" width="{fill_w:.1f}" height="{track_h}" rx="{fill_r:.1f}"/>\n'
            f'  <text class="fg-muted" x="0" y="{top + 52}" font-size="11">目标 {money(target, cfg)} · {sub}</text>\n'
            f'  <text class="fg-muted" x="{width}" y="{top + 52}" text-anchor="end" font-size="11">'
            f'已积累 {money(cur, cfg)} · 还差 {money(remain, cfg)}</text>'
        )

    body = "\n".join(parts)
    title = " · ".join(f'{g["label"]} {g["progress_pct"]:.1f}%' for g in items)
    desc = "；".join(
        f'{g["label"]} {money(g["target_cny"], cfg)}（{g.get("subtitle") or ""}）'
        for g in items
    )
    primary_label = next((g["label"] for g in items if g.get("is_primary")), items[0]["label"])
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" role="img" aria-label="三级门槛进度：出发门槛、咖啡师 FIRE、完全 FIRE">
  <title>{title}（主进度：{primary_label}）</title>
  <desc>三条线回答三个不同问题：{desc}。当前资产 {money(cur, cfg)}。主进度为{primary_label}。</desc>
  <style>
    .fg {{ fill: #1f2328; font-family: ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif; }}
    .fg-muted {{ fill: #57606a; font-family: ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif; }}
    .track {{ fill: #e7ebef; }}
    .fill-a {{ fill: #2563eb; }}
    .fill-b {{ fill: #d97706; }}
    .fill-c {{ fill: #7c3aed; }}
    @media (prefers-color-scheme: dark) {{
      .fg {{ fill: #e6edf3; }}
      .fg-muted {{ fill: #8b949e; }}
      .track {{ fill: #21262d; }}
      .fill-a {{ fill: #60a5fa; }}
      .fill-b {{ fill: #f0b429; }}
      .fill-c {{ fill: #a78bfa; }}
    }}
  </style>
{body}
</svg>
"""


# ---------------------------------------------------------------- 曲线 SVG


def curve_svg(
    history: list[dict],
    cfg,
    departure_cny: float | None = None,
    full_fire_cny: float | None = None,
) -> str:
    """进度曲线：三条线，回答三个不同问题（2026-11-05 起）。

    - **出发门槛**完成度   = 资产 ÷ 出发门槛（`departure_cny`）——主进度
    - **咖啡师 FIRE**完成度 = 资产 ÷ `target_cny`（有兼职，逐日留档）
    - **完全 FIRE**完成度   = 资产 ÷ 全额月开销 × 12 ÷ 提取率（完全不工作）

    为什么画三条
    ------------
    原来第二条叫「不工作门槛」，但它其实是**有兼职**的口径，名实不符。
    现在把「完全不工作」单列一条，三者距离就是「离能走 / 离能只做兼职 /
    离能完全不工作还有多远」——只画一条会把三个问题混成一个数。

    ⚠️ 出发门槛（2026-10-31 起）与完全 FIRE 门槛（2026-11-05 起）都是后来
    定义的概念，此前的记录里没有对应字段，这段按**当前门槛**折算，是反事实，
    不是当时记录的值。图注里会写明。门槛只由月开销/应急决定，不含行情，
    所以折算段是平滑线；而 `target_cny` 逐日留档，因此有台阶。
    """
    width, height = 680, 262
    pad_l, pad_r, pad_t, pad_b = 58, 62, 48, 34

    rows: list[dict] = []
    for row in history:
        if not row.get("date") or row.get("progress_pct") is None:
            continue
        total = float(row.get("total_cny") or 0.0)
        gate = row.get("departure_cny") or departure_cny
        full = row.get("full_fire_cny") or full_fire_cny
        rows.append(
            {
                "date": row["date"],
                "target": row.get("target_cny"),
                "fire": float(row["progress_pct"]),
                "dep": (total / float(gate) * 100.0) if gate else None,
                "full": (total / float(full) * 100.0) if full else None,
            }
        )

    if len(rows) < 2:
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
            f'width="{width}" height="{height}" role="img">'
            f'<title>进度曲线</title>'
            f'<rect x="0" y="0" width="{width}" height="{height}" fill="none"/>'
            f'<text x="{width / 2}" y="{height / 2}" text-anchor="middle" font-size="13" '
            f'font-family="ui-sans-serif,system-ui,sans-serif" fill="#57606a">'
            f"进度曲线数据积累中（至少需要 2 天记录）</text>"
            f"</svg>"
        )

    rows.sort(key=lambda r: r["date"])
    has_dep = all(r["dep"] is not None for r in rows)
    has_full = all(r["full"] is not None for r in rows)
    # 折算起点：第一条自带门槛值的记录（没有则视为全程折算）
    derived_from = next(
        (r["date"] for r in history if r.get("departure_cny")), None
    )
    full_from = next(
        (r["date"] for r in history if r.get("full_fire_cny")), None
    )

    values = [r["fire"] for r in rows]
    if has_dep:
        values += [r["dep"] for r in rows]
    if has_full:
        values += [r["full"] for r in rows]
    y_max = max(values) if values else 0.0
    y_max = y_max * 1.15 if y_max > 0 else 1.0

    plot_w = width - pad_l - pad_r
    plot_h = height - pad_t - pad_b

    def x_at(i: int) -> float:
        return pad_l + (plot_w * i / (len(rows) - 1))

    def y_at(v: float) -> float:
        return pad_t + plot_h * (1 - v / y_max)

    def path_of(key: str) -> tuple[str, tuple[float, float] | None]:
        pts = [(x_at(i), y_at(r[key])) for i, r in enumerate(rows) if r[key] is not None]
        if not pts:
            return "", None
        d = " ".join(
            f"{'M' if i == 0 else 'L'}{x:.1f},{y:.1f}" for i, (x, y) in enumerate(pts)
        )
        return d, pts[-1]

    fire_path, fire_end = path_of("fire")
    dep_path, dep_end = path_of("dep") if has_dep else ("", None)
    full_path, full_end = path_of("full") if has_full else ("", None)

    grid: list[str] = []
    for step in range(5):
        ratio = step / 4
        y = pad_t + plot_h * ratio
        grid.append(
            f'<line class="grid" x1="{pad_l}" y1="{y:.1f}" x2="{pad_l + plot_w}" y2="{y:.1f}"/>'
        )
        grid.append(
            f'<text class="fg-muted" x="{pad_l - 8}" y="{y + 4:.1f}" text-anchor="end" '
            f'font-size="10">{y_max * (1 - ratio):.2f}%</text>'
        )

    # 口径调整点：相邻两天的 target_cny 不同，说明 FIRE 目标（分母）变了。
    # 这类台阶不是资产涨跌造成的，必须在图上标出来，否则会被误读。
    # 出发门槛只在月开销变化时才动，历史上没有对应的台阶可标。
    marks: list[str] = []
    for i in range(1, len(rows)):
        prev_t, cur_t = rows[i - 1]["target"], rows[i]["target"]
        if prev_t is None or cur_t is None or prev_t == cur_t:
            continue
        mx = x_at(i)
        marks.append(
            f'<line class="mark" x1="{mx:.1f}" y1="{pad_t}" '
            f'x2="{mx:.1f}" y2="{pad_t + plot_h:.1f}"/>'
        )

    legend = (
        f'<rect x="{pad_l}" y="12" width="10" height="10" rx="2" fill="#2563eb"/>'
        f'<text class="fg-muted" x="{pad_l + 16}" y="21" font-size="11">出发门槛（主进度）</text>'
        f'<rect x="{pad_l + 158}" y="12" width="10" height="10" rx="2" fill="#d97706"/>'
        f'<text class="fg-muted" x="{pad_l + 174}" y="21" font-size="11">咖啡师 FIRE（有兼职）</text>'
        f'<rect x="{pad_l + 330}" y="12" width="10" height="10" rx="2" fill="#7c3aed"/>'
        f'<text class="fg-muted" x="{pad_l + 346}" y="21" font-size="11">完全 FIRE（完全不工作）</text>'
    )

    end_labels = ""
    if fire_end:
        end_labels += (
            f'<circle cx="{fire_end[0]:.1f}" cy="{fire_end[1]:.1f}" r="3.5" fill="#d97706"/>'
            f'<text class="fg-muted" x="{fire_end[0] + 7:.1f}" y="{fire_end[1] + 4:.1f}" '
            f'font-size="11" font-weight="500" fill="#d97706">{rows[-1]["fire"]:.2f}%</text>'
        )
    if dep_end:
        end_labels += (
            f'<circle cx="{dep_end[0]:.1f}" cy="{dep_end[1]:.1f}" r="3.5" fill="#2563eb"/>'
            f'<text class="fg-muted" x="{dep_end[0] + 7:.1f}" y="{dep_end[1] + 4:.1f}" '
            f'font-size="11" font-weight="500" fill="#2563eb">{rows[-1]["dep"]:.2f}%</text>'
        )
    if full_end:
        end_labels += (
            f'<circle cx="{full_end[0]:.1f}" cy="{full_end[1]:.1f}" r="3.5" fill="#7c3aed"/>'
            f'<text class="fg-muted" x="{full_end[0] + 7:.1f}" y="{full_end[1] + 4:.1f}" '
            f'font-size="11" font-weight="500" fill="#7c3aed">{rows[-1]["full"]:.2f}%</text>'
        )

    note = "竖虚线处为 FIRE 目标变化（分母变了），不是资产变动。"
    if has_dep and derived_from:
        note += (
            f" 出发门槛自 {derived_from} 起逐日记录，之前按当前门槛折算，"
            "因此那一段是平滑线——它不是历史记录，是反事实。"
        )
    if has_full:
        if full_from:
            note += f" 完全 FIRE 门槛自 {full_from} 起逐日记录，之前按当前门槛折算（反事实）。"
        else:
            note += " 完全 FIRE 门槛没有对应的逐日字段，全程按当前门槛折算，是反事实而非历史实测。"
    extra = str(cfg.display.get("capital_change_note") or "").strip()
    if extra:
        note = f"{note} {extra}".strip()

    dep_desc = f"，出发门槛 {rows[-1]['dep']:.2f}%" if has_dep else ""
    full_desc = f"，完全 FIRE {rows[-1]['full']:.2f}%" if has_full else ""
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" role="img" aria-label="进度曲线：出发门槛、咖啡师 FIRE 与完全 FIRE">
  <title>进度曲线：出发门槛、咖啡师 FIRE、完全 FIRE</title>
  <desc>从 {rows[0]['date']} 到 {rows[-1]['date']}，咖啡师 FIRE 完成度 {rows[-1]['fire']:.2f}%{dep_desc}{full_desc}。{note}</desc>
  <defs>
    <style>
      .fg-muted {{ fill: #57606a; font-family: ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif; }}
      .grid {{ stroke: #d8dee4; stroke-width: 1; stroke-dasharray: 3 4; }}
      .mark {{ stroke: #b9c0c8; stroke-width: 1; stroke-dasharray: 2 3; }}
      .line-dep {{ fill: none; stroke: #2563eb; stroke-width: 2.5; stroke-linejoin: round; stroke-linecap: round; }}
      .line-fire {{ fill: none; stroke: #d97706; stroke-width: 2; stroke-linejoin: round; stroke-linecap: round; }}
      .line-full {{ fill: none; stroke: #7c3aed; stroke-width: 2; stroke-linejoin: round; stroke-linecap: round; }}
      @media (prefers-color-scheme: dark) {{
        .fg-muted {{ fill: #8b949e; }}
        .grid {{ stroke: #30363d; }}
        .mark {{ stroke: #4d545c; }}
        .line-dep {{ stroke: #60a5fa; }}
        .line-fire {{ stroke: #f0b429; }}
        .line-full {{ stroke: #a78bfa; }}
      }}
    </style>
  </defs>
  {legend}
  {''.join(grid)}
  {''.join(marks)}
  {f'<path d="{dep_path}" class="line-dep"/>' if dep_path else ''}
  <path d="{fire_path}" class="line-fire"/>
  {f'<path d="{full_path}" class="line-full"/>' if full_path else ''}
  {end_labels}
  <text class="fg-muted" x="{pad_l}" y="{height - 12}" font-size="10">{rows[0]['date']}</text>
  <text class="fg-muted" x="{pad_l + plot_w}" y="{height - 12}" text-anchor="end" font-size="10">{rows[-1]['date']}</text>
</svg>
"""


# ---------------------------------------------------------------- 资产走势
#
# 和上面「进度曲线」的分工，别搞混：
#   进度曲线 = 资产 ÷ 门槛（百分比，三条线）→ 回答「离目标还有多远」
#   资产走势 = 资产账面值（¥，一条线）      → 回答「钱本身长成什么样」
# 后者才看得出入金、回撤和跳变，前者被门槛拉平了起伏。两张图不是重复。

# 分子里每一项对应的历史字段 → 图上的标注文字。
# 用来识别「口径扩大」：某天某字段从无到有，说明那天把一项新资产纳进了分子。
# 标签要短：三个跳变在图上只隔几十像素，长一个字符就可能撞在一起。
_ASSET_FIELDS = (
    ("ndx100_cny", "纳指纳入"),
    ("stablecoin_cny", "稳定币纳入"),
    ("broker_wealth_cny", "理财纳入"),
    ("cash_cny", "活钱纳入"),
    # 2026-12-03 起小荷包从活钱里拎出单列。它**不影响总资产**
    # （活钱等额减少），所以跳幅匹配不会命中，这张图不会多出一个标注——
    # 这是对的：口径拆分类不该在「钱本身」的曲线上留下台阶。
    ("emergency_reserve_cny", "应急纳入"),
)

# 手动报数的两项：环比明显上调时标出来——那不是行情赚的。
_MANUAL_FIELDS = (
    ("cash_cny", "活钱上调"),
    ("stablecoin_cny", "稳定币上调"),
)


def _asset_breaks(raw: list[dict]) -> list[tuple[int, str]]:
    """找出「不是行情」的跳变日，返回 [(索引, 标签)]。

    两类：
      1. **口径扩大**——新增字段的金额能解释当天总资产的跳幅（0.7–1.3 倍）。
         为什么要比对跳幅、而不是「字段首次出现就标」：
         2026-11-13 稳定币字段和活钱字段同一天首次出现，但当天总资产只涨了
         约 ¥5,960——稳定币早就在分子里，只是那天才开始记字段。
         按跳幅匹配就只标出活钱那一项，不会误标成「一天多了 1.38 万」。
      2. **手动报数上调**——活钱/稳定币环比涨超 10% 且超过 ¥500。
         本人不定期报数，某次把余额报高就是真入金，图上是个台阶。
    """
    out: list[tuple[int, str]] = []
    for i in range(1, len(raw)):
        prev, cur = raw[i - 1], raw[i]
        # 只有「逐日实测 → 逐日实测」的相邻对才可能是口径变化；
        # 跨过起点锚或孤立记录的跳变是数据缺口，不是口径变化。
        # 缺 kind 的裸数据按实测算（测试与老调用方都这么传）。
        if prev.get("kind", "real") != "real" or cur.get("kind", "real") != "real":
            continue
        try:
            delta = float(cur["total_cny"]) - float(prev["total_cny"])
        except (KeyError, TypeError, ValueError):
            continue
        if delta <= 0:
            continue

        hit: str | None = None
        for key, label in _ASSET_FIELDS:
            if prev.get(key) or not cur.get(key):
                continue
            value = float(cur[key] or 0.0)
            if value and 0.7 * delta <= value <= 1.3 * delta:
                hit = label
                break
        if hit is None:
            for key, label in _MANUAL_FIELDS:
                before, after = prev.get(key), cur.get(key)
                if not before or not after:
                    continue
                before, after = float(before), float(after)
                if after - before > 500 and after / before - 1 > 0.10:
                    hit = label
                    break
        if hit:
            out.append((i, hit))
    return out


def asset_breaks(history: list[dict], cfg) -> list[tuple[str, str]]:
    """跳变清单：[(日期, 说明)]，给 README 图注用。

    图变窄之后（加了起点锚，实测段只占一成多宽度）竖虚线旁边放不下文字，
    具体日期改由图注列出。这里和 `assets_curve_svg` 共用同一套判定，
    避免图上标的和文字说的对不上。
    """
    raw = sorted(
        (r for r in history if r.get("date") and r.get("total_cny") is not None),
        key=lambda r: r["date"],
    )
    if len(raw) < 2:
        return []

    origin_date = str(cfg.display.get("assets_curve_origin_date") or "").strip()
    origin_cny = cfg.display.get("assets_curve_origin_cny")
    real_dates = {r["date"] for r in raw}
    points: list[dict] = []
    if origin_date and origin_cny is not None and origin_date < raw[0]["date"]:
        points.append(
            {"date": origin_date, "total_cny": float(origin_cny), "kind": "assume"}
        )
    for a in cfg.display.get("assets_curve_anchors") or []:
        if not isinstance(a, dict):
            continue
        ad = str(a.get("date") or "").strip()
        av = a.get("cny")
        if ad and av is not None and ad not in real_dates:
            points.append({"date": ad, "total_cny": float(av), "kind": "anchor"})
    points.extend({**r, "kind": "real"} for r in raw)
    points.sort(key=lambda p: p["date"])
    return [(points[i]["date"], label) for i, label in _asset_breaks(points)]


def assets_curve_svg(history: list[dict], cfg) -> str:
    """资产走势：总资产账面值随时间的曲线（¥ 轴 + 面积填充）。

    分两段画，因为这两段的性质完全不同：

    - **无记录期**：`display.assets_curve_origin_date` 到第一条记录。
      虚线、不填面积。起点金额 `display.assets_curve_origin_cny` 是**假设**，
      不是实测——那天起本人没有记账，只知道「当时基本没钱」。
      画成直线不代表这段时间匀速增长，只是没有别的信息可用。
    - **实测期**：第一条记录到现在。实线 + 面积填充，
      每个点都是当天 `data/history.json` 的原值。

    ⚠️ 它**不是收益率曲线**。账面值的上升同时来自三件事：入金、口径扩大
       （新资产纳入分子）、行情涨跌。三者在这张图上没有拆分，
       所以不能拿首尾两点算「收益率」。口径扩大与手动报数上调的日子
       用竖虚线标出来——那些台阶不是赚来的。

    ⚠️ 有起点锚时纵轴从 0 起（资产不会是负数），代价是实测段被压扁；
       没有起点锚时纵轴按数据范围自适应，日间波动才看得见。
       两种情况都在图注里写明，别让读者自己猜。
    """
    width, height = 680, 320
    pad_l, pad_r, pad_t, pad_b = 62, 74, 66, 34

    raw = [r for r in history if r.get("date") and r.get("total_cny") is not None]
    raw.sort(key=lambda r: r["date"])

    if len(raw) < 2:
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
            f'width="{width}" height="{height}" role="img"><title>资产走势</title>'
            f'<text x="{width / 2}" y="{height / 2}" text-anchor="middle" font-size="13" '
            f'font-family="ui-sans-serif,system-ui,sans-serif" fill="#57606a">'
            f"资产走势数据积累中（至少需要 2 天记录）</text></svg>"
        )

    sym = cfg.fire.get("currency_symbol", "¥")
    masked = cfg.privacy.get("mode") == "masked"

    # 起点锚：人生起点（高考结束），当时没记账，按假设金额起算。
    # 只影响这张图的左端，不参与任何计算，也不写进 history。
    origin_date = str(cfg.display.get("assets_curve_origin_date") or "").strip()
    origin_cny = cfg.display.get("assets_curve_origin_cny")
    has_origin = (
        bool(origin_date)
        and origin_cny is not None
        and origin_date < raw[0]["date"]
    )

    # 点序列有三种性质，画法不同：
    #   assume —— 起点锚（0 元），本人假设，不是记录
    #   anchor —— 孤立记录：确有其事，但前后没有逐日数据
    #   real   —— data/history.json 的逐日快照
    anchors_raw = cfg.display.get("assets_curve_anchors") or []
    real_dates = {r["date"] for r in raw}
    anchors: list[dict] = []
    for a in anchors_raw:
        if not isinstance(a, dict):
            continue
        ad = str(a.get("date") or "").strip()
        av = a.get("cny")
        # 与逐日记录同一天的不收——那条已经在 history 里了，重复会打乱顺序
        if ad and av is not None and ad not in real_dates:
            anchors.append({"date": ad, "cny": float(av)})

    points: list[dict] = []
    if has_origin:
        points.append(
            {"date": origin_date, "total_cny": float(origin_cny), "kind": "assume"}
        )
    for a in anchors:
        points.append({"date": a["date"], "total_cny": a["cny"], "kind": "anchor"})
    points.extend({**r, "kind": "real"} for r in raw)
    points.sort(key=lambda p: p["date"])

    ords = [_date.fromisoformat(p["date"]).toordinal() for p in points]
    vals = [float(p["total_cny"]) for p in points]
    x0, x1 = ords[0], ords[-1]
    if x1 == x0:
        x1 = x0 + 1

    # Y 轴范围：资产不会是负数，下沿不越过 0；
    # 有起点锚（0 元）时自然从 0 起，没有锚时按数据自适应。
    lo, hi = min(vals), max(vals)
    span = max(hi - lo, 1.0)
    lo_p = max(lo - span * 0.14, 0.0) if lo >= 0 else lo - span * 0.14
    hi_p = hi + span * 0.16
    rough = max((hi_p - lo_p) / 4, 1e-6)
    mag = 10 ** math.floor(math.log10(rough))
    step = 10 * mag
    for m in (1, 2, 2.5, 5, 10):
        candidate = m * mag
        ticks = math.ceil((hi_p - lo_p) / candidate)
        if 3 <= ticks <= 6:
            step = candidate
            break
    y_lo = math.floor(lo_p / step) * step
    y_hi = math.ceil(hi_p / step) * step
    if y_hi - y_lo < step:
        y_hi = y_lo + step

    plot_w = width - pad_l - pad_r
    plot_h = height - pad_t - pad_b
    base = pad_t + plot_h
    first_real = next((i for i, p in enumerate(points) if p["kind"] == "real"), 0)
    first_real_ord = ords[first_real]

    # 横轴按真实时间长度画，不压缩无记录期——一天就是一像素，谁也别骗谁。
    # 代价：472 天 vs 68 天，实测段只占一成多宽度，曲线缩成一条窄带。
    # 这是真实比例该有的样子；要看细节请用「进度曲线」那张图。
    def x_at(o: int) -> float:
        return pad_l + plot_w * (o - x0) / (x1 - x0)

    def y_at(v: float) -> float:
        return pad_t + plot_h * (1 - (v - y_lo) / (y_hi - y_lo))

    pts = [(x_at(o), y_at(v)) for o, v in zip(ords, vals)]

    # 逐段画：相邻两点都是逐日实测才用实线 + 面积，否则虚线。
    # 虚线的含义是「这两点之间没有逐日数据」，不是「这几天没涨」——
    # 面积也只填在实线段，让「哪里是连续的记录」一眼可辨。
    segs: list[str] = []
    areas: list[str] = []
    i = 0
    n = len(points)
    while i < n - 1:
        solid = points[i]["kind"] == "real" and points[i + 1]["kind"] == "real"
        j = i
        while j < n - 1:
            s = points[j]["kind"] == "real" and points[j + 1]["kind"] == "real"
            if s != solid:
                break
            j += 1
        d = " ".join(
            f"{'M' if k == i else 'L'}{pts[k][0]:.1f},{pts[k][1]:.1f}"
            for k in range(i, j + 1)
        )
        segs.append(f'<path d="{d}" class="{"line" if solid else "ghost"}"/>')
        if solid:
            areas.append(
                f'<path d="{d} L{pts[j][0]:.1f},{base:.1f} '
                f'L{pts[i][0]:.1f},{base:.1f} Z" fill="url(#acFill)"/>'
            )
        i = j

    # 孤立记录：实心点 + 金额。它和前后点之间都是虚线，
    # 但点本身是真实值，不能混进虚线里当成假设。
    anchor_dots = ""
    for idx, p in enumerate(points):
        if p["kind"] != "anchor":
            continue
        ax, ay = pts[idx]
        ly = ay + 16 if ay + 16 < base - 2 else ay - 8
        anchor_dots += (
            f'<circle cx="{ax:.1f}" cy="{ay:.1f}" r="3.2" class="dot-anchor"/>'
            f'<text class="fg-muted" x="{ax:.1f}" y="{ly:.1f}" text-anchor="middle" '
            f'font-size="9">{money(p["total_cny"], cfg, decimals=0)}</text>'
        )

    # 图例：有虚线就出现，说明「虚线 = 没有逐日数据」；
    # 有孤立记录再加一项，免得读者把实心点当成普通实测点。
    legend = ""
    if has_origin or anchors:
        legend = (
            f'<line class="legend-real" x1="{pad_l}" y1="14" x2="{pad_l + 20}" y2="14"/>'
            f'<text class="fg-muted" x="{pad_l + 26}" y="18" font-size="10">'
            f"实测记录 {len(raw)} 天</text>"
            f'<line class="legend-ghost" x1="{pad_l + 128}" y1="14" x2="{pad_l + 148}" y2="14"/>'
            f'<text class="fg-muted" x="{pad_l + 154}" y="18" font-size="10">'
            f"无逐日数据</text>"
        )
        if anchors:
            legend += (
                f'<circle cx="{pad_l + 232}" cy="14" r="3" class="dot-anchor"/>'
                f'<text class="fg-muted" x="{pad_l + 240}" y="18" font-size="10">'
                f"孤立记录 {len(anchors)} 个</text>"
            )

    # 网格与纵轴刻度（左侧，与同页其他图对齐）。
    # masked 模式下不写刻度数字——形状可以露，金额不行。
    grid: list[str] = []
    tick = y_lo
    guard = 0
    while tick <= y_hi + step * 1e-6 and guard < 12:
        y = y_at(tick)
        grid.append(
            f'<line class="grid" x1="{pad_l}" y1="{y:.1f}" x2="{pad_l + plot_w}" y2="{y:.1f}"/>'
        )
        if not masked:
            grid.append(
                f'<text class="fg-muted" x="{pad_l - 8}" y="{y + 3.5:.1f}" text-anchor="end" '
                f'font-size="10">{sym}{tick:,.0f}</text>'
            )
        tick += step
        guard += 1

    # 口径扩大 / 手动报数上调日：这些台阶不是赚来的，必须标出来。
    # 横轴按真实比例后实测段只有几十像素，标签会糊成一团——
    # 宽度不够就只画虚线，日期交给 README 图注。
    marks: list[str] = []
    show_labels = (x_at(x1) - x_at(first_real_ord)) > 240
    for idx, label in _asset_breaks(points):
        mx = pts[idx][0]
        marks.append(
            f'<line class="mark" x1="{mx:.1f}" y1="{pad_t}" x2="{mx:.1f}" y2="{base:.1f}"/>'
        )
        if not show_labels:
            continue
        anchor = "end" if mx > pad_l + plot_w * 0.7 else "start"
        tx = mx - 4 if anchor == "end" else mx + 4
        marks.append(
            f'<text class="fg-muted" x="{tx:.1f}" y="{pad_t - 9}" text-anchor="{anchor}" '
            f'font-size="9">{label}</text>'
        )

    # X 轴刻度：跨度超过 300 天时按等距时间标 4 个，
    # 否则只标首尾——实测段太窄，挤三个日期会重叠。
    # 中间刻度取整到月初，免得出现 2025-12-06 这种读起来别扭的日子。
    span_days = x1 - x0
    if span_days > 300:
        label_points = []
        for i in range(4):
            o = x0 + round(span_days * i / 3)
            if 0 < i < 3:
                d = _date.fromordinal(o)
                if d.day <= 10:
                    o = _date(d.year, d.month, 1).toordinal()
            anchor = "start" if i == 0 else ("end" if i == 3 else "middle")
            label_points.append((o, anchor))
    elif span_days > 120:
        label_points = [(x0, "start"), ((x0 + x1) // 2, "middle"), (x1, "end")]
    else:
        label_points = [(x0, "start"), (x1, "end")]
    xlabels = ""
    for o, anchor in label_points:
        if anchor == "middle" and (
            x_at(o) - x_at(x0) < 80 or x_at(x1) - x_at(o) < 80
        ):
            continue
        xlabels += (
            f'<text class="fg-muted" x="{x_at(o):.1f}" y="{height - 12}" '
            f'text-anchor="{anchor}" font-size="10">'
            f"{_date.fromordinal(o).isoformat()}</text>"
        )

    ex, ey = pts[-1]
    breaks = _asset_breaks(points)
    break_txt = "、".join(f'{points[i]["date"]} {lb}' for i, lb in breaks)
    break_desc = f"竖虚线为口径扩大或手动报数上调日：{break_txt}。" if break_txt else ""

    first_txt = money(raw[0]["total_cny"], cfg, decimals=0)
    last_txt = money(raw[-1]["total_cny"], cfg, decimals=0)
    if has_origin:
        head = (
            f"起点 {origin_date} 按 {money(origin_cny, cfg, decimals=0)} 起算，"
            f"是假设不是实测（本人当时没有记账），图上用虚线表示、不填面积；"
            f"实测从 {raw[0]['date']} 的 {first_txt} 开始，"
            f"到 {raw[-1]['date']} 的 {last_txt}，共 {len(raw)} 个实测点。"
        )
    else:
        head = (
            f"从 {raw[0]['date']} 的 {first_txt} 到 {raw[-1]['date']} 的 {last_txt}，"
            f"共 {len(raw)} 个实测点。"
        )
    axis_note = "纵轴从 0 起。" if y_lo <= 0 else "纵轴不从 0 起，按数据范围自适应。"
    anchor_txt = ""
    if anchors:
        anchor_txt = "孤立记录：" + "、".join(
            f"{a['date']} {money(a['cny'], cfg, decimals=0)}" for a in anchors
        ) + "，与相邻点之间用虚线连接（中间没有逐日数据）。"
    desc = (
        f"{head}上升同时来自入金、口径扩大与行情，不是收益率。"
        f"{anchor_txt}{break_desc}{axis_note}"
    )

    if has_origin:
        start_dots = (
            f'<circle cx="{pts[0][0]:.1f}" cy="{pts[0][1]:.1f}" r="3" class="dot-ghost"/>'
            f'<circle cx="{pts[1][0]:.1f}" cy="{pts[1][1]:.1f}" r="2.6" class="dot" opacity="0.55"/>'
        )
    else:
        start_dots = (
            f'<circle cx="{pts[0][0]:.1f}" cy="{pts[0][1]:.1f}" r="2.6" class="dot" opacity="0.55"/>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" role="img" aria-label="资产走势：账面值 {first_txt} 到 {last_txt}">
  <title>资产走势（账面值）</title>
  <desc>{desc}</desc>
  <defs>
    <linearGradient id="acFill" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" class="ac-a" stop-opacity="0.26"/>
      <stop offset="100%" class="ac-b" stop-opacity="0.02"/>
    </linearGradient>
    <style>
      .fg-muted {{ fill: #57606a; font-family: ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif; }}
      .fg-end {{ fill: #1f2328; font-family: ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif; }}
      .grid {{ stroke: #d8dee4; stroke-width: 1; stroke-dasharray: 3 4; }}
      .mark {{ stroke: #b9c0c8; stroke-width: 1; stroke-dasharray: 2 3; }}
      .line {{ fill: none; stroke: #2563eb; stroke-width: 2; stroke-linejoin: round; stroke-linecap: round; }}
      .ghost {{ fill: none; stroke: #2563eb; stroke-width: 1.6; stroke-dasharray: 5 4; opacity: 0.5; }}
      .dot {{ fill: #2563eb; }}
      .dot-anchor {{ fill: none; stroke: #2563eb; stroke-width: 2; }}
      .dot-ghost {{ fill: none; stroke: #2563eb; stroke-width: 1.6; opacity: 0.7; }}
      .legend-real {{ stroke: #2563eb; stroke-width: 2; }}
      .legend-ghost {{ stroke: #2563eb; stroke-width: 1.6; stroke-dasharray: 5 4; opacity: 0.5; }}
      .ac-a, .ac-b {{ stop-color: #2563eb; }}
      @media (prefers-color-scheme: dark) {{
        .fg-muted {{ fill: #8b949e; }}
        .fg-end {{ fill: #e6edf3; }}
        .grid {{ stroke: #30363d; }}
        .mark {{ stroke: #4d545c; }}
        .line {{ stroke: #60a5fa; }}
        .ghost {{ stroke: #60a5fa; }}
        .dot {{ fill: #60a5fa; }}
        .dot-anchor {{ stroke: #60a5fa; }}
        .dot-ghost {{ stroke: #60a5fa; }}
        .legend-real {{ stroke: #60a5fa; }}
        .legend-ghost {{ stroke: #60a5fa; }}
        .ac-a, .ac-b {{ stop-color: #60a5fa; }}
      }}
    </style>
  </defs>
  {legend}
  {''.join(grid)}
  {''.join(marks)}
  {''.join(areas)}
  {''.join(segs)}
  {anchor_dots}
  {start_dots}
  <circle cx="{ex:.1f}" cy="{ey:.1f}" r="3.6" class="dot"/>
  <text class="fg-end" x="{ex + 9:.1f}" y="{ey + 4:.1f}" font-size="11.5" font-weight="600">{money(vals[-1], cfg, decimals=0)}</text>
  {xlabels}
</svg>
"""


# ---------------------------------------------------------------- 挂图 SVG
#
# 《要钱还是要生活》第 5 步的 Wall Chart：三条线按月描点——
#   月总收入、月总支出、月投资收益；投资收益追上支出的点即 crossover。
# 只画全尺度：收入远高于支出是真实比例，不额外放大局部。


def wall_chart_svg(history: list[dict], data: dict, cfg) -> str:
    """挂图：当前实际收支 vs 投资收入，标出交叉点所需资产。

    ⚠️ 收入/支出是**当前值**画成水平线（没有逐月历史留档）；
       投资收入线由历史资产 × 当前预期年化折算，是反事实、不是历史实测收益。
       这两点必须写进图注，否则读者会当成真实历史投资收益。
    """
    wc = data.get("wall_chart") or {}
    income = wc.get("monthly_income_cny")
    expense = wc.get("monthly_expense_cny")
    rate = wc.get("expected_rate")
    if income is None or expense is None:
        return ""

    income, expense = float(income), float(expense)
    rate = float(rate) if rate else 0.0

    width, height = 680, 244
    pad_l, pad_r = 58, 66
    plot_w = width - pad_l - pad_r

    # 投资收入序列：历史资产 × 当前预期年化 ÷ 12（反事实，图注说明）
    series: list[tuple[str, float]] = []
    if rate > 0:
        for row in history:
            if row.get("date") and row.get("total_cny") is not None:
                series.append((row["date"], float(row["total_cny"]) * rate / 12))
    series.sort(key=lambda p: p[0])
    inv_max = max((v for _, v in series), default=0.0)

    # 全尺度：收入远高于支出是真实比例，不额外放大局部
    a_top, a_h = 60.0, 150.0
    a_max = max(income, expense, inv_max) * 1.12

    def ya(v: float) -> float:
        return a_top + a_h * (1 - v / a_max)

    def path(panel, col: int) -> str:
        if len(series) < 2:
            return ""
        pts = [
            (pad_l + plot_w * i / (len(series) - 1), panel(series[i][col]))
            for i in range(len(series))
        ]
        return " ".join(
            f"{'M' if i == 0 else 'L'}{x:.1f},{y:.1f}" for i, (x, y) in enumerate(pts)
        )

    inv_path = path(ya, 1)

    def hline(y: float, cls: str) -> str:
        return f'<line class="{cls}" x1="{pad_l}" y1="{y:.1f}" x2="{pad_l + plot_w}" y2="{y:.1f}"/>'

    # 网格与刻度
    grid: list[str] = []
    for step in range(5):
        r = step / 4
        y = a_top + a_h * r
        grid.append(
            f'<line class="grid" x1="{pad_l}" y1="{y:.1f}" x2="{pad_l + plot_w}" y2="{y:.1f}"/>'
        )
        grid.append(
            f'<text class="fg-muted" x="{pad_l - 8}" y="{y + 4:.1f}" text-anchor="end" '
            f'font-size="10">{money(a_max * (1 - r), cfg)}</text>'
        )

    inc_label = money(income, cfg)
    exp_label = money(expense, cfg)
    inv_now = wc.get("investment_monthly_cny")
    inv_label = money(inv_now, cfg) if inv_now is not None else "—"
    cross = wc.get("crossover_capital_cny")
    cross_txt = money(cross, cfg) if cross else "—"
    pct_txt = f"{wc['crossover_pct']:.1f}%" if wc.get("crossover_pct") is not None else "—"

    legend = (
        f'<rect x="{pad_l}" y="20" width="10" height="10" rx="2" fill="#2563eb"/>'
        f'<text class="fg-muted" x="{pad_l + 16}" y="29" font-size="11">月收入 {inc_label}</text>'
        f'<rect x="{pad_l + 170}" y="20" width="10" height="10" rx="2" fill="#dc2626"/>'
        f'<text class="fg-muted" x="{pad_l + 186}" y="29" font-size="11">月开销 {exp_label}</text>'
        f'<rect x="{pad_l + 340}" y="20" width="10" height="10" rx="2" fill="#16a34a"/>'
        f'<text class="fg-muted" x="{pad_l + 356}" y="29" font-size="11">投资收入（当前 {inv_label}）</text>'
    )

    note = (
        "收入与开销是当前值（无逐月留档），画成水平线；"
        "投资收入线由历史资产按当前预期年化折算，是反事实、不是历史实测收益。"
    )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" role="img" aria-label="挂图：月收入、月开销与投资收入">
  <title>挂图：当前实际收支与投资收入</title>
  <desc>月收入 {inc_label}，月开销 {exp_label}，投资收入 {inv_label}。交叉点：投资收入覆盖月开销需资产 {cross_txt}，当前 {pct_txt}。{note}</desc>
  <defs>
    <style>
      .fg-muted {{ fill: #57606a; font-family: ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif; }}
      .grid {{ stroke: #d8dee4; stroke-width: 1; stroke-dasharray: 3 4; }}
      .line-income {{ fill: none; stroke: #2563eb; stroke-width: 1.5; stroke-dasharray: 5 4; }}
      .line-expense {{ fill: none; stroke: #dc2626; stroke-width: 1.5; stroke-dasharray: 5 4; }}
      .line-inv {{ fill: none; stroke: #16a34a; stroke-width: 2.5; stroke-linejoin: round; stroke-linecap: round; }}
      @media (prefers-color-scheme: dark) {{
        .fg-muted {{ fill: #8b949e; }}
        .grid {{ stroke: #30363d; }}
        .line-income {{ stroke: #60a5fa; }}
        .line-expense {{ stroke: #f87171; }}
        .line-inv {{ stroke: #4ade80; }}
      }}
    </style>
  </defs>
  {legend}
  {''.join(grid)}
  {hline(ya(income), 'line-income')}
  {hline(ya(expense), 'line-expense')}
  {f'<path d="{inv_path}" class="line-inv"/>' if inv_path else ''}
  <text class="fg-muted" x="{pad_l + plot_w}" y="{ya(income) - 6:.1f}" text-anchor="end" font-size="11">月收入 {inc_label}</text>
  <text class="fg-muted" x="{pad_l + plot_w}" y="{ya(expense) - 6:.1f}" text-anchor="end" font-size="11">月开销 {exp_label}</text>
  <text class="fg-muted" x="{pad_l}" y="{height - 32}" font-size="11">交叉点：投资收入 = 月开销 {exp_label} · 需资产 {cross_txt} · 当前 {pct_txt}</text>
  <text class="fg-muted" x="{pad_l}" y="{height - 12}" font-size="10">{series[0][0] if series else ''}</text>
  <text class="fg-muted" x="{pad_l + plot_w}" y="{height - 12}" text-anchor="end" font-size="10">{series[-1][0] if series else ''}</text>
</svg>
"""
