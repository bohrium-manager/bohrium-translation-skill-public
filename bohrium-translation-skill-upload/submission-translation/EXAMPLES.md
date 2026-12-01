# 最小调用示例（示意，非正式案例）

> 以下为**示意示例**，说明接口与完整流程，**不是**任何正式测试案例的结果。正式案例由评测平台提供。

## 输入

`/input/case.json`（示意）：

```json
{
  "case_id": "trans-demo-001",
  "task_instruction": "将给定论文翻译为中文，保持术语一致、段落对齐",
  "materials": [{"path": "/input/paper.pdf", "kind": "pdf"}],
  "output_contract": {
    "case_id": "原样保留",
    "status": "answered|partial|insufficient_evidence|input_error",
    "result": "题目主结果（结构化）",
    "claims": "每条关键结论附 kind、evidence、source_id、location",
    "uncertainties": "未报告、无法判断、冲突、人工复核项"
  }
}
```

## 调用方式（Agent 侧）

1. Skill 加载后，Agent 读 `/input/case.json` 与 `/input/task.md`，确定翻译方向与范围。
2. 运行 `prepare_translation.py` 生成带源文哈希的段落和批次；扫描件则先走 ocr-tool。
3. 审定并锁定术语表，按 `chunks` 逐批翻译，保留数字、单位、公式、引用与否定关系。
4. 每批更新 result.json，并用 `render_bilingual.py` 重新生成 bilingual.md。
5. 最后运行 `verify_translation.py`；硬错误全部修复，警告逐条复核后才能以 answered 交付。

```bash
python3 /skills/weekly-skill/scripts/prepare_translation.py --input /input
python3 /skills/weekly-skill/scripts/render_bilingual.py
python3 /skills/weekly-skill/scripts/verify_translation.py
```

开发资源的本地合成回归测试：`python3 scripts/self_test.py`。该测试不读取正式案例，也不产生平台成绩。

## 示意输出（节选）

`/app/output/result.json`：

```json
{
  "case_id": "trans-demo-001",
  "status": "answered",
  "result": {
    "direction": "en2zh",
    "term_table": [
      {"source_term": "photocatalysis", "translation": "光催化", "status": "locked", "note": ""}
    ],
    "paragraphs": [
      {"para_id": "P001", "page": 1, "type": "heading", "source_text": "Photocatalytic Degradation of Dyes", "translation": "染料的光催化降解", "notes": ""},
      {"para_id": "P002", "page": 1, "type": "body", "source_text": "The degradation rate reached 98% in 60 min.", "translation": "60 分钟内降解率达到 98%。", "notes": "数字与单位逐字保留"}
    ],
    "artifact": "bilingual.md"
  },
  "claims": [
    {"kind": "数字", "evidence": "reached 98% in 60 min", "source_id": "P002", "location": "页1"}
  ],
  "uncertainties": []
}
```

`/app/output/bilingual.md`（示意）：

```markdown
# 染料的光催化降解（译文）

**【原文 P001】** Photocatalytic Degradation of Dyes
**【译文 P001】** 染料的光催化降解

**【原文 P002】** The degradation rate reached 98% in 60 min.
**【译文 P002】** 60 分钟内降解率达到 98%。
```

## 说明

- 示例中的数值、页码、字段均为**演示用途**，与实际案例无关。
- 正式运行时 `result.json` 字段以该案例 `output_contract` 为准（见 `references/output-schema.md`）。
