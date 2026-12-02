---
name: evidence-linked-academic-notes
description: >-
  Turn a real research paper into section-aligned, field-complete, searchable
  notes with verbatim evidence anchors and numeric/unit verification, then
  compile reusable Markdown/JSON/JSONL, an editable academic PPTX with speaker
  notes, rendered previews, and a Harbor-compliant result.json. Use for 文献总结、
  结构化笔记、论文卡片、章节总结、知识点提取、来源回链、可检索笔记、paper card、
  section summary、evidence-linked reading. Do not use for pure translation,
  polishing, bibliographic retrieval, or numerical simulation without reading.
---

# 证据锚定的学术精读笔记 + 可编辑 PPT

目标不是压缩摘要，而是同时做到：**对得上**（沿用原文章节与论证顺序）、**留得住**（问题、数据、方法条件、发现、结论、局限）、**找得回**（逐字引文回到页/块/坐标）、**用得上**（统一卡片、检索、跨篇比较）。

## 不可绕过的规则

1. 实际 PDF、`case.json`、`task.md` 是事实来源；不凭标题、领域标签或模型常识补造内容。
2. `start` 生成的章节模板必须逐节处理。关键论断、章节要点和知识点必须有 `evidence`；`not_reported` 必须写检索范围或原因。
3. `quote` 是原文连续逐字片段，不是改写。笔记里的数值与单位必须在该字段自己的引文中出现；章节证据必须属于本节，显式页码必须与真实块一致。
4. 最终 `status` 由脚本根据新鲜校验决定。不得自报 success，不得在验证失败后覆盖 result.json 假装成功。
5. 机器能检查结构、引文和数值，不能证明释义被原文语义蕴含；主体、比较方向、否定、因果与图表像素必须列入人工复核。

## 路径与依赖

本 Skill 通常位于 `/skills/weekly-skill`。使用绝对路径，不依赖当前目录：

```bash
SKILL_DIR=/skills/weekly-skill
[ -f "$SKILL_DIR/scripts/run_all.py" ] || SKILL_DIR="$(dirname "$(dirname "$(find /skills -name run_all.py 2>/dev/null | head -1)")")"
```

必需：Python 3、`pdftotext -bbox-layout`（poppler）。解析回退：PyMuPDF、pypdf；表格矢量线重建可选 `mutool`。PPT 仅用 Python 标准库。预览用 LibreOffice + `pdftoppm`；不可用时如实记录，不伪造。

## Step 0：读任务与契约

读 `/input/case.json` 和 `/input/task.md`，记录 `case_id`、全部原始 `output_contract` 字段、材料路径、指定输出和限制。`output_contract` 的未知字段之后用 `contract_answers` 回答，不得漏字段。

## Step 1：立即建立可交付的 partial

```bash
python3 "$SKILL_DIR/scripts/run_all.py" start \
  --case /input/case.json --work /app/work --out /app/output
```

该步骤自动发现 PDF、计算源 SHA-256、解析词级坐标与阅读顺序、生成章节树，并立即写出诚实的 `/app/output/result.json`。产物：

- `/app/work/parsed.json`：带 `pNN-bMMM` 块号、页码、坐标和结构的唯一事实底稿。
- `/app/work/outline.md`：原文章节顺序与页/块范围；无章节时明确降级为物理页单元。
- `/app/work/notes.json`：当前论文专用待填模板，含所有章节与源哈希。

若材料缺失、加密、无文字层或解析失败，保留 unable/partial 与人工接管原因，不继续编造。

## Step 2：按证据阅读，而非先写摘要

```bash
python3 "$SKILL_DIR/scripts/digest.py" --parsed /app/work/parsed.json --list
python3 "$SKILL_DIR/scripts/digest.py" --parsed /app/work/parsed.json --card
```

按 `outline.md` 顺序阅读。每次取 2–4 节，输出含可直接复制的块号和原文：

```bash
python3 "$SKILL_DIR/scripts/digest.py" --parsed /app/work/parsed.json \
  --section p01-b015 --section p02-b004 --max-chars 7000
```

出现 `CONTINUE` 就用其 `--offset` 续读，不能把截断当作读完整节。再取定量与图表证据：

```bash
python3 "$SKILL_DIR/scripts/digest.py" --parsed /app/work/parsed.json --numbers --max-chars 7000
python3 "$SKILL_DIR/scripts/digest.py" --parsed /app/work/parsed.json --tables
```

长文也要给每个实质章节写一条具体笔记；优先完整覆盖一级节，再补子节。900 秒预算下先保存 paper_card 与全部一级节，再补子节和知识点，但覆盖不足只能是 partial。

## Step 3：填写 notes.json

先读 `references/notes-schema.md`，在现有 `/app/work/notes.json` 上填写，保持 `case_id`、`source_sha256` 和章节 id 不变。

- **论文卡片**：六必填字段为 `research_question/data_materials/methods/main_findings/conclusions/limitations`；推荐补 `novelty/preconditions/contributions/reported_metrics`。
- **方法条件**：记录输入输出、样本规模/划分、参数、仪器或模型版本、评价设置；不要只列方法名。
- **主要发现**：对象 + 指标 + 数值/方向 + 基线 + 条件。保留不确定措辞，不把相关写成因果。
- **局限**：区分作者自述与笔记推断；作者没写就 `not_reported`，不得编造“常见局限”。
- **章节笔记**：`purpose/method/results/conclusion/link + key_points`，目的和要点必须是本节独有内容，不跨节复制模板句。
- **知识点**：一条一个概念/变量/方法/指标/结论；处理缩写、别名与 `related`，不重复建条。
- **未报告与冲突**：原文未报告、材料内部冲突、OCR/解析不确定分别写明；冲突两侧都保留锚点，不私自平均或择一。

## Step 4：校验、修复、再校验

```bash
python3 "$SKILL_DIR/scripts/verify_notes.py" \
  --parsed /app/work/parsed.json --notes /app/work/notes.json \
  --case /input/case.json --out /app/work/verification.json --allow-partial
```

逐项修复 `errors`：缺节、错序、空字段、未知块、过短/伪造/错位引文、数值或单位不受支持、重复术语、契约缺答。`warnings` 写入 `uncertainty` 或人工复核清单。不要为消除错误而删除有证据的负面结果或局限。

## Step 5：生成全部交付物与真实预览

```bash
python3 "$SKILL_DIR/scripts/run_all.py" finalize \
  --case /input/case.json --work /app/work --out /app/output --allow-partial
```

`finalize` 重新读取当前文件并新鲜校验，生成：

| 文件 | 用途 |
|---|---|
| `result.json` | `case_id`、原始契约字段（同时嵌套与顶层投影）、状态、来源、证据、边界、变更记录 |
| `notes.md` / `notes.json` | 人读版与完整结构化笔记 |
| `paper_card.json` | 多篇统一字段比较 |
| `knowledge_points.jsonl` / `search_index.jsonl` | 原子知识与检索索引 |
| `evidence.json` / `slide_evidence.json` / `verification.json` | 笔记锚点、PPT 页级映射与机器质量门 |
| `review_checklist.md` | 错误、警告和必须人工确认的语义边界 |
| `deck.pptx` | 可编辑学术 PPT；标题、论文卡片、知识点、逐节总结、图表、参考文献、证据地图；备注含引文锚点 |
| `previews/deck.pdf` 与 `slide-*.png` | 实际渲染预览（渲染器可用时） |
| `artifact_manifest.json` | 交付物大小与 SHA-256 |

只有无错误且契约完整时才为 `success`；有可用内容但存在缺口为 `partial`；无有效内容或材料不可读为 `unable`。

## 检索与跨篇复用

```bash
python3 "$SKILL_DIR/scripts/note_tools.py" search \
  --index /app/output/search_index.jsonl --query "optical modulation" -k 5
python3 "$SKILL_DIR/scripts/note_tools.py" compare \
  /path/paper1/notes.json /path/paper2/notes.json \
  --out-md comparison.md --out-csv comparison.csv
```

检索返回稳定条目 id、类型、正文和锚点；比较多篇使用相同卡片字段。未经当前验证通过的条目不得当作已核实知识复用。

## 异常处理

| 情况 | 处理 |
|---|---|
| 缺 PDF / 路径失效 | `unable`，列出缺失材料与所需输入 |
| 加密或权限受限 | 报告错误，不用文件名推断正文 |
| 无文字层/扫描页 | 标 `no_text_layer`；用可用 OCR 后重跑，否则只交付可读部分并列未读页 |
| 双栏错序/跨栏图 | 以词坐标和栏流重排；不能确认时记录 warning，并降低锚点精度声明 |
| 章节未识别 | 按物理页单元写笔记，标题标“章节未识别” |
| 表格/公式不完整 | 保留可读文本与坐标，标 partial；不猜像素数值 |
| 多篇 PDF | 明确主文档选择依据，其他文件列入 `other_materials`；不静默合并 |
| 超长文/预算不足 | 先落盘 partial，报告未精读章节；不以局部覆盖冒充全文 |
| 渲染器缺失 | 保留可编辑 PPT，预览标 unavailable |

## 最小示例（合成接口示意，非正式案例）

```bash
python3 "$SKILL_DIR/scripts/run_all.py" start --case /input/case.json --work /app/work --out /app/output
python3 "$SKILL_DIR/scripts/digest.py" --parsed /app/work/parsed.json --list
# Agent 逐节读取 digest，并按 references/notes-schema.md 填完 notes.json
python3 "$SKILL_DIR/scripts/run_all.py" finalize --case /input/case.json --work /app/work --out /app/output --allow-partial
```

示意返回：`{"case_id":"SYNTHETIC-01","status":"partial","verification":{"status":"fail","errors":[{"code":"QUOTE_UNRESOLVED"}]}}`。它演示失败也会被诚实保留；实际案例的状态以运行时校验为准。

维护者离线回归：`python3 "$SKILL_DIR/tests/selftest.py"`，使用纯合成数据，覆盖 45 项反向/集成检查；包括伪造引文/数值、单位错配、缺节、跨节证据、虚假未报告、旧源哈希、异常失效、契约类型、检索信任和真实 PPT 渲染。不包含正式案例或平台分数。
