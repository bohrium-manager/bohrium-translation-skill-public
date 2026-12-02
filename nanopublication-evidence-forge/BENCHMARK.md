# 可复核测试记录

## 本地合成回归

运行日期：2026-12-01。

命令：

```bash
python3 -m py_compile scripts/contract.py scripts/nanopub.py
python3 scripts/contract.py --self-test
python3 scripts/nanopub.py selftest
```

基础实际结果：

```json
{
  "passed": true,
  "accepted": 4,
  "rejected": 5,
  "negative_fixtures": 5,
  "contract": "passed",
  "export_audit": "passed",
  "note": "Synthetic fixtures only; not a formal-case score."
}
```

扩展回归实际通过 13 项：

1. `contract_values_protection`：自定义契约字段不能覆盖 case_id、计算状态或断言数组。
2. `empty_quote`：空引文局部拒绝。
3. `numeric_quote`：非字符串引文局部拒绝，不复核时崩溃。
4. `null_conditions`：非法条件类型局部拒绝。
5. `metadata_value_grounding`：元数据值本身必须出现在证据引文中。
6. `revision_state_preservation`：后续仅含 claims 的修订稿不会清空先前 coverage 和来源元数据。
7. `nested_contract_and_alias`：嵌套 result_json、字典形式 required、items 别名和状态 enum 映射。
8. `exact_schema`：additionalProperties=false 时不交付未声明字段，verify 仍通过。
9. `other_relation_dedup_guard`：relation_label 不同的 other 关系不误合并。
10. `projected_claim_tamper_detection`：result.json 中同长度但被篡改的投影断言无法通过 verify。
11. `const_status_projection`：const=completed 在完整有效构建中正确映射。
12. `unresolved_constraint_blocks_success`：未解析 $ref 进入 review 并阻止完成态。
13. `empty_input_warning`：无材料输入产生明确警告，并按 enum 映射为 unverifiable，初始契约校验通过。

`contract.py --self-test` 另覆盖字段列表、普通字段字典、嵌套 result_json 列表、enum、minItems、const 与 pattern 状态映射。

## CLI 与格式实测

- 完整 CLI：prepare、candidates、read、build、verify 成功执行。
- 合成夹具含 5 个负例时：`build --final` 实际退出码 2；`verify --strict` 实际退出码 1；普通结构 verify 通过。
- 合成 PDF：使用 Poppler `pdftotext` 成功提取，定位到物理页 1，找到预期合成句。
- 安装临时 rdflib 7.6.0 后，selftest 内 TriG 与 JSON-LD 均通过真实解析器；未安装时仅执行内置结构审计并明确不声称外部解析。
- 相同快照和 draft 的 TriG 字节一致。

这些回归只证明脚本对合成夹具的行为，不证明正式科学案例的语义质量，也不等同于平台分数。

## 平台历史

Attempt 129215：v1 文档型 Skill，最终分 67.3333，scoreIsFinal=true。平台未提供逐维扣分明细；v3 的优化方向来自公开实现比较与工程检查，不把推断写成官方反馈。
