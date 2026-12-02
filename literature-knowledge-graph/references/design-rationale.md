# 设计依据与公开作品学习记录

本文件区分**可核验公开材料**与**本项目的设计选择**，不把安全评级当作比赛分数，也不声称隐藏提交内容可读取。

## 1. 历届公开高分作品

平台技能目录公开了来源路径、分数和 Attempt ID；本工作实际读取了对应公开 spec：

- `scientific-reproducibility`，来源路径标注 score=100、attempt=20128，开源仓库为 `Osgood001/agentic-science-playground-skills`。可迁移实践：先识别交付契约、检查环境、保存可执行实现、独立数值验证。[Playground 公开 spec](https://play.bohrium.com/api/skills/scientific-reproducibility-20128)
- `runbook-driven-reproduction`，来源路径标注 score=100、attempt=20461。可迁移实践：按规定顺序执行、检查退出码、失败即诊断、重复运行验证确定性。[Playground 公开 spec](https://play.bohrium.com/api/skills/runbook-driven-reproduction-20461)
- `scientific-reproduction-runner`，来源路径标注 score=100、attempt=21125。可迁移实践：先自测、保存分项产物、独立复核、保留运行证据。[Playground 公开 spec](https://play.bohrium.com/api/skills/scientific-reproduction-runner-21125)
- `reproducible-science-submission`，来源路径标注 score=99.97、attempt=20186。可迁移实践：新鲜重跑、输出哈希、失败模式与产物对应。[Playground 公开 spec](https://play.bohrium.com/api/skills/reproducible-science-submission-20186)

这些作品属于其他科学计算题，不能直接提供本题的实体/关系答案。本项目只借鉴其可复现工程纪律，未复制其领域求解方法。

## 2. 同系列公开阅读 Skill

- `evidence-anchored-reading-notes` 的公开 spec 展示了 list/dict/fields 形式的 output_contract 处理、引文 exact/relocated/unresolved 反查、早落盘与最终自检。本项目据此实现了契约初始化和独立证据校验，但把页/块锚点改为本题要求的 JATS `source_id + paragraph_id`。[Playground 公开 spec](https://play.bohrium.com/api/skills/evidence-anchored-reading-notes)
- `literature-document-parsing` 与 `literature-translation-review` 的公开 spec 强调真实材料、早保存、结构与视觉核验。平台文件接口当时仅列出 SKILL.md，而其 spec 引用了未随公开包列出的脚本；本项目因此把所有命令所需脚本实际纳入提交并用端到端测试验证。[解析 Skill](https://play.bohrium.com/api/skills/literature-document-parsing) [翻译 Skill](https://play.bohrium.com/api/skills/literature-translation-review)

这些同系列页面的公开元数据未给出可核验分数，因此本文件不称它们为“高分作品”。

## 3. 本题公开榜单的边界

本题公开 attempts 接口可见 89.67、87.67、86.00 等真实成绩，但赛事进行期间其他选手的包与轨迹不公开。本项目只把这些分数当作可参照的结果水平，不声称读过其隐藏实现。[本题公开 attempts](https://play.bohrium.com/api/challenges/product-arena-10-760d1a0b/attempts?sort=score)

## 4. 本项目新增的可验证机制

- **证据闭环**：装配和终检两次将 quote 反查到指定论文段落，错误来源与未解析引文直接失败。
- **三层身份**：概念、实例、数值观察分开；候选只触发复核，显式 merge 才应用且保留 `into/absorbed_ids`。
- **真实查询**：查询器输出子图、证据、未决项、执行命令和最终图哈希；手写查询对象不具备执行回执。
- **实际增量更新**：primary 基线与最终图做 ID 集合和图哈希差异，旧 ID 被删除即失败。
- **契约与产物闭环**：原 output_contract 字段缺失即失败；GraphML 保留全部证据和合并谱系；PNG/PDF/SVG 由最终图真实渲染并校验文件签名。
- **可运行合成测试**：正例与错误引文、错误来源、未审候选、伪造数值、产物哈希/图哈希篡改用例均由 `tests/test_workflow.py` 实际执行。

这些机制对应题面的“抽得准、连得对、对得齐、查得到回得去”，但最终分数只能由平台固定案例的实际运行与评审确定。
