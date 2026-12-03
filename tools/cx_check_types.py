# SPDX-FileCopyrightText: 2026 Zefyro-N
# SPDX-License-Identifier: MIT
"""按题型统计作答情况，并抽样看填空（UEditor）与选择题的实际落值。

用法：python tools\\cx_check_types.py [--wait 60]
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

JS = r"""
() => {
  const clean = s => (s || '').replace(/\s+/g, ' ').trim();
  const qs = Array.from(document.querySelectorAll('.TiMu, .questionLi'));
  const insts = (window.UE && window.UE.instants) ? window.UE.instants : null;
  const rows = qs.map((q, i) => {
    const t = q.querySelector('input[id^="answertype"]');
    const a = q.querySelector('input[id^="answer"]:not([id^="answertype"])');
    let ue = null;
    try {
      const box = q.querySelector('[id^="edui"]');
      if (box && insts) {
        for (const k of Object.keys(insts)) {
          const c = insts[k] && insts[k].container;
          if (c && q.contains(c)) { ue = clean(insts[k].getContent()); break; }
        }
      }
    } catch (e) {}
    return {
      i: i + 1,
      type: t ? t.value : null,
      answer: a ? (a.value || '') : '',
      ue,
      filled: !!((a && a.value) || (ue && ue.length)),
    };
  });
  const byType = {};
  rows.forEach(r => {
    const k = r.type || 'null';
    byType[k] = byType[k] || { total: 0, filled: 0 };
    byType[k].total++;
    if (r.filled) byType[k].filled++;
  });
  const pick = t => rows.filter(r => r.type === t).slice(0, 3);
  return {
    total: rows.length,
    filled: rows.filter(r => r.filled).length,
    byType,
    samples: {
      judge: pick('3'),
      single: pick('0'),
      multiple: pick('1'),
      completion: pick('2'),
    },
    emptyList: rows.filter(r => !r.filled).slice(0, 10).map(r => ({ i: r.i, type: r.type })),
  };
}
"""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--wait", type=int, default=0)
    args = ap.parse_args()

    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(CDP)
        page = None
        for key in ["studentstudy", "mycourse", "doHomeWorkNew", "dowork"]:
            for pg in browser.contexts[0].pages:
                if key in pg.url:
                    page = pg
                    break
            if page is not None:
                break
        if page is None:
            print("  ❌ 没找到页面")
            return
        if args.wait:
            print(f"  等待 {args.wait}s 让脚本继续作答…")
            time.sleep(args.wait)

        data = None
        for i, fr in enumerate(page.frames):
            try:
                d = fr.evaluate(JS)
            except Exception:
                continue
            if d and d.get("total"):
                data = d
                data["frame"] = i
                break
        if not data:
            print("  ❌ 没找到题目")
            return

        print(f"  frame[{data['frame']}]  题量={data['total']}  已填={data['filled']}")
        print(f"\n  === 按题型（answertype）===")
        name = {"0": "单选", "1": "多选", "2": "填空", "3": "判断"}
        for k, v in sorted(data["byType"].items()):
            print(f"    {k} ({name.get(k, '?')}): {v['filled']}/{v['total']} 已填")

        print(f"\n  === 抽样 ===")
        for label, rows in data["samples"].items():
            if not rows:
                continue
            print(f"    [{label}]")
            for r in rows:
                print(f"      Q{r['i']:<3} answer={r['answer'][:26]!r} ue={r['ue'][:40] if r['ue'] else None!r}")

        if data["emptyList"]:
            print(f"\n  === 未填的题（前 10）: {data['emptyList']}")
        browser.close()


if __name__ == "__main__":
    main()
