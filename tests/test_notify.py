"""每日邮件摘要（notify.py）的回归测试。

邮件是最容易「悄悄算错」的展示面——发出去就收不回，而收件人往往只扫一眼。
钉住这几条：

  1. 基准选取：只取 history 里**严格早于当天**的记录。当天的行与 latest
     是同一时点，拿它当基准差额恒为 0，没有信息量。
  2. 差额口径：+¥27.04（+0.09%）这样的「金额，百分比」对；零变动 ±¥0.00；
     无基准 —。缺数据给 None，不猜 0。
  3. 隐私：masked 模式下金额一律「已隐藏」，但百分比与进度保留
     （与 README 的 masked 口径一致：只显示百分比与进度条）。
  4. 被动收入只做展示、绝不参与 FIRE 目标，且必须带提取率（4.3%）对照。
  5. HTML 涨跌颜色遵守 A 股习惯：涨红跌绿；告警内容必须 HTML 转义。
  6. MIME 组装：UTF-8 编码的主题、正确的发件人/收件人、text 与 html 两个部分。
  7. 全程不联网、不读真实时钟：日期一律来自数据本身（as_of_date / history.date）。

运行：python tests/test_notify.py
"""

import sys
from email.header import decode_header
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import config as cfgmod  # noqa: E402
from scripts import notify as notify_mod  # noqa: E402

cfg = cfgmod.load()
MASKED_CFG = cfgmod.Config({**cfg, "privacy": {"mode": "masked"}})

failures: list[str] = []


def ok(label: str, cond: bool, extra: str = "") -> None:
    if cond:
        print(f"  ok   {label}")
    else:
        print(f"  FAIL {label}" + (f" -- {extra}" if extra else ""))
        failures.append(label)


LATEST = {
    "as_of": "2027-01-01T21:30:00+08:00",
    "as_of_date": "2027-01-01",
    "assets": {
        "total_cny": 29550.19,
        "progress_pct": 39.8076,
        "sp500": {"value_cny": 1600.98},
        "ndx100": {"value_cny": 4210.64},
        "stablecoin": {"value_cny": 6755.84},
        "broker_wealth": {"value_cny": 10027.40},
        "cash_cny": {"value_cny": 2949.13},
        "emergency_reserve": {"value_cny": 4006.20},
    },
    "fire": {"target_cny": 74232.56, "full_fire_target_cny": 363069.77},
    "departure": {"low_cny": 53903.0, "progress_low": 0.54821},
    "goals": {
        "primary": "departure",
        "items": [
            {"key": "departure", "label": "出发门槛", "target_cny": 53903.0,
             "progress_pct": 54.821, "remaining_cny": 24352.81, "reached": False,
             "is_primary": True},
            {"key": "coffee_fire", "label": "咖啡师 FIRE 门槛", "target_cny": 74232.56,
             "progress_pct": 39.8076, "remaining_cny": 44682.37, "reached": False,
             "is_primary": False},
            {"key": "full_fire", "label": "完全 FIRE 门槛", "target_cny": 363069.77,
             "progress_pct": 8.139, "remaining_cny": 333519.58, "reached": False,
             "is_primary": False},
        ],
    },
    "passive_income": {
        "hourly_cny": 0.165347, "daily_cny": 3.96833,
        "hourly_low_cny": 0.084481, "hourly_high_cny": 0.187667,
        "hourly_at_withdrawal_cny": 0.125387, "withdrawal_rate": 0.043,
    },
    "warnings": ["纳指100：读取失败，沿用上次成功值"],
}

HISTORY = [
    {"date": "2026-12-30", "total_cny": 29500.00, "sp500_cny": 1610.00,
     "ndx100_cny": 4180.00, "stablecoin_cny": 6740.00, "broker_wealth_cny": 10025.20,
     "cash_cny": 2949.13, "emergency_reserve_cny": 4005.80},
    {"date": "2026-12-31", "total_cny": 29523.15, "sp500_cny": 1604.10,
     "ndx100_cny": 4198.09, "stablecoin_cny": 6747.63, "broker_wealth_cny": 10026.30,
     "cash_cny": 2949.13, "emergency_reserve_cny": 4006.00},
    # 当天也有记录（material 提交会重写当天行）——基准绝不能选它
    {"date": "2027-01-01", "total_cny": 29550.19, "sp500_cny": 1600.98,
     "ndx100_cny": 4210.64, "stablecoin_cny": 6755.84, "broker_wealth_cny": 10027.40,
     "cash_cny": 2949.13, "emergency_reserve_cny": 4006.20},
]

print("基准选取：只取严格早于当天的记录")
prev = notify_mod.previous_row(HISTORY, "2027-01-01")
ok("基准是 2026-12-31（跳过当天自己的行）", prev is not None and prev["date"] == "2026-12-31",
   str(prev and prev["date"]))
ok("history 乱序也能取对基准", notify_mod.previous_row(HISTORY[::-1], "2027-01-01")["date"] == "2026-12-31")
ok("只有当天记录时基准为 None", notify_mod.previous_row(HISTORY[-1:], "2027-01-01") is None)
ok("history 为空时基准为 None", notify_mod.previous_row([], "2027-01-01") is None)

print()
print("差额格式：金额，百分比；零变动与无基准")
ok("正差额 +¥27.04", notify_mod.fmt_delta(27.04, cfg) == "+¥27.04", notify_mod.fmt_delta(27.04, cfg))
ok("负差额 -¥3.12", notify_mod.fmt_delta(-3.12, cfg) == "-¥3.12")
ok("零变动 ±¥0.00", notify_mod.fmt_delta(0.0, cfg) == "±¥0.00")
ok("无基准 —", notify_mod.fmt_delta(None, cfg) == "—")
ok("百分比 +0.09%", notify_mod.fmt_pct(27.04, 29523.15) == "+0.09%",
   notify_mod.fmt_pct(27.04, 29523.15))
ok("百分比 -0.19%", notify_mod.fmt_pct(-3.12, 1604.10) == "-0.19%")
ok("基数为 0 时不给百分比（除零）", notify_mod.fmt_pct(1.0, 0) == "")
ok("delta 为 None 时不给百分比", notify_mod.fmt_pct(None, 100.0) == "")
ok("合成对：+¥27.04，+0.09%",
   notify_mod.delta_pair(27.04, 29523.15, cfg) == "+¥27.04，+0.09%",
   notify_mod.delta_pair(27.04, 29523.15, cfg))
ok("零变动只有金额没有百分比", notify_mod.delta_pair(0.0, 100.0, cfg) == "±¥0.00")

print()
print("主题：full 带金额，masked 只带进度")
subject, text, html = notify_mod.build_digest(LATEST, HISTORY, cfg)
ok("主题含日期", "2027-01-01" in subject, subject)
ok("主题带总资产与变动（精确匹配）",
   subject == "FIRE 日报 2027-01-01：总资产 ¥29,550.19（+¥27.04，+0.09%）", subject)
m_subject, m_text, m_html = notify_mod.build_digest(LATEST, HISTORY, MASKED_CFG)
ok("masked 主题只带主进度百分比",
   m_subject == "FIRE 日报 2027-01-01：出发门槛 54.82%", m_subject)
ok("masked 主题不含金额", "¥" not in m_subject, m_subject)

print()
print("正文：总资产、分项、汇率折算标注")
ok("总资产行", "【总资产】¥29,550.19" in text, text[:200])
ok("基准日期标注（较上一条记录）", "较上一条记录（2026-12-31）：+¥27.04，+0.09%" in text)
ok("标普500 行（负差额）", "标普500：¥1,600.98（-¥3.12，-0.19%）" in text)
ok("纳指100 行", "纳指100：¥4,210.64（+¥12.55，+0.30%）" in text)
ok("稳定币行带汇率折算标注", "稳定币：¥6,755.84（+¥8.21，+0.12%，汇率折算）" in text)
ok("券商理财行", "券商理财：¥10,027.40（+¥1.10，+0.01%）" in text)
ok("活钱零变动", "人民币活钱：¥2,949.13（±¥0.00）" in text)
ok("应急储备行", "应急储备：¥4,006.20（+¥0.20，+0.00%）" in text)
ok("数据时点含北京时间标注", "数据时点：2027-01-01 21:30（北京时间）" in text)

print()
print("正文：进度三条线")
ok("出发门槛（主进度）", "出发门槛：54.82%（还差 ¥24,352.81）" in text)
ok("咖啡师 FIRE", "咖啡师 FIRE 门槛：39.81%（还差 ¥44,682.37）" in text)
ok("完全 FIRE", "完全 FIRE 门槛：8.14%（还差 ¥333,519.58）" in text)

reached = cfgmod.Config({**LATEST})
reached["goals"] = {"primary": "departure",
                    "items": [{**LATEST["goals"]["items"][0], "reached": True}]}
r_subject, r_text, _ = notify_mod.build_digest(reached, HISTORY, cfg)
ok("目标达成时显示「已达成」", "出发门槛：54.82%，已达成" in r_text, r_text[r_text.index("【进度】"):][:80])
ok("达成后不再显示「还差」", "还差 ¥24,352.81" not in r_text)

print()
print("正文：被动收入与告警")
ok("被动收入每小时值", "每小时 ¥0.165 ≈ 每天 ¥3.97" in text)
ok("被动收入带 4.3% 提取率对照", "4.3% 提取率对照 ¥0.125" in text)
ok("被动收入标注不参与 FIRE 目标", "绝不参与 FIRE 目标" in text)
ok("告警进入正文", "【告警】" in text and "- 纳指100：读取失败，沿用上次成功值" in text)

no_warn = cfgmod.Config({**LATEST, "warnings": []})
_, nw_text, _ = notify_mod.build_digest(no_warn, HISTORY, cfg)
ok("无告警时不出现告警节", "【告警】" not in nw_text)

no_passive = cfgmod.Config({**LATEST, "passive_income": None})
_, np_text, _ = notify_mod.build_digest(no_passive, HISTORY, cfg)
ok("被动收入缺项时不出现该节", "【被动收入】" not in np_text)

print()
print("正文：goals 缺失时兜底拼接")
no_goals = cfgmod.Config({k: v for k, v in LATEST.items() if k != "goals"})
fallback = notify_mod.goal_rows(no_goals)
ok("兜底仍有三条门槛", len(fallback) == 3, str([g["label"] for g in fallback]))
ok("兜底第一条是出发门槛（主进度）",
   fallback[0]["label"] == "出发门槛" and fallback[0]["primary"] is True)
ok("兜底咖啡师目标等于 fire.target_cny",
   notify_mod.fmt_pct(fallback[1]["remaining"], 1) == "+0.00%" or fallback[1]["remaining"] == 74232.56 - 29550.19,
   str(fallback[1]["remaining"]))
_, ng_text, _ = notify_mod.build_digest(no_goals, HISTORY, cfg)
ok("兜底正文仍含进度", "咖啡师 FIRE：39.81%" in ng_text)

print()
print("masked 模式：金额隐藏、百分比保留")
ok("masked 正文不含总资产金额", "29,550.19" not in m_text)
ok("masked 正文金额替换为「已隐藏」", "已隐藏" in m_text)
ok("masked 正文保留进度百分比", "出发门槛：54.82%" in m_text)
ok("masked HTML 也不含金额", "29,550.19" not in m_html)

print()
print("HTML：涨红跌绿、转义、看板链接")
ok("正差额用涨红", notify_mod.UP_COLOR in html)
ok("负差额用跌绿", notify_mod.DOWN_COLOR in html)
ok("HTML 含看板链接", (cfg.get("display") or {}).get("site_url") in html)
ok("HTML 含总资产表行", ">总资产</td>" in html and ">¥29,550.19</td>" in html)

bad_warn = cfgmod.Config({**LATEST, "warnings": ["数据源异常 <script>alert(1)</script>"]})
_, _, bw_html = notify_mod.build_digest(bad_warn, HISTORY, cfg)
ok("告警内容已 HTML 转义", "&lt;script&gt;" in bw_html and "<script>alert(1)</script>" not in bw_html)

print()
print("MIME 组装：UTF-8 主题、发件人、收件人、两个部分")
msg = notify_mod.build_message(subject, text, html, "bot@qq.com", ["a@qq.com", "b@163.com"])
decoded = "".join(
    part.decode(enc or "utf-8") if isinstance(part, bytes) else part
    for part, enc in decode_header(str(msg["Subject"]))
)
ok("主题解码后与原文一致", decoded == subject, decoded)
ok("发件人是 SMTP 认证账号", "bot@qq.com" in str(msg["From"]), str(msg["From"]))
ok("收件人列表完整", "a@qq.com" in str(msg["To"]) and "b@163.com" in str(msg["To"]))
types = [p.get_content_type() for p in msg.walk() if p.get_content_type() in ("text/plain", "text/html")]
ok("同时含 text/plain 与 text/html", types == ["text/plain", "text/html"], str(types))
plain_part = next(p for p in msg.walk() if p.get_content_type() == "text/plain")
ok("纯文本部分与 digest 一致", plain_part.get_payload(decode=True).decode("utf-8") == text)

print()
if failures:
    print(f"失败 {len(failures)} 项：")
    for f in failures:
        print(f"  - {f}")
    sys.exit(1)
print(f"全部通过（主题：{subject}）")
