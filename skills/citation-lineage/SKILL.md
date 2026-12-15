---
name: citation-lineage
version: "1.0"
description: 本地文献库引文图谱分析、库内高被引统计与学术渊源追溯
when_to_use: 用户询问文献库中哪篇文献被引最多、引用关系、奠基工作、衍生后续或同时需要数值差值计算
max_tool_rounds: 3
evidence_budget_items: 16
allowed_tools: [filter_papers, get_citation_network, search_evidence, safe_calculate, report_insufficient_data]
required_before_synthesis: [get_citation_network]
synthesis_contract: citation_network_grounded
faithfulness_mode: risk_gated_nli
---

# 引文网络与学术谱系 Skill（Citation Lineage）

## 执行规程
1. **库级排行直查**：当询问“文献库里哪些论文被库内其他论文引用最多”时，调用 `get_citation_network(mode='top_cited', limit=10)` 直接获取 SQLite `paper_citations` 全库聚合排行，不要逐篇盲查 `paper_id`。
2. **单篇谱系追查**：对关键高被引文献可追加 `search_evidence` 核查其奠基贡献，并区分“一手实证文献”与“综述转引”。
3. **精确统计**：所有引文频次、百分比与差值严格以 `ResultStore` 中的工具产物与 `safe_calculate` 结果为准。
