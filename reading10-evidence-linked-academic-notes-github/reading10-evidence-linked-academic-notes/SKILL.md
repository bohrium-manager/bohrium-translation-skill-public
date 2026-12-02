---
name: evidence-linked-academic-notes
description: >-
  Read a real research PDF into accurate, section-aligned notes with verbatim
  evidence and checked numbers. Produce reusable Markdown/JSON/JSONL, an editable
  PPTX with speaker notes and real previews, and a Harbor-compliant result.json.
  Use for 文献总结、结构化笔记、论文卡片、章节总结、知识点提取、来源回链、paper card、
  section summary、evidence-linked reading. Do not use for pure translation or polishing.
---

# 证据锚定的学术精读笔记

目标按优先级排列：**先读准主要科学内容，再覆盖一级章节，最后生成附加格式**。所有事实来自实际 PDF、`case.json`、`task.md`，不得凭标题或常识补造。

## 路径与启动

Skill 通常位于 `/skills/weekly-skill`：

```bash
SKILL_DIR=/skills/weekly-skill
[ -f "$SKILL_DIR/scripts/run_all.py" ] || SKILL_DIR="$(dirname "$(dirname "$(find /skills -name run_all.py 2>/dev/null | head -1)")")"
```

先读 `/input/case.json` 与 `/input/task.md`，确认 `case_id`、全部 `output_contract` 字段和指定产物，再启动：

```bash
python3 "$SKILL_DIR/scripts/run_all.py" start \
  --case /input/case.json --work /app/work --out /app/output
```

`start` 自动选择并披露主 PDF、计算 SHA-256、解析页/块/章节，立即保存诚实的 `result.json`，生成 `/app/work/parsed.json`、`outline.md` 和 `notes.json`。必需工具为 Python 3 与 `pdftotext -bbox-layout`；解析回退为 PyMuPDF/pypdf。PPT 仅用标准库，真实预览使用 LibreOffice 与 `pdftoppm`。

## 1. 顺序读原文

先看摘要和结构，再用统一阅读包顺序读完全文：

```bash
python3 "$SKILL_DIR/scripts/digest.py" --parsed /app/work/parsed.json --card
python3 "$SKILL_DIR/scripts/digest.py" --parsed /app/work/parsed.json \
  --reading-pack --offset 0 --max-chars 12000
```

阅读包含 `pNN-bMMM` 块号、页码和逐字原文。按输出中的 `NEXT_OFFSET` 续读，直到 `DONE`；它不是每节各自计数。需要补看某节时：

```bash
python3 "$SKILL_DIR/scripts/digest.py" --parsed /app/work/parsed.json \
  --section SECTION_ID --max-chars 9000
```

表格或公式只读文本不够时，再运行 `--tables` 并查看对应 PDF 页；不能把未读取的像素数值写成已报告。无需重复运行 `--numbers`，阅读包已含这些原文。

## 2. 分批填写笔记

在现有 `/app/work/notes.json` 上填写，不改变 `case_id`、`source_sha256` 或已有 `section_id`。为避免反复重写长 JSON，每批写一个 patch 并合并：

```bash
python3 "$SKILL_DIR/scripts/patch_notes.py" \
  --notes /app/work/notes.json --patch /app/work/patch-01.json
```

字段要求如下；更完整类型见 `references/notes-schema.md`。

- **六字段卡片**：`research_question`、`data_materials`、`methods`、`main_findings`、`conclusions`、`limitations`。方法写输入输出、样本/划分、参数与评价条件；发现写对象、指标、方向/数值、基线与条件。局限未报告时用 `{"status":"not_reported","reason":"已检查……；未找到……"}`。
- **一级章节**：每节写本节独有的 `purpose`，并按内容选择 `method`、`results`、`conclusion`、`link`；至少一项实质内容和本节证据。`key_points` 用于补重要细节，不要求每节凑满五段。
- **子章节**：有独立重要内容时填写；不得为填子节牺牲一级章节和主要发现。
- **知识点**：仅在契约要求或确有复用价值时生成；一个条目一个概念，不设通用数量门槛。
- **任务专属字段**：`output_contract` 中不能自动映射的字段写入 `contract_answers`，仍附证据或诚实 `not_reported`。
- **边界**：区分作者自述与笔记推断；保留否定、条件和不确定性。内部冲突两侧均保留，不擅自择一。

### 引文规则与复用

每个报告型卡片字段、章节和知识点都需要 `evidence`。`quote` 必须是该块中的连续逐字片段；关键数值、单位、主体和比较方向必须由本字段引文支持，章节证据必须属于该节。短但精确的引文可以使用，仍需人工确认语义覆盖。

同一引文重复使用时，可在 patch 的 `evidence_registry` 注册一次：

```json
{
  "evidence_registry": {"E1": {"block": "p03-b012", "quote": "原文中的完整连续片段"}},
  "paper_card": {"main_findings": [{"status": "reported", "text": "含条件的主要发现", "evidence": [{"evidence_id": "E1"}]}]}
}
```

`finalize` 会在校验和 PPT 生成前展开引用。直接写完整 `evidence` 对象同样有效。

## 3. 一次集中校验与修复

完成六字段卡片和全部一级章节后立即校验：

```bash
python3 "$SKILL_DIR/scripts/verify_notes.py" \
  --parsed /app/work/parsed.json --notes /app/work/notes.json \
  --case /input/case.json --out /app/work/verification.json --allow-partial
```

集中修复 `errors` 一轮：当前源/案例不一致、缺契约字段、缺一级节、错序、空卡片、伪造或跨节引文、关键数值/单位不受支持、未读扫描页。`warnings` 是人工复核提示，不必为消除警告反复改写；不得删除真实负面结果或不确定性。

最后做一次内容导向的语义复核，而不是再查字段数量：公式的分子/分母、缩放与梯度方向是否写反；base/big 等模型变体的条件是否混用；基线是否属于相同数据和训练设置；内部冲突是否同时检查摘要、正文与表格；未来工作只能写“本文未报告实验/作为未来工作”，不能推断作者“尚未完成”。这些语义判断不能由引文字符串匹配替代。

## 4. 最终交付

```bash
python3 "$SKILL_DIR/scripts/run_all.py" finalize \
  --case /input/case.json --work /app/work --out /app/output --allow-partial
```

`finalize` **先编译核心笔记和 result，再生成 PPT 与预览**。异常不会删除当前源下已有笔记；PPT/预览失败保留核心交付并记录警告。

| 产物 | 内容 |
|---|---|
| `result.json` | case_id、原始契约字段、状态、来源、边界与变更记录 |
| `notes.md` / `notes.json` / `paper_card.json` | 人读笔记、结构化笔记、统一卡片 |
| `knowledge_points.jsonl` / `search_index.jsonl` | 原子知识与逐条可信状态检索索引 |
| `evidence.json` / `verification.json` / `review_checklist.md` | 引文锚点、硬错误/软警告、人工语义复核项 |
| `deck.pptx` / `slide_evidence.json` | 可编辑 PPT、演讲者备注引文与页级证据映射 |
| `previews/deck.pdf` / `slide-*.png` | 渲染器可用时的真实 PDF/PNG 预览 |
| `artifact_manifest.json` | 文件大小与 SHA-256；不包含未登记的旧预览 |

只有硬校验无错误且原始契约完整时才为 `success`；有可用内容但存在实质缺口为 `partial`；无有效内容或材料不可读为 `unable`。不得手工覆盖状态。

## 预算 checkpoint

- 前 1/3 时间：完成原文阅读、六字段卡片和主要章节 patch，并落盘。
- 中间 1/3：补齐一级节、任务专属字段，做一次集中校验与修复。
- 约 650 秒：无论附加格式是否完成，都先执行一次 `finalize --no-ppt --no-render` 保存当前核心结果。
- 最后阶段：运行完整 `finalize`，生成 PPT/预览并复核 result。时间不足时优先核心笔记，不执行 selftest、检索演示或开源操作。

## 异常与复用

- 缺 PDF、加密或无权限：报告 unable/partial 和实际原因，不根据文件名猜正文。
- 扫描页：列 `unread_pages`；有可用 OCR 时先 OCR 再重跑，否则只交付已读部分。
- 章节未识别：按 PDF 物理页组织，标题标“章节未识别”。多 PDF 的选择依据和其他材料均披露，不静默合并。
- 表格/公式不完整：保留文本与坐标并标边界，不猜图中数值。
- 检索：`note_tools.py search --index /app/output/search_index.jsonl --query "..."` 默认只返回逐条验证可用的条目，即使整篇为 partial；`--include-unverified` 必须显式使用。跨篇复用可用 `note_tools.py compare`。

维护者离线回归：`python3 tests/selftest.py`。62 项合成/集成检查覆盖伪引文、错单位、缺节、跨节证据、未读页、契约类型、异常保留、分页 PPT 和真实渲染；不包含官方案例或平台分数声明。
