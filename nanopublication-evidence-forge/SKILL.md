---
name: nanopublication-evidence-forge
description: "Evidence-first scientific Nanopublication authoring. Index the actual case/PDF into stable source anchors, split atomic falsifiable claims while preserving conditions/polarity/modality/attribution, bind minimum sufficient verbatim evidence, separate this work from cited work, project onto the case's original output_contract, and export JSONL plus unsigned four-named-graph TriG and JSON-LD. Use for Nanopublication, scientific claim extraction, evidence grounding and Reading-14; never fabricate missing evidence or metadata."
version: 3.0.0
---

# Nanopublication Evidence Forge

把当前案例的真实论文变成**逐条可独立判真、可回原文复核、可被程序读取**的原子断言。本 Skill 不代替科学阅读：Agent 负责理解、拆分和判断；脚本负责真实文本索引、锚点/引文核验、去重、契约映射与序列化。

## 1. 适用边界与硬约束

- 触发：Nanopublication、科研断言拆解、证据绑定、结论核验、机器可读知识单元导出。
- 每个案例独立工作目录，材料以 `/input/case.json`、`task.md` 和实际文件为准；文件名或领域标签不是证据。
- `/app/output/result.json` 必须有与原输入**类型和值完全一致**的 `case_id`，并覆盖原始 `output_contract` 的全部字段。随附参考 Schema 只补足语义，**绝不覆盖当前案例契约**。
- 只生成未签名本地 Nanopublication 草稿，不宣称已注册/发布到 nanopub 网络。缺 DOI、作者、年份、版本或证据时保留 `null`/未报告状态并列入 `uncertainty`，不编造。
- 预算：64 次模型请求、900 秒、单次响应 16384 tokens。先落盘合法 partial，再分批改进；不要一次通读整篇后才开始写结果。

## 2. 四步主流程

设：

```bash
SK=/skills/weekly-skill
W=/app/work/nanopub
O=/app/output
mkdir -p "$W" "$O"
```

### Step 1 — 读取真实输入，建立证据快照并早落盘

```bash
python3 -B "$SK/scripts/nanopub.py" prepare \
  --case /input/case.json --input /input --work "$W" --out "$O"
```

先亲自阅读 case/task，明确要求的范围、断言数量、语言和输出字段。`prepare` 自动发现 PDF/DOCX/MD/TXT/TEX/JSON 等材料，生成：

- `snapshot.json`：来源路径、SHA-256、解析器、页数、OCR/失败警告和本次 `snapshot_id`；
- `units.jsonl`：带 `S1-U0001` 等稳定锚点的实际段落/句子，含页码、章节、段落和原文；
- 初始 `/app/output/result.json`：诚实的 `partial`，不冒充已完成答案。

扫描件仅在工具可用时有限 OCR，并在来源记录标注；无法读取的页不得臆测。若材料为空、加密或路径错误，保留失败原因并人工接管，不把 `case.json` 的任务文字当作论文证据。

### Step 2 — 先选证据，再写断言工作稿

用候选检索定位高信号段落，再按锚点读取完整上下文：

```bash
python3 -B "$SK/scripts/nanopub.py" candidates --work "$W" --section Results --limit 18
python3 -B "$SK/scripts/nanopub.py" read --work "$W" S1-U0012 S1-U0014
```

候选排序只是检索辅助；相关段落即使排名低也要阅读。读结论句前后的定义、研究对象、表头、图注和限制。

把真实判断写入 `$W/claims.json`（UTF-8 JSON），结构见 `references/schema.md`。每条已报告断言至少含：

```json
{
  "key": "c01",
  "status": "reported",
  "statement": "Model Cedar reached 92% accuracy on the held-out split.",
  "subject": {"label": "Model Cedar", "type": "model"},
  "predicate": "has_value",
  "object": {"label": "accuracy", "value": 92, "unit": "%"},
  "conditions": ["held-out split"],
  "polarity": "positive",
  "modality": "asserted",
  "origin": "this_work",
  "evidence_type": "direct",
  "source_id": "S1",
  "evidence": [{"anchor": "S1-U0012", "quote": "原文中最短充分的连续子串", "role": "support"}],
  "confidence": {"level": "high", "basis": "该句同时给出模型、指标、数值与数据集划分。"}
}
```

`quote` 必须是对应锚点原文的非空连续子串；省略 quote 表示绑定完整锚点单元。仅空白与跨行断词的保守规范化用于核验，不改变大小写、数字或符号，也不把改写当逐字引文。跨句证据用多个锚点及 `support/context/counter/reference` 角色表达，不拼接成假引文。

### Step 3 — 构建、导出并复核

```bash
python3 -B "$SK/scripts/nanopub.py" build \
  --case /input/case.json --work "$W" --out "$O" --draft "$W/claims.json"
python3 -B "$SK/scripts/nanopub.py" verify \
  --case /input/case.json --work "$W" --out "$O"
```

`build` 逐条隔离错误到 `rejected_claims`，保留其他有效项；同主体/关系/客体/条件/极性/来源的等价断言才合并证据，条件不同绝不误并。生成：

- `result.json`：案例契约字段、状态、来源、断言、证据、覆盖范围、不确定性、拒绝项和变更记录；
- `assertions.jsonl`、`evidence_index.json`：逐条可机读记录；
- `nanopublications.trig`、`nanopublications.jsonld`：每条含 Head/assertion/provenance/pubinfo 四个非空命名图；论文作者与来源证据在 provenance，策展 Agent 只在 pubinfo；
- `validation.json`：本次实际计数、契约检查、警告和导出审计；`verify_report.json`：重新打开产物后的独立复核。

`verify` 默认检查结构、契约、证据和导出；最终交付前另跑 `verify --strict`，它还会要求完成状态和零 rejected claims。若原任务只能部分完成，则不要为追求退出码而隐去真实缺口。

若 `rejected_claims` 非空，只修对应 key；支持后续 `--draft` 文件按 key 修订，并再次 build/verify。全部问题修复且覆盖范围满足原任务后才可写 `status=success`；否则保留 `partial`/`unable_to_determine` 和明确缺口。复合句警告仍需人工拆分，不能因脚本退出码为 0 就忽略。

## 3. 科学判定规则（决定正确性）

详见 `references/rules.md`，最低要求：

1. **一条一命题**：并列、多个结局、因果链和对比分别拆；每条陈述脱离原文也能知道主体、关系、客体和条件。
2. **条件守恒**：人群/材料、模型版本、数据集、温度、剂量、时间窗、比较基线、阈值、单位写入 conditions/object，不泛化局部结果。
3. **语义而非词袋**：证据必须真正支持关系方向、数值归属、否定和限定；字面匹配只是机械门槛，不是语义蕴含证明。
4. **语气与归属**：`positive/negative/no_effect`、`asserted/hedged/hypothesis`、`this_work/cited_work/background` 分开；相关不升级为因果，作者转引不冒充本文发现。
5. **最小充分证据**：quote 覆盖主体、关系、客体及必要条件；太短丢条件、太长整段照搬都不合格。
6. **缺失与冲突**：`not_reported` 必须写 `reason` 和实际 `searched` 范围；冲突保留双方证据，不擅自裁决。

## 4. 异常处理与预算收尾

| 情况 | 正确动作 |
|---|---|
| 无文本层/扫描件 | 记录 OCR 页与未读页；数字、否定词和符号须回看页面，无法确认即 unverified。 |
| 原文不可访问/加密 | 保留合法 partial，列缺失文件和人工接管点，不用标题或常识补答案。 |
| 断言无支撑 | 不进入 accepted；进入 unresolved/rejected，并写已查范围。 |
| 证据跨图表/跨段 | 多锚点分别记录；在 basis 说明它们如何共同支持，不伪造连续 quote。 |
| 断言与证据冲突 | 保留 support 与 counter 双方锚点，状态 conflict，不输出确定结论。 |
| 契约字段含义不明 | 读原 task/case，使用 draft 的 `contract_values` 提供有证据的值；`verify` 未通过不得标 success。 |
| 接近预算 | 保存当前 build 和真实缺口；优先保证已读结论正确，不牺牲证据换数量。 |

## 5. 最小示例、自测与资源

- 字段与契约映射：`references/schema.md`
- 拆解/证据/去重/置信度：`references/rules.md`
- 20 条合成断言样例和最小示例：`references/examples.md`
- 正例与五类负例：`tests/fixtures.json`（重复 key、错锚点、坏引文、未映射谓词、缺证据）

真实本地自测（仅合成材料，不是正式案例成绩）：

```bash
python3 -B /skills/weekly-skill/scripts/contract.py --self-test
python3 -B /skills/weekly-skill/scripts/nanopub.py selftest
```

Python 3.10+ 标准库即可处理文本；PDF 使用可用的 PyMuPDF 或 Poppler `pdftotext`，OCR 需要 `pdftoppm` 和 `tesseract`。缺失依赖会如实记录，不静默伪造解析状态。
