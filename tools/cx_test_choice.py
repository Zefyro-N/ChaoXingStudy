# SPDX-FileCopyrightText: 2026 Zefyro-N
# SPDX-License-Identifier: MIT
"""只读探针：确认章节测验「选择题」的选中机制（点哪个元素、状态怎么变）。

本页结构（实测）：选项是 <a class="fl after">文本</a>，不是 .answerBg。
需要确认：点 <a> 后，谁能反映"已选中"（a 的 class / li 的 class / 隐藏 input 的 value）。

做法：对多选/单选各取一题，点第 2 个选项 → 读全部状态 → 再点一次还原。

用法：python tools\\cx_test_choice.py
"""
import sys

from playwright.sync_api import sync_playwright

CDP = "http://127.0.0.1:20022"

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

JS = r"""
(sel) => {
  const clean = s => (s || '').replace(/\s+/g, ' ').trim();
  const qs = Array.from(document.querySelectorAll('.TiMu, .questionLi'));
  // 优先挑多选题(rawType=1)，没有就单选(0)
  let q = qs.find(x => (x.querySelector('input[id^="answertype"]') || {}).value === '1');
  if (!q) q = qs.find(x => (x.querySelector('input[id^="answertype"]') || {}).value === '0');
  if (!q) return { error: 'no-choice-question' };

  const tInput = q.querySelector('input[id^="answertype"]');
  const ansInput = q.querySelector('input[id^="answer"]:not([id^="answertype"])');
  const opts = Array.from(q.querySelectorAll('a.fl.after, a.after'));
  if (!opts.length) return { error: 'no-option-anchor', cls: (q.className || '').toString().slice(0, 40) };

  const state = () => ({
    answer: ansInput ? ansInput.value : null,
    opts: opts.map(o => ({
      text: clean(o.innerText).slice(0, 16),
      cls: (o.className || '').toString().slice(0, 40),
      parentCls: (o.parentElement && o.parentElement.className || '').toString().slice(0, 40),
      checked: (o.parentElement && o.parentElement.querySelector('input')) ? o.parentElement.querySelector('input').checked : null,
    })),
  });

  const before = state();
  const target = opts[1] || opts[0];
  target.click();
  const afterClick = state();
  target.click();
  const afterRestore = state();

  return {
    qType: tInput ? tInput.value : null,
    qTag: q.tagName,
    qCls: (q.className || '').toString().slice(0, 40),
    optCount: opts.length,
    answerInputId: ansInput ? ansInput.id : null,
    before, afterClick, afterRestore,
    works: JSON.stringify(before) !== JSON.stringify(afterClick),
  };
}
"""


def main() -> None:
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

        for i, fr in enumerate(page.frames):
            try:
                d = fr.evaluate(JS)
            except Exception:
                continue
            if not d or d.get("error"):
                continue
            print(f"  frame[{i}]  题容器=<{d['qTag']} class={d['qCls']!r}> answertype={d['qType']} 选项数={d['optCount']}")
            print(f"  answer 隐藏域: {d['answerInputId']!r}")
            print(f"\n  === 点击前 ===")
            print(f"   answer={d['before']['answer']!r}")
            for o in d["before"]["opts"]:
                print(f"     {o['text']!r:<20} cls={o['cls']!r} parentCls={o['parentCls']!r} checked={o['checked']}")
            print(f"\n  === 点击第2个选项后 ===")
            print(f"   answer={d['afterClick']['answer']!r}")
            for o in d["afterClick"]["opts"]:
                print(f"     {o['text']!r:<20} cls={o['cls']!r} parentCls={o['parentCls']!r} checked={o['checked']}")
            print(f"\n  ▶ 点击是否改变状态: {'✅ 是' if d['works'] else '❌ 否（点这里没用）'}")
            print(f"  ▶ 还原后 answer={d['afterRestore']['answer']!r}")
            break
        browser.close()


if __name__ == "__main__":
    main()
