# SPDX-FileCopyrightText: 2026 Zefyro-N
# SPDX-License-Identifier: MIT
"""解剖指定题目：为什么这一题没被填进去。

用法：python tools\\cx_inspect_question.py --index 35
"""
import argparse
import json
import sys

from playwright.sync_api import sync_playwright

CDP = "http://127.0.0.1:20022"

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

JS = r"""
(args) => {
  const idx = args[0];
  const clean = s => (s || '').replace(/\s+/g, ' ').trim();
  const qs = Array.from(document.querySelectorAll('.TiMu, .questionLi'));
  const q = qs[idx - 1];
  if (!q) return { error: 'no-question', count: qs.length };

  const insts = (window.UE && window.UE.instants) ? window.UE.instants : null;
  const ansInput = q.querySelector('input[id^="answer"]:not([id^="answertype"])');
  const typeInput = q.querySelector('input[id^="answertype"]');

  // 所有可能承载答案的元素
  const textareas = Array.from(q.querySelectorAll('textarea')).map((t, i) => ({
    i, id: t.id || '', cls: (t.className || '').toString().slice(0, 26),
    visible: (() => { const r = t.getBoundingClientRect(); return r.width > 0 && r.height > 0; })(),
    value: (t.value || '').slice(0, 40),
    inEditor: !!t.closest('.textDIV, .eidtDiv'),
  }));
  const inputs = Array.from(q.querySelectorAll('input')).map((t, i) => ({
    i, id: t.id || '', name: t.name || '', type: t.type,
    value: (t.value || '').slice(0, 30),
  })).slice(0, 8);
  const editors = Array.from(q.querySelectorAll('.textDIV, .eidtDiv')).map((el, i) => {
    const box = el.querySelector('[id^="edui"]');
    let instKey = null, content = null;
    if (insts) {
      for (const k of Object.keys(insts)) {
        const c = insts[k] && insts[k].container;
        if (c && (el.contains(c) || (box && c.id === box.id))) {
          instKey = k;
          try { content = clean(insts[k].getContent()); } catch (e) {}
          break;
        }
      }
    }
    const frame = el.querySelector('iframe');
    const r = el.getBoundingClientRect();
    return {
      i, cls: (el.className || '').toString().slice(0, 26),
      eduiId: box ? box.id : null, instKey, content,
      visible: r.width > 0 && r.height > 0, w: Math.round(r.width), h: Math.round(r.height),
      hasFrame: !!frame,
      frameBodyLen: (() => { try { return frame && frame.contentDocument && frame.contentDocument.body ? frame.contentDocument.body.innerHTML.length : null; } catch (e) { return null; } })(),
    };
  });

  return {
    index: idx,
    qid: q.getAttribute('data') || '',
    qTag: q.tagName,
    qCls: (q.className || '').toString().slice(0, 40),
    answertype: typeInput ? typeInput.value : null,
    answerInputId: ansInput ? ansInput.id : null,
    answerInputValue: ansInput ? ansInput.value : null,
    stem: clean(q.querySelector('.Zy_TItle, h3, .mark_name') ? q.querySelector('.Zy_TItle, h3, .mark_name').innerText : '').slice(0, 120),
    textareas, inputs, editors,
    allIframes: q.querySelectorAll('iframe').length,
    blankHint: (clean(q.innerText).match(/_{3,}/g) || []).length,
    htmlHead: q.outerHTML.replace(/\s+/g, ' ').slice(0, 700),
  };
}
"""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--index", type=int, default=35)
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

        data = None
        for i, fr in enumerate(page.frames):
            try:
                d = fr.evaluate(JS, [args.index])
            except Exception:
                continue
            if d and not d.get("error"):
                data = d
                data["frame"] = i
                break
        if not data:
            print("  ❌ 没取到该题")
            return

        print(f"  frame[{data['frame']}]  Q{data['index']}")
        print(f"  容器: <{data['qTag']} class={data['qCls']!r}> qid={data['qid']!r}")
        print(f"  answertype={data['answertype']}  answer隐藏域={data['answerInputId']!r} 值={data['answerInputValue']!r}")
        print(f"  题干: {data['stem']!r}")
        print(f"  下划线≈{data['blankHint']}  iframe数={data['allIframes']}  编辑器={len(data['editors'])}")

        print(f"\n  === 编辑器 ===")
        for e in data["editors"]:
            print(f"   [{e['i']}] cls={e['cls']!r} edui={e['eduiId']!r} inst={e['instKey']!r} 可见={e['visible']} {e['w']}x{e['h']} content={e['content']!r} frameBodyLen={e['frameBodyLen']}")
        if not data["editors"]:
            print("   （本题没有 .textDIV / .eidtDiv！）")

        print(f"\n  === textarea ===")
        for t in data["textareas"]:
            print(f"   [{t['i']}] id={t['id']!r} 可见={t['visible']} 在编辑器内={t['inEditor']} value={t['value']!r}")
        if not data["textareas"]:
            print("   （没有 textarea）")

        print(f"\n  === input ===")
        for t in data["inputs"]:
            print(f"   [{t['i']}] id={t['id']!r} type={t['type']} value={t['value']!r}")

        print(f"\n  === HTML 片段 ===\n  {data['htmlHead'][:640]}")
        browser.close()


if __name__ == "__main__":
    main()
