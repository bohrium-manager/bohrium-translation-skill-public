# 方法参考与独立实现说明

本项目是针对 2026 年 Bohr 产品周赛 Nanopublication 任务重新实现的 v3 工具链。工作流吸收了公开作品中可复用的方法思想：原子断言、证据锚点、来源元数据、角色隔离、逐条错误隔离和四命名图导出。未直接复制下列仓库的脚本或文档；本项目的解析、契约投影、验证与序列化代码为本次独立实现，并采用 MIT 许可。

公开参考：

1. Xiasts，Nanopublication Extractor：原子拆分、最小证据和四图结构的公开 Skill。  
   https://github.com/Xiasts/bohrium-zzu-p1-skills/tree/main/04-product-arena-09-0e8befd4
2. zongson，Reading-14 Nanopublication V5：受控谓词、角色隔离、局部拒绝和 TriG/JSON-LD 审计的公开实现。  
   https://github.com/zongson/bohrium-buct-p1-skills/tree/main/submissions/product-arena-09-0e8befd4
3. makabaka-antoine，Nanopub Evidence：快照、证据锚点、未解决状态和契约投影的公开实现。  
   https://github.com/makabaka-antoine/academic_skill/tree/main/nanopub-evidence-submission
4. Richard-He-happy，dsh-bohr-arena 历史记录：Nanopublication 的评分关注点和失败模式总结。  
   https://github.com/Richard-He-happy/dsh-bohr-arena/tree/a3b2ec0aae4ae283f502490fba0b801516319f4f

上述公开作品未在本项目中被声明为与任何具体平台 Attempt ID 绑定。本项目仅引用其可阅读的方法，不声称复现其分数。

## 诚实性

- `tests/fixtures.json` 全部是合成材料，不是正式案例答案。
- README 中的自测计数来自 2026-12-01 实际本地运行；不是正式评测成绩。
- 本 Skill 输出的 Nanopublication 是未签名本地草稿，未进行网络注册或发布。
- 缺失的论文事实和不可读材料必须保留为未知/未解决，不能由模型常识补齐。
