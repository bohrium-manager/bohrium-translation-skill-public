# Evidence-linked Academic Notes

面向玻尔产品周赛「阅读10｜文献总结与结构化笔记」的可执行 Agent Skill。将真实科研 PDF 转为与原文章节对齐、字段完整、引文可回核、数值可验证、可检索与可比较的笔记，同时生成可编辑学术 PPT 和真实渲染预览。

## 核心差异

- **章节骨架来自原文**：支持单双栏、跨流拆分标题、阿拉伯/罗马/中文编号与无编号标准章节；识别失败时按物理页诚实降级。
- **笔记不是自由文本黑箱**：统一论文卡片、逐节目录与知识点模板均由当前 PDF 动态生成。
- **证据与数值硬校验**：引文必须在声明块内逐字出现；数值、百分比和单位必须由该字段自己的引文支持。
- **状态不能自报**：`finalize` 强制重新校验；缺一级节、伪造引文、关键数值错误和契约漏答属于硬错误，知识点数量、近似模板和可选预览仅产生警告。
- **核心内容先落盘**：先编译笔记和 result，再生成 PPT/预览；异常保留当前源下可恢复的笔记，不再清空契约。
- **可继续加工**：Markdown、JSON、JSONL、检索、跨篇比较、证据坐标、可编辑 PPT、PDF/PNG 预览与 SHA-256 清单。

## 依赖

必需：Python 3.9+、poppler `pdftotext`。

可选回退/增强：PyMuPDF、pypdf、`mutool`（表格矢量线）、LibreOffice 与 `pdftoppm`（PPT 预览）、OCR 工具（扫描件）。PPT 生成、笔记校验、检索与比较仅使用 Python 标准库。

## 快速开始

```bash
export SKILL_DIR=/path/to/evidence-linked-academic-notes

# 1. 发现材料、解析原文并立即保存 partial
python3 "$SKILL_DIR/scripts/run_all.py" start \
  --case /input/case.json --work /app/work --out /app/output

# 2. 查看篇首，以全局游标顺序读原文；按 NEXT_OFFSET 续读至 DONE
python3 "$SKILL_DIR/scripts/digest.py" --parsed /app/work/parsed.json --card
python3 "$SKILL_DIR/scripts/digest.py" --parsed /app/work/parsed.json \
  --reading-pack --offset 0 --max-chars 12000

# 3. Agent 分批写 patch，按 section_id 合并；相同引文可用 evidence_registry 复用
python3 "$SKILL_DIR/scripts/patch_notes.py" \
  --notes /app/work/notes.json --patch /app/work/patch-01.json

# 4. 校验、修复，再生成最终交付物
python3 "$SKILL_DIR/scripts/verify_notes.py" \
  --parsed /app/work/parsed.json --notes /app/work/notes.json \
  --case /input/case.json --out /app/work/verification.json --allow-partial
python3 "$SKILL_DIR/scripts/run_all.py" finalize \
  --case /input/case.json --work /app/work --out /app/output --allow-partial
```

独立使用时，`--case` 可指向一个包含 `case_id` 和 `output_contract` 的 JSON；也可通过 `--pdf /path/paper.pdf` 显式指定主文档。

## 输出

| 文件 | 内容 |
|---|---|
| `result.json` | case_id、原始 output_contract、状态、来源、证据、不确定性与变更记录 |
| `notes.md` / `notes.json` | 人读笔记与完整结构化数据 |
| `paper_card.json` | 统一字段卡片 |
| `knowledge_points.jsonl` | 原子知识点 |
| `search_index.jsonl` | 可查询卡片、章节要点与知识点 |
| `evidence.json` / `slide_evidence.json` | 笔记锚点与 PPT 页级证据映射 |
| `verification.json` / `review_checklist.md` | 机器质量门与人工复核边界 |
| `deck.pptx` | 可编辑演示文稿，备注含证据锚点 |
| `previews/` | 实际 PDF 与逐页 PNG（渲染器可用时） |
| `artifact_manifest.json` | 文件大小和 SHA-256 |

## 检索与比较

```bash
python3 scripts/note_tools.py search --index /app/output/search_index.jsonl \
  --query "optical modulation" -k 5
# 默认按条目排除验证失败内容；仅在调试时追加 --include-unverified
python3 scripts/note_tools.py compare paper1/notes.json paper2/notes.json \
  --out-md comparison.md --out-csv comparison.csv
```

## 文档导航

- `SKILL.md`：Agent 执行流程、异常处理与最小示例。
- `references/notes-schema.md`：字段、证据、状态与契约字典。
- `references/method.md`：解析、校验、检索与状态模型。
- `references/open-source-review.md`：实际研读的开源作品、吸收机制与未照搬缺陷。
- `references/evaluation.md`：真实开发测试、复现命令与公平对照协议。

## 测试

```bash
python3 tests/selftest.py
```

正向流水线与 62 项合成反向/集成检查均应通过；环境具备 LibreOffice 与 pdftoppm 时还会实际渲染 PPT 为 PDF/PNG。测试只使用合成数据；真实公开论文回归结果见 `references/evaluation.md`。这些测试不构成平台分数声明。

## 适用范围与限制

适用于有文字层的科研 PDF 和结构化阅读任务。扫描件依赖 OCR；公式和图像的科学含义不能由文本匹配自动证明。引文/数值核验不代替语义蕴含复核，最终产物明确保留人工检查项。多 PDF 输入不会静默合并，主文档选择与未读材料均会记录。

## 维护与许可

版本：3.0.0（2026-12-02）。修改脚本后须同步更新 SKILL/README、运行回归并核对实际输出。许可证：MIT；开源方法学习与归因见 `NOTICE.md` 和 `references/open-source-review.md`。
