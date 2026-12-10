#!/usr/bin/env python3
"""WA09 必查体检：配送设置合理性、常规活动设置合理性。
缺数按原文披露，不写成 0。输出结构化逐项结论，供摘要／看板／第 7 表使用。
所有线上修改建议均须双确认；本模块不改后台。
"""
from __future__ import annotations
import json, re
from pathlib import Path


def _daily_orders(e1_orders, days=30):
    try:
        if e1_orders is None:
            return None
        return float(e1_orders) / float(days or 30)
    except Exception:
        return None


def _tier_label(daily):
    if daily is None:
        return "日单量档未核清"
    if daily < 20:
        return "日单量＜20"
    return "日单量≥20"


def parse_a1_overview(md_text: str) -> dict:
    """解析 a1_进行中活动原文.md 中的类型计数（进行中／待生效／已结束）。缺项保持 None，不写成 0。"""
    out = {"raw_lines": {}, "header": {}, "notes": []}
    if not md_text:
        return out
    # 页眉
    m = re.search(r"进行中\s*(\d+).*?待生效\s*(\d+).*?异常变更\s*(\d+)", md_text)
    if m:
        out["header"] = {"进行中": int(m.group(1)), "待生效": int(m.group(2)), "异常变更": int(m.group(3))}
    # 类型行如：- 店铺满减：0 / 0 / 2
    for name in ("商品券", "立减运费", "店铺满减", "部分满减", "满减运费", "加价换购", "折扣活动", "超值单品", "新客立减", "神价", "超值特惠"):
        pat = rf"{re.escape(name)}[：:]\s*(\d+)\s*/\s*(\d+)\s*/\s*(\d+)"
        m = re.search(pat, md_text)
        if m:
            out["raw_lines"][name] = {"进行中": int(m.group(1)), "待生效": int(m.group(2)), "已结束": int(m.group(3)), "seen": True}
        elif re.search(rf"{re.escape(name)}.*未显示", md_text) or re.search(rf"「?{re.escape(name)}」?.*未显示", md_text):
            out["raw_lines"][name] = {"进行中": None, "待生效": None, "已结束": None, "seen": False, "note": "总览页未显示，不能写成 0"}
    if "新客立减" not in out["raw_lines"] and re.search(r"新客立减", md_text) and re.search(r"未显示", md_text):
        out["raw_lines"]["新客立减"] = {"进行中": None, "待生效": None, "已结束": None, "seen": False, "note": "总览页未显示，不能写成 0"}
    if "神价" not in out["raw_lines"] and re.search(r"「神价」.*未显示|神价.*未显示", md_text):
        out["raw_lines"]["神价"] = {"进行中": None, "待生效": None, "已结束": None, "seen": False, "note": "总览页未显示，不能写成 0；待报名见 A2"}
    return out


def delivery_checkup(r6: dict, weather: dict, e1_orders, r8: dict | None = None) -> dict:
    daily = _daily_orders(e1_orders)
    tier = _tier_label(daily)
    fulfill = None
    if r8:
        fulfill = r8.get("履约") or r8.get("履约分") or ((r8.get("dims") or {}).get("履约") if isinstance(r8.get("dims"), dict) else None)
        if fulfill is None:
            # try nested
            for k, v in (r8.items() if isinstance(r8, dict) else []):
                if "履约" in str(k) and not isinstance(v, (dict, list)):
                    fulfill = v
                    break
    items = []

    def add(name, current, verdict, advice, reason):
        items.append({"项目": name, "现状": current, "是否合理": verdict, "调整建议": advice, "理由": reason, "可执行": "待双确认" if verdict in ("待观察", "建议调整") else "否（仅披露）"})

    method = r6.get("方式") or "未读到"
    radius = r6.get("最大可见范围") or r6.get("范围") or "未读到"
    tiers = r6.get("配送费档") or []
    tier_txt = "；".join(f"{int(a[0])}公里 起送¥{a[1]} / 配送费¥{a[2]}" for a in tiers) if tiers else (r6.get("起送价_列表页") or "档位未完整露出，不编造")
    cut = r6.get("减配") or "减配原文未读到，不写成无"
    hours = r6.get("时段") or "时段未读到"
    add("配送方式与半径", f"{method}；{radius}",
        "待观察" if "3" in str(radius) else "需核对",
        "履约偏弱时不扩半径；更远档未点编辑，不编造、不建议扩圈",
        f"当前日单量档：{tier}" + (f"（近30日有效订单 {e1_orders} / 30 ≈ {daily:.1f} 单/日）" if daily is not None else "") +
        (f"；体验分履约 {fulfill}" if fulfill is not None else "；履约分按页面原文，不编造"))

    # 日单量≥20 参考档：2km 9.9。本店 2.01 公里起送 12.9，高于参考但仍须结合履约，不盲目降起送。
    rec = "日单量≥20 参考：2km 起送 9.9。本店二公里档起送高于该参考，但是否下调须结合履约与补贴，不得自动改档。" if daily and daily >= 20 else (
        "日单量＜20 参考：2km 起送 4.8。是否调整须双确认。" if daily is not None else "日单量未核清，只对照已读档位，不自动改档。"
    )
    add("起送价与配送费", tier_txt, "待观察", rec, "改档须落在 4.6 现有规则档位内，须双确认。未点开的更远档不编造。")
    add("减配补贴", str(cut), "待观察", "核对立减运费是否与减配叠加过深；本轮只出建议，不改补贴。", "减配原文按配送页照录。")
    add("夜间时段", str(hours), "合理" if "00:00-24:00" in str(hours) else "待观察",
        "正常时段已覆盖全天的，夜间订单档仅作说明，不改开关。", "按配送页原文。")

    s7 = (weather or {}).get("summary_7d") or {}
    days7 = ((weather or {}).get("daily") or [])[:7]
    rain_dates = s7.get("rain_dates") or [d["date"] for d in days7 if (d.get("precip_mm") or 0) >= 1 or (d.get("precip_prob_max") or 0) >= 60]
    snowish = [d for d in days7 if "雪" in str(d.get("sky") or "")]
    wtxt = "；".join(f"{d.get('date')} {d.get('sky')} {d.get('t_min')}~{d.get('t_max')}℃" for d in days7[:7]) or "天气页未读到，不编造"
    if rain_dates or snowish:
        advice = "按日单量档执行既有雨天规则；非雨天不加价。恶劣天气开关本轮只读，不改。"
        if daily and daily < 20:
            advice = "日单量＜20：不建议雨天加价。只作提醒，不改档、不改开关。"
        verdict = "提醒"
    else:
        advice = "未来 7 日按阈值未记入降水日的，仅观察，不改档。"
        verdict = "观察"
    add("未来7天天气", wtxt + (f"；达阈值降水日：{', '.join(map(str, rain_dates))}" if rain_dates else "；达阈值降水日：无（小雪未达阈值的按原文分记，不计入）"),
        verdict, advice, "天气只作配送提醒，不以预报改已生效档位。")

    overall = "须结合履约与天气观察，不扩半径、不自动改档；建议待双确认。"
    return {"模块": "配送设置体检", "日单量档": tier, "日均单量": daily, "结论": overall, "逐项": items}


def activity_checkup(overview: dict, a2: dict | None = None) -> dict:
    lines = (overview or {}).get("raw_lines") or {}
    header = (overview or {}).get("header") or {}
    items = []

    def status(name, good_need_on=True):
        rec = lines.get(name)
        if not rec:
            return "未在本轮原文中单独计数，不写成 0", "缺数披露", "下次取数补该卡片；不得用空白页写成 0。"
        if rec.get("seen") is False:
            return rec.get("note") or "总览页未显示，不能写成 0", "缺数披露", "按原文披露缺口，不编造在投数。"
        return f"进行中 {rec['进行中']}／待生效 {rec['待生效']}／已结束 {rec['已结束']}", None, None

    # 满减
    cur, v, adv = status("店铺满减")
    rec = lines.get("店铺满减")
    if rec and rec.get("seen") and rec.get("进行中") == 0 and (rec.get("已结束") or 0) > 0:
        verdict, advice = "建议调整", "店铺满减进行中为 0、已结束有记录，属于过期未续。建议核档后续报，须双确认。"
    elif rec and rec.get("seen") and rec.get("进行中", 0) > 0:
        verdict, advice = "合理", "进行中满减仍在，到期前复核是否续报。"
    else:
        verdict, advice = v or "缺数披露", adv or "按原文披露。"
    items.append({"项目": "店铺满减是否过期未续", "现状": cur, "是否合理": verdict, "调整建议": advice, "可执行": "待双确认" if verdict == "建议调整" else "否（仅披露）"})

    # 部分满减 / 满减运费 一并披露
    for name in ("部分满减", "满减运费"):
        cur, v, adv = status(name)
        rec = lines.get(name)
        if rec and rec.get("seen") and rec.get("进行中") == 0 and (rec.get("已结束") or 0) > 0:
            verdict, advice = "待观察", f"{name}进行中为 0、已结束有记录，是否续报须结合满减策略，待双确认。"
        else:
            verdict, advice = v or "缺数披露", adv or "按原文披露。"
        items.append({"项目": name, "现状": cur, "是否合理": verdict, "调整建议": advice, "可执行": "否（仅披露）"})

    cur, v, adv = status("立减运费")
    rec = lines.get("立减运费")
    if rec and rec.get("seen") and rec.get("进行中", 0) > 0:
        verdict, advice = "待观察", "已有在投立减运费，须核对是否与减配叠加过深；本轮不改补贴，建议待双确认复核力度。"
    else:
        verdict, advice = v or "缺数披露", adv or "按原文披露。"
    items.append({"项目": "立减运费补贴是否合理", "现状": cur, "是否合理": verdict, "调整建议": advice, "可执行": "待双确认" if verdict == "待观察" else "否（仅披露）"})

    cur, v, adv = status("新客立减")
    items.append({"项目": "新客立减是否配齐", "现状": cur, "是否合理": v or "缺数披露", "调整建议": adv or "总览未显示时不能写成未配置或 0；若需补齐须先补读页面再建议。", "可执行": "否（仅披露）"})

    cur, v, adv = status("商品券")
    rec = lines.get("商品券")
    # 进行中 0 但 A2 有待报名商品券
    pending_coupon = (a2 or {}).get("coupon_n")
    if rec and rec.get("seen") and rec.get("进行中") == 0:
        extra = f"待报名商品券 {pending_coupon} 条（无官方清单则不可报）。" if pending_coupon is not None else ""
        verdict, advice = "待观察", "进行中商品券为 0；是否补券须待有官方清单或店内券策略确认后再执行。" + extra
    else:
        verdict, advice = v or "缺数披露", adv or "按原文披露。"
        if rec and rec.get("seen") and rec.get("进行中", 0) > 0:
            verdict, advice = "合理", "进行中商品券仍在，到期前复核。"
    items.append({"项目": "商品券是否配齐", "现状": cur, "是否合理": verdict, "调整建议": advice, "可执行": "否（仅披露）"})

    cur, v, adv = status("加价换购")
    rec = lines.get("加价换购")
    if rec and rec.get("seen") and rec.get("进行中", 0) > 0:
        verdict, advice = "合理", "加价换购进行中已有配置；名称含「超值」的换购不得计入超值单品。"
    elif rec and rec.get("seen") and rec.get("进行中") == 0:
        verdict, advice = "建议调整", "加价换购进行中为 0，建议核是否补齐，须双确认。"
    else:
        verdict, advice = v or "缺数披露", adv or "按原文披露。"
    items.append({"项目": "加价换购是否配齐", "现状": cur, "是否合理": verdict, "调整建议": advice, "可执行": "待双确认" if verdict == "建议调整" else "否（仅披露）"})

    abnormal = header.get("异常变更")
    if abnormal is None:
        items.append({"项目": "单品折扣异常变更下线", "现状": "页眉异常变更条数本轮原文未解析到，不写成 0", "是否合理": "缺数披露", "调整建议": "补读「异常变更」列表后再处理。", "可执行": "否（仅披露）"})
    elif abnormal == 0:
        items.append({"项目": "单品折扣异常变更下线", "现状": "页眉异常变更 0", "是否合理": "合理", "调整建议": "保持观察。", "可执行": "否（仅披露）"})
    else:
        items.append({"项目": "单品折扣异常变更下线", "现状": f"页眉异常变更 {abnormal}（进行中 {header.get('进行中')}／待生效 {header.get('待生效')}）",
                      "是否合理": "建议核查", "调整建议": "打开异常变更列表逐条核是否未处理／应续未续，处理后须双确认再改线上。不得把条数写成 0。", "可执行": "待双确认"})

    n_adj = sum(1 for x in items if x["是否合理"] in ("建议调整", "建议核查"))
    overall = f"必查 {len(items)} 项，其中建议调整／核查 {n_adj} 项；缺数项已按原文披露。全部待双确认，本轮不改线上。"
    return {"模块": "常规活动设置体检", "页眉": header, "结论": overall, "逐项": items}


def to_html_card(block: dict, accent="#0B5CAB") -> str:
    rows = []
    for it in block.get("逐项") or []:
        verdict = it.get("是否合理") or ""
        color = "#c01840" if verdict in ("建议调整", "建议核查") else ("#0062cc" if verdict in ("待观察", "提醒", "缺数披露") else "#1f8a3c")
        rows.append(
            "<tr>"
            f"<td>{_esc(it.get('项目'))}</td>"
            f"<td>{_esc(it.get('现状'))}</td>"
            f"<td style='color:{color};font-weight:700'>{_esc(verdict)}</td>"
            f"<td>{_esc(it.get('调整建议') or it.get('理由') or '')}</td>"
            f"<td>{_esc(it.get('可执行'))}</td>"
            "</tr>"
        )
    return (
        f'<div class="card s12 wa09-check" style="border-left:6px solid {accent}">'
        f'<div class="lbl">{_esc(block.get("模块"))}（WA09 必查·待双确认）</div>'
        f'<p>{_esc(block.get("结论"))}</p>'
        '<div style="overflow:auto"><table style="width:100%;border-collapse:collapse;font-size:12.5px">'
        '<thead><tr><th>项目</th><th>现状</th><th>是否合理</th><th>调整建议</th><th>可执行</th></tr></thead>'
        f'<tbody>{"".join(rows)}</tbody></table></div></div>'
    )


def to_markdown(block: dict) -> str:
    lines = [f"### {block.get('模块')}", "", f"- 结论：{block.get('结论')}"]
    for it in block.get("逐项") or []:
        lines.append(f"- **{it.get('项目')}**：{it.get('是否合理')}。现状：{it.get('现状')}。建议：{it.get('调整建议') or it.get('理由') or '—'}（{it.get('可执行')}）")
    return "\n".join(lines) + "\n"


def to_rows(block: dict) -> list:
    rows = []
    for it in block.get("逐项") or []:
        rows.append({
            "模块": block.get("模块"),
            "项目": it.get("项目"),
            "现状": it.get("现状"),
            "是否合理": it.get("是否合理"),
            "待执行动作": it.get("调整建议") or it.get("理由") or "",
            "可执行": it.get("可执行") or "否（仅披露）",
            "确认": "",
        })
    return rows


def _esc(s):
    import html
    return html.escape("" if s is None else str(s))


def run_all(page_reads: Path, r6, weather, e1_orders, r8=None, a2_ctx=None) -> dict:
    md = ""
    p = Path(page_reads) / "a1_进行中活动原文.md"
    if p.exists():
        md = p.read_text(encoding="utf-8")
    ov = parse_a1_overview(md)
    d = delivery_checkup(r6 or {}, weather or {}, e1_orders, r8)
    a = activity_checkup(ov, a2_ctx)
    return {"配送设置体检": d, "常规活动设置体检": a, "a1_overview": ov}
