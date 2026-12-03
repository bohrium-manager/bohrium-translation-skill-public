# 字段与 output_contract 映射

## 原则

1. 当前 `/input/case.json.output_contract` 优先。本文件定义的是规范断言记录和默认投影，不要求覆盖官方案例的字段名、类型、枚举或数组约束。
2. `result.json.case_id` 与输入值及 JSON 类型完全一致。
3. 已知字段由 `build` 自动投影；案例特有且需要科学判断的字段，在 draft 的 `contract_values` 中显式给出。`verify` 对字段名、类型、必需项、enum 和数组边界做递归检查；无法机械判断的约束会列入 review。
4. 最终 JSON 不带注释、不含 NaN/Infinity；缺失值用 `null` 或契约允许的空数组，并解释原因。

## 工作稿结构

```text
{
  snapshot_id: string,               // prepare 本次输出的真实快照 ID
  curator: string,                   // 策展 Agent URI；默认 urn:agent:nanopublication-skill
  created_at?: ISO-8601 带时区时间,   // 不提供则不伪造
  sources?: SourceMetadataProposal[],
  claims: ClaimProposal[],
  coverage: {complete: boolean, scope: string, gaps: string[]},
  uncertainty?: Uncertainty[],
  contract_values?: {caseSpecificField: value}
}
```

多个 `--draft` 按顺序读取，后一个文件可以按相同 `key` 修订前一个文件；同一文件内重复 key 会被拒绝。所有 draft 的 `snapshot_id` 必须等于本次 prepare 的快照。

## ClaimProposal

| 字段 | 必需 | 取值与含义 |
|---|---|---|
| `key` | 是 | 本次工作的稳定提议键，如 `c01`；最终 ID 为 `np-c01`。 |
| `status` | 是 | `reported` 或 `not_reported/unclear/conflict/unsupported`。 |
| `statement` | reported 必需 | 自包含、原子、可独立判真假的单句；保留语气和条件。 |
| `subject` | reported 必需 | 字符串或 `{label, type, identifier, value, unit}`。 |
| `predicate` | reported 必需 | 受控关系，见下表；`other` 时必须附 `relation_label`。 |
| `object` | reported 必需 | 字符串或实体对象；数值与单位不可丢。 |
| `conditions` | reported 必需 | 数组；无额外条件可 `[]`，不能把未知条件写成已验证。 |
| `polarity` | reported 必需 | `positive/negative/neutral/no_effect`。 |
| `modality` | reported 必需 | `asserted/hedged/hypothesis`。 |
| `origin` | reported 必需 | `this_work/cited_work/background`。 |
| `evidence_type` | reported 必需 | `direct/indirect` 或细分 `direct_measurement/author_claim/cited_work/inference`。 |
| `source_id` | 推荐 | `S1` 等；省略时由首条证据的来源决定。 |
| `evidence` | reported 必需 | 至少一个有效 support；其他角色见下文。 |
| `confidence` | reported 必需 | `{level: high/medium/low/unverified, basis: string}`；描述抽取与对齐可信度，不是论文结论的普遍真实概率。 |
| `basis` | 可代替 confidence.basis | 简述证据怎样支持主体、方向、客体、条件和归属。 |
| `citation` | cited_work 推荐 | 原文参考文献标号或作者-年份标记。 |
| `relation_label` | predicate=other 必需 | 更精确的关系文字。 |

## EvidenceProposal

```json
{
  "anchor": "S1-U0012",
  "quote": "该锚点原文中的连续子串；省略则绑定整个单元",
  "role": "support"
}
```

- `role`：`support` 直接/主要支持；`context` 提供定义、范围、表头等必要上下文；`counter` 反证或冲突；`reference` 指向参考文献条目。
- 页码为 PDF 物理页、从 1 开始；章节和段落来自实际解析。锚点、单元 SHA-256 和解析方式由脚本自动保存。
- quote 必须为非空字符串，先按原文精确匹配；仅在空白、跨行断词的保守归一化后匹配时给警告。不做大小写折叠、数字或化学符号归一化；数字、否定词和关系方向仍需 Agent 语义复核。
- 不把不同单元的两段文字拼接成一条 quote。多处证据应列多个 evidence 对象。

## 未解决提议

`not_reported/unclear/conflict/unsupported` 不进入 accepted assertions。必须写：

- `statement`：待解决的问题或待核验命题；
- `reason`：为何无法确定；
- `searched`：实际检查过的章节、页码或锚点数组；
- 若为 conflict，另附 support 与 counter 证据位置。

这些信息进入 `uncertainty` 和 `missing`，不冒充否定答案。

## 来源元数据提议

```json
{
  "source_id": "S1",
  "fields": {
    "title": {"value": "Visible title", "anchor": "S1-U0001", "quote": "Visible title"},
    "authors": {"value": ["A. Author"], "anchor": "S1-U0001"},
    "year": {"value": 2026, "anchor": "S1-U0001"},
    "doi": {"value": "10....", "anchor": "S1-U0001"}
  }
}
```

支持 `title/authors/year/doi/arxiv_id/version/venue/url`。每个值须能在同一来源的指定锚点找到；未知值保持 `null`。原始字节 SHA-256 始终保留，即使已有 DOI。

## 规范断言记录

`build` 输出的每条断言包含：

- `id/identifier/nanopub_uri/content_sha256`：稳定本地标识、确定性草稿 URI 与内容哈希；`unsigned=true`。
- `statement/assertion_text`、规范 `subject/object`、`predicate/relation/relation_label`。
- `conditions/polarity/modality/origin/evidence_type/citation`。
- `evidence[]`：锚点、角色、逐字 quote、来源、页/章节/段落定位、单元哈希与解析方式。
- `source.source_id`：链接 `sources[]` 中的真实论文及锚定元数据。
- `confidence.level/basis`、`warnings`、`merged_keys`。

## 根层常见字段别名

为适配不同案例，`build` 支持下列根层语义投影；实际是否出现由 output_contract 决定：

| 契约字段 | 投影来源 |
|---|---|
| `assertions/nanopublications` | 规范断言数组 |
| `claims/nanopubs/items/records` | 同一断言数组的别名 |
| `sources/input/source_metadata` | 来源与锚定元数据 |
| `evidence/evidence_index` | 带 claim_id 的扁平证据索引 |
| `uncertainty/uncertainties/limitations` | 缺口、未解决和拒绝原因 |
| `change_records/change_log` | 准备、修订与合并记录 |
| `summary` | 本次实际接受/拒绝/未解决计数 |
| `coverage` | 请求范围、完成布尔值与缺口 |
| `status` | 按契约 enum 映射的 success/partial/unable_to_determine 等 |

不要为“字段更多”而人为加入契约禁止的键；`additionalProperties:false` 会由 verify 报错。

## 四命名图草稿

每条断言导出四个同基址、非空且顺序固定的命名图：

1. `#Head`：Nanopublication 类型与三个子图链接。
2. `#assertion`：原子 statement、SPO、条件、极性与语气。
3. `#provenance`：论文来源、论文作者（如已核实）、证据类型、锚点、引文和定位。
4. `#pubinfo`：策展 Agent、内容哈希、可选真实创建时间、unsignedDraft 标记。

JSON-LD 使用真实 `@id + @graph` 命名图对象，不以普通嵌套对象冒充。TriG/JSON-LD 都是未签名本地草稿；URI 不是已注册的网络 nanopublication。
