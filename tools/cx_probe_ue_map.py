# SPDX-FileCopyrightText: 2026 Zefyro-N
# SPDX-License-Identifier: MIT
"""只读探针：确认 UEditor 实例 ↔ .textDIV ↔ 隐藏 textarea 的三方对应关系。

要回答两个问题（决定修复方案）：
  1. 写入应该用哪个 API：网页里有 window.UE，能否 getEditor(key).setContent() / .sync()？
  2. 多空题的「空顺序」以什么为准：.textDIV 的 DOM 顺序，还是 hidden textarea 的 id 顺序？
     （Q1 的 eduiId 是 25/23/21 递减，而 textarea 是 …51/52/53 递增，必须确认）

用法：python tools\\cx_probe_ue_map.py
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

JS = r"""
() => {
  const clean = s => (s || '').replace(/\s+/g, ' ').trim();
  const result = { hasUE: typeof window.UE !== 'undefined', instants: [], api: {} };

  // 1) 实例清单 + 各自容器/textarea
  try {
    const insts = window.UE && window.UE.instants ? window.UE.instants : {};
    Object.keys(insts).slice(0, 16).forEach((key) => {
      const it = insts[key] || {};
      let containerId = null, containerCls = null, containerInQuestion = null, textareaId = null;
      try {
        const c = it.container || (it.iframe && it.iframe.parentElement);
        if (c) {
          containerId = c.id || null; containerCls = (c.className || '').toString().slice(0, 40);
        }
      } catch (e) {}
      try {
        const ta = it.textarea || (it.container && it.container.querySelector('textarea'));
        if (ta) textareaId = ta.id || ta.name || null;
      } catch (e) {}
      result.instants.push({
        key,
        containerId, containerCls, textareaId,
        hasSetContent: typeof it.setContent === 'function',
        hasSync: typeof it.sync === 'function',
        hasGetContent: typeof it.getContent === 'function',
        contentLen: (() => { try { return (it.getContent() || '').length; } catch (e) { return null; } })(),
      });
    });
    result.api.getEditorWorks = (() => { try { return !!window.UE.getEditor(result.instants[0] && result.instants[0].key); } catch (e) { return false; } })();
  } catch (e) { result.api.error = String(e); }

  // 2) 每题的空顺序：DOM 顺序的 .textDIV 列表 与其内 iframe 的 UE 容器 id 对照
  const qs = Array.from(document.querySelectorAll('.TiMu, .questionLi'));
  result.questions = qs.map((q, i) => {
    const typeInput = q.querySelector('input[id^="answertype"]');
    const divs = Array.from(q.querySelectorAll('.textDIV, .eidtDiv')).map((el, j) => {
      const box = el.querySelector('[id^="edui"]');
      const ta = q.querySelectorAll('textarea')[j];
      return {
        domIndex: j,
        eduiId: box ? box.id : null,
        pairedTextareaId: ta ? (ta.id || ta.name) : null,
        pairedTextareaLen: ta ? (ta.value || '').length : null,
      };
    });
    const textareas = Array.from(q.querySelectorAll('textarea')).map((t) => ({ id: t.id || t.name, len: (t.value || '').length }));
    return {
      index: i + 1,
      answertype: typeInput ? typeInput.value : null,
      title: clean(q.querySelector('.Zy_TItle, h3, .mark_name') ? q.querySelector('.Zy_TItle, h3, .mark_name').innerText : '').slice(0, 50),
      divCount: divs.length, divs,
      textareaCount: textareas.length, textareas,
      // 题干里下划线的数量（估算空数）
      blankHint: (clean(q.innerText).match(/_{3,}/g) || []).length,
    };
  });
  return result;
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
                d = fr.evaluate(JS)
            except Exception:
                continue
            if d and d.get("questions"):
                data = d
                data["frameIndex"] = i
                break
        if data is None:
            print("  ❌ 没找到题目")
            return

        print(f"  frame[{data['frameIndex']}]  UE={data['hasUE']}  getEditor可用={data['api'].get('getEditorWorks')}")
        print(f"\n  === UEditor 实例（前 16）===")
        for it in data["instants"]:
            print(f"   {it['key']:<20} container={it['containerId']!r} textarea={it['textareaId']!r} "
                  f"setContent={it['hasSetContent']} sync={it['hasSync']} 内容长={it['contentLen']}")

        print(f"\n  === 每题空顺序 ===")
        for q in data["questions"]:
            print(f"   Q{q['index']} [type={q['answertype']}] .textDIV={q['divCount']} textarea={q['textareaCount']} 题干下划线≈{q['blankHint']}")
            for d in q["divs"]:
                print(f"      DOM[{d['domIndex']}] edui={d['eduiId']!r} → 同序textarea={d['pairedTextareaId']!r}(len={d['pairedTextareaLen']})")
            print(f"      textarea 顺序: {[t['id'] for t in q['textareas']]}")

        out = ROOT / ".logs" / f"ue-map-{int(time.time())}.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\n  完整 JSON: {out}")
        browser.close()


if __name__ == "__main__":
    main()
