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

双语稿由 `scripts/render_bilingual.py` 从 result.json 与可信分段源文自动生成，不手工维护两份源文。每段采用：

```markdown
#### 【P001】页 1｜body

**原文**

...与 segmented_doc.json 完全一致的源文...

**译文**

...对应译文...
```

- 段号与 result.json 的 `paragraphs[].para_id` 一致，顺序与源文一致。
- 公式、图表编号、文献引用在译文中原样保留。
- 每次修改 result.json 后重新渲染；最终 `verify_translation.py` 检查 Markdown 是否漏段。

## 7. 中间产物与质量报告

- `/app/work/segmented_doc.json`：源文件哈希、段号、页码、源文哈希、候选术语与批次。
- `/app/output/result.json`：唯一业务事实源，逐批原子更新。
- `/app/output/bilingual.md`：自动渲染的可编辑双语对照稿。
- `/app/output/qa_report.json`：最终确定性检查的真实错误与警告，不得手工改写为通过。

## 8. 铁律（官方案例约束）

1. **只用包内材料**：只依据实际提供的 PDF；材料没写的明确写「未报告」，不联网补、不用模型自身知识补。
2. **数字/表头/单位逐字保留**，不擅自换算。
3. **不新增材料外事实**，不补造文献、DOI、作者。
4. **诚实优先**：译不出/译不准就标注，不猜。
