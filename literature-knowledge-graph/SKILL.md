---
name: literature-knowledge-graph
description: 从一篇或多篇真实科研论文（JATS/JSON/文本/PDF）构建证据绑定的知识图谱。用于文献知识图谱构建、实体关系抽取、跨篇别名归一、来源反查、图谱查询和增量更新；覆盖研究者/材料/方法/任务/指标/结论六类实体及使用/比较/优于/支持/矛盾五类关系。提供材料规范化、引文逐条反查、稳定 ID、显式合并、真实查询执行、output_contract 回填、GraphML/Mermaid 导出及真实 PNG/PDF/SVG 预览。材料缺失、证据不足或跨篇同名时保持不确定或分离，不补造论文内容。
---

# 文献知识图谱构建

把论文转成**每个节点和每条边都可回到原文**的可查询图谱。Agent 负责语义抽取和科学判断；随包脚本负责确定性的材料索引、证据反查、ID/合并、增量差异、查询、导出与终检。不要把脚本当成自动语义抽取器，也不要用手写 JSON 冒充脚本执行结果。

## 1. 四条铁律

1. **抽得准**：只抽论文实际出现的科研对象；找不到原文短引的实体删除，不用领域常识补全。
2. **连得对**：关系必须有直接、作者自述的证据。共现、综述转述、推测、假设语气不能单独建边，记入 `rejected_relations`。
3. **对得齐**：表面相似只生成候选，不自动合并。概念、论文特定实例、数值观察分层处理；不同条件/数值不合成一个结论，也不自动当成矛盾。
4. **查得到、回得去**：至少执行 `entity_lookup`、`relation_query`、`cross_paper_alignment` 三类查询；每条证据用 `source_id + paragraph_id + quote`，定位是组织方 JATS 段落 ID，不是自编 PDF 页码。

## 2. 输入识别与立即落盘

1. 读取 `/input/case.json`、实际 `task.md`、`environment/resources.yaml`（若存在）及真实材料；材料可能位于其他路径时先 `find /input -type f`。
2. 从 `case.json` 读取 `case_id` 与原始 `output_contract`。本 Skill 支持 list、`{"fields": [...]}`、`properties` 和普通字段映射；未知字段必须在 `graph.work.json` 的 `contract_answers` 中给出证据支持的值，不能用 `null` 或占位符冒充完成。
3. 典型材料为 `corpus-manifest.json`、`material.json`、`primary-material.json`、`secondary-material.json`、`secondary-publisher.xml`。`material.json` 是索引，不允许借此把同篇不同格式当跨篇证据。
4. 根 DOI/title/authors 只属第一篇；第二篇只用自己的元数据。先读少量真实段落确认结构，再批量处理；文件名和领域标签不是正文。
5. 若另提供 PDF，读取真实 PDF；扫描件先 OCR 并标记识别限制。本修订材料没有 PDF 页码时不得编造页码，行内公式/上下标需核对时用原 XML。

运行：

```bash
SKILL_DIR=/skills/weekly-skill
python3 "$SKILL_DIR/scripts/prepare_materials.py" \
  --input /input --work /app/work --out /app/output
```

该步生成 `/app/work/paragraphs.jsonl`、`sources.json`、`contract.json`，并立即保存诚实的 `/app/output/result.json`（`status=partial`）。输入哈希是脚本对实际文件计算的 SHA-256；manifest 中声明的哈希与实际文件不符时须记录冲突。

## 3. 900 秒内的强制流程

> 64 次模型请求内按 4–8 个段落一批读取；每批更新工作文件。先保契约、证据、更新和三类查询，再增加可选节点或额外表图。

| 时间参考 | 动作 | 必备产物 |
|---|---|---|
| 0–60 s | 读取输入、运行 prepare | partial result、段落索引 |
| 60–300 s | 抽取第一篇 | `graph.primary.work.json` |
| 300–450 s | 抽取第二篇，形成未合并候选 | `graph.work.json` |
| 450–570 s | 引文反查、跨篇逐项决策 | 候选与双边证据 |
| 570–650 s | 保存基线并应用更新 | 稳定 ID、增量差异 |
| 650–720 s | 写查询规格并实际执行 | ≥3 个执行回执 |
| 720–800 s | 导出与渲染 | JSON/Mermaid/GraphML/PNG/PDF/SVG |
| 800–860 s | 严格校验和修复 | validation-report.json |

### 3.1 第一篇基线

复制 `templates/graph.work.json` 为 `/app/work/graph.primary.work.json`，只填第一篇节点/边，然后运行：

```bash
python3 "$SKILL_DIR/scripts/kg_tool.py" assemble \
  --case /input/case.json --paragraphs /app/work/paragraphs.jsonl \
  --work /app/work/graph.primary.work.json \
  --out /app/work/primary-result.json
```

基线查询尚不存在，`partial` 是正常状态。保存后不得重排其 ID。

### 3.2 第二篇与候选对齐

复制完整工作模板为 `/app/work/graph.work.json`，保留第一篇全部 ID，加入第二篇独立候选节点/边。然后生成候选：

```bash
python3 "$SKILL_DIR/scripts/kg_tool.py" candidates \
  --work /app/work/graph.work.json \
  --out /app/work/alignment-candidates.json
```

逐条审阅候选，在 `entity_alignment.merge_decisions` 写 `candidate_a`、`candidate_b`、`decision`、`basis` 和两篇各自证据。`decision` 只能是：

- `merge`：有唯一标识、明确同义或足够上下文证据；必须另写 `into`，其值为要保留的基线节点 ID。装配器会真实合并别名与全部来源，并记录 `absorbed_ids`。
- `keep_separate`：同名但不同样品、模型实例、数据集切片、实验条件或论文特定观察；也说明概念层与实例层是否不同。
- `undetermined`：证据不足，写清还需要什么信息。不得悄悄合并。

仅 `merge` 会改变图；`keep_separate` 是普通对齐决策，不自动等于 `conflicts`。`conflicts` 只记录真正不兼容的主张/数值，并保留双方条件与证据。

### 3.3 查询规格与最终装配

从 `templates/queries.json` 创建 `/app/work/queries.json`。至少包含：

1. `entity_lookup`：实体名称/别名与证据；
2. `relation_query`：关系、方向、条件和端点；
3. `cross_paper_alignment`：一项真实 `merge` 与一项 `keep_separate`/`undetermined`（可分多个查询）。

可增加 `provenance`、`neighborhood`、`conflict_query`。查询文件只写规格，不手写结果。运行总控：

```bash
python3 "$SKILL_DIR/scripts/finalize.py" \
  --case /input/case.json --paragraphs /app/work/paragraphs.jsonl \
  --work /app/work/graph.work.json --queries /app/work/queries.json \
  --baseline /app/work/primary-result.json \
  --candidates /app/work/alignment-candidates.json \
  --out /app/output --tmp /app/work/finalize --require-preview
```

总控真实执行：预装配 → 查询 → 最终装配 → 导出 → 渲染 → 严格校验，保存每步命令、stdout/stderr 和退出码。若渲染工具确实不可用，保留可编辑图源并写明原因；不得用空白图或源码冒充已渲染预览。

## 4. 实体、关系与证据规则

### 实体六类

`researcher`、`material`、`method`、`task`、`metric`、`conclusion`。详细边界见 `references/entity_relation_taxonomy.md`。

- `entity_level=concept`：通用方法/任务/材料概念；`instance`：特定样品、模型实例、数据切片或论文特定观察。
- 同名不同对象用 `disambiguator` 区分；跨篇不同数值放在论文特定 metric/conclusion 节点或边的 `attributes` 与 `claim_key`，不得合并成单一数值。
- 每个实质节点至少一条 `direct` 证据；引用他人可标 `citation_attribution`，但不能因此建成本文实证关系。

### 关系五类

`uses`、`compares`、`outperforms`、`supports`、`contradicts`。关系必须保留 `source → target` 方向、`condition`、可选 `negated` 和 `claim_key`。数值比较须将原数值放 `attributes`，且每个数值必须能在支持引文中找到。缺条件写 `not_reported`，不要补造。

### 证据对象（必填）

```json
{
  "source_id": "primary 或 secondary",
  "paragraph_id": "实际 JATS 段落 ID",
  "quote": "该段落中连续、原样的短引",
  "role": "author_claim 或 citation_attribution",
  "evidence_strength": "direct 或 indirect"
}
```

禁止省略号拼接、跨段拼接、替换公式后冒充原引。脚本会做 Unicode/空白规范化后的连续子串反查；通过机械反查不等于关系语义必然正确，Agent 还须逐边确认主语、谓语、方向、宾语和条件都在该证据中。

## 5. 输出与验收

`/app/output/result.json` 至少含：

- `case_id`、`status`、`status_detail`；
- `graph.nodes`、`graph.edges`；
- `entity_alignment.candidates/merge_decisions/conflicts`；
- `queries`（每项含结果子图、证据、undetermined、执行命令、图哈希与退出码）；
- `incremental_update`（added/preserved/removed/merged/kept_separate/undetermined/conflicts 与图哈希）；
- `rejected_relations`、`uncertainty`、`change_log`、`contract_coverage`、`artifacts`；
- 原始 `output_contract` 的所有字段，字段名保持不变。

同时交付 `graph.json`、`graph.mmd`、`graph.graphml`、`graph.png`、`graph.pdf`、`graph.svg`、`validation-report.json` 和真实执行清单。GraphML 的 `evidence_json` 保留全部证据，`absorbed_ids` 保留合并谱系。

独立终检命令：

```bash
python3 "$SKILL_DIR/scripts/validate_result.py" \
  --case /input/case.json --paragraphs /app/work/paragraphs.jsonl \
  --result /app/output/result.json --baseline /app/work/primary-result.json \
  --check-files --strict
```

只有结构、引文、数值、契约、候选复核、三类查询、基线 ID 与产物均通过，且语义复核完成，才可保留 `success`；部分完成必须说明限制和人工接管位置。不得编造运行日志、工具版本、科学数据或评测分数。

## 6. 异常处理

| 情形 | 处置 |
|---|---|
| 缺 `case.json`/材料或无法解析 | prepare 保留 partial；写清缺哪个文件/字段，其他可读部分继续 |
| 引文不在指定段落 | 回到原文重定位；不得改写成能通过校验的“原引” |
| 同名/同名冲突 | 候选保持分离或 undetermined，记录双边证据 |
| 两篇数值不同 | 分条件保留观察；只有真正不兼容时才记 conflict |
| 查询无结果 | 返回空子图与“证据不足”，不把无结果写成不存在 |
| 图哈希/基线 ID 校验失败 | 重跑查询或修复更新，不能删除校验来通过 |
| 渲染失败 | 保存 JSON/Mermaid/GraphML 与真实错误，preview=unavailable |
| 时间不足 | 保留当前 result 和工作文件；先完成契约、证据、更新和三类查询，再扩实体 |

## 7. 最小示例（合成，非正式案例答案）

`examples/synthetic/` 提供可运行的合成两篇语料、primary 工作文件、含合并/保持分离决策的完整工作文件及四个查询规格。它不包含任何正式案例论文、白板或答案。

```bash
python3 tests/test_workflow.py
```

该测试实际执行 prepare、primary 基线、候选生成、finalize、渲染和严格校验，并用错误引文、错误来源、未审候选、伪造数值和图哈希篡改做负例。示例输出只用于说明接口，不得复制为正式案例结果。

## 8. 提交前清单

- [ ] 所有 `output_contract` 字段与 `case_id` 已回填，未知字段无 null/占位符。
- [ ] 所有实质节点/边及对齐、冲突、查询证据均通过原段落反查。
- [ ] 关系有直接 `author_claim`；共现/转述/推测已列入 rejected_relations。
- [ ] 候选全部复核；merge 有 `into` 和双边证据；不同样品/实例/数值未误并。
- [ ] 三类以上查询实际执行，图哈希等于最终图；空结果有 honest undetermined。
- [ ] primary→secondary 后旧 ID 全保留，removed 为空，合并谱系可回查。
- [ ] GraphML 未丢第二篇证据；PNG/PDF/SVG 来自最终图或如实标 unavailable。
- [ ] `validate_result.py --strict` 为 0；示例与正式结果明确区分。

## 9. 文件索引

- `references/entity_relation_taxonomy.md`：实体/关系定义与反例。
- `references/evidence_and_alignment.md`：证据分级、三层身份和合并规程。
- `references/query_and_update.md`：查询规格、更新与产物字段。
- `references/design-rationale.md`：公开高分作品的学习点、适用边界与来源。
- `schema/result.schema.json`：结果结构参考；运行校验以 `validate_result.py` 为准。
- `templates/`：工作文件与查询规格模板。
- `scripts/`：本文件全部命令的实现。
