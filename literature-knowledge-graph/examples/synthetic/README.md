# 合成最小示例（非正式案例）

本目录所有论文、实体、数值与结论均为**人工构造的接口测试数据**，不是平台固定案例，也不是任何正式答案。数值 0.80、0.72、0.83 只用于测试数值证据守恒与跨篇非合并规则。

## 输入

- `input/case.json`：`case_id` 与六种 output_contract 字段；
- `input/primary-material.json`：5 个 JATS 段落；
- `input/secondary-material.json`：4 个独立段落；
- `input/material.json`：段落索引；
- `input/corpus-manifest.json`：两篇的作者、许可证与实际 SHA-256。

- 
正式案例运行时若提供 `secondary-publisher.xml`，直接从 `/input` 读取核对；该 XML 不是合成测试依赖，也不重复打包为 Skill 资源。

## 工作文件

- `graph.primary.work.json`：primary-only 基线；
- `graph.work.json`：加入第二篇后的候选、关系与四种对齐决策；
- `queries.json`：四个待执行查询规格，不含预设查询结果。

## 实际执行

从仓库根目录运行：

```bash
python3 tests/test_workflow.py
```

测试会真实执行 prepare、基线装配、候选生成、finalize、查询、GraphML/Mermaid 导出、PNG/PDF/SVG 渲染及严格校验。还验证以下错误会被拒绝：错误引文、错误来源、未审候选、伪造数值、产物哈希篡改、查询图哈希不匹配。

开发环境实测：9 项测试通过；最终图 10 节点、5 边、4 个执行查询；41 条证据反查，0 错误、0 警告。该结果只证明合成夹具上的可运行性，不代表正式案例成绩或相对基础 Agent 的实测增益。
