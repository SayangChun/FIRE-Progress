"""每日邮件摘要：读 data/ 下已提交的快照，组装并发送一封日报邮件。

为什么只读落盘数据、不重新抓行情：

  README 与静态页都渲染自 data/latest.json。邮件若再抓一次行情，
  同一分钟内就会出现「邮件一个数、README 另一个数」——口径分叉
  比数字旧几个小时更伤信任。行情由主工作流按小时抓取并提交，
  邮件读到的永远是同一套已提交的数字。

「当日收益」的口径：

  当前快照 vs history 里上一条**早于当天**的记录。两点之间的差额
  混合了净值日变动、汇率折算变动与按日计提，统一表述为
  「较上一条记录（YYYY-MM-DD）」，不假装它是收盘价差。

工程约束：

  - 凭证（SMTP 授权码、收件地址）只走环境变量（CI 里是 GitHub Secrets），
    绝不写进仓库；没配凭证就跳过，本地与 CI 都不会因此失败。
  - 被动收入只是展示，绝不参与 FIRE 目标；必须带提取率（4.3%）对照。
  - HTML 涨跌颜色遵守 A 股习惯：涨红跌绿。

用法：
    python scripts/notify.py             # 配好凭证就发送；没配就跳过
    python scripts/notify.py --dry-run   # 只打印邮件内容，不发送

环境变量：
    NOTIFY_MAIL_HOST   SMTP 服务器（QQ 邮箱 smtp.qq.com、163 邮箱 smtp.163.com）
    NOTIFY_MAIL_PORT   端口，默认 465（SSL）；587（STARTTLS）亦可
    NOTIFY_MAIL_USER   发件邮箱
    NOTIFY_MAIL_PASS   SMTP 授权码（不是网页登录密码）
    NOTIFY_MAIL_TO     收件邮箱，多个用英文逗号分隔
"""

from __future__ import annotations

import argparse
import html as html_mod
import json
import smtplib
import sys
from datetime import datetime
from email.header import Header
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import formataddr
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import config as cfgmod  # noqa: E402
from scripts import fmt  # noqa: E402

# (latest.assets 的 key, history 行的字段, 展示名)。
# history 的字段名由 update.upsert_snapshot 决定，这里只读不写。
ASSET_ROWS = [
    ("sp500", "sp500_cny", "标普500"),
    ("ndx100", "ndx100_cny", "纳指100"),
    ("stablecoin", "stablecoin_cny", "稳定币"),
    ("broker_wealth", "broker_wealth_cny", "券商理财"),
    ("cash_cny", "cash_cny", "人民币活钱"),
    ("emergency_reserve", "emergency_reserve_cny", "应急储备"),
]

# A 股习惯：涨红跌绿，持平灰。
UP_COLOR = "#c0392b"
DOWN_COLOR = "#1e8449"
FLAT_COLOR = "#888888"


def read_json(path: Path, default):
    if not path.exists():
        return default
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return default


# ------------------------------------------------------------------ 格式化


def _masked(cfg) -> bool:
    return cfg.privacy.get("mode") == "masked"


def fmt_delta(delta, cfg) -> str:
    """差额：+¥27.04 / -¥3.12 / ±¥0.00；masked 模式不显示金额；无基准显示 —。"""
    if delta is None:
        return "—"
    if _masked(cfg):
        return "已隐藏"
    if abs(delta) < 0.005:
        return "±¥0.00"
    sign = "+" if delta > 0 else "-"
    return f"{sign}¥{abs(delta):,.2f}"


def fmt_pct(delta, base) -> str:
    """差额百分比（不带括号）：+0.09%；无基准、基数为 0 或零变动时为空。"""
    if delta is None or base is None or base == 0 or delta == 0:
        return ""
    pct = delta / base * 100.0
    sign = "+" if pct >= 0 else "-"
    return f"{sign}{abs(pct):.2f}%"


def delta_pair(delta, base, cfg) -> str:
    """「差额，百分比」合成一段：+¥27.04，+0.09%；±¥0.00；masked 时 已隐藏，+0.09%。"""
    amount = fmt_delta(delta, cfg)
    pct = fmt_pct(delta, base)
    if not pct:
        return amount
    return f"{amount}，{pct}"


# ------------------------------------------------------------------ 数据组装


def previous_row(history: list[dict], as_of_date: str) -> dict | None:
    """history 里早于当天的最后一条记录（基准）。

    只取严格早于 as_of_date 的行：当天的行与 latest.json 是同一时点的数据，
    拿它当基准差额恒为 0，没有信息量。
    """
    rows = sorted((r for r in history if r.get("date")), key=lambda r: r["date"])
    older = [r for r in rows if r["date"] < as_of_date]
    return older[-1] if older else None


def asset_deltas(data: dict, prev: dict | None) -> list[dict]:
    """每个分项的当前值、基准值与差额。缺数据的项给 None，不猜 0。"""
    assets = data.get("assets") or {}
    rows = []
    for key, field, label in ASSET_ROWS:
        cur = (assets.get(key) or {}).get("value_cny")
        base = prev.get(field) if prev else None
        delta = None
        if cur is not None and base is not None:
            delta = float(cur) - float(base)
        rows.append({"key": key, "label": label, "cur": cur, "base": base, "delta": delta})
    return rows


def goal_rows(data: dict) -> list[dict]:
    """三个门槛的进度行；goals 缺失时按门槛字段手工拼（兜底极简数据）。"""
    items = ((data.get("goals") or {}).get("items")) or []
    rows = [
        {
            "label": g.get("label") or g.get("key") or "目标",
            "pct": g.get("progress_pct"),
            "remaining": g.get("remaining_cny"),
            "reached": bool(g.get("reached")),
            "primary": bool(g.get("is_primary")),
        }
        for g in items
    ]
    if rows:
        return rows

    assets = data.get("assets") or {}
    total = assets.get("total_cny")
    fire = data.get("fire") or {}
    dep = data.get("departure") or {}
    out: list[dict] = []
    if total is not None and dep.get("low_cny") is not None:
        out.append({
            "label": "出发门槛",
            "pct": (dep.get("progress_low") or 0) * 100,
            "remaining": dep["low_cny"] - total,
            "reached": total >= dep["low_cny"],
            "primary": True,
        })
    if total is not None and fire.get("target_cny") is not None:
        out.append({
            "label": "咖啡师 FIRE",
            "pct": assets.get("progress_pct") or 0,
            "remaining": fire["target_cny"] - total,
            "reached": total >= fire["target_cny"],
            "primary": False,
        })
    full = (data.get("full_fire") or {}).get("target_cny") or fire.get("full_fire_target_cny")
    if total is not None and full is not None:
        out.append({
            "label": "完全 FIRE",
            "pct": total / full * 100,
            "remaining": full - total,
            "reached": total >= full,
            "primary": False,
        })
    return out


def passive_summary(data: dict, cfg) -> str | None:
    """被动收入一句话摘要；None = 配置缺项或开关关闭，不出这一节。"""
    pi = data.get("passive_income")
    if not pi:
        return None
    rate = pi.get("withdrawal_rate")
    rate_txt = f"{float(rate) * 100:g}%" if rate is not None else "4.3%"
    return (
        f"每小时 {fmt.money(pi.get('hourly_cny'), cfg, decimals=3)}"
        f" ≈ 每天 {fmt.money(pi.get('daily_cny'), cfg, decimals=2)}；"
        f"区间 {fmt.money(pi.get('hourly_low_cny'), cfg, decimals=3)}"
        f"–{fmt.money(pi.get('hourly_high_cny'), cfg, decimals=3)}；"
        f"{rate_txt} 提取率对照 {fmt.money(pi.get('hourly_at_withdrawal_cny'), cfg, decimals=3)}"
    )


# ------------------------------------------------------------------ 邮件内容


def build_subject(latest: dict, history: list[dict], cfg) -> str:
    """主题：full 模式带总资产与变动；masked 模式只带主进度百分比。"""
    date = latest.get("as_of_date") or "未知日期"
    assets = latest.get("assets") or {}
    total = assets.get("total_cny")
    prev = previous_row(history, date)
    total_delta = None
    if total is not None and prev and prev.get("total_cny") is not None:
        total_delta = float(total) - float(prev["total_cny"])

    if _masked(cfg):
        goals = goal_rows(latest)
        primary = next((g for g in goals if g["primary"]), None)
        if primary and primary["pct"] is not None:
            return f"FIRE 日报 {date}：{primary['label']} {float(primary['pct']):.2f}%"
        return f"FIRE 日报 {date}"
    if total is None:
        return f"FIRE 日报 {date}"
    if total_delta is not None:
        return (
            f"FIRE 日报 {date}：总资产 {fmt.money(total, cfg)}"
            f"（{delta_pair(total_delta, prev['total_cny'], cfg)}）"
        )
    return f"FIRE 日报 {date}：总资产 {fmt.money(total, cfg)}"


def build_digest(latest: dict, history: list[dict], cfg) -> tuple[str, str, str]:
    """返回 (subject, text, html)。纯函数：不读时钟、不联网。"""
    date = latest.get("as_of_date") or "未知日期"
    time_part = ""
    if latest.get("as_of"):
        try:
            time_part = datetime.fromisoformat(str(latest["as_of"])).strftime("%H:%M")
        except ValueError:
            time_part = ""
    stamp = f"{date} {time_part}".strip()

    assets = latest.get("assets") or {}
    total = assets.get("total_cny")
    prev = previous_row(history, date)
    base_date = prev.get("date") if prev else None
    total_delta = None
    if total is not None and prev and prev.get("total_cny") is not None:
        total_delta = float(total) - float(prev["total_cny"])

    subject = build_subject(latest, history, cfg)

    # ---- 纯文本 ----
    lines: list[str] = [f"FIRE 日报 · {date}", f"数据时点：{stamp}（北京时间）", ""]
    lines.append("【总资产】" + (fmt.money(total, cfg) if total is not None else "—"))
    if prev and total_delta is not None:
        lines.append(
            f"较上一条记录（{base_date}）："
            f"{delta_pair(total_delta, prev.get('total_cny'), cfg)}"
        )
    elif prev:
        lines.append(f"较上一条记录（{base_date}）：—")

    lines.append("")
    lines.append(f"【分项】较上一条记录（{base_date or '无基准'}）")
    for row in asset_deltas(latest, prev):
        fx = "，汇率折算" if row["key"] == "stablecoin" and row["delta"] else ""
        cur_txt = fmt.money(row["cur"], cfg)
        lines.append(f"{row['label']}：{cur_txt}（{delta_pair(row['delta'], row['base'], cfg)}{fx}）")

    goals = goal_rows(latest)
    lines.append("")
    lines.append("【进度】")
    for g in goals:
        pct_txt = f"{float(g['pct']):.2f}%" if g["pct"] is not None else "—"
        if g["reached"]:
            lines.append(f"{g['label']}：{pct_txt}，已达成")
        else:
            rem = fmt.money(g["remaining"], cfg) if g["remaining"] is not None else "—"
            lines.append(f"{g['label']}：{pct_txt}（还差 {rem}）")

    passive = passive_summary(latest, cfg)
    if passive:
        lines.append("")
        lines.append("【被动收入】（假设性测算，绝不参与 FIRE 目标）")
        lines.append(passive)

    warns = [w for w in (latest.get("warnings") or []) if w]
    if warns:
        lines.append("")
        lines.append("【告警】")
        lines.extend(f"- {w}" for w in warns)

    site = (cfg.get("display") or {}).get("site_url")
    lines.append("")
    if site:
        lines.append(f"数据看板：{site}")
    lines.append("本邮件由 FIRE-Progress 自动发送；数字与 README/看板同源同口径。")
    text = "\n".join(lines)

    # ---- HTML ----
    esc = html_mod.escape

    def delta_cell(delta, base) -> str:
        if delta is None:
            return f"<td style=\"text-align:right;color:{FLAT_COLOR};\">—</td>"
        color = UP_COLOR if delta > 0 else (DOWN_COLOR if delta < 0 else FLAT_COLOR)
        return (
            f"<td style=\"text-align:right;color:{color};\">"
            f"{esc(delta_pair(delta, base, cfg))}</td>"
        )

    def row_html(label, amount, delta, base, bold=False) -> str:
        weight = "font-weight:600;" if bold else ""
        return (
            "<tr>"
            f"<td style=\"padding:6px 0;color:#555;{weight}\">{esc(label)}</td>"
            f"<td style=\"text-align:right;{weight}\">{esc(amount)}</td>"
            f"{delta_cell(delta, base)}"
            "</tr>"
        )

    total_base = prev.get("total_cny") if prev else None
    rows_html = [row_html("总资产", fmt.money(total, cfg), total_delta, total_base, bold=True)]
    for row in asset_deltas(latest, prev):
        rows_html.append(row_html(row["label"], fmt.money(row["cur"], cfg), row["delta"], row["base"]))

    goals_html = []
    for g in goals:
        pct_txt = f"{float(g['pct']):.2f}%" if g["pct"] is not None else "—"
        if g["reached"]:
            tail = "，已达成"
        elif g["remaining"] is not None:
            tail = f"，还差 {esc(fmt.money(g['remaining'], cfg))}"
        else:
            tail = ""
        goals_html.append(f"<li>{esc(g['label'])}：<b>{pct_txt}</b>{tail}</li>")

    passive_html = ""
    if passive:
        passive_html = (
            "<p style=\"margin:14px 0 0;color:#555;font-size:12px;\">"
            "被动收入（假设性测算，绝不参与 FIRE 目标）：<br>"
            f"{esc(passive)}</p>"
        )

    warn_html = ""
    if warns:
        items = "".join(f"<li>{esc(w)}</li>" for w in warns)
        warn_html = (
            "<div style=\"margin:14px 0 0;background:#fff4e5;border-left:4px solid #e67e22;"
            "padding:8px 12px;font-size:12px;\"><b>告警</b>"
            f"<ul style=\"margin:4px 0 0;padding-left:18px;\">{items}</ul></div>"
        )

    html_body = (
        "<html><body style=\"margin:0;padding:16px;background:#f5f5f5;\">"
        "<div style=\"max-width:480px;margin:0 auto;background:#fff;border:1px solid #e5e5e5;"
        "border-radius:8px;padding:20px;font-family:-apple-system,'PingFang SC',"
        "'Hiragino Sans GB','Microsoft YaHei',sans-serif;color:#1a1a1a;font-size:14px;"
        "line-height:1.6;\">"
        f"<h2 style=\"margin:0 0 4px;font-size:17px;\">FIRE 日报 · {esc(date)}</h2>"
        f"<p style=\"margin:0 0 16px;color:#888;font-size:12px;\">数据时点：{esc(stamp)}（北京时间）</p>"
        f"<table style=\"border-collapse:collapse;width:100%;font-size:13px;\">{''.join(rows_html)}</table>"
        "<h3 style=\"margin:16px 0 6px;font-size:14px;\">进度</h3>"
        f"<ul style=\"margin:0;padding-left:18px;\">{''.join(goals_html)}</ul>"
        f"{passive_html}{warn_html}"
        "<p style=\"margin:16px 0 0;color:#999;font-size:11px;\">"
        f"数字与 <a href=\"{esc(site or '')}\">FIRE 看板</a> 同源同口径；本邮件由 FIRE-Progress 自动发送。</p>"
        "</div></body></html>"
    )

    return subject, text, html_body


# ------------------------------------------------------------------ 发送


def build_message(subject: str, text: str, html_body: str, sender: str, to_list: list[str]) -> MIMEMultipart:
    msg = MIMEMultipart("alternative")
    msg["Subject"] = Header(subject, "utf-8")
    msg["From"] = formataddr((str(Header("FIRE 日报", "utf-8")), sender))
    msg["To"] = ", ".join(to_list)
    msg.attach(MIMEText(text, "plain", "utf-8"))
    msg.attach(MIMEText(html_body, "html", "utf-8"))
    return msg


def send_mail(host: str, port: int, user: str, password: str, msg: MIMEMultipart, to_list: list[str]) -> None:
    if port == 465:
        server = smtplib.SMTP_SSL(host, port, timeout=30)
    else:
        server = smtplib.SMTP(host, port, timeout=30)
        server.starttls()
    try:
        server.login(user, password)
        server.sendmail(user, to_list, msg.as_string())
    finally:
        server.quit()


# ------------------------------------------------------------------ 主流程


def main() -> int:
    parser = argparse.ArgumentParser(description="发送每日 FIRE 摘要邮件")
    parser.add_argument("--config", default=None, help="配置文件路径")
    parser.add_argument("--dry-run", action="store_true", help="只打印邮件内容，不发送")
    args = parser.parse_args()

    cfg = cfgmod.load(args.config)
    notify_cfg = cfg.get("notify") or {}
    if not notify_cfg.get("enabled", True):
        print("notify.enabled=false，跳过邮件摘要")
        return 0

    host = cfgmod.env("NOTIFY_MAIL_HOST")
    user = cfgmod.env("NOTIFY_MAIL_USER")
    password = cfgmod.env("NOTIFY_MAIL_PASS")
    to_raw = cfgmod.env("NOTIFY_MAIL_TO")

    latest = read_json(cfgmod.LATEST_PATH, None)
    history = read_json(cfgmod.HISTORY_PATH, [])
    if not isinstance(history, list):
        history = []
    if not isinstance(latest, dict) or not (latest.get("assets") or {}).get("total_cny"):
        print("data/latest.json 缺失或无资产数据，无法发送（先跑 scripts/update.py）")
        return 1

    subject, text, html_body = build_digest(latest, history, cfg)

    # --dry-run 在凭证检查之前：本地没配 Secrets 也能预览邮件内容。
    if args.dry_run:
        print(f"主题：{subject}")
        print("-" * 46)
        print(text)
        print("-" * 46)
        print(f"（HTML 版本已生成，{len(html_body)} 字符；--dry-run 不发送）")
        return 0

    if not (host and user and password and to_raw):
        print("未配置邮件凭证（NOTIFY_MAIL_HOST / USER / PASS / TO），跳过发送")
        return 0
    try:
        port = int(cfgmod.env("NOTIFY_MAIL_PORT", "") or 465)
    except ValueError:
        port = 465
    to_list = [x.strip() for x in to_raw.split(",") if x.strip()]

    msg = build_message(subject, text, html_body, user, to_list)
    try:
        send_mail(host, port, user, password, msg, to_list)
    except Exception:
        import traceback

        print("邮件发送失败：")
        print(traceback.format_exc())
        return 1
    print(f"已发送每日摘要邮件 → {', '.join(to_list)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
