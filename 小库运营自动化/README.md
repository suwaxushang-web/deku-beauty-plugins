> 2026-11-07 修订（Asia/Shanghai）：一店一包，供货价/采购价/供应商/来源名/他店数据公开；只脱内部打分法子。audience双版本停用。旧profile仅在私有事务中生成兼容中间产物，finalize_stage后只剩stage/single，发布仅允许一个整套包zip；内部json、脚本、旧审阅截图留私有证据，不交付。
> 文件名：{店}_整套包_{日期}[_缺口版][_补采v2].zip；补采配置supplement_v2=true。报名/活动价/商品优化统一在一个九板块xlsx。现行铁律、输入门禁、推广流水不替代、西厂终验与Suwa双确认全部保持。
> 离线合成空跑：python3 test_singlepack_wa08.py；现有负向测试：python3 test_wa08_gates.py（需reportlab）。无真实门店重构、无后台访问、无外发。

# WA08 71项出包硬门禁（2026-11-07 Asia/Shanghai）

- 唯一发布入口：`run_wa07_store.py --config <新配置>`；`build_store_pack.py` 独立执行也转入该入口。
- 先全量输入37项，再构建私有事务并执行71项AND审计；任何FAIL/报错/提取失败/自检非零，均exit 2、清掉中间PDF/zip，不创建发布目录。只发布71/71 PASS且西厂终验通过的产物；已有输出目录拒绝覆盖。
- 看板双评分/新品独立、PDF文本/Excel逐格扫描、成本匹配逐表实算、防蒸馏、货盘诊断、评分历史均接入正常流程。
- 每店只出一个整套包、一个xlsx，恰好九张（`nine_sheets.NINE`）；4/5/9逐款原价→建议活动价→折扣。每次重新打开小新最新热销库，条码优先、ref_cost兜底。没有成本仍给折扣，成本空，备注「成本价未查到，折扣照做」。活动不按毛利限制；只改活动价，不改标价。
- 货盘18组明细只留私有_internal_evidence的json，不进整套包，不再额外18-sheet xlsx。报价相关资料保留内部活动与报价json；执行行归入九表。
- 外发flag仅约束此本地流水线无发送；独立聊天/人工外发仍须Suwa具体批准，不宣称为全局权限控制。
- 输入证据契约及现行单包说明：见 `WA08_GATE_INPUTS.md`。回归：`test_wa08_gates.py`。

---
以下为旧脚本说明，入口与Excel交付形式以上述WA08更新为准。

# 门店诊断数据包 · 脚本说明（草案，待 Suwa 确认）

> 只读本地文件出包。脚本**不登录、不打开、不修改**美团/迷你橙任何页面；所有线上动作（报名/发券/保存/提交/下架/改活动价）仍按 WA04 铁律 2.1–2.3 走 Suwa 双确认。



## WA08 硬门禁（出包前必跑）
- `validate_all_inputs.py`：**5.16**（E1–E8＋E9＋E10＋R1–R9＋天气）＋**5.17 活动与报价**（`exports_activity/`）
  - **A1** 进行中活动商品明细（csv/xlsx 下载表，或 A1/超值/折扣 全页截图；或 `A1_后台无数据`＋证明）
  - **A2** `A2_待报名活动规则.md`（声明「待报名总数: N」，正文活动条数须等于 N；每活动含规则／价格／准入）
  - **A3** `A3_*.xlsx|json` 报价表：每行有「建议活动价」或明确原因；摘要「匹配 N/M」须等于明细实算
- 用法：
```bash
python3 validate_all_inputs.py --raw /workspace/<店>_<日期> --mt-id <美团ID> --store <店名> \
  --scan-outputs /workspace/out_<店>_<日期>
```
- 退出码 2＝硬门禁失败，**内部包与加盟商包都不出**。备份：`validate_all_inputs.py.bak_actgate_20261107`。
- 规则正文：WA08 `5.16`／`5.17`（knowledge `执行纪律与格式资料_WA08`）。

## 文件
| 文件 | 作用 | 通用程度 |
|---|---|---|
| `build_store_pack.py` | 总入口：预检 → check_exports → check_promo → newprod_dedup → 门店 profile → 汇总自检 | 通用 |
| `check_exports.py` | E1–E9 导出表与页面读数核对（以表格为准），写 `inputs/exports_check.json` | 通用（环境变量 DIAG_RAW/DIAG_OUT/DIAG_MT） |
| `check_promo.py` | 推广费/账户流水与推广页核对，写 `inputs/promo_check.json` | 通用 |
| `newprod_dedup.py` | WA04 5.9 新品三层去重（真条码 → 品牌+品名+规格 → 相似度 ≥85/70–85/<70），排除十三类与打假，执照问题只提醒不剔除 | 通用（也可单独跑，见下） |
| `profiles/huaihua_20261104_profile.py` | 怀化 v4 的看板/缺口包/加盟商包/PDF/zip/66 项自检 | **门店专用**，新店复制后改 |
| `configs/huaihua_20261104.json` | 门店身份、日期、路径、预期行数 | 每店一份 |

## 跑法
```bash
# 0) 原始采集放 /workspace/<店拼音>_<日期>/（exports/ exports2/ products_all.xlsx notes.md 截图），页面读数 json 放 <inputs目录>
# 1) 只预检
python3 build_store_pack.py --config configs/<店>_<日期>.json --raw /workspace/<店>_<日期>/ --out /workspace/out_<店>/ --inputs <inputs目录> --preflight-only
# 2) 出包（约 35 秒，含 chrome 无头转 PDF/PNG）
python3 build_store_pack.py --config configs/<店>_<日期>.json --raw /workspace/<店>_<日期>/ --out /workspace/out_<店>/ --inputs <inputs目录>
# 只跑新品去重
python3 newprod_dedup.py --store-full "<门店全称>" --store-short <简称> --city <城市> --mt-id <美团ID> --src <raw>/products_all.xlsx --outd <out>/新品推荐/ --date <YYYYMMDD>
```
退出码 2 = 自检有 FAIL，看 `review/自检结果_<日期>.txt`。

## 输入约定（`<out>/inputs/`）
- `backend.json`：首页/经营/流量/今日页面读数；`wx.json`：天气；`<page_reads>`（如 `gap2_1104.json`）：5.8 一次取齐的配送10档、违规、待报名全页、站内信、低质商品等读数。
- `exports_check.json`、`promo_check.json` 由脚本生成，不用手填。
- 得库国贸店货盘默认用小新给的 `01M6GWY2KHE52GE70N59V7HY36.xlsx`；国贸店月汇总 `01M6GWY2M0TCNT8593V5WFCX4Q.xlsx`。换货盘用 `--deku/--sumf`。

## 新店改造：每店必改块（profile 里）
不能自动套的部分（都是怀化店页面读数的解读与文案），复制 `profiles/huaihua_20261104_profile.py` 为 `profiles/<店>_<日期>_profile.py` 后逐块改：
1. **P1 平台活动 / 待报名解读**（必报项、23项/3页等数字）
2. **EXPI 体验分 / 经营指标解读**，**GAPS 缺口表**（六类缺口、已补状态、已试路径——含"花名册无本店"这类事实）
3. **TOP5 本周优先动作**、**ITEMS 确认项**、**ONE 一页纸**中的文字数字（如"曝光30,109人"）
4. **LIC_SCOPE 执照经营范围**（从资质页读，不记证件号）
5. 看板卡片里的说明文字、配送/天气段
6. **自检门槛**：`ck(...)` 里写死的怀化数（204/4.9%、84.3/50,155.90…、3,051.19/559.95、低质 321/281、神价线 ¥3.96/¥7.56、缺口数＝6 等）改成本店数或改为从 inputs 读
7. config 的 `expect`（导出行数/售卖中/无法售卖）填本店实际，或填 null 跳过

改完先 `--preflight-only`，再出包；66 项自检全 PASS 才进归档（流程包 E 阶段）。

## 已验证（2026-11-04，北京时间）
用怀化原始数据重跑到 `/workspace/diag_sop/test_huaihua/out/`，对比 v4（`/workspace/out_huaihua/`）：
- 自检 66/66 PASS，项目名与结果一致（只差时间戳）；新品推荐 240、执照提醒 108、候选 6116、去重层 ①361 ②54 ③96 疑似214 未上6485、十三类 12、打假 270 全一致
- 全部 xlsx（新品/改动明细/待执行确认/补货）、html、md 逐字一致；两份 PDF 文本一致；加盟商 zip 文本一致
- 内部缺口包里随包脚本改为通用版文件名（build_store_pack.py / newprod_dedup.py / profile / config），其余一致


## 2026-11-09 原地修订【WA08·t284u】（Asia/Shanghai；覆盖上文冲突处，上文保留留档）
- 渠道只做美团；R9 只查美团站内信（迷你橙／牵牛花不作必需输入，#26/#28 不因其阻断）。
- #71 按 5.18（t265u）改为「按需送审」：仅 Suwa 本人明确指定送审本文件（config/delivery_policy 的 `xichang_review_requested_by_suwa={"requested":true,"suwa_message_id":"…"}`）时才要求真实西厂PASS；未指定＝不送、不伪造审核，70项全过即出正式包交 Suwa。脚本无外发实现。
- 新货盘适配 `hotdb_v1.py`（热销品库_v1_可用版_20261109_小库共享版.xlsx 固定路径，不按 mtime 挑文件）；超值推荐区 60 款进第4表超值候选（活动区 50/30/20 对照）；常规补充 `supplement_wa08.py` 按 40/20/15/10/5/5/3/1/1，按本店条码／品牌+规格／品牌+品名去重；共享版无热度，不编造。
- 八条定价规则 `pricing_wa08.py`＋第4表 `activity_wa08.py`（超值单品／单品活动折扣分区块分列＋数据来源＋未达标缺口）；门禁 #50（待补价、不报）／#63（逐行核验）。
- 新品：本轮未提供新品货盘时 `newprod_disclosure.py` 如实披露「本轮未提供新品货盘」，不把旧候选冒充新品；#54 披露模式。`newprod_xp03.py` 拒绝把 v1 货盘当新品源。
- 加盟商扫描：日期 20xx.mm.dd 不按三段编号误杀；xlsx 商品名称类列不做禁词误杀（如「红线丝袜」）。
- 测试：`test_wa08_gates.py`（#71 新语义）、`test_wa08_rules_20261109.py`（八条＋导出列＋新货盘＋扫描）。
