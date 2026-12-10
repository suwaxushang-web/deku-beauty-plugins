# WA09 出包脚本（不破坏 WA08 历史脚本）

本目录是 WA09 专用出包与规则落地代码。`/workspace/diag_sop/scripts/` 与 WA08 流程包内历史脚本保持不动。

| 文件 | 用途 |
| --- | --- |
| `pricing_wa09.py` | 神价／超值忽略采购成本（5.26）；单品折扣沿用 WA08 定价 |
| `wa09_newprod_priority.py` | 第 3 表置顶分区：神价缺品、超值单品新品、礼品类新品 |
| `wa09_checkups.py` | 配送设置体检、常规活动设置体检 |
| `np_page_wa09.py` | 新品 HTML 在锁定模块顺序内置顶三个分区 |
| `build_pack_chuli_wa09_dryrun.py` | 用初哩松原店既有取数做离线回归，输出到 `/workspace/wa09_dryrun_chuli/` |

门禁仍调用 WA08 的 `html_lock_wa08.py`、`stock_gate_wa08.py`（不改原件）。
