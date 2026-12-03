# SPDX-FileCopyrightText: 2026 Zefyro-N
# SPDX-License-Identifier: MIT
"""只读探针：摸清学习页的章节/任务点/测验入口，不点击、不进入测验。

目的：定位该课程「章节测验」的入口与任务点结构，
为后续检查主观题答题框做准备（进入测验会创建作答记录，因此分开做）。

用法：python tools\\cx_probe_course.py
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

  // 1) 左侧章节目录
  const chapters = Array.from(document.querySelectorAll('.posCatalog_select, .chapter_item, .catalog_points_yi, li'))
    .filter(e => /第\s*\S+\s*章|测验|作业|考试/.test(clean(e.innerText)))
    .slice(0, 30)
    .map(e => ({ cls: (e.className || '').toString().slice(0, 50), text: clean(e.innerText).slice(0, 60) }));

  // 2) 任务点（学习内容里的各项）
  const tasks = Array.from(document.querySelectorAll('[onclick*="job"], .ans-attach-ct, .prev_ul li, .orientation, .nodes'))
    .slice(0, 40)
    .map(e => ({
      cls: (e.className || '').toString().slice(0, 50),
      text: clean(e.innerText).slice(0, 60),
      onclick: (e.getAttribute('onclick') || '').slice(0, 70),
      href: (e.getAttribute('href') || '').slice(0, 70),
    })).filter(t => t.text || t.href || t.onclick);

  // 3) 所有含「测验」「作业」「考试」的链接/按钮
  const entries = Array.from(document.querySelectorAll('a, button, div, li, span'))
    .filter(e => {
      const t = clean(e.innerText);
      return t.length > 0 && t.length < 30 && /(章节测验|测验|作业|考试|随堂练习)/.test(t);
    })
    .slice(0, 30)
    .map(e => ({
      tag: e.tagName,
      cls: (e.className || '').toString().slice(0, 50),
      text: clean(e.innerText).slice(0, 30),
      href: (e.getAttribute('href') || '').slice(0, 90),
      onclick: (e.getAttribute('onclick') || '').slice(0, 60),
    }));

  // 4) 当前章节标题
  const cur = document.querySelector('.posCatalog_active, .currents, .active');
  return {
    url: location.href.slice(0, 110),
    title: document.title,
    currentChapter: cur ? clean(cur.innerText).slice(0, 40) : null,
    chapterCount: chapters.length,
    chapters,
    taskCount: tasks.length,
    tasks,
    entryCount: entries.length,
    entries,
  };
}
"""


def main() -> None:
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(CDP)
        ctx = browser.contexts[0]
        page = None
        for pg in ctx.pages:
            if "studentstudy" in pg.url or "mycourse" in pg.url:
                page = pg
        if page is None:
            print("  ❌ 没找到学习页")
            return
        print(f"  页面: {page.title()}")
        print(f"  URL : {page.url[:110]}")
        print(f"  frames: {len(page.frames)}")

        blocks = []
        for i, fr in enumerate(page.frames):
            try:
                d = fr.evaluate(JS)
            except Exception as exc:
                continue
            if d and (d.get("entryCount") or d.get("taskCount") or d.get("chapterCount")):
                blocks.append((i, fr.url[:80], d))

        for idx, furl, d in blocks:
            print(f"\n  === frame[{idx}] {furl} ===")
            print(f"  当前章节: {d['currentChapter']}")
            print(f"  章节条目: {d['chapterCount']}  任务点: {d['taskCount']}  测验/作业入口: {d['entryCount']}")
            if d["entries"]:
                print(f"  -- 测验/作业入口（前 12）--")
                for e in d["entries"][:12]:
                    print(f"     [{e['text']}] <{e['tag']} class={e['cls']!r}> href={e['href']!r} onclick={e['onclick']!r}")

        out = ROOT / ".logs" / f"course-{int(time.time())}.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps([{"frame": i, "url": u, "data": d} for i, u, d in blocks], ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\n  完整 JSON: {out}")
        browser.close()


if __name__ == "__main__":
    main()
