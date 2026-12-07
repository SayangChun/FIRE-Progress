"""主入口：抓取 -> 计算 -> 落盘 -> 渲染 README。

用法：
    python scripts/update.py              # 正常跑（CI 用）
    python scripts/update.py --mock       # 用本地 fixture 跑，不联网
    python scripts/update.py --force      # 忽略变更阈值，强制重写
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import config as cfgmod  # noqa: E402
from scripts import fire as firemod  # noqa: E402
from scripts import render as rendermod  # noqa: E402
from scripts import whv as whvmod  # noqa: E402
from scripts.sources import (  # noqa: E402
    ndx100 as ndx100_src,
    price as price_src,
    sp500 as sp500_src,
)


# ------------------------------------------------------------------ 工具函数


def read_json(path: Path, default):
    if not path.exists():
        return default
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return default


def write_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
        fh.write("\n")


def read_fixture(name: str) -> str:
    # utf-8-sig：文件可能带 BOM，带与不带都能正确读取
    return (cfgmod.FIXTURES_DIR / name).read_text(encoding="utf-8-sig")


def load_fixture_json(name: str) -> dict:
    return json.loads(read_fixture(name))


# ------------------------------------------------------------------ 数据抓取


def fetch_all(cfg, mock: bool) -> tuple[dict, dict, dict]:
    """返回 (price, sp500, ndx100)。单个来源失败不阻断整体。"""
    if mock:
        print("[mock] 使用 tests/fixtures 下的样例数据")
        price = load_fixture_json("price.json")
        sp500 = load_fixture_json("sp500.json")
        ndx100 = load_fixture_json("ndx100.json")
        return price, sp500, ndx100

    price = price_src.resolve(cfg)

    if cfg.sources.sp500.get("enabled", True):
        sp500 = sp500_src.fetch(cfg.sources.sp500)
    else:
        sp500 = {"available": False, "warnings": ["标普500：已在配置中禁用"]}

    if cfg.sources.get("ndx100", {}).get("enabled", True):
        ndx100 = ndx100_src.fetch(cfg.sources.ndx100)
    else:
        ndx100 = {"available": False, "warnings": ["纳指100：已在配置中禁用"]}

    return price, sp500, ndx100


def apply_last_good(
    sp500, ndx100, previous: dict
) -> tuple[dict, dict, list[str]]:
    """某个来源挂掉时沿用上次的可用值，并明确告警——绝不用 0 冒充持仓。

    注意：必须把「替换后的对象」显式返回，否则调用方拿到的仍是原来的变量。
    """
    notes: list[str] = []
    prev_assets = (previous or {}).get("assets") or {}

    if not sp500.get("available") and prev_assets.get("sp500", {}).get("value_cny") is not None:
        sp = prev_assets["sp500"]
        sp500 = {
            "available": True,
            "market_value": sp.get("value_cny", 0.0),
            "invested": sp.get("invested_cny", 0.0),
            "profit": sp.get("profit_cny", 0.0),
            "return_rate": sp.get("return_rate"),
            "latest_nav_date": sp.get("latest_nav_date"),
            "funds": sp.get("funds", []),
            "timeline": [],
            "warnings": ["标普500：读取失败，沿用上次成功值"],
        }
        notes.append("标普500 市值取自上次成功值")

    if not ndx100.get("available") and prev_assets.get("ndx100", {}).get("value_cny") is not None:
        nd = prev_assets["ndx100"]
        ndx100 = {
            "available": True,
            "market_value": nd.get("value_cny", 0.0),
            "invested": nd.get("invested_cny", 0.0),
            "profit": nd.get("profit_cny", 0.0),
            "return_rate": nd.get("return_rate"),
            "latest_nav_date": nd.get("latest_nav_date"),
            "funds": nd.get("funds", []),
            "warnings": ["纳指100：读取失败，沿用上次成功值"],
        }
        notes.append("纳指100 市值取自上次成功值")

    return sp500, ndx100, notes


# ------------------------------------------------------------------ 快照


def upsert_snapshot(history: list[dict], data: dict) -> list[dict]:
    row = {
        "date": data["as_of_date"],
        "as_of": data["as_of"],
        "total_cny": data["assets"]["total_cny"],
        "progress_pct": data["assets"]["progress_pct"],
        # 稳定币 / 券商理财 / 人民币活钱 / 应急储备：
        # 都计入分子，逐日留档。稳定币按当日汇率折算，所以留档里能看出汇率带来的变动；
        # 券商理财按日计提利息，留档后能对上它的累计值；应急储备逐日增长 ¥0.2。
        # 旧记录没有这些字段，读的时候要容忍缺失。
        "stablecoin_cny": (data["assets"].get("stablecoin") or {}).get("value_cny"),
        "broker_wealth_cny": (data["assets"].get("broker_wealth") or {}).get(
            "value_cny"
        ),
        "cash_cny": (data["assets"].get("cash_cny") or {}).get("value_cny"),
        "emergency_reserve_cny": (data["assets"].get("emergency_reserve") or {}).get(
            "value_cny"
        ),
        "sp500_cny": data["assets"]["sp500"]["value_cny"],
        # 纳指100（2026-10-27 加入）：逐日留档，否则事后无法拆出它的贡献。
        # 旧记录没有这个字段，读的时候要容忍缺失（用 .get）。
        "ndx100_cny": (data["assets"].get("ndx100") or {}).get("value_cny"),
        "target_cny": data["fire"]["target_cny"],
        # 完全 FIRE 门槛（2026-11-05 新增）：完全不工作，资产覆盖全额月开销。
        # 与 target_cny 同源但**不扣兼职净收入**，两者都要逐日留档。
        # 旧记录没有这个字段，读的时候要容忍缺失（用 .get + 按当前门槛折算）。
        "full_fire_cny": (data.get("full_fire") or {}).get("target_cny"),
        # 出发门槛（2026-10-31 新增）：与 target_cny 同理，逐日留档。
        # 它只由医疗应急、月开销决定，不含行情——但月开销会改，
        # 所以今天不记，事后同样无法精确重建。
        # 旧记录没有这个字段，读的时候要容忍缺失（用 .get）。
        "departure_cny": (data.get("departure") or {}).get("low_cny"),
        # 当日汇率：稳定币折人民币靠它，不记下来事后无法审计
        "fx_usd_cny": (data.get("price") or {}).get("usd_cny"),
    }
    kept = [r for r in history if r.get("date") != row["date"]]
    kept.append(row)
    kept.sort(key=lambda r: r.get("date", ""))
    return kept


def is_material(
    previous: dict, data: dict, cfg, history: list[dict] | None = None
) -> tuple[bool, str]:
    """判断本次结果是否值得提交。

    五类情况必提交：
      1. 首次生成
      2. 跨天（保证进度曲线每天至少一个点）
      3. **数据源告警状态发生变化**（新增或消除）
      4. **门槛口径发生变化**（`target_cny` 或 `departure.low_cny`）
      5. **外推输入发生变化**（`projection.daily_cny` / `weighted_rate`）

    其余情况按阈值判断：阈值 = max(绝对下限, 上次总资产 × 比例)。

    为什么用比例而不是固定金额：固定金额不随资产规模变化。
    资产 ¥13k 时「变动 1 元」只占 0.007%，行情几秒就能波动这么多，
    结果就是每小时都提交（实测约 720 次/月）；等资产涨到几十万，
    同一个金额又小到失去意义。按比例设阈值才能真正「只在有意义时提交」。
    """
    if not previous:
        return True, "首次生成"
    if previous.get("as_of_date") != data["as_of_date"]:
        return True, "新的一天（保证曲线每天至少一个点）"

    # 告警状态变化也必须提交。
    # 否则会出现这种情况：某次运行数据源挂了 → README 写上告警 → 下次运行数据源恢复、
    # 但资产变动没到阈值 → 门控跳过 → README 一直挂着已经过期的告警。
    # 告警是给人看的信号，过期不消比没有更糟。
    prev_warnings = set(previous.get("warnings") or [])
    cur_warnings = set(data.get("warnings") or [])
    if prev_warnings != cur_warnings:
        added = len(cur_warnings - prev_warnings)
        removed = len(prev_warnings - cur_warnings)
        return True, f"数据源告警状态变化（新增 {added} 条、消除 {removed} 条）"

    # 口径变更也必须提交：门槛变了，曲线末端就该出现台阶。
    # ⚠️ 实际踩过：出发门槛口径一变（如出发门槛计算方式调整），
    #    但资产没动、又是同一天，门控可能判「不值得写」→ history 当天记录
    #    一直停在旧门槛，曲线末端画的是错的数。
    # 两个来源都要比：previous（latest.json）可能已被手工/上一次运行
    # 更新成新口径，而 history 当天那条还是旧值——只看前者会漏。
    cur_target = (data.get("fire") or {}).get("target_cny")
    cur_dep = (data.get("departure") or {}).get("low_cny")
    cur_full = (data.get("full_fire") or {}).get("target_cny")

    def _changed(old, new) -> bool:
        # 「有 → 无」（例如关掉出发门槛）也算变化：当天记录必须重写，
        # 否则 history 里会留着一条已经失效的 departure_cny。
        if old is None and new is None:
            return False
        if old is None or new is None:
            return True
        return abs(float(old) - float(new)) > 0.01

    def _fmt(value) -> str:
        return "—" if value is None else f"¥{float(value):,.2f}"

    prev_target = (previous.get("fire") or {}).get("target_cny")
    prev_dep = (previous.get("departure") or {}).get("low_cny")
    prev_full = (previous.get("full_fire") or {}).get("target_cny")
    # target_cny 在正常输出里一定存在；只有测试用的极简夹具可能缺，
    # 缺的时候不拿它做「有→无」判断（那不是口径变化，是数据没带）。
    if cur_target is not None and _changed(prev_target, cur_target):
        return True, f"咖啡师 FIRE 门槛变化（{_fmt(prev_target)} → {_fmt(cur_target)}）"
    if _changed(prev_dep, cur_dep):
        return True, f"出发门槛变化（{_fmt(prev_dep)} → {_fmt(cur_dep)}）"
    if cur_full is not None and _changed(prev_full, cur_full):
        return True, f"完全 FIRE 门槛变化（{_fmt(prev_full)} → {_fmt(cur_full)}）"

    last = (history or [])[-1] if history else None
    if last and last.get("date") == data["as_of_date"]:
        if cur_target is not None and _changed(last.get("target_cny"), cur_target):
            return True, (
                "当天历史记录的咖啡师 FIRE 门槛过期"
                f"（{_fmt(last.get('target_cny'))} → {_fmt(cur_target)}）"
            )
        if _changed(last.get("departure_cny"), cur_dep):
            return True, (
                "当天历史记录的出发门槛过期"
                f"（{_fmt(last.get('departure_cny'))} → {_fmt(cur_dep)}）"
            )
        if cur_full is not None and _changed(last.get("full_fire_cny"), cur_full):
            return True, (
                "当天历史记录的完全 FIRE 门槛过期"
                f"（{_fmt(last.get('full_fire_cny'))} → {_fmt(cur_full)}）"
            )

    # 外推的输入变了，也必须重写 README。
    # 定投额与预期年化都直接写在 README 的「外推」段上，但它们既不改资产、
    # 也不改三个门槛——上面四类判定一个都命中不了。改完配置若恰好遇上
    # 同一天、行情没动，门控就会判「不值得写」，README 会一直挂着旧定投额
    # 和旧的达成年限。这两项是**配置口径**，和门槛口径同等对待。
    prev_proj = previous.get("projection") or {}
    cur_proj = data.get("projection") or {}
    for key, label, tol in (
        ("daily_cny", "日定投额", 0.01),
        ("weighted_rate", "加权预期年化", 1e-6),
    ):
        old, new = prev_proj.get(key), cur_proj.get(key)
        if old is None or new is None:
            continue
        if abs(float(old) - float(new)) > tol:
            return True, f"{label}变化（{old} → {new}）"

    # 手动维护的资产虽计入分子，但「只改数量、同一天行情没动」时总资产会变，
    # 一般能过阈值；不过数量很小或汇率反向抵消时可能漏，所以显式比一次数量。
    prev_sc = ((previous.get("assets") or {}).get("stablecoin") or {}).get("total_units")
    cur_sc = ((data["assets"].get("stablecoin") or {}).get("total_units"))
    prev_cash = ((previous.get("assets") or {}).get("cash_cny") or {}).get("value_cny")
    cur_cash = ((data["assets"].get("cash_cny") or {}).get("value_cny"))
    prev_bw = ((previous.get("assets") or {}).get("broker_wealth") or {}).get("value_cny")
    cur_bw = ((data["assets"].get("broker_wealth") or {}).get("value_cny"))
    prev_em = ((previous.get("assets") or {}).get("emergency_reserve") or {}).get("value_cny")
    cur_em = ((data["assets"].get("emergency_reserve") or {}).get("value_cny"))
    for old, new, label in (
        (prev_sc, cur_sc, "稳定币数量"),
        (prev_bw, cur_bw, "券商理财余额"),
        (prev_cash, cur_cash, "活钱余额"),
        (prev_em, cur_em, "应急储备余额"),
    ):
        if (old is None) != (new is None) or (
            old is not None and new is not None and abs(float(old) - float(new)) > 0.01
        ):
            return True, f"{label}变化（{old} → {new}）"

    prev_total = ((previous.get("assets") or {}).get("total_cny")) or 0.0
    cur_total = data["assets"]["total_cny"]
    delta = abs(cur_total - prev_total)

    floor = float(cfg.automation.get("min_commit_delta_cny", 1.0))
    ratio = float(cfg.automation.get("min_commit_delta_ratio", 0.003))
    threshold = max(floor, prev_total * ratio)

    if delta >= threshold:
        return True, f"总资产变动 ¥{delta:,.2f}，达到阈值 ¥{threshold:,.2f}"
    return False, (
        f"总资产变动 ¥{delta:,.2f}，未达阈值 ¥{threshold:,.2f}"
        f"（{ratio * 100:.2f}% 与 ¥{floor:,.0f} 取大）"
    )


# ------------------------------------------------------------------ 主流程


def main() -> int:
    parser = argparse.ArgumentParser(description="更新 FIRE 进度")
    parser.add_argument("--config", default=None, help="配置文件路径")
    parser.add_argument("--mock", action="store_true", help="使用本地样例数据，不联网")
    parser.add_argument("--force", action="store_true", help="忽略变更阈值，强制重写")
    args = parser.parse_args()

    cfg = cfgmod.load(args.config)
    cfgmod.DATA_DIR.mkdir(parents=True, exist_ok=True)
    cfgmod.REPORTS_DIR.mkdir(parents=True, exist_ok=True)

    previous = read_json(cfgmod.LATEST_PATH, {})
    history = read_json(cfgmod.HISTORY_PATH, [])
    if not isinstance(history, list):
        history = []

    print("→ 抓取数据源…")
    price, sp500, ndx100 = fetch_all(cfg, args.mock)
    print(f"  USD/CNY  = {price['usd_cny']:.4f} ({price['fx_source']})")

    sp500, ndx100, fallback_notes = apply_last_good(sp500, ndx100, previous)

    # 手动报数的四项资产：零网络请求，按当日汇率折算后计入分子。
    stablecoin, broker_wealth, cash_cny, emergency_reserve = firemod.manual_assets(
        cfg, price
    )

    print("→ 计算 FIRE 进度…")
    data = firemod.compute(
        cfg,
        price=price,
        sp500=sp500,
        ndx100=ndx100,
        stablecoin=stablecoin,
        broker_wealth=broker_wealth,
        cash_cny=cash_cny,
        emergency_reserve=emergency_reserve,
        history=history,
    )

    extra_warnings: list[str] = []

    # 应急储备按「快照 + 每日固定收益」自动推算，久了会与真实余额脱节
    # （比如早把钱取出来了、或者小荷包收益调了）。超过阈值就告警——
    # 宁可吵一次，也不要看板替他凭空生息。
    _em = data["assets"].get("emergency_reserve") or {}
    _stale = _em.get("stale_warn_days")
    if _stale and int(_em.get("accrued_days") or 0) > int(_stale):
        extra_warnings.append(
            f"应急储备已 {_em['accrued_days']} 天未重报（阈值 {_stale} 天）："
            "请核对小荷包实际余额并更新 config.yaml 的 emergency_reserve"
        )

    # 券商理财到期后计提会停在 term_days（不会继续替他生息），但账面值也就此冻结。
    # 必须告警，否则看板会一直显示一笔已经到期、实际应该赎回或续投的钱。
    _bw = data["assets"].get("broker_wealth") or {}
    if _bw.get("matured"):
        extra_warnings.append(
            f"券商理财已到期（{_bw.get('maturity_date') or '—'}，本金 ¥{_bw.get('principal_cny', 0):,.2f}）："
            "计提已停止，请赎回或续投后更新 config.yaml 的 broker_wealth"
        )

    # 兜底说明排在前面，并去重（同一告警可能从来源和兜底两处各来一次）
    seen: set[str] = set()
    merged: list[str] = []
    for warn in [*fallback_notes, *extra_warnings, *data.get("warnings", [])]:
        if warn not in seen:
            seen.add(warn)
            merged.append(warn)
    data["warnings"] = merged

    fire = data["fire"]
    assets = data["assets"]
    plan = data.get("life_plan")
    if plan:
        print(f"  生活规划 = {plan.get('headline') or plan.get('profile')}")
        for group in plan.get("groups", []):
            print(f"    {group['group']}：¥{group['subtotal']:,.2f}")
        note = "（手工覆盖）" if plan.get("override") else "（逐项推导）"
        print(f"    月开销合计 = ¥{plan['monthly_expense']:,.2f}{note}")
        labor = plan.get("labor_income")
        if labor:
            print(
                f"    兼职净收入 = ¥{labor['net_monthly_cny']:,.2f}"
                f"（毛 ¥{labor['gross_monthly_cny']:,.2f}"
                f" − 消耗 ¥{labor['cost_monthly_cny']:,.2f}）"
            )
            print(f"    组合需覆盖 = ¥{plan['net_monthly_expense']:,.2f}")
        if plan.get("one_off_total"):
            print(f"    一次性支出 = ¥{plan['one_off_total']:,.2f}（不计入月开销）")
    # 目标由 target_profile 的净支出决定（见 lifeplan.target_profile_name），
    # 不是当前城市的 net_monthly_expense——两者在「阶段 A 换城市」时会不同。
    base = fire.get(
        "target_net_monthly_expense",
        fire.get("net_monthly_expense", fire["monthly_expense"]),
    )
    print(f"  目标 = ¥{fire['target_cny']:,.2f}（{base:.0f} × 12 ÷ {fire['withdrawal_rate']}）")
    print(f"  标普500 = ¥{assets['sp500']['value_cny']:,.2f}")
    if assets.get("ndx100"):
        print(f"  纳指100 = ¥{assets['ndx100']['value_cny']:,.2f}")
    sc = assets.get("stablecoin")
    if sc:
        rate_txt = (
            f"，分档加权年化 {sc['effective_rate'] * 100:.2f}%"
            if sc.get("effective_rate") is not None
            else ""
        )
        print(
            f"  稳定币 = {sc['total_units']:,.0f} × {sc['usd_cny']:.4f} "
            f"= ¥{sc['value_cny']:,.2f}{rate_txt}"
        )
    cash = assets.get("cash_cny")
    if cash:
        print(f"  人民币活钱 = ¥{cash['value_cny']:,.2f}")
    bw = assets.get("broker_wealth")
    if bw:
        print(
            f"  券商理财 = ¥{bw['value_cny']:,.2f}"
            f"（本金 ¥{bw['principal_cny']:,.2f} + 计提 ¥{bw['accrued_cny']:,.2f}，"
            f"{bw['accrued_days']}/{bw['term_days']} 天，"
            f"{bw['annual_rate'] * 100:g}% 约定年化）"
        )
    em = assets.get("emergency_reserve")
    if em:
        print(
            f"  应急储备 = ¥{em['value_cny']:,.2f}"
            f"（快照 ¥{em['base_cny']:,.2f} + ¥{em['daily_yield_cny']:g}/天 × "
            f"{em['accrued_days']} 天）"
        )
    print(f"  合计 = ¥{assets['total_cny']:,.2f}　完成度 = {assets['progress_pct']:.4f}%")

    # 毕业后 WHV 路径（2029-07 起）。⚠️ 纯展示：算的是「回国时能有多少」，
    # 那笔钱还没挣到，所以不进 total_cny、不进完成度、不进外推，
    # 也不参与 is_material 的门控判断——它变了不需要重写当天记录。
    whv_est = whvmod.estimate(
        cfg,
        assets["total_cny"],
        {
            "coffee_cny": fire["target_cny"],
            "full_cny": (data.get("full_fire") or {}).get("target_cny"),
        },
    )
    if whv_est:
        data["whv"] = whv_est
        for row in whv_est.get("plan_rows") or []:
            print(
                f"  WHV {row['label']} {row['months']} 个月（中性档）"
                f"= ¥{row['total_cny']:,.2f}"
            )

    material, reason = is_material(previous, data, cfg, history)
    if not material and not args.force:
        print(f"→ 跳过写入：{reason}")
        return 0
    if not material:
        print(f"→ 强制写入（忽略阈值：{reason}）")
    else:
        print(f"→ 写入（{reason}）")

    history = upsert_snapshot(history, data)
    data["history_days"] = len(history)
    write_json(cfgmod.HISTORY_PATH, history)
    write_json(cfgmod.LATEST_PATH, data)

    if cfg.display.get("show_progress_bar", True):
        # 有 departure 数据时画双线（出发门槛 / 不工作门槛），
        # 否则退回单条 FIRE 完成度，行为与旧口径完全一致。
        svg = rendermod.dual_progress_svg(data, cfg) or rendermod.progress_svg(data, cfg)
        (cfgmod.REPORTS_DIR / "progress.svg").write_text(svg, encoding="utf-8")
        print("→ 已写出 reports/progress.svg")

    if cfg.display.get("show_curve", True):
        svg = rendermod.curve_svg(
            history,
            cfg,
            (data.get("departure") or {}).get("low_cny"),
            (data.get("full_fire") or {}).get("target_cny"),
        )
        (cfgmod.REPORTS_DIR / "curve.svg").write_text(svg, encoding="utf-8")
        print(f"→ 已写出 reports/curve.svg（{len(history)} 个数据点）")

    if cfg.display.get("show_assets_curve", True):
        svg = rendermod.assets_curve_svg(history, cfg)
        (cfgmod.REPORTS_DIR / "assets.svg").write_text(svg, encoding="utf-8")
        print(f"→ 已写出 reports/assets.svg（{len(history)} 个数据点）")

    if cfg.display.get("show_wall_chart", True) and data.get("wall_chart"):
        svg = rendermod.wall_chart_svg(history, data, cfg)
        if svg:
            (cfgmod.REPORTS_DIR / "wall_chart.svg").write_text(svg, encoding="utf-8")
            print("→ 已写出 reports/wall_chart.svg")

    block = rendermod.render_block(data, cfg, history)
    readme_path = ROOT / "README.md"
    existing = readme_path.read_text(encoding="utf-8") if readme_path.exists() else ""
    if rendermod.START_MARK in existing:
        merged_readme = rendermod.merge_readme(existing, block)
    else:
        merged_readme = rendermod.default_readme(
            block,
            cfg,
            fire["monthly_expense"],
            fire["net_monthly_expense"],
            data.get("departure"),
        )
    readme_path.write_text(merged_readme, encoding="utf-8")
    print("→ 已更新 README.md")

    if data["warnings"]:
        print("⚠️ 告警：")
        for warn in data["warnings"]:
            print(f"   - {warn}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
