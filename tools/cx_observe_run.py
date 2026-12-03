# SPDX-FileCopyrightText: 2026 Zefyro-N
# SPDX-License-Identifier: MIT
"""带日志观测地跑一次测验：抓 [CXStudy] 控制台输出 + 面板版本 + 每题实际作答值。

用法：
    python tools\\cx_observe_run.py            # 刷新当前页并观测 45s
    python tools\\cx_observe_run.py --no-reload --seconds 30
"""
import argparse
import sys
import time

from playwright.sync_api import sync_playwright

CDP = "http://127.0.0.1:20022"

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

STATE_JS = r"""
() => {
  const clean = s => (s || '').replace(/\s+/g, ' ').trim();
  const qs = Array.from(document.querySelectorAll('.TiMu, .questionLi'));
  const rows = qs.map((q, i) => {
    const t = q.querySelector('input[id^="answertype"]');
    const a = q.querySelector('input[id^="answer"]:not([id^="answertype"])');
    // 填空：读第一个 UEditor 实例内容
    let ueText = null;
    try {
      const box = q.querySelector('[id^="edui"]');
      const insts = window.UE && window.UE.instants ? window.UE.instants : null;
      if (box && insts) {
        for (const k of Object.keys(insts)) {
          const c = insts[k] && insts[k].container;
          if (c && (q.contains(c))) { ueText = clean(insts[k].getContent()); break; }
        }
      }
    } catch (e) {}
    return { i: i + 1, type: t ? t.value : null, answer: a ? a.value : null, ue: ueText };
  });
  const panel = document.querySelector('ocs-panel, ocs, [class*="ocs"]');
  return {
    questionCount: qs.length,
    answered: rows.filter(r => (r.answer && r.answer.length) || (r.ue && r.ue.length)).length,
    rows: rows.slice(0, 12),
    hasOCS: typeof window.OCS !== 'undefined',
    panelText: panel ? clean(panel.innerText).slice(0, 120) : null,
  };
}
"""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=int, default=45)
    ap.add_argument("--no-reload", action="store_true")
    ap.add_argument("--url", default=None, help="先导航到这个学习页（含章节测验）")
    args = ap.parse_args()

    logs = []
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(CDP)
        ctx = browser.contexts[0]
        page = None
        for key in ["studentstudy", "mycourse", "doHomeWorkNew", "dowork"]:
            for pg in ctx.pages:
                if key in pg.url:
                    page = pg
                    break
            if page is not None:
                break
        if page is None:
            print("  ❌ 没找到学习页")
            return

        page.on("console", lambda m: logs.append(("console:" + m.type, m.text)))
        page.on("pageerror", lambda e: logs.append(("pageerror", str(e))))

        if args.url:
            print("  导航到指定章节…")
            page.goto(args.url, wait_until="domcontentloaded", timeout=90000)
            time.sleep(6)
        if not args.no_reload and not args.url:
            print("  刷新页面…")
            page.reload(wait_until="domcontentloaded", timeout=90000)
        print(f"  观测 {args.seconds}s …")
        for _ in range(args.seconds):
            time.sleep(1)

        print("\n  === [CXStudy] 相关日志 ===")
        hits = [(k, t) for k, t in logs if "CXStudy" in t or "OCS" in t]
        if not hits:
            print("  （没有抓到 [CXStudy] 日志）")
        for kind, text in hits[:60]:
            print(f"  [{kind}] {text[:200]}")

        print(f"\n  === 其他日志（后 15 条，共 {len(logs)} 条）===")
        for kind, text in logs[-15:]:
            if "CXStudy" in text:
                continue
            print(f"  [{kind}] {text[:160]}")

        print("\n  === 页面作答状态 ===")
        found = False
        for i, fr in enumerate(page.frames):
            try:
                d = fr.evaluate(STATE_JS)
            except Exception:
                continue
            if not d or not d["questionCount"]:
                continue
            found = True
            print(f"  frame[{i}] 题量={d['questionCount']} 已作答={d['answered']}  OCS={d['hasOCS']}")
            if d["panelText"]:
                print(f"    面板文本: {d['panelText']}")
            for r in d["rows"]:
                print(f"    Q{r['i']:<3} type={r['type']} answer={r['answer']!r} ue={r['ue']!r}")
        if not found:
            print("  （没找到题目）")
        browser.close()


if __name__ == "__main__":
    main()
