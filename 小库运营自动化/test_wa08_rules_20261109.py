#!/usr/bin/env python3
"""WA08·2026-11-09：八条定价规则、导出格式、新货盘适配、R9只美团、新品披露、#63门禁 离线回归。不联网、不碰后台。"""
import unittest,sys,json,tempfile
from pathlib import Path
import pandas as pd
HERE=Path(__file__).resolve().parent;sys.path.insert(0,str(HERE))
import pricing_wa08 as PR, hotdb_v1 as H, supplement_wa08 as SUP
from activity_wa08 import SHEET4_COLS,SHEET4_REQUIRED

class Pricing(unittest.TestCase):
    def test_r1_cost_5_to_10_below3_negative_margin(self):
        for cost in (5,7.5,10):
            q=PR.supervalue_quote(39.9,cost)
            self.assertTrue(q['ok']);self.assertLess(q['price']/39.9*10,3);self.assertIn('会产生负毛利',q['note'])
        self.assertEqual(PR.supervalue_quote(39.9,7)['price'],11.96)   # 39.9×0.3=11.97 → 严格<3折取11.96
        self.assertNotIn('会产生负毛利',PR.supervalue_quote(39.9,4.9)['note'])  # 2.5折=9.98>4.9
    def test_r1_exact_3zhe_never_shown(self):
        p=PR.below3(10);self.assertEqual(p,2.99);self.assertLess(p/10*10,3)
    def test_r2_pallet_discount_below3_reclassified(self):
        r=PR.single_discount(50,2.8);self.assertEqual(r['kind'],'超值单品')
        r=PR.single_discount(50,3.0);self.assertEqual(r['kind'],'单品活动折扣');self.assertEqual(r['price'],15.0)
    def test_r3_missing_price_not_quoted(self):
        for q in (PR.supervalue_quote(None,6),PR.single_discount(None)):
            self.assertFalse(q['ok']);self.assertEqual(q['note'],'待补价、不报')
    def test_r4_gap_only_reminds(self):
        t=PR.gap_text('单品活动折扣',0,existing=120)
        self.assertIn('差280',t);self.assertIn('只提醒',t);self.assertIn('不进看板评分',t)
    def test_r5_pools_independent(self):
        self.assertEqual(PR.SV_CAP,100);self.assertEqual(PR.BAOPIN_CAP,100)
        self.assertIn('与爆品不共用',PR.gap_text('超值单品',3,existing=10))
    def test_r6_seven_day_split(self):
        need,r=PR.split_rounds(10,5)
        self.assertTrue(need);self.assertEqual(r[-1],5)
        prev=10
        for x in r:self.assertGreaterEqual(x,round(prev*0.7,2)-0.001);prev=x
        self.assertFalse(PR.split_rounds(10,7.5)[0])
        self.assertIn('首次报名',PR.seven_day_check(None,5))
        self.assertIn('拆轮',PR.seven_day_check(10,2))
    def test_r7_limit_boundaries(self):
        self.assertIn('限购1件',PR.purchase_limit('单品活动折扣',5.0))
        self.assertIn('限购1件',PR.purchase_limit('单品活动折扣',4.99))
        self.assertIn('不限购',PR.purchase_limit('单品活动折扣',5.01))
        self.assertIn('-1',PR.purchase_limit('单品活动折扣',9.0))
        self.assertIn('限购1件',PR.purchase_limit('超值单品',2.5))
    def test_r8_single_targets_not_scored(self):
        self.assertEqual(PR.SINGLE_TARGETS,(400,600,1000));self.assertIn('不进看板评分',PR.gap_text('单品活动折扣',1000))
    def test_tiers(self):
        self.assertEqual(PR.supervalue_quote(4.5,None)['price'],0.01)
        self.assertEqual(PR.supervalue_quote(59,30)['price'],14.75)
        self.assertFalse(PR.supervalue_quote(0.01,None)['ok'])

class ExportFormat(unittest.TestCase):
    def test_columns_split_and_new(self):
        for c in ('区块','超值单品（申报价）','单品活动折扣（折扣）','数据来源','未达标缺口','每单限购','7天调价校验'):self.assertIn(c,SHEET4_COLS)
        self.assertLess(SHEET4_COLS.index('超值单品（申报价）'),SHEET4_COLS.index('单品活动折扣（折扣）'))
        self.assertTrue(set(SHEET4_REQUIRED)<=set(SHEET4_COLS))

@unittest.skipUnless(Path(H.V1_DEFAULT).exists(),'新货盘文件不在本机')
class NewHotDB(unittest.TestCase):
    def test_catalog_and_reco(self):
        c=H.load_catalog();self.assertEqual(len(c),8356);self.assertTrue(c['热度指数'].isna().all())
        # 2026-11-10 Suwa t323（WA08 5.9）：推荐源再按进口一二线品牌过滤；20261109 超值区60款中 YSL 1ml 小样被剔除 → 59
        s=H.load_supervalue();self.assertEqual(len(s),59);self.assertEqual(len(s.attrs.get('brand_block_removed') or []),1)
        self.assertEqual(sum(H.quota(100).values()),100)
        self.assertEqual(H.quota(100,H.SV_STRUCTURE),{'个护家清':50,'彩妆护肤':30,'日用百货':20})
    def test_supplement_dedupe_and_ratios(self):
        c=H.load_catalog();empty=pd.DataFrame({'商品名称':[],'规格名称':[],'条形码(upc/ean等)':[]})
        rows,st=SUP.build(empty,c,100)
        self.assertEqual(st['quota'],{'彩妆护肤':40,'日用百货':20,'个护家清':15,'服饰穿搭':10,'3C数码':5,'礼品玩具':5,'时尚潮玩':3,'成人用品':1,'其他':1})
        self.assertEqual(rows['板块'].value_counts().to_dict(),st['picked']);self.assertIn('未编造热度',st['heat'])
        top=rows.iloc[0];e8=pd.DataFrame({'商品名称':[top['商品名称']],'规格名称':[top['规格名称']],'条形码(upc/ean等)':[top['条形码']]})
        rows2,st2=SUP.build(e8,c,100)
        self.assertNotIn(str(top['条形码']),rows2['条形码'].astype(str).tolist());self.assertGreaterEqual(st2['dropped']['条码已在店'],1)
        self.assertTrue((rows.groupby(['板块','品牌']).size()<=2).all())

class Gates(unittest.TestCase):
    def test_r9_meituan_only(self):
        src=(HERE/'gates_wa08.py').read_text(encoding='utf-8')
        self.assertIn("['美团']",src);self.assertNotIn("'迷你橙','牵牛花']",src)
    def test_scanner_date_and_name_not_false_positive(self):
        sys.path.insert(0,str(HERE/'wa07'));from scan_franchisee_wa08 import scan
        import openpyxl
        d=Path(tempfile.mkdtemp());wb=openpyxl.Workbook();ws=wb.active;ws.append(['商品名称','备注']);ws.append(['红线丝袜','有效期至2026.12.31']);wb.save(d/'a.xlsx')
        self.assertEqual(scan(d),[])
        wb=openpyxl.Workbook();ws=wb.active;ws.append(['备注']);ws.append(['评分红线']);wb.save(d/'a.xlsx')
        self.assertTrue(scan(d))

if __name__=='__main__':unittest.main(verbosity=2)
