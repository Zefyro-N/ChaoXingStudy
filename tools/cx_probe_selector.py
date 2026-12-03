# SPDX-FileCopyrightText: 2026 Zefyro-N
# SPDX-License-Identifier: MIT
"""只读探针：用 cx.ts 的**原始 selector 字符串**统计每题的选项匹配结果。

为什么必须查：章节测验的 options 选择器是
    'ul li .after,ul li textarea,ul textarea,ul li label:not(.before),.textDIV,.eidtDiv,.answerBg .answer_p'
UEditor 会在编辑器里放一个隐藏 textarea。如果它同时命中 `.textDIV` 和 `ul textarea`，
options 数量就会翻倍 → resolveCompletion 的「段数 == 空数」不成立 → 整题失败。

用法：python tools\\cx_probe_selector.py
"""
import json
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

CDP = "http://127.0.0.1:20022"
ROOT = Path(r"E:\Code\ChaoXingStudy")

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

SELECTOR = 'ul li .after,ul li textarea,ul textarea,ul li label:not(.before),.textDIV,.eidtDiv,.answerBg .answer_p'

JS = r"""
(sel) => {
  const clean = s => (s || '').replace(/\s+/g, ' ').trim();
  const qs = Array.from(document.querySelectorAll('.TiMu, .questionLi'));
  return qs.map((q, i) => {
    const typeInput = q.querySelector('input[id^="answertype"]');
    const matched = Array.from(q.querySelectorAll(sel));
    return {
      index: i + 1,
      answertype: typeInput ? typeInput.value : null,
      title: clean(q.querySelector('.Zy_TItle, h3, .mark_name') ? q.querySelector('.Zy_TItle, h3, .mark_name').innerText : '').slice(0, 40),
      matchedCount: matched.length,
      editorDivCount: q.querySelectorAll('.textDIV, .eidtDiv').length,
      textareaCount: q.querySelectorAll('textarea').length,
      ulCount: q.querySelectorAll('ul').length,
      matched: matched.slice(0, 12).map(el => ({
        tag: el.tagName,
        cls: (el.className || '').toString().slice(0, 36),
        id: el.id || '',
        visible: (() => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; })(),
      })),
    };
  });
}
"""


def main() -> None:
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(CDP)
        ctx = browser.contexts[0]
        page = None
        for key in ["doHomeWorkNew", "dowork", "studentstudy"]:
            for pg in ctx.pages:
                if key in pg.url:
                    page = pg
                    break
            if page is not None:
                break
        if page is None:
            print("  ❌ 没找到作答页")
            return
        data = None
        for i, fr in enumerate(page.frames):
            try:
                d = fr.evaluate(JS, SELECTOR)
            except Exception:
                continue
            if d:
                data = {"frameIndex": i, "questions": d}
                break
        if data is None:
            print("  ❌ 没找到题目")
            return

        print(f"  frame[{data['frameIndex']}]  使用 cx.ts 的原始 options 选择器")
        print(f"  selector = {SELECTOR}\n")
        for q in data["questions"]:
            flag = "⚠️ 数量与空数不符" if q["matchedCount"] != q["editorDivCount"] and q["editorDivCount"] else ""
            print(f"  Q{q['index']} [type={q['answertype']}] 匹配={q['matchedCount']} "
                  f"编辑器={q['editorDivCount']} textarea={q['textareaCount']} ul={q['ulCount']}  {flag}")
            for m in q["matched"]:
                print(f"      <{m['tag']} class={m['cls']!r} id={m['id']!r}> 可见={m['visible']}")

        out = ROOT / ".logs" / f"selector-{int(time.time())}.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\n  完整 JSON: {out}")
        browser.close()


if __name__ == "__main__":
    main()
