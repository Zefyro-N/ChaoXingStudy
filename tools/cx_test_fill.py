# SPDX-FileCopyrightText: 2026 Zefyro-N
# SPDX-License-Identifier: MIT
"""实证探针：在真实作业页上验证「写入 UEditor」是否真的生效。

做法（可还原）：
  1. 记录目标题每个空的原始内容（UEditor getContent + 隐藏 textarea.value）
  2. 用 cx-rich-text.ts 里同一套 writeRichTextAnswer 逻辑写入测试值
  3. 读回：UEditor getContent / 隐藏 textarea.value / iframe body.innerText
  4. 还原为原始内容

用途：区分两类失败
  A. 写入逻辑本身有问题（读回为空）
  B. 写入没问题，但脚本没走到这里（例如安装了旧版本、或 options 选择器没匹配到）

用法：python tools\\cx_test_fill.py [--question 1]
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

# 与 packages/scripts/src/utils/cx-rich-text.ts 中 writeRichTextAnswer 等价的实现
WRITE_JS = r"""
(args) => {
  const [qIndex, testText] = args;
  const qs = Array.from(document.querySelectorAll('.TiMu, .questionLi'));
  const q = qs[qIndex - 1];
  if (!q) return { error: 'no-question' };

  const clean = s => (s || '').replace(/\s+/g, ' ').trim();
  const divs = Array.from(q.querySelectorAll('.textDIV, .eidtDiv'));
  if (!divs.length) return { error: 'no-textDIV', qIndex };

  const UE = window.UE;
  const instants = (UE && UE.instants) ? UE.instants : null;

  const snapshot = el => {
    const box = el.querySelector('[id^="edui"]');
    let inst = null, instKey = null;
    if (instants) {
      for (const k of Object.keys(instants)) {
        const c = instants[k] && instants[k].container;
        if (c && (el.contains(c) || (box && c.id === box.id))) { inst = instants[k]; instKey = k; break; }
      }
    }
    const frame = el.querySelector('iframe');
    const ta = el.querySelector('textarea');
    let bodyText = null;
    try { bodyText = frame && frame.contentDocument && frame.contentDocument.body ? frame.contentDocument.body.innerText : null; } catch (e) {}
    return {
      eduiId: box ? box.id : null,
      instKey,
      hasSetContent: !!(inst && typeof inst.setContent === 'function'),
      hasSync: !!(inst && typeof inst.sync === 'function'),
      ueContent: (inst && typeof inst.getContent === 'function') ? inst.getContent() : null,
      textareaValue: ta ? ta.value : null,
      bodyText,
      divText: clean(el.innerText).slice(0, 40),
    };
  };

  const before = divs.map(snapshot);

  // ── 写入（与 writeRichTextAnswer 相同顺序）──
  const results = divs.map((el, i) => {
    const text = testText + (i + 1);
    let method = 'none';
    // 1) UEditor 实例
    try {
      const box = el.querySelector('[id^="edui"]');
      if (instants) {
        for (const k of Object.keys(instants)) {
          const inst = instants[k];
          const c = inst && inst.container;
          if (!c) continue;
          const mine = el.contains(c) || (box && c.id === box.id);
          if (mine && typeof inst.setContent === 'function') {
            inst.setContent(text);
            if (typeof inst.sync === 'function') inst.sync();
            method = 'ue:' + k;
            break;
          }
        }
      }
    } catch (e) {}
    // 2) 回退
    if (method === 'none') {
      const frame = el.querySelector('iframe');
      const body = frame && frame.contentDocument && frame.contentDocument.body;
      if (body) {
        body.innerHTML = text;
        try { body.dispatchEvent(new Event('input', { bubbles: true })); } catch (e) {}
        const ta = el.querySelector('textarea');
        if (ta) { ta.value = text; try { ta.dispatchEvent(new Event('input', { bubbles: true })); } catch (e) {} }
        method = 'fallback';
      }
    }
    return { i, text, method };
  });

  const after = divs.map(snapshot);

  // ── 还原 ──
  const restored = divs.map((el, i) => {
    const orig = before[i];
    try {
      if (orig.instKey && instants && instants[orig.instKey] && typeof instants[orig.instKey].setContent === 'function') {
        instants[orig.instKey].setContent(orig.ueContent || '');
        if (typeof instants[orig.instKey].sync === 'function') instants[orig.instKey].sync();
        return 'ue-restored';
      }
    } catch (e) {}
    try {
      const ta = el.querySelector('textarea');
      if (ta && orig.textareaValue !== null) { ta.value = orig.textareaValue; return 'ta-restored'; }
    } catch (e) {}
    return 'not-restored';
  });

  const finalState = divs.map(snapshot);
  return { qIndex, divCount: divs.length, before, results, after, restored, finalState };
}
"""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--question", type=int, default=1)
    args = ap.parse_args()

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

        target = None
        for i, fr in enumerate(page.frames):
            try:
                cnt = fr.evaluate("() => document.querySelectorAll('.TiMu, .questionLi').length")
            except Exception:
                continue
            if cnt:
                target = (i, fr, cnt)
                break
        if target is None:
            print("  ❌ 没找到题目")
            return
        idx, fr, cnt = target
        print(f"  frame[{idx}]  题量={cnt}")

        data = fr.evaluate(WRITE_JS, [args.question, "测试答案"])
        if data.get("error"):
            print("  ❌", data["error"])
            return

        print(f"\n  === Q{data['qIndex']} 共 {data['divCount']} 个空 ===")
        for b in data["before"]:
            print(f"   原始: edui={b['eduiId']!r} inst={b['instKey']!r} setContent={b['hasSetContent']} sync={b['hasSync']}")
            print(f"         ue内容={b['ueContent']!r} textarea={b['textareaValue']!r} bodyText={b['bodyText']!r}")

        print(f"\n  === 写入结果 ===")
        for r in data["results"]:
            print(f"   空{r['i']+1}: 方式={r['method']!r} 写入={r['text']!r}")

        print(f"\n  === 写入后读回（关键）===")
        for a in data["after"]:
            print(f"   ue内容={a['ueContent']!r}  textarea={a['textareaValue']!r}  bodyText={a['bodyText']!r}")

        ok = all((a["ueContent"] or "").strip() or (a["textareaValue"] or "").strip() for a in data["after"])
        print(f"\n  ▶ 写入是否生效: {'✅ 成功' if ok else '❌ 失败（读回为空）'}")
        print(f"  ▶ 还原方式: {data['restored']}")
        print(f"  ▶ 还原后: {[f['ueContent'] for f in data['finalState']]}")

        out = {"frameIndex": idx, **data}
        print(json.dumps({"frame": idx}, ensure_ascii=False))
        browser.close()


if __name__ == "__main__":
    main()
