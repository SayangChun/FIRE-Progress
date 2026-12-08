"""时间独立性守则：测试不许读真实时钟。

为什么需要这一条：

  券商理财（起息日 + 按天计提）和应急储备（快照日 + 按天计提）的金额，
  都随「今天」变化。测试里一旦漏传 today，断言就会随真实时间漂移——
  在某个特定日期之前一直通过，过了那天就永久失败。

  2026-12-08 的 CI 就是这么红的：起息日当天 accrued_days = 0，
  「起息当天 == 本金」通过；第二天起累计 1 天（¥10,001.10），
  这条断言此后每天都会失败，而代码本身一行没错。

本测试做两件事：

  1. 静态扫描 tests/ 下所有测试文件，禁止两种写法：
     · manual_assets(...) 不显式传 today=
     · 直接读真实时钟（date.today() / datetime.now() / firemod._now() 等）
  2. 用一段合成的「坏代码」反过来验证扫描器确实能抓到违规。
     扫描器自己写错了会静默放行，那比没有扫描器更糟，所以它必须自证。

运行：python tests/test_time_independence.py
"""

import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TESTS_DIR = Path(__file__).resolve().parent

failures: list[str] = []


def ok(label: str, cond: bool, extra: str = "") -> None:
    if cond:
        print(f"  ok   {label}")
    else:
        print(f"  FAIL {label}" + (f" -- {extra}" if extra else ""))
        failures.append(label)


# 真实时钟的调用形式：(对象名, 方法名)。对象名为 None 表示裸函数名。
WALL_CLOCK = {
    ("date", "today"),
    ("datetime", "now"),
    ("datetime", "today"),
    ("datetime", "utcnow"),
    ("time", "time"),
}


def scan(source: str, filename: str = "<memory>") -> list[str]:
    """返回违规描述列表；空列表 = 这段代码不依赖真实时钟。"""
    tree = ast.parse(source, filename=filename)
    found: list[str] = []

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func

        if isinstance(func, ast.Attribute):
            owner = getattr(func.value, "id", None)
            attr = func.attr
            bare = None
        elif isinstance(func, ast.Name):
            owner = None
            attr = None
            bare = func.id
        else:
            continue

        name = attr or bare

        if name == "manual_assets":
            if not any(kw.arg == "today" for kw in node.keywords):
                found.append(f"第 {node.lineno} 行 manual_assets() 未显式传 today=")

        if name == "_now":
            found.append(f"第 {node.lineno} 行调用了 _now()，读的是真实时钟")

        if (owner, attr) in WALL_CLOCK:
            found.append(f"第 {node.lineno} 行调用了 {owner}.{attr}()，读的是真实时钟")

    return found


print("扫描器自检：合成的坏代码必须被抓住，好代码必须放行")
SAMPLE = """
good = manual_assets(cfg, price, today=pinned)
bad  = manual_assets(cfg, price)
t1   = date.today()
t2   = datetime.now()
t3   = firemod._now()
t4   = firemod.manual_assets(cfg, price, today=pinned)
"""
_hits = scan(SAMPLE)
ok("抓到不传 today 的 manual_assets",
   any("manual_assets" in h and "未显式传 today" in h for h in _hits), str(_hits))
ok("抓到 date.today()", any("date.today" in h for h in _hits), str(_hits))
ok("抓到 datetime.now()", any("datetime.now" in h for h in _hits), str(_hits))
ok("抓到 firemod._now()", any("_now" in h for h in _hits), str(_hits))
ok("已传 today 的调用不误报（两条好代码零命中）",
   len(_hits) == 4, f"命中 {len(_hits)} 条，期望 4 条：{_hits}")

print()
print("真实测试文件：一个违规都不许有")
_files = sorted(TESTS_DIR.glob("test_*.py"))
ok("扫到的测试文件数量合理（防止 glob 写错导致空扫）",
   len(_files) >= 10, f"只扫到 {len(_files)} 个")

for _p in _files:
    _bad = scan(_p.read_text(encoding="utf-8"), _p.name)
    ok(f"{_p.name} 不读真实时钟", not _bad, "; ".join(_bad))

print()
if failures:
    print(f"失败 {len(failures)} 项：")
    for f in failures:
        print(f"  - {f}")
    sys.exit(1)
print(f"全部通过（{len(_files)} 个测试文件均不依赖真实时钟）")
