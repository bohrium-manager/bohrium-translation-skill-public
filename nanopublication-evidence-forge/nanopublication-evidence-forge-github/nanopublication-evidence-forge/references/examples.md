# 合成示例与边界

以下全部为说明字段和拆分的**合成示例**，不来自正式评测案例，不能当作任何论文事实。

## 最小可核验示例

原文单元：

```text
S1-U0003 | Results | page 1
Model Cedar reached 92% accuracy on the held-out split.
```

工作稿断言：

```json
{
  "key": "c01",
  "status": "reported",
  "statement": "Model Cedar achieved 92% accuracy on the held-out split.",
  "subject": {"label": "Model Cedar", "type": "model"},
  "predicate": "has_value",
  "object": {"label": "accuracy", "value": 92, "unit": "%"},
  "conditions": ["held-out split"],
  "polarity": "positive",
  "modality": "asserted",
  "origin": "this_work",
  "evidence_type": "direct",
  "source_id": "S1",
  "evidence": [{"anchor": "S1-U0003", "quote": "Model Cedar reached 92% accuracy on the held-out split.", "role": "support"}],
  "confidence": {"level": "high", "basis": "主体、指标、数值和数据划分均由同一句直接给出。"}
}
```

若原句是 `Model Cedar reached 92% accuracy and reduced latency to 18 ms`，应拆成 c01（accuracy）与 c02（latency），不能合并为 `has_value: 92% accuracy and 18 ms latency`。

## 二十条断言样例

| # | 合成 statement | subject → predicate → object | conditions | polarity / modality / origin | 说明 |
|---|---|---|---|---|---|
| 1 | Model Cedar achieved 92% accuracy on split A. | Model Cedar → has_value → 92% accuracy | split A | positive / asserted / this_work | 绝对性能值。 |
| 2 | Model Cedar achieved 88% accuracy on split B. | Model Cedar → has_value → 88% accuracy | split B | positive / asserted / this_work | 条件不同，不与 #1 合并。 |
| 3 | Model Cedar reduced latency to 18 ms on split A. | Model Cedar → decreases → latency to 18 ms | split A | positive / asserted / this_work | 与准确率结局拆开。 |
| 4 | Model Cedar outperformed Model Birch on accuracy on split A. | Model Cedar → outperforms → Model Birch | accuracy; split A | positive / asserted / this_work | 相对比较与绝对值拆开。 |
| 5 | Model Cedar did not differ significantly from Model Birch on calibration error (p=0.42). | Model Cedar → differs_from → Model Birch calibration error | p=0.42 | negative / asserted / this_work | 限定范围内的非显著结果。 |
| 6 | The results suggest that Model Cedar may generalize to dataset C. | Model Cedar → predicts → generalization to dataset C | dataset C | positive / hedged / this_work | 保留 may/suggest。 |
| 7 | Prior work reported 75% accuracy for Model Birch. | Model Birch → reports_value → 75% accuracy | cited work [12] | positive / asserted / cited_work | 不冒充本文实验。 |
| 8 | Catalyst X reduced activation energy by 0.25 eV at 450 K under N2. | Catalyst X → decreases → activation energy by 0.25 eV | 450 K; N2 | positive / asserted / this_work | 单位、温度、气氛守恒。 |
| 9 | Catalyst X achieved 94.2% selectivity at 450 K under N2. | Catalyst X → has_value → 94.2% selectivity | 450 K; N2 | positive / asserted / this_work | 与 #8 不同结局。 |
| 10 | Catalyst Y was reported to give 81.0% selectivity. | Catalyst Y → reports_value → 81.0% selectivity | cited work [2] | positive / asserted / cited_work | 转引归属。 |
| 11 | Drug D inhibited kinase K with an IC50 of 42 nM in the biochemical assay. | Drug D → inhibits → kinase K | biochemical assay; IC50 42 nM | positive / asserted / this_work | assay 条件不可丢。 |
| 12 | Drug D did not significantly change cell viability at 10 nM. | Drug D → affects → cell viability | 10 nM | no_effect / asserted / this_work | 不外推到其他剂量。 |
| 13 | Expression of gene G was positively correlated with marker M in cohort A. | gene G expression → correlates_with → marker M | cohort A | positive / asserted / this_work | 相关不写成因果。 |
| 14 | Knockout of gene G reduced marker M in cohort A. | gene G knockout → decreases → marker M | cohort A | positive / asserted / this_work | 干预结果可与相关结论并存。 |
| 15 | Method M requires feature normalization. | Method M → requires → feature normalization | stated pipeline | positive / asserted / this_work | 方法条件。 |
| 16 | Method M was evaluated on dataset D. | Method M → evaluated_on → dataset D | reported evaluation | neutral / asserted / this_work | 数据角色而非效果。 |
| 17 | Sensor S detected analyte A at a limit of 3 nM. | Sensor S → has_value → detection limit 3 nM | stated assay | positive / asserted / this_work | 检测限与响应值区分。 |
| 18 | Sensor S showed no detectable response to interferent I at 1 µM. | Sensor S → reports → no detectable response to interferent I | 1 µM | negative / asserted / this_work | 只表示该条件下的可检测性。 |
| 19 | The authors hypothesize that pathway P mediates the observed effect. | pathway P → causes → observed effect | hypothesis | positive / hypothesis / this_work | 不写成已证实机制。 |
| 20 | The simulation predicted a band gap of 1.8 eV for material Q. | material Q → has_value → predicted band gap 1.8 eV | simulation setup | positive / asserted / this_work | 计算预测不冒充实验测量。 |

## 典型错误对照

| 错误 | 修正 |
|---|---|
| `statement="A improves accuracy and latency"` | 拆为 accuracy、latency 两条。 |
| `quote="A improves accuracy"`（原句没有该文字） | 使用真实连续原文，不能为了“最短”而改写。 |
| `predicate="makes_better"` | 改为受控 `improves/outperforms/decreases`，按实际指标选择。 |
| 把 `may generalize` 写成 `generalizes` | modality=hedged，statement 保留 may。 |
| 把 `[12] reported ...` 标为 this_work | origin=cited_work，并保存 citation=[12]。 |
| 把无显著差异写成完全等效 | 保留指标、统计阈值与研究范围，polarity=negative。 |
| 两个相同 SPO 但不同 split 合并 | 条件不同必须保留两条。 |
| 引用两段原文并拼成一个 quote | 使用两个 evidence 锚点，basis 解释共同支持。 |

完整可执行正例和五类负例见 `tests/fixtures.json`。
