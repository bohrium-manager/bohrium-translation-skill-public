# 查询、增量更新与产物

## 1. 真实查询

查询规格只描述要查什么，不包含预设答案。`finalize.py` 先序列化最终图，再调用 `kg_tool.py query` 实际检索，最后将执行结果装回 result.json。

```json
{"id":"q1","query_type":"entity_lookup","text":"实体名","question":"..."}
{"id":"q2","query_type":"relation_query","relation":"outperforms","source":"方法名","question":"..."}
{"id":"q3","query_type":"cross_paper_alignment","text":"候选名","question":"..."}
```

可选：

```json
{"id":"q4","query_type":"provenance","target":"node-or-edge-id"}
{"id":"q5","query_type":"neighborhood","center":"node-id-or-name","hops":1}
{"id":"q6","query_type":"conflict_query","text":"对象名"}
```

每项执行结果含：

- `result.nodes/edges/subgraph/answer`；
- `evidence` 与 `undetermined`；
- `execution.status/command/executed_at/exit_code/graph_sha256/query_spec_sha256`。

`graph_sha256` 必须等于最终图，否则严格校验失败。查询无结果时返回空子图，并说明“当前图证据不足”，不能据此断言原文不存在。

## 2. 增量更新

先生成 primary-only `primary-result.json`，再让最终工作文件保留其全部 ID。merge 决策用 `into` 指定保留的基线 ID；最终装配生成：

- `added`：新论文新增节点/边 ID；
- `preserved`：基线中仍存在且编号不变的 ID；
- `removed`：必须为空，非空表示旧编号被删/改；
- `merged`：真实 merge 决策及 `into/absorbed_ids` 谱系；
- `kept_separate`、`undetermined`：未合并与未决项；
- `conflicts`：实质不兼容项；
- `baseline_graph_sha256`、`final_graph_sha256`。

校验器对照实际基线再次计算 ID 集合和图哈希，不能只靠文字声称“保留了编号”。最终查询在更新后的图上执行。

## 3. 产物

| 文件 | 用途 |
|---|---|
| `result.json` | 主结构化结果、契约、状态、证据、查询、更新与不确定性 |
| `graph.json` | 最终图的可编辑 JSON |
| `graph.mmd` | 有向 Mermaid；关系与 negated 均显式标注 |
| `graph.graphml` | 可导入图工具；evidence_json 含全部证据，absorbed_ids 含合并谱系 |
| `graph.png/pdf/svg` | 从最终图真实渲染的预览/矢量图 |
| `export-manifest.json` | 导出文件哈希与图哈希 |
| `preview-manifest.json` | 实际渲染器、版本、命令、图哈希与产物哈希 |
| `validation-report.json` | 独立严格校验的错误/警告与统计 |
| `finalization-manifest.json` | 每个真实步骤的命令、退出码与日志路径 |

渲染器缺失时 preview=unavailable，必须保留原因；可编辑源码不是渲染预览，不能冒充。
