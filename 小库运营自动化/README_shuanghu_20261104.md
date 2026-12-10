# 新罗印象美妆集合店（双湖店）诊断包 · 重跑说明（2026-11-04）

只做离线数据处理：不登录美团、不访问任何网站、不发送任何东西。

## 目录
- `build_store_pack.py` 主脚本（通用）；`profiles/shuanghu_20261104_profile.py` 双湖店本期 profile
- `configs/shuanghu_20261104.json` 门店参数（美团 33116863、迷你橙 43200063、执照经营范围、执照提醒规则）
- `newprod_dedup.py` 新品三层去重（真条码 → 品牌+品名+规格 → 相似度≥85；70–85 为疑似待人工确认）
- `check_exports.py`／`check_promo.py` 导出表格与推广流水核对（以表格为准）
- `inputs/` 本期页面读数与核对结果（backend.json、gap_shuanghu_1104.json、exports_check.json、promo_check.json）

## 重跑
```
cd scripts
python3 build_store_pack.py --config configs/shuanghu_20261104.json \
  --raw <原始数据目录> --out <输出目录> --readme README_shuanghu_20261104.md
```
自检全部 PASS 才算完成；出现 FAIL 时改脚本/profile 后重跑，不得手改输出文件。

## 口径
- 执行纪律：WA04 现行版（WA05 为草稿，不采用）
- 执照问题只提醒：⚠执照提醒：该品类不在执照经营范围内，上架前请确认执照/资质（不剔除、不限制推荐）
- 新品价格：参考店采购价，本店进货渠道和价格待核；活动价一律待核成本
- 天气、违规明细、E9 服务指标明细为缺口，待补采
