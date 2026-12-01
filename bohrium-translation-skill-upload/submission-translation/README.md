# Bohrium Translation Skill

面向科研文献翻译的 Agent Skill。目标是把论文或指定章节翻译为**段落级对齐的双语对照结果**，同时保持术语一致、逻辑关系准确，并保留页码、段落和原文短引文等证据定位。

## 文件说明

- `SKILL.md`：主工作流程、异常处理与输出约定。
- `references/terminology.md`：术语抽取、译名选择与全篇一致性锁定。
- `references/segmentation.md`：长文分段、跨页跨栏与段落编号规则。
- `references/translation-rules.md`：否定、限定、因果、指代、数字单位、公式和引用的保真规则。
- `references/output-schema.md`：`result.json` 与双语对照工件的格式。
- `references/self-check.md`：提交前自查清单。
- `scripts/check_output.py`：产物结构自检脚本，仅使用 Python 标准库。
- `EXAMPLES.md`：明确标注为示意用途的最小调用示例。
- `GITHUB_URL.txt`：本作品公开仓库链接。

## 使用方式

本 Skill 面向玻尔竞赛的 Skill 评测运行方式。评测方将 Skill 安装到 `/skills/weekly-skill`，Agent 读取 `/input/case.json` 和 `/input/task.md` 后执行：

1. 识别翻译方向、范围、输入文件与 `output_contract`。
2. 从实际材料读取原文；无文字层时使用 OCR，并标注不可读内容。
3. 建立并锁定术语表，按语义边界分段。
4. 逐段翻译并保留数字、单位、公式、图表编号和文献引用。
5. 输出 `/app/output/result.json` 及双语对照工件。

`result.json` 的字段名和状态枚举始终以具体案例的 `output_contract` 为准。

## 依赖与自检

Skill 工作流使用评测环境提供的 PDF 文本提取、页面渲染和 OCR 工具。自检脚本只依赖 Python 3 标准库：

```bash
python3 scripts/check_output.py /app/output/result.json
```

## 适用范围与限制

- 不包含任何平台正式案例答案、预制测试输出、评测成绩或运行日志。
- 扫描件、图片公式和图片表格可能只能部分识别；不可读或不确定内容必须明确标注，不得猜测补全。
- 术语表用于提高一致性，但专业译名仍可能需要领域专家复核。
- 本项目不依赖未说明的个人文件或手工步骤。

## 原创与许可

本作品由参赛者提交并负责审阅，开发过程中使用了 AI 辅助。公开内容为本次 Skill 及其说明和自检资源，不包含其他参赛者的提交内容。若后续引入第三方代码或材料，应在对应位置补充来源与原许可证。

本仓库采用 MIT License，详见 `LICENSE`。
