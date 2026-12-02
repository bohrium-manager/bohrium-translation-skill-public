# 证据反查与跨篇实体对齐

## 1. 证据对象

```json
{
  "source_id": "primary | secondary",
  "paragraph_id": "原论文 JATS 段落 ID",
  "quote": "该段落内连续、原样的短引",
  "role": "author_claim | citation_attribution",
  "evidence_strength": "direct | indirect"
}
```

- 每篇论文独立 `source_id`；根 DOI/title/authors 仅用于第一篇。
- `paragraph_id` 不是 PDF 页码。无 PDF 页码时不得写“第 1 页”；图表/公式编号可作为补充定位。
- `quote` 不使用省略号，不拼接非相邻文本。公式/上下标线性化有疑义时核对 `secondary-publisher.xml`，但证据仍回到相应材料段落。
- `direct` 是直接陈述；`indirect` 只能补充定位，不能成为实质节点/关系的唯一依据。
- 机械检查验证“这段文字是否真实位于该来源段落”；Agent 另行判断关系语义、方向和条件。两者不可互相替代。

## 2. 反查失败处理

`kg_tool.py assemble` 会拒绝：未知 source/paragraph、引文非连续子串、缺 role/strength、关系缺 direct author_claim。`validate_result.py` 再次独立检查，并搜索引文实际出现位置，帮助区分 `wrong_source` 与 `unresolved`。

发现失败时回原 JSON/XML 修正定位，不得为通过校验而改写原文。数值属性中的每个数值必须出现在支持引文中；图像、补充附件或未提供实验数据中的数值不得推断。

## 3. 候选生成不是合并

```bash
python3 "$SKILL_DIR/scripts/kg_tool.py" candidates \
  --work /app/work/graph.work.json --out /app/work/alignment-candidates.json
```

候选来自跨篇表面形式、别名或全称首字母相似。它只表示“需要复核”，永远没有自动 merge。最终所有候选必须是 `reviewed`，否则严格校验失败。

## 4. 三种决策

### merge

需要唯一标识一致、明确同义、或足以判定同一概念的强上下文证据。记录：

```json
{
  "candidate_a": "primary-id",
  "candidate_b": "secondary-id",
  "into": "primary-id",
  "decision": "merge",
  "basis": "同一概念的具体依据",
  "evidence": ["primary 证据对象", "secondary 证据对象"]
}
```

`into` 是保留的稳定 ID。装配器真实合并别名与全部证据，记录 `absorbed_ids`；若双方属性冲突则拒绝合并。不得合并不同论文的条件、样本、模型实例或数值结果。

### keep_separate

用于同名但不同的样品、checkpoint、数据切片、实验设置或论文特定观察。也说明是否仅实例不同而概念可保持独立。普通 keep_separate 不自动写入 conflicts。

### undetermined

证据不足时保持分离，写明需要哪些信息才能判定。禁止为了图更“完整”而静默归并。

## 5. 冲突

只有真正不兼容且条件可比较的主张才进入 `conflicts`；记录 `item_a/item_b/issue/evidence`。不同条件下的不同数值通常只是不同观察，不是矛盾。无法判断时写入 `uncertainty`，而不是选择一方。
