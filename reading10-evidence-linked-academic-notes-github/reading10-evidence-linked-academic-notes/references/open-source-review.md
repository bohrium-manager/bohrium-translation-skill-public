# 开源作品学习记录与改进边界

本版本在 2026-12-01 进行了公开资料与代码级审阅。以下记录说明实际读取的内容，不把仓库星数、自述或榜单名次混作已验证事实。

## 平台公开信息

本题公开 attempts API 按分数排序时，最高记录为 85.3333，其后有多份 84 分左右作品。最高分提交的原始 bundle 不可通过公开文件接口下载；v3 复查 123165、120404、123066 均返回 HTTP 401 `worker_unauthorized`，因此本版本没有声称读过其未公开实现。技能广场的 `evidence-anchored-reading-notes` 提供了可下载 spec，其引文四级状态、数值独立核验、即时 partial 和契约覆盖设计被吸收；其引用脚本未随公开 bundle 提供，故本版本自行实现并进行了反向测试。

## 逐代码审阅的开源仓库

| 仓库 | 吸收机制 | 审阅后不照搬的部分 |
|---|---|---|
| [SH-scholarly-note-cards](https://github.com/EXIST-D/SH-scholarly-note-cards) | 原子笔记、证据检索、BM25、跨篇比较、机器/人工复核分栏 | 句级锚点在部分路径退化为整段核验；本版本统一以声明块和引文为硬边界 |
| [reading-10-evidence-linked-paper-notes](https://github.com/Nirene215/reading-10-evidence-linked-paper-notes) | 源文件哈希、草稿绑定、变更记录、失败时防止旧成功残留 | 原实现缺少数值核验；本版本加入数值与单位校验及新鲜状态约束 |
| [structured-paper-notes](https://github.com/chengshuo123/structured-paper-notes) | 即时 partial、原子写入、契约多形态投影、全文证据包 | 不用默认空值伪装契约完成，不在 compile 时忽略 validation errors |
| [bohrium-paper-notes-skill](https://github.com/wrunze325-dot/bohrium-paper-notes-skill) | 方法前提、知识点字段、分层质量门、负向测试思路 | 不接受“中文引文绕过”“数字只在全文出现”“verification=fail 仍 success” |
| [paper2arm-reading10-structured-notes](https://github.com/wlin96565-commits/paper2arm-reading10-structured-notes) | 细粒度字段与任务覆盖矩阵 | 不仅检查文件名/字段非空，直接读取当前笔记与原文证据 |
| [product-arena-06-notes](https://github.com/Archer-red-applejuice/product-arena-06-notes) | 简洁卡片与 Markdown 导出思路 | 不使用仅检查非空、verify 与 export 脱节的实现 |
| [paper-reading-note](https://github.com/William-JT-Shen/paper-reading-note) | 方法优先、公式与结果证据、作者局限/进一步局限分离、可执行质量门 | 不直接照搬超长通用模板；按本题 900 秒和章节对齐约束裁剪 |

## v3 的二次审阅结论

2026-12-02 重新克隆并阅读其中五个可访问仓库的 SKILL、模板和验证脚本。二次比较显示，多个实现同时要求章节 prose、claims、卡片和知识点，容易重复书写；任一形式 issue 都映射为 partial，也会让 Agent 为辅助字段消耗预算。v3 因此采用一级章节优先、六字段卡片、统一阅读包、稀疏 patch、证据注册表和硬错误/软警告分级。没有把任何仓库自述的“过关分数”或本地自测当作已核实高分。

## 本版本的实质改进

1. 将源哈希、当前笔记、引文、数值、契约与最终状态绑定为一次新鲜校验。
2. 以原文真实块为证据单元，逐字 quote 错位会报错并提供真实块号，不静默修复。
3. 数值绑定到该字段自己的引文，并检查百分比/单位；增加科学计数与中英文数量级归一。
4. 解析器通过 WO3 双栏、Attention 与 BERT 公开论文回归；增加跨流拆分章节配对与序列过滤。
5. 同一交付同时提供人读 Markdown、完整 JSON、原子 JSONL、可查询索引、跨篇比较、可编辑 PPT 和真实预览。
6. 将伪造引文、伪造数值、单位错配、缺节、旧缓存、重复术语和契约缺答写成可重复运行的合成反向测试。

这些是与所读代码相比的工程差异，不是对未公开高分提交的内容断言，也不是平台分数承诺。
