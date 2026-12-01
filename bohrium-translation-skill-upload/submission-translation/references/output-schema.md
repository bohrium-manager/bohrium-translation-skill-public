# result.json 字段与双语对照工件规范

## 1. 最重要：以 case.json 的 output_contract 为准

`/input/case.json` 的 `output_contract` 规定 `result.json` 的**字段名**与 **status 取值**，逐字照用。阅读类题目的典型契约（实测自官方示例，供参照）：

```json
{
  "case_id": "原样保留",
  "status": "answered | partial | insufficient_evidence | input_error",
  "result": "题目主结果（结构化）",
  "claims": "每条关键结论附 kind、evidence、source_id、location",
  "uncertainties": "未报告、无法判断、冲突、人工复核项"
}
```

## 2. status 四选一

- `answered`：任务范围内段落已全部翻译完毕
- `partial`：实际已给内容有部分尚未译完
- `insufficient_evidence`：材料不足以完成翻译（如缺页/扫描不清），但能说明缺口
- `input_error`：输入材料缺失/损坏/无法读取

不要用 `success`/`failed`。

## 3. result 字段（双语对照主结果）

```json
{
  "term_table": [
    {"source_term": "photocatalysis", "translation": "光催化", "status": "locked", "note": ""}
  ],
  "direction": "en2zh",
  "scope": "全文 / 指定章节",
  "paragraphs": [
    {
      "para_id": "P001",
      "page": 1,
      "type": "body | heading | caption | table_header | footnote | reference",
      "source_text": "原文段落（逐字）",
      "translation": "译文段落",
      "notes": "译法依据 / 特殊处理说明"
    }
  ],
  "artifact": "bilingual.md"
}
```

要点：

- `source_text` 逐字取自原文（不改写原文）。
- `translation` 为对应译文，段落与原文一一对齐。
- `notes` 说明关键译法依据（尤其术语、歧义、意译处）。
- `artifact` 指向 `/app/output/` 下的可编辑双语对照文件。

## 4. claims 字段（证据链）

关键术语、数字、逻辑关系等的溯源：

```json
{"kind": "术语|数字|关系|公式|引用", "evidence": "原文短引文",
 "source_id": "P003 第2句", "location": "页3右栏"}
```

## 5. uncertainties 字段（缺口与不确定）

所有译不准、歧义、缺失、待人工确认项：

- 术语无通用译名（status=new 的术语）
- 代词指代不清、否定范围不清
- 公式/表格为图片且无法识别
- 扫描不清、原文残缺、跨页续接待确认

## 6. 双语对照工件（bilingual.md）格式

```markdown
# 论文标题（译文）

> 方向：英→中；术语表见 result.json term_table

## 摘要
**【原文 P001】** ...原文...
**【译文 P001】** ...译文...

## 1 引言
**【原文 P002】** ...原文...
**【译文 P002】** ...译文...
```

- 每个段落用 `【原文 para_id】` / `【译文 para_id】` 成对出现，保证可逐段回看。
- 段号与 result.json 的 `paragraphs[].para_id` 一致。
- 公式、图表编号、文献引用在译文中原样保留。

## 7. 铁律（官方案例约束）

1. **只用包内材料**：只依据实际提供的 PDF；材料没写的明确写「未报告」，不联网补、不用模型自身知识补。
2. **数字/表头/单位逐字保留**，不擅自换算。
3. **不新增材料外事实**，不补造文献、DOI、作者。
4. **诚实优先**：译不出/译不准就标注，不猜。
