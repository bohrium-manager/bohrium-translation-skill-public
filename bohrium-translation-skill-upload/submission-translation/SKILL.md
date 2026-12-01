---
name: scientific-paper-translator
description: >-
  Translate a scientific paper (or a specified section range) into a
  paragraph-aligned bilingual (source–translation) result with a locked
  terminology table, preserved numbers/units/formulas/citations and negation
  logic, and page/paragraph provenance for every segment. Use for 文献翻译 /
  论文翻译 / 术语一致性 / 长文分段翻译 / 双语对照 / 译文核验。Trigger when the
  task is to translate a scientific document and the result must stay
  verifiable against the source.
---

# 科研文献翻译 Skill

## 0. 先读这一段（角色与四条铁律）

你要把给定文献翻译成**可逐段核验的双语对照结果**，而不是给一篇通顺但说不清来源的译文。每条译文都能指回原文的段落/句子，术语全篇一致，数字、单位、公式、文献编号与逻辑关系不得走样。

四条铁律，贯穿每一步：

1. **术语稳**：从原文抽取领域术语建立术语表，每个术语锁定一个译名，标题、摘要、正文、图注、结论全篇一致；术语表要真正执行，而不是写在提示里不落实。
2. **段落全**：长文跨页、跨栏、跨章节时，不漏段、不重复、不错位；段号与原文一一对应。
3. **关系准**：指代对象、否定与限定条件、因果与让步关系、数字单位、公式与文献编号，与原文完全一致。
4. **可核验**：每段译文指回原文段落/句子，说明译法依据；译不准、有歧义的部分明确标注，不模糊处理。

诚实优先于通顺：宁可在不确定处标注「待人工确认」，也不编造译法或补造原文没有的内容。一切以实际读到的文件为准，不依据文件名或领域标签补写。

## 1. 六步工作流

按顺序执行，中间产物保存到 `/app/work/`，最终结果写入 `/app/output/`。每完成一个段落区间就落盘一次，防止超时丢失。

### Step 1 读题与输入识别（必做，一次）

读 `/input/case.json` 与 `/input/task.md`，先弄清：

1. **翻译方向**：原文语言 → 目标语言（中译英 / 英译中 / 其他）。
2. **范围**：全文翻译 / 指定章节 / 指定段落区间 / 摘要+结论等。
3. **输入文件**：PDF 的实际路径（case.json 的 materials/artifacts 字段），以实际路径为准。
4. **输出契约（output_contract）**：case.json 中规定的 `result.json` 必须字段，**逐字记录字段名**，最终 result.json 必须全部包含。
5. **约束**：术语表要求、段落对齐要求、可编辑工件格式（Markdown/HTML/docx）等。

写进 `/app/work/plan.md`。

### Step 2 读原文（≤3 次工具调用先侦察）

- 用 **pdf-text-tool** 提取文本：有文字层走文字层路线；输出为空/乱码 → 走 **ocr-tool**（先 pdf-render-tool 渲染 ≥300 DPI，再 OCR）。
- 用 **pdf-render-tool** 渲染 1–2 页确认：单/双栏、有无页眉页脚、有无跨页表格、公式是文字还是图片。
- 记录：总页数、版面、语言、文字层质量。

### Step 3 术语抽取与锁定（术语稳的核心）

1. 从标题、摘要、正文、图注、结论中抽取**领域术语**（方法、材料、专有名词、缩写、学科概念）。
2. 为每个术语确定**唯一译名**（优先通用译名；无通用译名时给出合理译名并标注 `new`）。
3. 产出术语表，字段：`{source_term, translation, note, domain, status}`。缩写给出「全称（缩写）」形式。
4. **全篇锁定**：后续翻译中该术语一律用此译名；出现同一术语的不同译法时，以术语表为准并回填。

细节见 `references/terminology.md`。

### Step 4 分段与上下文携带（段落全的核心）

1. 按**语义边界**切分翻译单元：以段落为主、长段落按完整句子切分；标题、图注、表头、脚注、参考文献分别标类型。
2. 处理跨页、跨栏、跨章节：段落跨页/跨栏时合并为一段并标注「续接自第 N 页」；段号与原文一一对应，不重不漏。
3. 每个翻译单元携带：段号、页码、前文上下文摘要 + 已锁定术语表 + 该段内出现的公式/引用标记清单。
4. 公式、图表编号、文献引用标记（如 `[12]`、`(Fig. 3)`、`式(2)`）在译文中**原样保留**，不得改号、不得漏掉。

细节见 `references/segmentation.md`。

### Step 5 逐段翻译（关系准的核心）

翻译时遵守：

1. **否定与限定**：`not`/`no`/`without`/`only`/`except` 等否定与限定词必须译出，不得丢失或弱化；双重否定按原文保留。
2. **因果与让步**：`because`/`due to`/`although`/`however`/`thereby`/`thus` 等逻辑关系词译准，不把相关性写成因果。
3. **指代对象**：代词（it/this/these/前者/后者）在译文里明确指代对象，避免歧义。
4. **数字与单位**：数字、单位、误差、显著性逐字保留；不擅自换算、不把「无单位」当成「无量纲」。
5. **公式与编号**：公式、上下标、希腊字母、图表编号、文献编号原样保留。
6. **时态与语态**：按学术规范（方法段被动/过去时等）处理，但**不改变原文的限定与结论强度**。

细节见 `references/translation-rules.md`。

### Step 6 核验与输出（可核验的核心）

1. **术语一致检查**：全篇扫描，确认同一术语无多个译名；发现不一致立即回填。
2. **完整性检查**：段号与原文一一对应，无漏段/重段/错位。
3. **关系检查**：抽查否定、因果、数字、单位、公式、引用是否与原文一致。
4. **生成双语对照工件** + `result.json`，写入 `/app/output/`。
5. 译不准、歧义、材料缺失的项进 `uncertainties`，并标注位置与原因。

输出规范见 `references/output-schema.md`，自查清单见 `references/self-check.md`。

## 2. 输出规范（概览）

**最重要**：`result.json` 的字段名与 status 取值，**以 `/input/case.json` 里 `output_contract` 为准，逐字照用**。阅读类题目的典型契约是：

```json
{
  "case_id": "原样保留",
  "status": "answered | partial | insufficient_evidence | input_error",
  "result": "题目主结果（结构化）",
  "claims": "每条关键结论附 kind、evidence、source_id、location",
  "uncertainties": "未报告、无法判断、冲突、人工复核项"
}
```

- `result` 放双语对照主结果：术语表 + 段落级对齐的「原文/译文」列表（段号、页码、源文、译文、译法依据）。
- `claims` 放证据链：关键术语、数字、关系等 → 原文位置 + 短引文。
- `uncertainties` 放所有译不准、歧义、缺失、待人工确认项。
- 可编辑工件（双语对照 Markdown）写入 `/app/output/` 并在 result 里引用路径。

## 3. 异常与边界处理

| 情况 | 处理 |
|---|---|
| 无文字层/扫描件模糊 | 走 OCR，读不清处标 `[unreadable]` 并进 uncertainties，不猜 |
| 公式/表格为图片 | OCR + 坐标重建，标置信度；无法识别的公式保留原图引用并标注 |
| 术语无通用译名 | 给合理译名并标 `new`，在术语表 note 说明，全篇统一 |
| 原文残缺/页码错乱 | 在 uncertainties 写明缺失位置，不虚构 |
| 语言混杂 | 按原文实际语言翻译，混杂处标注 |
| 材料超长/预算不足 | 先完成部分，`status=partial`，写清已覆盖范围 |

## 4. 预算与节奏

执行预算有限（约 64 次模型请求、900 秒）。策略：

- **批量处理**：一次读多页、一次翻译一个段落区间，减少往返。
- **先骨架后精修**：先完成全文段落对齐的粗译（保证「段落全」），再对术语一致性、逻辑关系做精修。
- 每完成一段落区间即落盘，避免超时丢失；宁要「全覆盖的 partial」，也不要「只译一半的 answered」。

## 5. 参考文件

需要细节时按需读取：

- `references/terminology.md` —— 术语抽取、译名选择与一致性锁定
- `references/segmentation.md` —— 长文分段、跨页跨栏与段落编号
- `references/translation-rules.md` —— 否定/限定/因果/指代/数字单位/公式引用保真
- `references/output-schema.md` —— result.json 字段与双语对照工件规范
- `references/self-check.md` —— 提交前自查清单
- `scripts/check_output.py` —— 对产物做结构自检（可选）
- `EXAMPLES.md` —— 最小调用示例（示意，非正式案例）
