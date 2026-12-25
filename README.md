# bio-research-skills

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

一套面向生物信息学与多组学实战的 **Agent Skills** 合集，遵循跨平台 `skills/<name>/SKILL.md` 标准（兼容 **Antigravity**、**Codex**、**Claude Code** 等主流 AI 编程与科研代理）。

每个 Skill 均提炼自真实多组学分析（scRNA-seq、snRNA-seq、scATAC-seq、Bulk RNA-seq、蛋白质组学、转录调控、拟时序/RNA Velocity 与远程计算集群运维）中的高频踩坑、统计红线与可复现工程规范。

---

## Skills 总览

| Skill | 适用场景 | 核心内容与随附工具 |
| :--- | :--- | :--- |
| [`scrna-qc-subcluster-audit`](skills/scrna-qc-subcluster-audit/SKILL.md) | 单细胞/单核转录组全流程与审计 | RDS 只读结构探测脚本 (`inspect_seurat_rds.R`)、SoupX/CellBender/scDblFinder 质控、混合污染亚群识别与提纯、cell-level vs pseudobulk (`DESeq2`) 严格口径、文献支撑结构化注释 |
| [`tf-regulon-triangulation`](skills/tf-regulon-triangulation/SKILL.md) | 转录因子调控机制三层验证 | 表达变化 + `decoupleR::run_ulm` 活性 + cCRE/启动子 JASPAR Motif 精确 FPR 扫描（附完整 Python 脚本与单元测试）+ Signac scATAC 两轮 CCA 与 pySCENIC 证据分层 |
| [`bulk-proteomics-pathway-audit`](skills/bulk-proteomics-pathway-audit/SKILL.md) | Bulk RNA-seq / 蛋白组差异、PPI 与跨队列验证 | 伪 `.xls`/TSV 探测、raw counts `DESeq2` 规范、离群样本敏感性对照、STRING 多中心性 Hub + MCODE 配受体审计、双语 GO/KEGG/GSEA 及 GEO 队列来源核验 |
| [`cell-comm-trajectory-verify`](skills/cell-comm-trajectory-verify/SKILL.md) | 拟时序、RNA Velocity 与细胞通讯 | Monocle2/3 + Slingshot + velocyto/scVelo 多方法交叉验证、`marker-anchor + velocity fate` 注释、scVelo 0.3.4 API 兼容、NicheNet/CellChat 抗污染与审稿人证据链 |
| [`bioinfo-r-engineering`](skills/bioinfo-r-engineering/SKILL.md) | 科研级 R 脚本工程规范与发刊图表 | 自包含脚本模板、Bioconductor 命名空间与双中括号 `[[col]]` 防错（附静态检查脚本 `r_script_audit.py`）、Seurat v5 `JoinLayers`、Windows `.libPaths` 与高对比发表级导出规范 |
| [`remote-r-server-ops`](skills/remote-r-server-ops/SKILL.md) | 远程 Linux 生信服务器安全 SSH/`Rscript` 运维与任务监控 | 参数化 SSH 运行脚本 (`remote_r_runner.py`)、脱敏任务监控与多渠道 Webhook 自动通知脚本 (`job_monitor_notify.py` + 离线单测)、CPU/RAM 红线、后台 `nohup`、`SIGSTOP` 温和暂停与 Rserve SSH 隧道规范 |

---

## 快速安装

### 1. 全局安装（Antigravity / Codex / Claude Code）

克隆本仓库后，将需要的技能文件夹复制到对应 Agent 的 skills 目录即可（支持按需挑选单个 Skill，不必全量安装）：

```bash
git clone https://github.com/LuisXing/bio-research-skills.git
cd bio-research-skills
```

- **Antigravity（全局）**：复制到 `~/.gemini/config/skills/`
- **Antigravity（项目级）**：复制到 `<project>/.agents/skills/`
- **Codex**：复制到 `~/.codex/skills/` 或 `<project>/.agents/skills/`
- **Claude Code**：复制到 `~/.claude/skills/` 或 `<project>/.claude/skills/`

#### PowerShell 一键复制全部 Skill 到 Antigravity 全局目录

```powershell
$dest = Join-Path $env:USERPROFILE ".gemini\config\skills"
New-Item -ItemType Directory -Force -Path $dest | Out-Null
Get-ChildItem ".\skills" -Directory | ForEach-Object {
  Copy-Item $_.FullName -Destination (Join-Path $dest $_.Name) -Recurse -Force
}
```

#### Bash 一键复制全部 Skill 到项目目录

```bash
mkdir -p /path/to/your-project/.agents/skills
cp -r skills/* /path/to/your-project/.agents/skills/
```

---

## 设计原则

1. **不做无把握的判断**：凡涉及样本剔除、QC 阈值、配对/批次设计、注释分辨率和坐标版本，未查清真实数据结构或未获研究者确认前，绝不擅自假设。
2. **区分统计证据层级**：严格区分单细胞 `cell-level`（探索性、伪重复风险）与 `sample-level`（pseudobulk `DESeq2` 生物学重复）结论，遇到方向或显著性不一致时并列如实报告。
3. **可追溯与可复现**：分析脚本必须显式读取输入文件、记录参数与哈希清单、导出 CSV/RDS/矢量 PDF+PNG 与 `sessionInfo()` 日志。
4. **环境与数据安全**：所有脚本均不包含硬编码账号、密码、IP、密钥或私密研究数据；远程服务器操作严格遵守共享算力资源红线。

---

## 相关仓库

- 通用学术文档、医学汇报 PPT、防过拟合量化回测、云电脑桥接内网服务器与公网分享工具集：[LuisXing/workflow-agent-skills](https://github.com/LuisXing/workflow-agent-skills)（含 [`cloud-sandbox-server-bridge`](https://github.com/LuisXing/workflow-agent-skills/tree/main/skills/cloud-sandbox-server-bridge)，适合需要从海外云电脑/手机端远程调度内网 R 服务器并通过 `ssh -R` 临时借网跑远程 AI CLI 的场景）

## License

MIT License — see [LICENSE](LICENSE).
