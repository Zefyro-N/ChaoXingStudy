# SPDX-FileCopyrightText: 2026 Zefyro-N
# SPDX-License-Identifier: MIT
"""检查当前探针浏览器里是否装了 OCS/CXStudy 脚本，以及测验的作答状态。

输出：
  1. 所有 page target 的 URL / 标题
  2. 已加载的扩展（通过 chrome-extension:// target 推断）
  3. 超星页面上是否存在脚本痕迹：window.OCS / GM_info / 面板元素 / 脚本注入的 style
  4. 题目的作答状态：每题 input#answer 是否有值（判断"是否真的填进去了"）

用法：python tools\\cx_check_state.py
"""
import json
import sys

from playwright.sync_api import sync_playwright

CDP = "http://127.0.0.1:20022"

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

PRESENCE_JS = r"""
() => {
  const clean = s => (s || '').replace(/\s+/g, ' ').trim();
  const markers = {
    hasOCS: typeof window.OCS !== 'undefined',
    hasGMInfo: typeof GM_info !== 'undefined',
    hasUnsafeWindow: typeof unsafeWindow !== 'undefined',
    panelByTag: !!document.querySelector('ocs-panel, ocs, [class*="ocs-"][class*="panel"], #ocs'),
    styleTags: Array.from(document.querySelectorAll('style')).filter(s => (s.textContent || '').includes('ocs')).length,
  };
  const qs = Array.from(document.querySelectorAll('.TiMu, .questionLi'));
  const answered = qs.map((q, i) => {
    const t = q.querySelector('input[id^="answertype"]');
    const a = q.querySelector('input[id^="answer"]:not([id^="answertype"])');
    return {
      i: i + 1,
      type: t ? t.value : null,
      answer: a ? (a.value || '').slice(0, 24) : null,
    };
  });
  return {
    markers,
    questionCount: qs.length,
    answeredCount: answered.filter(x => x.answer).length,
    sample: answered.slice(0, 20),
  };
}
"""


def main() -> None:
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(CDP)
        ctx = browser.contexts[0]
        print("=== 页面 ===")
        for pg in ctx.pages:
            print(f"  {pg.title()[:30]:<32} {pg.url[:88]}")

        exts = set()
        for pg in ctx.pages:
            if pg.url.startswith("chrome-extension://"):
                exts.add(pg.url.split("/")[2])
        print(f"\n=== 扩展（从 target 推断）: {sorted(exts) or '无'} ===")

        print("\n=== 超星页面上的脚本痕迹与作答状态 ===")
        for pg in ctx.pages:
            if "chaoxing" not in pg.url and "xueyinonline" not in pg.url:
                continue
            print(f"\n  ── {pg.title()[:26]} ──")
            print(f"    流动 frames: {len(pg.frames)}")
            hit = False
            for i, fr in enumerate(pg.frames):
                try:
                    d = fr.evaluate(PRESENCE_JS)
                except Exception:
                    continue
                if not d:
                    continue
                m = d["markers"]
                if d["questionCount"] or m["hasOCS"] or m["panelByTag"]:
                    hit = True
                    print(f"    frame[{i}] 题量={d['questionCount']} 已作答={d['answeredCount']}/{d['questionCount']}")
                    print(f"      脚本痕迹: OCS={m['hasOCS']} GM_info={m['hasGMInfo']} unsafeWindow={m['hasUnsafeWindow']} 面板={m['panelByTag']} ocs样式={m['styleTags']}")
                    if d["questionCount"]:
                        for s in d["sample"]:
                            if s["answer"]:
                                print(f"        Q{s['i']} type={s['type']} answer={s['answer']!r}")
            if not hit:
                print("    （没有检测到题目或脚本痕迹）")
        browser.close()


if __name__ == "__main__":
    main()
