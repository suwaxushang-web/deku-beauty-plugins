#!/usr/bin/env python3
"""WA09 定价：在 WA08 八条基础上落实 5.26。
报神价与超值单品完全忽略采购成本（忽略采购价与毛利下限拦截），不再因无采购价、成本倒挂或负毛利剔除候选。
常规单品折扣等非神价／非超值活动仍沿用原有定价与毛利规则。
对外严禁暴露数字供货价。只算建议价，不报名、不改线上；实际报名仍须 Suwa 双确认。
"""
from __future__ import annotations
import sys
from pathlib import Path

# 复用 WA08 纯函数，不修改原脚本
sys.path.insert(0, str(Path("/workspace/diag_sop/scripts")))
from pricing_wa08 import *  # noqa: F401,F403
from pricing_wa08 import supervalue_quote as _sv_quote_wa08
from pricing_wa08 import NEG_MARGIN, TODO_PRICE

WA09_IGNORE_COST_KINDS = ("神价", "官方神价", "超值单品", "超值")


def ignore_purchase_cost(kind: str) -> bool:
    k = str(kind or "")
    return any(x in k for x in ("神价", "超值"))


def supervalue_quote(retail, cost):
    """WA09：定价公式与 WA08 相同，但缺采购价／负毛利不得把 ok 打成 False，也不得改成「不报」。"""
    q = _sv_quote_wa08(retail, cost)
    if q.get("note") == TODO_PRICE and (retail is None or retail <= 0):
        return q  # 缺的是零售价，仍不报
    # 负毛利只作内部备注，不拦截
    q["ok"] = True if q.get("price") is not None else q.get("ok")
    if q.get("ok") and NEG_MARGIN in str(q.get("note") or ""):
        q["note"] = str(q.get("note") or "")
        q["cost_ignored"] = True
    if cost is None:
        q["cost_ignored"] = True
    return q


def drop_for_cost(kind, reason: str = "") -> bool:
    """是否允许因成本原因剔除候选。WA09 对神价／超值一律返回 False。"""
    if ignore_purchase_cost(kind):
        return False
    return False  # 常规折扣本就按 7.15／7.26 不按毛利拦截；真正「不报」只因缺零售价等非成本原因


def shenjia_keep_row(row: dict) -> bool:
    """官方神价候选：不因无采购价、成本倒挂、负毛利、建议价破成本而剔除。
    仍须由调用方另行核 5.19（在售有货）与平台门槛。无官方清单时不要编造 SKU。"""
    return True
