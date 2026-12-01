---
name: scientific-paper-translator
description: >-
  Source-grounded scientific literature translation with deterministic input
  segmentation, locked terminology, paragraph/order/source-hash verification,
  bidirectional number-unit-formula-citation checks, negation/modality review,
  incremental checkpointing, and rendered bilingual Markdown. Use for 文献翻译、
  论文翻译、长文分段翻译、术语一致性、双语对照、译文核验。Activate when the
  translation must be complete, editable and verifiable against real inputs.
---

# 科研文献翻译：源文绑定、逐段对齐与确定性门禁

## 0. 四条铁律与交付底线

1. **术语稳**：同一概念全篇只用一个锁定译名；缩写首次出现按任务要求给出全称与缩写。
2. **段落全**：实际覆盖标题、摘要、正文、图注、表头、脚注、参考文献及指定范围；段号不缺、不重、不乱序。
3. **关系准**：否定、限定、因果、让步、指代、比较方向、实验组对应关系不得改变；数字、单位、公式、引用和图表编号不得丢失或新增。
4. **可核验**：每段有 `para_id`、页码、源文与译文；关键结论有原文短引和位置；不确定项进入 `uncertainties`。

只依据实际材料翻译。不得联网补写原文，不得编造缺失内容、文献、DOI、对照结果、耗时或成绩。**脚本通过只表示确定性检查通过，不等于语义质量已被证明；仍须逐条复核警告。**

## 1. 读取任务与真实输入（一次完成）

读取 `/input/case.json`、`/input/task.md` 和 `/input/` 文件清单，写入 `/app/work/plan.md`：

- `case_id`、源语言、目标语言、翻译范围、真实材料路径；
- `output_contract` 的全部字段、类型和状态枚举；字段名逐字保留；
- 是否自带术语表、指定译名或交付文件格式。

最终 `/app/output/result.json` 必须含 `case_id` 和该案例 `output_contract` 要求的全部字段。不可得字段写 `null` 或空数组并解释，不省略、不臆造。

## 2. 一步生成可信分段与术语候选

```bash
mkdir -p /app/work /app/output
python3 -B /skills/weekly-skill/scripts/prepare_translation.py \
  --input /input --out /app/work/segmented_doc.json
```

读取输出中的 `sources`、`warnings`、`paragraphs`、`chunks`、`candidate_terms`：

- 每个翻译单元包含 `para_id`、真实文件、页码、章节、类型、完整 `source_text` 和源文 SHA-256；长段只按完整句子拆分，绝不截断。
- `chunks` 给出批次与 `context_before`；上下文只用于理解，不重复翻译。
- `candidate_terms` 只是候选，不是已确认译名。结合标题、摘要、结论和任务指定词表人工审定。

**异常必须处理**：PDF 无文字层、`(cid:N)` 乱码、页面提取失败或脚本返回非零时，先用 pdf-render-tool 与 ocr-tool 获取可校对文本；将 OCR 结果保存为 `/app/work/ocr_input/` 下的真实文本文件并重新分段。无法识别的页面、公式或表格在 `uncertainties` 标明位置，不得假装完整。

术语和分段细节见 `references/terminology.md`、`references/segmentation.md`。

## 3. 锁定术语并按批翻译、增量落盘

在 `result.json` 的主结果中建立 `term_table`（至少含 `source_term`、`translation`、`status`、`note`）与 `paragraphs`。案例指定译名优先于自动候选；无通用译名标 `new`，不得一词多译。

按 `chunks` 翻译，每批遵守：

1. 携带当前批次、前一段上下文和本批命中的锁定术语；以学术中文/目标语言重组长难句，不改变结论强度。
2. 每段输出 `{para_id, page, type, source_text, translation, notes}`；`source_text` 必须直接取自 `segmented_doc.json`，不得凭记忆重打。
3. 数字、单位、有效数字、比较符、误差、统计显著性、公式、URL/DOI、引文标记、图表编号原样保留，不擅自换算或增删。
4. 否定、条件、限定、因果、让步逐子句核对；代词指代不清时保留谨慎译法并标注。
5. 每批完成后立即更新 `/app/output/result.json`，先写临时文件再原子替换；未完成时 `status="partial"`，已覆盖范围和剩余工作写入 `uncertainties`。

每批或每两批从同一事实源重新生成可编辑双语稿，避免 JSON 与 Markdown 分叉：

```bash
python3 -B /skills/weekly-skill/scripts/render_bilingual.py \
  --result /app/output/result.json \
  --segmented /app/work/segmented_doc.json \
  --out /app/output/bilingual.md
```

翻译规范见 `references/translation-rules.md`，字段细节见 `references/output-schema.md`。

## 4. 最终门禁：先修复，再交付

完成全部范围后才改为 `status="answered"`，运行：

```bash
python3 -B /skills/weekly-skill/scripts/verify_translation.py \
  --result /app/output/result.json \
  --segmented /app/work/segmented_doc.json \
  --case /input/case.json \
  --report /app/output/qa_report.json
```

门禁会重新读取最终文件并检查：

- `case_id`、契约字段、状态、段号集合/顺序、源文一致性、空译和占位符；
- 术语锁及冲突译名；
- 数字（双向多重集）、比较方向、单位、引用、公式、URL/DOI、图表编号的缺失与新增；
- 否定、逻辑关系、限定/模态的定向复核；
- `bilingual.md` 是否包含全部已交付段号。

**退出码非零或存在硬错误时不得交付为 `answered`。** 修复后重新渲染、重跑。警告逐条人工复核；`--strict` 可把警告也设为非零。只有材料或预算确实不足时才保留 `partial`，最终命令追加 `--allow-partial`，并在 `uncertainties` 精确说明范围。不要为了通过检查删除源段、伪造译文或清空错误记录。

最后按需运行轻量结构检查：

```bash
python3 -B /skills/weekly-skill/scripts/check_output.py /app/output/result.json
```

## 5. 预算纪律与异常矩阵

预算约 64 次模型请求、900 秒、单响应 16,384 tokens。优先完整覆盖，不做无目标反复润色；每批 5–8 个语义连贯段落或直接使用 `chunks`。已用时间达到约 50% 时必须已有可恢复 checkpoint；剩余时间只够收尾时停止开新批，完成渲染、门禁和诚实状态。

| 情况 | 处理 |
|---|---|
| 扫描件/乱码/缺页 | OCR 与页面复核；不可读位置进 `uncertainties`，不猜 |
| 图片公式或表格 | 校对后重建；无法识别则保留位置并标人工复核 |
| 术语歧义或一词多义 | 按语境确定唯一主译名，记录依据；必要时标 `new` |
| 材料与任务范围不一致 | 以 case.json 和实际文件为准，记录差异，不自行扩大范围 |
| 预算不足 | 保留真实 partial 与完整 checkpoint，不虚报 answered |

## 6. 资源索引

- `scripts/prepare_translation.py`：真实输入发现、PDF/DOCX/文本分段、源文哈希、候选术语、批次。
- `scripts/render_bilingual.py`：由 result.json 与可信源文生成 bilingual.md。
- `scripts/verify_translation.py`：最终确定性门禁与 `qa_report.json`。
- `scripts/self_test.py`：合成回归测试；不是正式案例或成绩。
- `references/`：术语、分段、翻译规则、输出契约与自查清单。
- `EXAMPLES.md`：明确标注为合成示意的调用示例。
