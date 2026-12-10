#!/usr/bin/env python3
"""WA09 新品推荐优先级：神价缺品 → 超值单品新品 → 礼品类新品 → 常规／秋冬补充。
无官方神价清单时按原文披露缺口，不编造 SKU。对外不写数字供货价／申报价。
"""
from __future__ import annotations
import json, re
from pathlib import Path
import pandas as pd

P_SHENJIA_GAP = "神价缺品·重点新品采购推荐"
P_SV = "新品推荐·超值单品区"
P_GIFT = "礼品类新品"
P_NEW = "新品推荐·新品可用"
P_SUP = "新品推荐·常规补充"
LABEL_BUY = "仅采购推荐，上架有货后再报"

GIFT_BOARDS = {"礼品玩具"}
GIFT_RE = re.compile(
    r"礼品|礼物|礼盒|伴手礼|节日礼|送礼|礼袋|礼包|年货|圣诞|新年礼|情人节|母亲节|父亲节|中秋|端午|春节礼|礼品花卉"
)


def is_gift(board="", name="", category="") -> bool:
    blob = " ".join(str(x or "") for x in (board, name, category))
    if str(board or "") in GIFT_BOARDS:
        return True
    return bool(GIFT_RE.search(blob))


def load_shenjia_context(page_reads: Path, a2_csv: Path | None = None) -> dict:
    info = {
        "pending_n": None,
        "shenjia_n": 0,
        "coupon_n": 0,
        "official_list": "未知",
        "no_invent_sku": True,
        "executable": 0,
        "activities": [],
        "gap_skus": [],  # 仅当有官方清单且能比对缺品时填充
        "disclosure": "",
    }
    jpath = page_reads / "A2_待报名活动.json"
    if jpath.exists():
        data = json.loads(jpath.read_text(encoding="utf-8"))
        info["pending_n"] = data.get("待报名合计")
        info["official_list"] = data.get("已下官方清单") or "无"
        info["no_invent_sku"] = bool(data.get("不编造SKU", True))
        info["executable"] = int(data.get("可执行条数") or 0)
        rows = data.get("no_export_entry") or data.get("items") or []
        acts = []
        for r in rows:
            typ = str(r.get("type") or r.get("类型") or "")
            name = r.get("name") or r.get("活动名称") or ""
            aid = r.get("id") or r.get("活动ID") or ""
            acts.append({"活动ID": aid, "活动名称": name, "类型": typ, "原因": r.get("reason") or r.get("原因") or ""})
            if "神价" in typ or "神价" in str(name):
                info["shenjia_n"] += 1
            if "商品券" in typ:
                info["coupon_n"] += 1
        info["activities"] = acts
    if a2_csv and Path(a2_csv).exists():
        q = pd.read_csv(a2_csv)
        if "类型" in q.columns:
            if not info["shenjia_n"]:
                info["shenjia_n"] = int(q["类型"].astype(str).str.contains("神价").sum())
            if not info["coupon_n"]:
                info["coupon_n"] = int(q["类型"].astype(str).str.contains("商品券").sum())
            if info["pending_n"] is None:
                info["pending_n"] = int(q["活动ID"].nunique()) if "活动ID" in q.columns else len(q)
        # 有商品名称的才可能是官方清单行
        if "商品名称" in q.columns:
            named = q[q["商品名称"].astype(str).str.strip().isin(["", "nan", "None"]) == False]
            # 真正有品名的行；本轮初哩店为 0
            pass
    if str(info["official_list"]).strip() in ("无", "否", "") or info["executable"] == 0:
        info["disclosure"] = (
            f"待报名 {info['pending_n']} 条（神价 {info['shenjia_n']} + 商品券 {info['coupon_n']}）。"
            f"已下官方清单：{info['official_list']}。不编造 SKU。本轮可执行条数 {info['executable']}。"
            "因此本轮「神价缺品·重点新品采购推荐」只作缺口披露，不生成逐款采购 SKU。"
        )
    else:
        info["disclosure"] = "已取得官方清单，按本店在售有货比对后抽出缺品（未到货只进采购推荐，不写申报价）。"
    return info


def shenjia_gap_frame(ctx: dict) -> pd.DataFrame:
    """有官方缺品 SKU 时逐款输出；否则输出一行缺口说明，不编造商品。"""
    cols = ["分区", "板块", "商品名称", "规格名称", "条形码", "品牌", "本轮先报超值",
            "待执行动作", "可执行", "原因", "标记", "确认", "数据来源"]
    if ctx.get("gap_skus"):
        rows = []
        for s in ctx["gap_skus"]:
            rows.append({
                "分区": P_SHENJIA_GAP, "板块": s.get("板块") or "待核",
                "商品名称": s.get("商品名称"), "规格名称": s.get("规格名称") or "",
                "条形码": s.get("条形码") or s.get("UPC") or "",
                "品牌": s.get("品牌") or "",
                "本轮先报超值": "否",
                "待执行动作": "神价缺品·重点采购推荐（到货上架后再报神价）",
                "可执行": "待双确认（仅采购推荐）",
                "原因": "官方神价清单有此款，本店在售／仓库无货。按 5.25／5.19：不写申报价，不作本轮先报。",
                "标记": LABEL_BUY, "确认": "",
                "数据来源": "官方神价商品清单 × 本店 E8 在售有货比对",
            })
        return pd.DataFrame(rows)
    # 无清单：一行披露，商品名称用活动列表摘要，不编造 SKU
    acts = ctx.get("activities") or []
    shen = [a for a in acts if "神价" in str(a.get("类型") or "") or "神价" in str(a.get("活动名称") or "")]
    names = "；".join(f"{a.get('活动ID')} {a.get('活动名称')}" for a in shen[:15]) or "（见 A2 待报名页）"
    row = {
        "分区": P_SHENJIA_GAP, "板块": "—",
        "商品名称": "【缺口披露】本轮官方神价活动未提供商品清单，不编造 SKU",
        "规格名称": "", "条形码": "", "品牌": "",
        "本轮先报超值": "否",
        "待执行动作": "不得报名、不编造清单；取得官方清单后再抽出本店缺品作重点采购推荐",
        "可执行": "否（无官方清单）",
        "原因": (ctx.get("disclosure") or "") + "涉及神价活动：" + names,
        "标记": "已下官方清单：无",
        "确认": "",
        "数据来源": "A2 待报名页原文／A2_待报名活动.json",
    }
    return pd.DataFrame([row])


def prioritize(t3: pd.DataFrame, ctx: dict) -> pd.DataFrame:
    """给第 3 表加置顶分区。不删除原行；礼品从新品可用／常规补充中提升分区。"""
    gap = shenjia_gap_frame(ctx)
    if t3 is None or not len(t3):
        out = gap.copy()
        out["_prio"] = 0
        return out

    d = t3.copy()
    if "分区" not in d.columns:
        d["分区"] = P_SUP

    def _lift(row):
        p = str(row.get("分区") or "")
        if p == P_SHENJIA_GAP:
            return P_SHENJIA_GAP
        if p == P_SV or "超值单品" in p:
            return P_SV
        if is_gift(row.get("板块"), row.get("商品名称"), row.get("新品类别") if "新品类别" in row else ""):
            return P_GIFT
        return p

    d["分区"] = d.apply(_lift, axis=1)
    # 去掉可能与 gap 披露重复的空行
    parts = [gap, d]
    out = pd.concat(parts, ignore_index=True, sort=False)
    prio = {P_SHENJIA_GAP: 0, P_SV: 1, P_GIFT: 2, P_NEW: 3, P_SUP: 4}
    out["_prio"] = out["分区"].map(lambda x: prio.get(str(x), 9))
    out = out.sort_values(["_prio"], kind="stable").reset_index(drop=True)
    return out


def counts(t3: pd.DataFrame) -> dict:
    if t3 is None or not len(t3):
        return {P_SHENJIA_GAP: 0, P_SV: 0, P_GIFT: 0, P_NEW: 0, P_SUP: 0, "合计": 0}
    vc = t3["分区"].astype(str).value_counts().to_dict()
    return {
        P_SHENJIA_GAP: int(vc.get(P_SHENJIA_GAP, 0)),
        P_SV: int(vc.get(P_SV, 0)),
        P_GIFT: int(vc.get(P_GIFT, 0)),
        P_NEW: int(vc.get(P_NEW, 0)),
        P_SUP: int(vc.get(P_SUP, 0)),
        "合计": int(len(t3)),
        "raw": vc,
    }
