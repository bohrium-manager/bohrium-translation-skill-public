# notes.json 字段字典（v2.0）

`run_all.py start` 已按当前论文生成 `/app/work/notes.json`，其中包含所有待读章节。Agent 应在该文件上逐字段填写，不要另造章节编号或删除暂不会填的字段。

## 顶层字段

| 字段 | 必填 | 含义 |
|---|---|---|
| `schema` | 是 | 固定为 `evidence-linked-notes/2.0` |
| `case_id` | 是 | 与 `/input/case.json` 完全一致 |
| `source_sha256` | 是 | 与 `parsed.json.source.sha256` 完全一致，不得手改 |
| `doc` | 是 | 标题、论文类型、原文语言、笔记语言、一句话总览及其证据 |
| `paper_card` | 是 | 统一字段论文卡片 |
| `section_notes` | 是 | 按原论文顺序逐节填写 |
| `knowledge_points` | 是 | 可检索、可比较的原子条目 |
| `contract_answers` | 视任务 | 仅为自动映射无法覆盖的原始契约字段提供答案 |
| `unreported` | 是 | 原文未报告项及检索范围 |
| `uncertainty` | 是 | 解析、OCR、语义、冲突与笔记自身的边界 |
| `change_records` | 是 | 对模板或既有笔记的实质修改记录 |

## 证据对象

所有关键字段都使用相同的证据结构：

```json
{
  "block": "p03-b012",
  "quote": "原文中一个连续、逐字的片段；推荐至少 12 个归一化字符"
}
```

`page` 可省略，编译器会从块号补入真实物理页和坐标；若显式填写则必须与真实块页码一致。引文必须满足：

1. 从 `digest.py` 的输出中原样复制，不加省略号，不改大小写，不拼接不相邻句子。
2. 先在声明块内逐字匹配；若实际位于其他块，校验会报告 `QUOTE_RELOCATED`，须修正块号。
3. 关键论断中的数值、百分比及其单位必须在该字段自己的引文中出现。允许不改变结论的常规四舍五入；百分点差值可由同字段引文中的两个百分数直接计算。不得用全文其他位置的同数字代替。
4. 一个字段可有多个证据对象，分别支持其中的条件和数值。跨语言释义仍保留原文引文。
5. 公式或图表证据使用包含其编号/题注的块；图像像素本身的含义仍需人工复核。

重复引文可写入顶层 `evidence_registry`，其他字段用 `{"evidence_id":"E1"}` 引用。`run_all.py finalize` 在验证、编译和 PPT 生成前展开这些引用；独立调用 `verify_notes.py` 也会解析同一注册表。分批写入时使用 `patch_notes.py`，按 `section_id` 或知识点 `id` 合并，禁止 patch 改变案例或源哈希。

## doc

```json
{
  "title": "解析器识别并经原文复核的标题",
  "paper_type": "empirical | methods | review | theory | dataset | other",
  "language": "en",
  "notes_language": "zh",
  "one_sentence": "研究对象 + 方法 + 最重要结果；经验型论文保留关键数值",
  "evidence": [{"block": "p01-b014", "quote": "支持该总览的原文连续片段"}]
}
```

经验型、方法型或数据集型论文若原文报告定量结果，`main_findings` 不得只写“效果较好”。

## paper_card

六个必需字段：`research_question`、`data_materials`、`methods`、`main_findings`、`conclusions`、`limitations`。四个推荐字段：`novelty`、`preconditions`、`contributions`、`reported_metrics`。

普通字段：

```json
{
  "status": "reported",
  "text": "对原文的准确释义，主体、变量、条件与结论方向清楚",
  "conditions": "使结论成立的数据范围、样本、假设、仪器、参数或任务设置",
  "evidence": [{"block": "p02-b004", "quote": "原文连续片段"}]
}
```

`main_findings`、`limitations`、`contributions` 可使用数组，每条独立带证据。写作要求：

- `research_question`：作者要解决的问题，不把方法名当作研究问题。
- `data_materials`：数据集/样本/材料的来源、规模、划分与预处理；未给规模就说明未给。
- `methods`：输入、处理、输出与评价方法，保留数据划分、参数、模型/仪器版本、阈值等可复现条件。
- `main_findings`：对象 + 指标 + 数值/方向 + 对比基线 + 条件；相关关系不得改写为因果。
- `conclusions`：作者结论及其适用范围，保留 may/suggest 等语气。
- `limitations`：区分 `basis: author_reported` 与 `basis: inference`。推断局限必须说明依据，不得冒充作者自述。
- `preconditions`：让主要结论成立的假设、任务设置和边界；不要重复一句空泛的“结果可能不通用”。

原文确实未报告时：

```json
{
  "status": "not_reported",
  "reason": "已检查摘要、方法、结果与结论，未见样本量/代码链接/作者局限的明确报告"
}
```

不能为了形式完整而填 `not_reported`。若原文出现 limitation/future work 等线索，校验会给出人工复核警告。

## section_notes

每项对应 `outline.md` 中一个真实章节：

```json
{
  "section_id": "p02-b012",
  "number": "3.1",
  "title": "与解析章节标题一致",
  "status": "reported",
  "purpose": "本节在论证链中的局部任务，不复制整篇目的",
  "method": "本节的方法、数据与条件；无则留空",
  "results": "本节的定量/定性结果；无则留空",
  "conclusion": "本节自己的结论；无则留空",
  "link": "与前一节、后一节的承接；推断性承接不要冒充原文",
  "evidence": [{"block": "p02-b013", "quote": "支持本节总结的原文片段"}],
  "key_points": [
    {"text": "本节独有的具体要点", "evidence": [{"block": "p02-b014", "quote": "对应原文"}]}
  ]
}
```

有正文的一级章节必须有 `purpose` 和至少一项实质内容（方法、结果、结论或具体要点）；章节及要点证据必须落在本节块范围内，不能引用其他章节代替。子章节有独立重要内容时填写，不设机械数量门。父级标题没有独立正文时：

```json
{"status": "omitted", "omission_reason": "父级标题无独立正文，内容位于下一级章节"}
```

章节识别失败时，模板会按 PDF 物理页生成阅读单元，标题明确标为“章节未识别”；不得伪造章节号。

## knowledge_points

```json
{
  "id": "KP-01",
  "type": "concept | variable | method | result | metric | dataset | limitation | claim | term | assumption",
  "term": "标准术语或变量名",
  "aliases": ["原文缩写", "同义表述"],
  "text": "原文语境中的定义/作用/结果，一句话",
  "conditions": "适用条件（如适用）",
  "evidence": [{"block": "p04-b008", "quote": "定义或结论的原文"}],
  "related": ["KP-02"]
}
```

同一概念只建一条；别名用于归并而非重复建条。`related` 应引用已有 id。仅在契约要求或确有复用价值时生成，不设通用数量门；别名、关联和近似重复问题作为 warning 供人工归并。

## contract_answers

先检查 `case.json.output_contract`。已知字段由编译器自动映射。只有无法映射的字段才写：

```json
{
  "原始字段名": {
    "status": "reported",
    "text": "对任务问题的实际回答",
    "evidence": [{"block": "p05-b003", "quote": "支持答案的原文"}]
  }
}
```

无出处的纯字符串答案会被拒绝，嵌套属性中的数值同样受引文核验；不得覆盖可自动映射的字段。未知必填字段仅写 `not_reported` 仍属未完成。仍无法回答的字段不要强行填写，编译器会保留该字段并标 `missing`、将整体状态降为 `partial`。
