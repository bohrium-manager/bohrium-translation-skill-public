# Bohrium Translation Skill

面向科研文献翻译的 Agent Skill。目标是把论文或指定章节翻译为**段落级对齐的双语对照结果**，同时保持术语一致、逻辑关系准确，并保留页码、段落和原文短引文等证据定位。

## 文件说明

- `SKILL.md`：主工作流程、异常处理与输出约定。
- `references/terminology.md`：术语抽取、译名选择与全篇一致性锁定。
- `references/segmentation.md`：长文分段、跨页跨栏与段落编号规则。
- `references/translation-rules.md`：否定、限定、因果、指代、数字单位、公式和引用的保真规则。
- `references/output-schema.md`：`result.json` 与双语对照工件的格式。
- `references/self-check.md`：提交前自查清单。
- `scripts/prepare_translation.py`：真实输入发现、分段、源文哈希、候选术语与批次。
- `scripts/render_bilingual.py`：从 result.json 和可信源文自动渲染双语稿。
- `scripts/verify_translation.py`：严格检查段落、术语、数字、单位、公式、引用、逻辑提示与契约。
- `scripts/check_output.py`：轻量结构检查。
- `scripts/self_test.py`：合成回归测试，不是正式案例或成绩。
- `docs/OPEN_SOURCE_REVIEW.md`：公开作品调研、独立实现与证据边界说明。
- `EXAMPLES.md`：明确标注为示意用途的最小调用示例。
- `GITHUB_URL.txt`：本作品公开仓库链接。

## 使用方式

本 Skill 面向玻尔竞赛的 Skill 评测运行方式。评测方将 Skill 安装到 `/skills/weekly-skill`，Agent 读取 `/input/case.json` 和 `/input/task.md` 后执行：

1. 识别翻译方向、范围、输入文件与 `output_contract`。
2. 运行 `prepare_translation.py` 生成可信分段；无文字层时使用 OCR，并标注不可读内容。
3. 审定并锁定术语表，按 `chunks` 分批翻译，每批更新 result.json。
4. 保留数字、单位、公式、图表编号、引用与逻辑关系，逐批调用 `render_bilingual.py`。
5. 运行 `verify_translation.py`，修复硬错误并人工复核警告后交付。

`result.json` 的字段名和状态枚举始终以具体案例的 `output_contract` 为准。

## 依赖与自检

PDF 文本提取使用运行环境的 `pdfinfo`/`pdftotext`；扫描件使用评测环境提供的页面渲染和 OCR 工具。DOCX 与其他文本处理、渲染和核验脚本使用 Python 3 标准库。

```bash
python3 scripts/prepare_translation.py --input /input --out /app/work/segmented_doc.json
python3 scripts/self_test.py
python3 scripts/verify_translation.py \
  --result /app/output/result.json \
  --segmented /app/work/segmented_doc.json \
  --case /input/case.json \
  --report /app/output/qa_report.json
```

`verify_translation.py` 是确定性 lint，不是语义正确性的替代证明；否定作用域、跨段指代与专业译名仍需 Agent 复核。

## 适用范围与限制

- 不包含任何平台正式案例答案、预制测试输出、评测成绩或运行日志。
- 扫描件、图片公式和图片表格可能只能部分识别；不可读或不确定内容必须明确标注，不得猜测补全。
- 术语表用于提高一致性，但专业译名仍可能需要领域专家复核。
- 本项目不依赖未说明的个人文件或手工步骤。

## 原创与许可

本作品由参赛者提交并负责审阅，开发过程中使用了 AI 辅助。公开内容为本次 Skill 及其说明和自检资源，不包含其他参赛者的提交内容。若后续引入第三方代码或材料，应在对应位置补充来源与原许可证。

本仓库采用 MIT License，详见 `LICENSE`。
