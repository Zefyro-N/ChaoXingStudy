# SPDX-FileCopyrightText: 2026 Zefyro-N
# SPDX-License-Identifier: MIT
"""端到端实验：在真实测验页验证「选择题点击」与「填空题写入」是否真的生效。

不猜、不推断，直接做三件事并读回结果：
  1. 逐题打印：题型、our-selector 匹配到的选项元素、选项文本
  2. 单选题：点击第 2 个选项 → 读 input#answer<qid> 是否变化 → 再点一次还原
  3. 填空题：用 .15 的写入逻辑写测试值 → 读回 UEditor getContent/隐藏 textarea → 还原

用法：
    python tools\\cx_test_pipeline.py --url "<学习页URL>"
    python tools\\cx_test_pipeline.py            # 用当前已打开的页面
"""
import argparse
import json
import sys
import time

from playwright.sync_api import sync_playwright

CDP = "http://127.0.0.1:20022"

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

# 章节测验 worker 使用的原始 selector（与 cx.ts 一致）
CHAPTER_SELECTOR = (
    "ul li .after,ul li textarea,ul textarea,ul li label:not(.before),"
    ".textDIV,.eidtDiv,.answerBg .answer_p"
)

SCAN_JS = r"""
(sel) => {
  const clean = s => (s || '').replace(/\s+/g, ' ').trim();
  const qs = Array.from(document.querySelectorAll('.TiMu, .questionLi'));
  return qs.map((q, i) => {
    const typeInput = q.querySelector('input[id^="answertype"], input[name^="type"]');
    const raw = Array.from(q.querySelectorAll(sel));
    // 复刻 filterUEditorSyncTextareas：丢弃编辑器容器内部的 textarea
    const filtered = raw.filter(el => {
      if (el.matches('.textDIV, .eidtDiv')) return true;
      return !el.closest('.textDIV, .eidtDiv');
    });
    const qid = q.getAttribute('data') || (q.id || '').replace('question', '');
    // 本题作用域内的答案隐藏域（不同页面 qid 属性位置不同，优先作用域查找）
    const scoped = q.querySelector('input[id^="answer"]:not([id^="answertype"])');
    const answerInput = scoped || document.getElementById('answer' + qid);
    return {
      index: i + 1,
      rawType: typeInput ? typeInput.value : null,
      qid,
      dom: { tag: q.tagName, id: (q.id || '').slice(0, 24), cls: (q.className || '').toString().slice(0, 30), data: q.getAttribute('data') },
      answerValue: answerInput ? answerInput.value : null,
      answerInputId: answerInput ? answerInput.id : null,
      rawCount: raw.length,
      filteredCount: filtered.length,
      items: filtered.slice(0, 6).map(el => ({
        tag: el.tagName,
        cls: (el.className || '').toString().slice(0, 34),
        text: clean(el.innerText).slice(0, 34),
        hasFrame: !!el.querySelector('iframe'),
      })),
    };
  });
}
"""

CLICK_TEST_JS = r"""
() => {
  const q = document.querySelector('.TiMu, .questionLi');
  if (!q) return { error: 'no-question' };
  const inp = q.querySelector('input[id^="answer"]:not([id^="answertype"])');
  if (!inp) return { error: 'no-answer-input', cls: (q.className || '').toString().slice(0, 40) };
  const qid = inp.id.replace('answer', '');

  const opts = Array.from(q.querySelectorAll('.answerBg')).filter(el => !el.closest('.textDIV, .eidtDiv'));
  if (!opts.length) return { error: 'no-answerBg', qid };

  const before = inp.value;
  const target = opts[1] || opts[0];
  const aria = target.getAttribute('aria-label');
  const checkedBefore = (target.getAttribute('aria-checked') || '') + '/' + (target.className || '');

  target.click();                     // 与脚本一样点 .answerBg（气泡触发 addChoice）
  const afterClick = inp.value;

  target.click();                     // 再点一次还原（addChoice 是 toggle）

  return {
    qid,
    optionCount: opts.length,
    aria,
    checkedBefore,
    answerBefore: before,
    answerAfterClick: afterClick,
    answerAfterSecondClick: inp.value,
    works: afterClick !== before,
  };
}
"""

FILL_TEST_JS = r"""
(args) => {
  const [qIndex, testText] = args;
  const qs = Array.from(document.querySelectorAll('.TiMu, .questionLi'));
  const q = qs[qIndex - 1];
  if (!q) return { error: 'no-question' };
  const divs = Array.from(q.querySelectorAll('.textDIV, .eidtDiv')).filter(el => !el.closest('.textDIV, .eidtDiv') || el.matches('.textDIV, .eidtDiv'));
  if (!divs.length) return { error: 'no-editor' };

  const UE = window.UE;
  const instants = (UE && UE.instants) ? UE.instants : null;
  const snap = el => {
    const box = el.querySelector('[id^="edui"]');
    let inst = null, key = null;
    if (instants) {
      for (const k of Object.keys(instants)) {
        const c = instants[k] && instants[k].container;
        if (c && (el.contains(c) || (box && c.id === box.id))) { inst = instants[k]; key = k; break; }
      }
    }
    const ta = el.querySelector('textarea');
    return {
      eduiId: box ? box.id : null, instKey: key,
      ue: (inst && typeof inst.getContent === 'function') ? inst.getContent() : null,
      ta: ta ? ta.value : null,
    };
  };

  const before = divs.map(snap);
  const wrote = divs.map((el, i) => {
    const text = testText + (i + 1);
    const box = el.querySelector('[id^="edui"]');
    if (instants) {
      for (const k of Object.keys(instants)) {
        const inst = instants[k];
        const c = inst && inst.container;
        if (!c) continue;
        if ((el.contains(c) || (box && c.id === box.id)) && typeof inst.setContent === 'function') {
          inst.setContent(text);
          if (typeof inst.sync === 'function') inst.sync();
          return { i, text, method: 'ue:' + k };
        }
      }
    }
    const frame = el.querySelector('iframe');
    const body = frame && frame.contentDocument && frame.contentDocument.body;
    if (body) {
      body.innerHTML = text;
      const ta = el.querySelector('textarea');
      if (ta) ta.value = text;
      return { i, text, method: 'fallback' };
    }
    return { i, text, method: 'none' };
  });
  const after = divs.map(snap);

  // 还原
  divs.forEach((el, i) => {
    const b = before[i];
    if (b.instKey && instants && instants[b.instKey] && typeof instants[b.instKey].setContent === 'function') {
      instants[b.instKey].setContent(b.ue || '');
      if (typeof instants[b.instKey].sync === 'function') instants[b.instKey].sync();
    } else if (el.querySelector('textarea') && b.ta !== null) {
      el.querySelector('textarea').value = b.ta;
    }
  });

  return { qIndex, divCount: divs.length, before, wrote, after, restored: divs.map(snap) };
}
"""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default=None)
    args = ap.parse_args()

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
            print("  ❌ 没找到学习页/作答页")
            return

        if args.url:
            print("  导航到新章节…")
            page.goto(args.url, wait_until="domcontentloaded", timeout=60000)
            time.sleep(8)

        print(f"  页面: {page.title()}  frames={len(page.frames)}")

        # 找含题目的 frame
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
            print("  ❌ 当前页面没有题目（请先打开章节测验）")
            return
        idx, fr, cnt = target
        print(f"  frame[{idx}]  题量={cnt}")

        scan = fr.evaluate(SCAN_JS, CHAPTER_SELECTOR)
        print(f"\n  === 逐题扫描（用 cx.ts 的 selector + 过滤）===")
        for q in scan:
            print(f"  Q{q['index']} rawType={q['rawType']} qid={q['qid']} answer={q['answerValue']!r}")
            print(f"     原始匹配={q['rawCount']}  过滤后={q['filteredCount']}")
            for it in q["items"]:
                print(f"       <{it['tag']} class={it['cls']!r}> text={it['text']!r} frame={it['hasFrame']}")

        # 选择题点击实验
        print(f"\n  === 选择题点击实验 ===")
        click = fr.evaluate(CLICK_TEST_JS)
        if click.get("error"):
            print("  ❌", click)
        else:
            print(f"  qid={click['qid']} 选项数={click['optionCount']} aria={click['aria']!r}")
            print(f"  input#answer 前={click['answerBefore']!r} 点击后={click['answerAfterClick']!r} 再点后={click['answerAfterSecondClick']!r}")
            print(f"  ▶ 点击是否能写入答案: {'✅ 能' if click['works'] else '❌ 不能'}")

        # 填空题写入实验（找第一个含编辑器的题）
        fill_q = next((q["index"] for q in scan if any(i["hasFrame"] for i in q["items"])), None)
        if fill_q:
            print(f"\n  === 填空题写入实验（Q{fill_q}）===")
            fill = fr.evaluate(FILL_TEST_JS, [fill_q, "测试答案"])
            if fill.get("error"):
                print("  ❌", fill)
            else:
                print(f"  空的个数={fill['divCount']}")
                for b in fill["before"]:
                    print(f"    原始 edui={b['eduiId']!r} inst={b['instKey']!r} ue={b['ue']!r}")
                for w in fill["wrote"]:
                    print(f"    写入 空{w['i']+1}: 方式={w['method']!r} 文本={w['text']!r}")
                for a in fill["after"]:
                    print(f"    读回 ue={a['ue']!r} ta={a['ta']!r}")
                okfill = all((a["ue"] or "").strip() or (a["ta"] or "").strip() for a in fill["after"])
                print(f"  ▶ 写入是否生效: {'✅ 生效' if okfill else '❌ 未生效'}")
                print(f"    还原后 ue={[r['ue'] for r in fill['restored']]}")
        else:
            print("\n  （本题组没有富文本填空，跳过写入实验）")

        browser.close()


if __name__ == "__main__":
    main()
