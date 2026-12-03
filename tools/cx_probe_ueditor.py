# SPDX-FileCopyrightText: 2026 Zefyro-N
# SPDX-License-Identifier: MIT
"""只读探针：检查 UEditor（.textDIV）的实例接口与隐藏 textarea 关联。

背景：cx.ts 的填充实现是
    const frame = option.querySelector('iframe');
    frame.contentDocument.body.innerHTML = answer;
问题：UEditor 不监听 body.innerHTML 的直接改动，提交时站点读的是
      **隐藏 textarea**（或 UE 实例的 getContent()），所以「看着填了、提交是空」。

本探针只读，只收集结构信息：
  1. 每题有多少个 .textDIV / .eidtDiv / textarea / iframe，各自可见性
  2. 页面是否有 UE 全局对象，能否 getEditor(id)
  3. 每个 editor 容器与其隐藏 textarea 的 id 对应关系
  4. iframe body 现有内容长度（判断是否已初始化）

用法：python tools\\cx_probe_ueditor.py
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
  const qs = Array.from(document.querySelectorAll('.TiMu, .questionLi'));
  const out = qs.map((q, i) => {
    const typeInput = q.querySelector('input[id^="answertype"]');
    const editors = Array.from(q.querySelectorAll('.textDIV, .eidtDiv')).map((el, j) => {
      const frame = el.querySelector('iframe');
      let bodyLen = null, inited = false, hasEditable = false;
      try {
        const doc = frame && frame.contentDocument;
        if (doc && doc.body) {
          bodyLen = doc.body.innerHTML.length;
          inited = doc.body.getAttribute('contenteditable') !== null || !!doc.body.className;
          hasEditable = !!doc.querySelector('[contenteditable="true"], body[contenteditable]');
        }
      } catch (e) {}
      const r = el.getBoundingClientRect();
      // UEditor 常见结构：<div id="eduiN" class="edui-editor"> 内含 .edui-editor-iframeholder
      const editorBox = el.querySelector('[id^="edui"]');
      const holder = el.querySelector('.edui-editor-iframeholder');
      return {
        idx: j,
        cls: (el.className || '').toString().slice(0, 40),
        visible: r.width > 0 && r.height > 0,
        w: Math.round(r.width), h: Math.round(r.height),
        hasIframe: !!frame,
        iframeBodyLen: bodyLen,
        inited, hasEditable,
        editorBoxId: editorBox ? editorBox.id : null,
        holderId: holder ? holder.id : null,
        txtLen: clean(el.innerText).length,
      };
    });
    const textareas = Array.from(q.querySelectorAll('textarea')).map(t => ({
      id: t.id || '', name: t.name || '',
      visible: (() => { const r = t.getBoundingClientRect(); return r.width > 0 && r.height > 0; })(),
      len: (t.value || '').length,
      cls: (t.className || '').toString().slice(0, 30),
    }));
    return {
      index: i + 1,
      answertype: typeInput ? typeInput.value : null,
      title: clean(q.querySelector('.Zy_TItle, h3, .mark_name') ? q.querySelector('.Zy_TItle, h3, .mark_name').innerText : '').slice(0, 60),
      editorCount: editors.length,
      editors,
      textareaCount: textareas.length,
      textareas,
    };
  });

  const ue = {
    hasUE: typeof window.UE !== 'undefined',
    hasUEditor: typeof window.UEditor !== 'undefined',
    instantCount: (() => { try { return window.UE && window.UE.instants ? Object.keys(window.UE.instants).length : null; } catch (e) { return null; } })(),
    instantIds: (() => { try { return window.UE && window.UE.instants ? Object.keys(window.UE.instants).slice(0, 8) : null; } catch (e) { return null; } })(),
  };
  return { total: out.length, questions: out, ue, url: location.href.slice(0, 100) };
}
"""


def main() -> None:
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(CDP)
        ctx = browser.contexts[0]
        priority = ["doHomeWorkNew", "dowork", "studentstudy", "mycourse"]
        page = None
        for key in priority:
            for pg in ctx.pages:
                if key in pg.url:
                    page = pg
                    break
            if page is not None:
                break
        if page is None:
            print("  ❌ 没找到作答页")
            return
        print(f"  页面: {page.title()}  frames={len(page.frames)}")

        data = None
        for i, fr in enumerate(page.frames):
            try:
                d = fr.evaluate(JS)
            except Exception:
                continue
            if d and d.get("total"):
                data = d
                data["frameIndex"] = i
                data["frameUrl"] = fr.url[:90]
                break
        if data is None:
            print("  ❌ 没找到题目容器")
            return

        print(f"  frame[{data['frameIndex']}]: {data['frameUrl']}")
        print(f"  题量: {data['total']}")
        print(f"  UE 全局对象: {data['ue']}")

        for q in data["questions"]:
            print(f"\n  ── Q{q['index']} answertype={q['answertype']} 编辑器={q['editorCount']} 隐藏textarea={q['textareaCount']} ──")
            print(f"     题干: {q['title'][:56]!r}")
            for e in q["editors"]:
                print(f"     editor[{e['idx']}] 可见={e['visible']} {e['w']}x{e['h']} iframe={e['hasIframe']} "
                      f"body长={e['iframeBodyLen']} 可编辑={e['hasEditable']} eduiId={e['editorBoxId']} 容器文本长={e['txtLen']}")
            for t in q["textareas"]:
                print(f"     textarea id={t['id']!r} 可见={t['visible']} 值长={t['len']}")

        out = ROOT / ".logs" / f"ueditor-{int(time.time())}.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\n  完整 JSON: {out}")
        browser.close()


if __name__ == "__main__":
    main()
