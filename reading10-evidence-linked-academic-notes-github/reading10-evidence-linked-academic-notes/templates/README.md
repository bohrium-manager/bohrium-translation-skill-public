# 动态模板说明

正式运行时不要从静态示例复制论文内容。执行：

```bash
python3 scripts/run_all.py start --case /input/case.json --work /app/work --out /app/output
```

脚本会按当前 PDF 生成：

- `work/notes.template.json`：字段与证据结构模板；
- `work/notes.json`：绑定当前 `case_id` 和 `source_sha256`、包含所有真实章节 id 的待填笔记；
- `work/outline.md`：章节、页码和块范围；
- `output/result.json`：即时 partial。

字段定义见 `references/notes-schema.md`。这样可避免静态模板与论文实际章节不一致。
