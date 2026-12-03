# SPDX-FileCopyrightText: 2026 Zefyro-N
# SPDX-License-Identifier: MIT
"""只读探针：检查章节测验「主观题答题框」的真实结构，定位填不进去的原因。

背景（cx.ts:1106-1111 的写入实现）：
    const textareaFrame = option?.querySelector('iframe');
    if (textareaFrame?.contentDocument) {
        textareaFrame.contentDocument.body.innerHTML = answer;
    }
它假定答题框 = 「元素内套一个同源 iframe」。若实际是
  - contenteditable 直接编辑
  - iframe 异步加载（写进 about:blank 后被覆盖）
  - 跨域 iframe（contentDocument 为 null）
  - 多个 iframe（取到非编辑器那个）
就会静默不生效。

本探针只读，不写、不点、不提交。输出每个主观题的候选答题框及其可写性。

用法：python tools\\cx_probe_subjective.py
"""
import argparse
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
  // 章节测验的题目容器：TiMu；作业页是 .questionLi
  let nodes = Array.from(document.querySelectorAll('.TiMu'));
  let kind = 'TiMu';
  if (!nodes.length) { nodes = Array.from(document.querySelectorAll('.questionLi')); kind = 'questionLi'; }
  if (!nodes.length) return { error: 'no-question-node', url: location.href };

  const describe = (el) => {
    if (!el) return null;
    const r = el.getBoundingClientRect();
    const frame = el.querySelector('iframe');
    let frameInfo = null;
    if (frame) {
      let accessible = false, bodyLen = null, bodyHead = null;
      try {
        const doc = frame.contentDocument;
        accessible = !!doc;
        if (doc && doc.body) { bodyLen = doc.body.innerHTML.length; bodyHead = clean(doc.body.innerHTML).slice(0, 60); }
      } catch (e) { accessible = false; }
      frameInfo = {
        count: el.querySelectorAll('iframe').length,
        src: (frame.getAttribute('src') || '').slice(0, 70),
        srcdoc: !!frame.getAttribute('srcdoc'),
        accessible, bodyLen, bodyHead,
        frameW: Math.round(frame.getBoundingClientRect().width),
        frameH: Math.round(frame.getBoundingClientRect().height),
      };
    }
    return {
      tag: el.tagName,
      cls: (el.className || '').toString().slice(0, 60),
      id: el.id || '',
      visible: r.width > 0 && r.height > 0,
      w: Math.round(r.width), h: Math.round(r.height),
      contentEditable: el.getAttribute('contenteditable'),
      textLen: clean(el.innerText).length,
      hasIframe: !!frame,
      frameInfo,
      innerInputs: el.querySelectorAll('input,textarea,[contenteditable="true"]').length,
    };
  };

  const out = nodes.map((n, i) => {
    const typeInput = n.querySelector('input[id^="answertype"]');
    const answertype = typeInput ? typeInput.value : null;
    // 主观题常见 answertype：4 简答 / 5 名词解释 / 6 论述（getQuestionType 会压平成 completion）
    const cands = {
      textDIV: describe(n.querySelector('.textDIV')),
      eidtDiv: describe(n.querySelector('.eidtDiv')),
      textarea: describe(n.querySelector('textarea')),
      contenteditable: describe(n.querySelector('[contenteditable="true"]')),
      allIframes: Array.from(n.querySelectorAll('iframe')).length,
      iframeParents: Array.from(n.querySelectorAll('iframe')).slice(0, 3).map(f => {
        const p = f.parentElement;
        return { parentTag: p ? p.tagName : '', parentCls: p ? (p.className || '').toString().slice(0, 50) : '',
                 src: (f.getAttribute('src') || '').slice(0, 60), w: Math.round(f.getBoundingClientRect().width) };
      }),
    };
    return {
      index: i + 1, answertype,
      title: clean(n.querySelector('.Zy_TItle, h3, .mark_name') ? (n.querySelector('.Zy_TItle, h3, .mark_name').innerText) : '').slice(0, 80),
      hasTextDIV: !!n.querySelector('.textDIV'),
      hasEidtDiv: !!n.querySelector('.eidtDiv'),
      hasTextarea: !!n.querySelector('textarea'),
      hasContentEditable: !!n.querySelector('[contenteditable="true"]'),
      cands,
    };
  });

  // 只关心主观题（answertype 4/5/6 或存在富文本容器）
  const subjective = out.filter(q => ['4', '5', '6'].includes(String(q.answertype)) ||
      q.hasTextDIV || q.hasEidtDiv || q.hasContentEditable);
  return { kind, total: out.length, subjectiveCount: subjective.length, questions: subjective };
}
"""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--full", action="store_true", help="打印所有题目（默认只打印主观题）")
    args = ap.parse_args()

    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(CDP)
        ctx = browser.contexts[0]
        # 页面选择按优先级：作答页/学习页 > 其它超星页面
        # （个人空间 i.chaoxing.com 也含 "chaoxing"，宽匹配会取到错的那个）
        priority = ["dowork", "doHomeWorkNew", "studentstudy", "mycourse", "work"]
        target = None
        for key in priority:
            for pg in ctx.pages:
                if key in pg.url:
                    target = pg
                    break
            if target is not None:
                break
        if target is None:
            print("  ❌ 没找到学习页/作答页")
            return
        print(f"  页面: {target.title()}")
        print(f"  URL : {target.url[:110]}")
        print(f"  frames: {len(target.frames)}")

        found = None
        for i, fr in enumerate(target.frames):
            try:
                d = fr.evaluate(JS)
            except Exception:
                continue
            if d and not d.get("error") and d.get("subjectiveCount", 0) > 0:
                found = (i, fr.url[:90], d)
                break
        if not found:
            # 退一步：任何含 TiMu 的 frame
            for i, fr in enumerate(target.frames):
                try:
                    d = fr.evaluate(JS)
                except Exception:
                    continue
                if d and not d.get("error"):
                    found = (i, fr.url[:90], d)
                    break
        if not found:
            print("  ❌ 没有找到题目容器（.TiMu / .questionLi）——请确认已打开章节测验并处于作答状态")
            return

        idx, furl, data = found
        print(f"\n  命中 frame[{idx}]: {furl}")
        print(f"  题目容器: {data['kind']}  题量: {data['total']}  主观题: {data['subjectiveCount']}")

        qs = data["questions"] if not args.full else data["questions"]
        for q in qs:
            print(f"\n  ── Q{q['index']} answertype={q['answertype']} ──")
            print(f"     题干: {q['title'][:70]!r}")
            print(f"     容器: textDIV={q['hasTextDIV']} eidtDiv={q['hasEidtDiv']} textarea={q['hasTextarea']} contenteditable={q['hasContentEditable']}")
            if q["cands"]["allIframes"]:
                print(f"     iframe 数: {q['cands']['allIframes']}")
                for ip in q["cands"]["iframeParents"]:
                    print(f"       <{ip['parentTag']} class={ip['parentCls']!r}> src={ip['src']!r} w={ip['w']}")
            for name in ("textDIV", "eidtDiv", "textarea", "contenteditable"):
                d = q["cands"].get(name)
                if not d:
                    continue
                line = f"     [{name}] <{d['tag']} class={d['cls']!r}> 可见={d['visible']} {d['w']}x{d['h']} 文本长={d['textLen']} 内部输入={d['innerInputs']}"
                print(line)
                fi = d.get("frameInfo")
                if fi:
                    print(f"        └ iframe×{fi['count']} src={fi['src']!r} srcdoc={fi['srcdoc']} "
                          f"可访问={fi['accessible']} body长={fi['bodyLen']} 尺寸={fi['frameW']}x{fi['frameH']}")

        out = ROOT / ".logs" / f"subjective-{int(time.time())}.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\n  完整 JSON: {out}")
        browser.close()


if __name__ == "__main__":
    main()
