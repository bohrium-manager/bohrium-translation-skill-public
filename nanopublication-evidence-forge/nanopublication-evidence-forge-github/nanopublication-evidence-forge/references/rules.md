# 原子断言、证据与质量控制规则

## 1. 原子化判据

一条合格断言只提出一个可独立判真假的命题：给定其条件和证据，第三者无需同时裁决另一个结局或另一段因果链。

### 必须拆分

- 并列结局：`A improves accuracy and reduces latency` → accuracy 与 latency 两条。
- 不同受试者/数据集/时间窗：即使谓词相同，只要条件改变可独立判真，就分别建条。
- 比较与数值：`A outperforms B and reaches 92%` → 相对比较与绝对数值两条。
- 因果链：`A activates B, thereby lowering C` → 只有原文分别支持时才拆成 A→B、A→C；不得凭常识补中间机制。
- 对比与转折：主句与对照结果分别建条，不能把双方数值塞进同一 object。
- 方法与结果：`uses X` 与 `achieves Y` 是不同关系。

### 不应强拆

- 同义复述或仅为解释同一实体的同位语。
- 一个数值及其不确定区间/单位，若拆开会丢失测量含义。
- 定义一个复合条件所必需的限定语；它应进入 conditions 或 context evidence，而不是变成无证据的新结论。

### 自包含检查

隐去原文后，statement 仍能回答：谁/什么对象、什么关系、作用于谁/什么、在何条件、方向或否定是什么、作者语气如何。代词必须展开为实际实体。

## 2. 条件与语义守恒

以下条件若影响命题成立范围，必须保留：

- 研究对象、物种、人群、样本量、材料结构、模型/软件版本；
- 数据集及划分、评价指标、基线、统计阈值；
- 温度、压力、气氛、浓度、剂量、时间窗；
- 理论假设、仿真设置、适用域与外推限制。

数值比较必须检查归属：92% 属于哪个模型、哪个 split、哪个指标。`lower is better` 的指标不能把数值降低自动写成性能改善；只有在指标语义允许时使用 improves。

## 3. 受控关系

优先使用以下短谓词；只有无法表达时才用 `other + relation_label`，不能用自由长句作 predicate。

| 类别 | 关系 |
|---|---|
| 数值/属性 | `has_value, has_property, measures, characterizes, reports_value` |
| 方向/效应 | `increases, decreases, causes, activates, inhibits, regulates, improves, impairs` |
| 比较 | `outperforms, underperforms, differs_from, equals` |
| 关联/证据 | `associated_with, correlates_with, supports, contradicts, predicts` |
| 方法/数据 | `uses, requires, evaluated_on, trained_on, produces` |
| 结构/来源 | `contains, part_of, located_in, derived_from, is_a` |
| 物理/分子 | `binds, binds_to, interacts_with, converts_to` |
| 其他 | `achieves, reports, other` |

关系方向按证据原文，不从领域常识推断。`associated_with/correlates_with` 不能升级为 `causes`；非显著差异不能升级为等效或完全无效。

## 4. 最小充分证据

### 充分性

支撑证据合起来必须覆盖：

1. 主体及其指代；
2. 关系及方向/否定；
3. 客体、数值、单位或比较对象；
4. 使结论成立所必需的条件；
5. 归属与语气（本文结果、前人结果、假设、推测）。

### 最小性

- 优先单个完整结果句；不要无差别复制整段。
- 若条件或代词在前句/表头/图注中定义，用 `context` 锚点补足。
- 表格数值用实际数据行作 support，表头/脚注作 context。
- 多个前提支撑一个明确推论时，用多个 support/context，并在 confidence.basis 解释推理；标 `indirect/inference`。
- quote 不是关键词列表、翻译、改写或拼接。脚本只做空白/跨行断词的保守核验，不折叠大小写或改动数字符号；最终语义由 Agent 阅读确认。

## 5. 极性、语气、归属和证据类型

| 字段 | 判据 |
|---|---|
| `polarity=negative` | 原文明确否定该关系，或报告限定范围内的无显著差异；不能表示“证据不存在”。 |
| `polarity=no_effect` | 原文明确报告无效应；保留统计阈值与适用条件。 |
| `modality=hedged` | may/suggest/likely/可能/提示 等保留推测语气。 |
| `modality=hypothesis` | 尚待检验的假设、未来工作或研究设想。 |
| `origin=this_work` | 当前论文自己的实验、观察、仿真或明确结论。 |
| `origin=cited_work` | 当前论文转述的前人工作，保留引用标号。 |
| `origin=background` | 领域背景或定义，非本文新发现。 |
| `evidence_type=direct` | 证据文本直接陈述该断言；不要求 Agent 新增推理。 |
| `evidence_type=indirect` | 多个锚定前提共同支持一个明确、有限的推论。 |
| `direct_measurement` | 本文实验/表格/测量值；语义上比 direct 更具体。 |
| `author_claim` | 作者提出的定性机制或结论主张。 |
| `cited_work` | 证据来自被引工作的转述。 |
| `inference` | 作者或分析者的推测/间接推论，通常配 medium/low confidence。 |

“没有在该论文报告”用 claim.status=`not_reported`，不是 negative。“读不懂”用 unclear/unverified，不是 no_effect。

## 6. 去重与合并

仅当以下规范化语义键全部一致时合并：subject、predicate、object、conditions、polarity、modality、origin、source_id。合并只追加不同证据锚点，保留首个 ID，并写 `merged_keys` 与 change_records。

以下情况不得合并：

- 条件、数据集、模型版本或时间窗不同；
- 直接结果与推测结论；
- 本文发现与转引前人结果；
- 不同来源论文中表面相同的命题；
- 同主体但不同指标或关系。

## 7. 置信度依据

置信度评价“抽取和证据对齐是否可靠”，不是对科学命题真假的先验概率。

- `high`：原文直接给出完整主体/关系/客体/条件，锚点与数值清楚，无归属歧义。
- `medium`：需要有限上下文解析、规范化或明确的小步推理。
- `low`：文本模糊、OCR 风险、跨句推理或部分条件不清，但仍可诚实表达有限命题。
- `unverified`：尚无足够证据，通常应进入 unresolved 而非 accepted。

basis 必须具体指出判断依据和警告，不能只写“看起来合理”。

## 8. 覆盖与状态

`coverage.complete=true` 仅在已按原任务检查所有要求范围、数量、语言和限制后使用。遗漏高排名候选之外的结论时，应列 gaps。

- `success`：有 accepted 断言、覆盖完成、无 rejected/metadata 错误且契约通过。
- `partial`：有部分有效结果，但覆盖不全、存在被隔离错误或契约仍有问题。
- `unable_to_determine`：无有效断言或材料不足以支撑答案。
- 序列化成功不等于科学正确；verify 只证明结构、锚点和引文可回查，语义仍需 Agent 完成阅读复核。

## 9. 交付前负例清单

- 重复 ID/key；同一文件重复 key 必须拒绝。
- 不存在的锚点、错误页码或跨来源锚点。
- quote 不在原文、被翻译/改写、拼接不同段落。
- 自由谓词、反向关系、数值归错主体。
- 复合断言、条件丢失、否定/hedge 丢失。
- 转引冒充本文结果，作者与 curator 角色混淆。
- 缺 DOI/年份时猜测；用任务标签代替论文证据。
- 有 rejected/contract errors 却标 success；输出 JSON 带注释或不可解析。
