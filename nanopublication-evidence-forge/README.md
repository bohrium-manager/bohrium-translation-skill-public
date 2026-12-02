# Nanopublication Evidence Forge

面向 Harbor / Bohr「阅读14｜Nanopublication」的原创、可执行 Skill：从当前案例真实论文建立带页码/章节/段落的证据锚点，辅助 Agent 拆解原子断言，逐条验证引文和来源，按原 `output_contract` 输出结果，并导出 JSONL、四命名图 TriG 与 JSON-LD 未签名草稿。

## 设计目标

- **契约优先**：每个案例的 `case_id` 和原始 `output_contract` 是最终 JSON 的权威来源。
- **证据优先**：先读取实际证据单元，再写断言；锚点、quote、来源字节 SHA-256 和页码可回查。
- **语义保真**：一条一命题，保留条件、单位、极性、语气、归属和统计限制。
- **局部失败隔离**：错误进入 rejected_claims，不拖垮其他有效断言；状态保持诚实。
- **确定性导出**：相同快照和 draft 生成相同 TriG；JSON-LD 使用真实命名图结构。
- **低依赖**：Python 3.10+ 标准库完成主流程，PDF/OCR 使用环境中已有工具。

## 文件

```text
SKILL.md                       Agent 主流程与异常处理
scripts/nanopub.py             prepare/candidates/read/build/verify/selftest
scripts/contract.py            动态 output_contract 递归校验
references/schema.md           工作稿、输出与契约映射
references/rules.md            原子化、证据、去重、置信度规则
references/examples.md         20 条合成样例与反例
tests/fixtures.json            合成正例和五类负例
tests/run.sh                   可重复本地自测
NOTICE.md                      公开方法参考与原创性说明
GITHUB_URL.txt                 本题公开目录与入口文件
LICENSE                        MIT
```

## Harbor 使用

```bash
SK=/skills/weekly-skill
W=/app/work/nanopub
O=/app/output

python3 -B "$SK/scripts/nanopub.py" prepare --case /input/case.json --input /input --work "$W" --out "$O"
python3 -B "$SK/scripts/nanopub.py" candidates --work "$W" --section Results --limit 18
python3 -B "$SK/scripts/nanopub.py" read --work "$W" S1-U0012

# Agent 阅读真实材料后写 $W/claims.json；snapshot_id 来自本次 prepare。
python3 -B "$SK/scripts/nanopub.py" build --case /input/case.json --work "$W" --out "$O" --draft "$W/claims.json"
python3 -B "$SK/scripts/nanopub.py" verify --case /input/case.json --work "$W" --out "$O"
```

本地运行时把上述路径替换为本地目录。脚本不会自动编造断言；没有 Agent 提供的科学判断，prepare 只生成诚实的 partial 结果。

## 可选依赖

- PDF 文本：PyMuPDF (`fitz`) 或 Poppler `pdftotext`。
- 扫描页 OCR：`pdftoppm` + `tesseract`；默认最多 6 页，可用 `NP_OCR_MAX_PAGES` 调整。
- 纯文本、Markdown、TeX、CSV、JSON、HTML 和 DOCX 无需第三方 Python 包。

OCR 数字、上下标、否定词和符号仍需人工复核。没有文本层且 OCR 不可用时，来源警告会保留在结果中，不会伪造解析成功。

## 自测

```bash
bash tests/run.sh
# 或
python3 scripts/contract.py --self-test
python3 scripts/nanopub.py selftest
```

2026-12-01 本地合成测试结果：4 条有效断言被接受，5 个错误提议被拒绝（重复 key、未知锚点、坏引文、未映射谓词、缺证据），动态契约与 TriG/JSON-LD 四图审计通过，并检查相同输入的 TriG 字节确定性。另有 13 项扩展回归覆盖状态覆盖防护、空/非字符串引文、null 条件、元数据值接地、修订稿状态保留、嵌套契约、精确 Schema、other 关系去重防护、投影断言篡改检测、const 状态映射、未解决约束阻断完成态和空输入警告。完整 CLI 退出码、PDF 物理页定位以及 rdflib 7.6.0 的 TriG/JSON-LD 实际解析也已验证。该结果只验证工具行为，不是正式案例成绩。

## 输出

- `result.json`：按当前案例契约投影的主结果。
- `assertions.jsonl`：逐条规范原子断言。
- `evidence_index.json`：证据—断言—来源定位索引。
- `nanopublications.trig` / `.jsonld`：每条四命名图、未签名的本地草稿。
- `validation.json`：实际接受/拒绝计数、契约检查、警告与审计结果。
- `verify_report.json`：重新打开已提交产物后的独立结构复核；`verify --strict` 另检查完成状态与拒绝项。

`nanopub_uri` 是确定性 `urn:nanopub:draft:<hash>`，不是已发布或已签名 Nanopublication 的网络地址。

## 局限

- 检索排序不保证覆盖所有结论；Agent 必须按任务范围阅读 Results、图表、结论和限制。
- quote 接地只证明文字存在，不证明逻辑蕴含；主体/关系方向、条件和归属由 Agent 负责。
- 当前 RDF 映射是受控关系的本地草稿映射，未进行 nanopub 网络签名、Trusty URI 转换或发布。
- PDF 多栏、复杂表格和扫描数学式可能需要页面级人工复核；工具会披露解析限制。

## 许可与参考

代码与文档采用 MIT 许可，见 `LICENSE`。公开方法参考和独立实现说明见 `NOTICE.md`。
