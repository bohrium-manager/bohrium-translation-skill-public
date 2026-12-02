# 实体与关系分类法

本文件展开 `SKILL.md` 第 4 节。宁可少抽，不可脑补；每个对象都必须在指定论文段落中有连续短引。

## 实体六类

| type | 覆盖 | 应保留 | 不抽取 |
|---|---|---|---|
| `researcher` | 作者、被引研究者、机构、团队 | 姓名/机构、作者自述或转述角色 | “previous studies”等无具体对象 |
| `material` | 材料、样品、数据集、软件系统、模型实例 | 名称、版本、来源、样品/实例区分 | 未具体命名的“various catalysts”等 |
| `method` | 方法、算法、技术、流程、工具 | 方法名、关键条件/步骤 | 泛化的“analysis/modeling” |
| `task` | 命名任务、benchmark、评测数据集任务 | 任务名、输入输出约束 | 未命名的“the task” |
| `metric` | 指标、测量、评价标准 | 指标名、数值、单位、适用条件 | 原文未报告的指标或外推数值 |
| `conclusion` | 发现、结论、主张 | 原句、作者自述/他人转述、限定强度 | Agent 推断的引申结论 |

### 概念、实例、观察

- `concept`：方法或 benchmark 的概念身份；可以跨篇合并，但需正证据。
- `instance`：具体样品、模型 checkpoint、数据集切片、实验设置；通用术语相同不代表同一实例。
- 数值观察用论文特定的 metric/conclusion 实例与条件表示。不同数值不自动意味着概念不同，也不自动构成矛盾。

## 关系五类

| type | 含义与方向 | 可接受证据 | 不建边情形 |
|---|---|---|---|
| `uses` | 主体使用/采用对象 | use、employ、based on、fine-tune on、采用、基于 | 仅同段共现、参考文献顺带提及 |
| `compares` | 主体与对象比较 | compare/contrast/相比，比较条件明确 | 两个数值并列但没有比较陈述 |
| `outperforms` | 优胜方→被超越方 | outperform、exceed、优于、超过，含数值/条件 | “may be better”等推测 |
| `supports` | 证据→被支持结论 | support、confirm、consistent with、证实、一致 | 综述转述被当成本文实证 |
| `contradicts` | 一方与另一方不兼容 | contradict、inconsistent、矛盾、相反 | 条件不同但主张并非互斥 |

每条边记录 `condition`、`direction`、`claim_key`；负关系用 `negated=true` 并在 Mermaid/GraphML 中显式标注。`claim_key` 用于区分同类型、同端点但不同论文/条件/数值的主张，防止数值合并。

## 作者自述与转述

- `author_claim`：本文作者自己的方法、结果或判断。
- `citation_attribution`：本文引用/转述他人工作。
- 节点可用 direct citation attribution 证明“论文中提到了这个对象”；实质关系至少需要一条 `direct + author_claim`。其余情况放入 `rejected_relations`，写明共现、转述、推测或跨篇实例不明等原因。
