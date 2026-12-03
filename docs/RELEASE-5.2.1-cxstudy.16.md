# Release `v5.2.1-cxstudy.16`

> 这份文本可直接粘贴到 GitHub Release 的说明里。

---

## 本版重点：答题写入的可靠性

这一版几乎全部围绕一个真实问题：**模型已经给出正确答案，但页面上填不进去**。

### 修复 1：选项元素被重复计数 → 模型答案被丢弃

超星章节测验里，每个空是一个 UEditor 富文本编辑器（`.textDIV` 内含 `edui-editor-iframeholder > iframe`，
另有一个隐藏的同步 `textarea`）。原选项选择器同时命中 `.textDIV` 和 `ul textarea`，
于是**每个空被数了两次**：

| 题 | 实际空数 | 选择器命中 | 结果 |
|---|---|---|---|
| Q1 | 3 | **6** | 解析判定失败 |
| Q2 | 2 | **4** | 解析判定失败 |
| Q3 | 1 | **2** | 解析判定失败 |

`resolveCompletion` 要求「答案段数 == 空数」，数量翻倍直接导致 `finish: false`
→ **模型答案被丢弃** → 随后走随机兜底，把「不会 / 不知道 / 不清楚」写进每个空。

修复：新增 `filterUEditorSyncTextareas()`，过滤掉编辑器容器内的隐藏同步 textarea。

### 修复 2：UEditor 写入不同步

原实现只改 `iframe.contentDocument.body.innerHTML`。UEditor 不监听这个改动，
提交时站点读的是**实例内容 / 隐藏 textarea**，所以「看着填了、提交是空」。

修复：新增 `writeRichTextAnswer()`，写入顺序为

```
UE.instants[key].setContent(text) + sync()
    → 回退：iframe body + 派发 input/change + 写隐藏 textarea
    → 再回退：contenteditable
```

### 新增 3：填充失败闭环（本版核心）

填完之后**校验页面实际值**，没写进去就再写一次，仍失败则**如实标记**为「需手动作答」：

- `readAnswerState()` —— 读取隐藏答案域 / UEditor `getContent()` / textarea
- `verifyFilled()` —— 按题型判定：选择看隐藏域是否含期望字母；填空比编辑器文本；多空按「；」拆开逐个比
- 开关「**填充失败自动重试**」（`cxRetryOnFail`，默认开，最多 1 次）
- 重试后仍失败：标记该题，不谎报完成（宁可你知道它没填上，也不要交一份空白卷）

---

## 验证

```
测试 427 项全绿
  164 resolver · 12 letter-mapping · 18 screenshot-decision · 16 blank-format
  38 cx-rich-text · 25 latex-linearize · 6 config-defaults
  98 cx-model.handler · 20 blank-answers · 30 cx-videoquiz
```

真实页面实测（未提交的演练）：

| 验证项 | 结果 |
|---|---|
| 选择题点击 | ✅ `input#answer` 由 `''` 变为 `'B'`，再点一次可还原 |
| UEditor 写入 | ✅ `getContent()` 读回 `<p>测试答案1</p>`，`sync` 成功 |
| 整卷作答 | ✅ 判断题 24/24、填空 11/12、多选持续递增（填入的都是真实答案）|

## 资产

| 文件 | 说明 |
|---|---|
| `ocs.user.js` | 504,833 bytes · `@version 5.2.1-cxstudy.16` |
| `patches/ocsjs-cxstudy.patch` | 580,606 bytes（相对上游基线 `8b25a3f`）|
| `SHA256SUMS.txt` | 上述两个文件的校验和 |

```
7aea43ce654d455c603713781c1a45f21696e1225bc714f9e187ce71171769d0  ocs.user.js
485124c530dff70556568aa0a32cc8385a6d7fa201dff70362c332a16e517d0b  patches/ocsjs-cxstudy.patch
```

## 已知限制

- 极少数填空（如多空 `div.blankItemDiv` 布局且**没有** `input#answer<qid>` 隐藏域的题）
  重试后仍可能写不进去 —— 本版会如实标记「需手动作答」，不会伪装成已完成。
- 「失败后截图重问模型」尚未实现，设计记录在 `docs/HANDOFF.md` 的 P0。

## 升级提示

- 已保存的面板配置会覆盖默认值。若之前开过「答不出时随机兜底」，建议**手动取消勾选**。
- 本版新增「填充失败自动重试」，默认开启。
