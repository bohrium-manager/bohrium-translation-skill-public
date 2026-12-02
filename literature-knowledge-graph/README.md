# Literature Knowledge Graph Skill

面向 Bohrium Playground「阅读15｜文献知识图谱构建」（`product-arena-10-760d1a0b`）的可执行 Skill。目标不是生成一段看似合理的图谱描述，而是让论文中的每个实体、关系、合并决策和查询结果都能回到指定论文的 JATS 段落与连续原文短引。

## 能力

- 六类实体：研究者、材料、方法、任务、指标、结论；五类关系：使用、比较、优于、支持、矛盾。
- 两篇独立论文的段落索引、来源元数据边界和实际输入 SHA-256。
- 引文逐条反查、数值证据检查、作者自述/转述区分、直接/间接证据分级。
- 跨篇候选生成但不自动合并；显式 merge/keep_separate/undetermined，保留稳定 ID 与 `absorbed_ids`。
- primary→secondary 实际增量差异；旧 ID 被删除或重编号即校验失败。
- 真正执行实体、关系、跨篇对齐、溯源、邻域和冲突查询，记录最终图哈希与执行回执。
- 原样回填 `case_id` 与 `output_contract` 字段；未知字段缺失即失败。
- 导出 JSON、Mermaid、GraphML，并从最终图真实渲染 PNG/PDF/SVG；GraphML 不丢第二篇证据或合并谱系。
- 合成端到端正例与负例测试，不包含正式案例论文、白板或预制答案。

## 依赖

- Python 3.9+；核心流程仅使用标准库。
- 真实预览可选依赖 Matplotlib；运行环境中存在时使用，不存在则诚实记录 `preview=unavailable`，不会生成假图。
- 无网络访问、个人本地路径或未声明服务依赖。

## 正式案例调用顺序

```bash
export SKILL_DIR=/skills/weekly-skill

# 1. 真实材料规范化，立即写出 partial result
python3 "$SKILL_DIR/scripts/prepare_materials.py" \
  --input /input --work /app/work --out /app/output

# 2. Agent 按 SKILL.md 读取段落，填写 primary 工作文件后，建立基线
python3 "$SKILL_DIR/scripts/kg_tool.py" assemble \
  --case /input/case.json --paragraphs /app/work/paragraphs.jsonl \
  --work /app/work/graph.primary.work.json \
  --out /app/work/primary-result.json

# 3. 加入第二篇独立候选，生成待审跨篇候选（绝不自动合并）
python3 "$SKILL_DIR/scripts/kg_tool.py" candidates \
  --work /app/work/graph.work.json --out /app/work/alignment-candidates.json

# 4. Agent 审完候选并写查询规格；总控执行查询、更新、导出、渲染与终检
python3 "$SKILL_DIR/scripts/finalize.py" \
  --case /input/case.json --paragraphs /app/work/paragraphs.jsonl \
  --work /app/work/graph.work.json --queries /app/work/queries.json \
  --baseline /app/work/primary-result.json \
  --candidates /app/work/alignment-candidates.json \
  --out /app/output --tmp /app/work/finalize --require-preview
```

完整规则、时间预算和异常处理见 [SKILL.md](SKILL.md)。

## 最小合成示例

`examples/synthetic/` 含两篇明确标注为 synthetic 的 JSON 论文、段落索引、manifest、primary/final 工作文件和四个查询规格。它演示：

- AlphaParser、BetaSet 的概念合并并保留 primary ID；
- 同名 SharedSolvent 的不同样品保持分离；
- 不同条件下的 F1=0.80 与 F1=0.83 作为不同观察保留，不合成、不误判矛盾；
- 第二篇未评价 BaseReader，因此不创建第二篇 outperforms 边。

运行完整正例与负例：

```bash
python3 tests/test_workflow.py
```

开发环境中最后一次实际执行为 **9 项测试全部通过**：10 个最终节点、5 条边、4 个执行查询、41 条证据反查，0 错误、0 警告，PNG/PDF/SVG 均由 Matplotlib 3.10.9 实际生成。这些是合成夹具的测试结果，不是平台成绩。

## 目录

```text
SKILL.md                         Agent 主流程与验收门槛
README.md                        安装/调用/依赖/限制
LICENSE                          MIT
requirements.txt                 依赖说明（核心无第三方依赖）
references/                      分类法、证据对齐、查询更新、公开作品学习记录
schema/result.schema.json        结果 JSON Schema 参考
scripts/prepare_materials.py     真实材料规范化与契约初始化
scripts/kg_tool.py               证据装配、候选、显式合并、更新、查询
scripts/finalize.py              固定终检顺序与真实步骤日志
scripts/validate_result.py       独立结构/证据/契约/查询/产物校验
scripts/export_graph.py          JSON/Mermaid/GraphML 无损证据导出
scripts/render_graph.py          真实 PNG/PDF/SVG 渲染与签名检查
templates/                       工作文件与查询规格模板
examples/synthetic/              可运行合成最小示例
tests/test_workflow.py           正例与负例端到端测试
```

## 限制与维护

- Agent 负责语义抽取；脚本不提供无依据的自动实体识别或“语义向量”。机械引文匹配通过仍需 Agent 判断关系语义。
- 当前材料定位使用组织方 JATS 段落 ID；若案例另给 PDF，则按实际工具读取并保留真实定位，不能把自建页码冒充原 PDF 页码。
- 大图的全景预览可能密集，应优先保证 JSON/GraphML 的完整证据，并可按真实查询子图渲染补充面板。
- 公开作品来源与借鉴边界见 [references/design-rationale.md](references/design-rationale.md)。目标分数不是已获得的分数，最终以平台固定案例评测为准。

开源地址见 `GITHUB_URL.txt`（发布时必须为未登录浏览器可访问的公开链接）。
