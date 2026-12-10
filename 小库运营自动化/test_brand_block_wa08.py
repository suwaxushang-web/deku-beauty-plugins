# -*- coding: utf-8 -*-
"""WA08 5.9（Suwa t323）进口一二线美妆品牌过滤 + Suwa t322 E9 豁免 + v2 货盘标签 的正/负向测试。"""
import json, hashlib, tempfile, unittest
from pathlib import Path
import pandas as pd
import brand_block_wa08 as BB
import hotdb_v1 as H
import wa08_rule_policy as P
import supplement_wa08 as SUP

PNG = bytes.fromhex('89504e470d0a1a0a0000000d4948445200000001000000010806000000') + b'\x00' * 64
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()


class BrandBlock(unittest.TestCase):
    def test_required_brands_cn_and_en(self):
        for name in ['雅诗兰黛小棕瓶7ml小样', '兰蔻粉水旅行装', 'YSL恒久无暇持妆粉底液LC2 1ml', 'SK-II神仙水30ml', '植村秀洁颜油', '迪奥口红999',
                     '香奈儿可可小姐', '娇兰帝皇蜂姿', '资生堂红腰子', '肌肤之钥光透', 'CPB隔离', '海蓝之谜面霜', '科颜氏高保湿', '碧欧泉男士',
                     '赫莲娜黑绷带', '娇韵诗双萃', '欧舒丹护手霜', 'MAC魅可子弹头', 'NARS腮红', '阿玛尼权力粉底', 'TF口红小样', 'bobbi brown妆前',
                     '倩碧黄油', '悦木之源菌菇水', '芭比波朗', 'POLA美白丸', '黛珂紫苏水', '雪花秀滋盈肌本', '后天气丹', '修丽可色修',
                     'Estee Lauder ANR', 'Lancome Genifique', 'Dior Addict', 'CHANEL N5', "Kiehl's Ultra", 'La Mer Creme', 'Clinique 3-step',
                     'Shiseido Ultimune', 'Guerlain Abeille', 'Origins Mega', 'Sulwhasoo', 'SkinCeuticals CE', 'Tom Ford Lip']:
            self.assertIsNotNone(BB.hit(None, name), name)

    def test_brand_field_whoo_exact(self):
        self.assertIsNotNone(BB.hit('后', '韩国护肤套装'))

    def test_domestic_not_filtered(self):
        for b, n in [('珀莱雅', '珀莱雅双抗精华'), ('薇诺娜', '薇诺娜舒敏霜'), ('花西子', '花西子空气蜜粉'), ('完美日记', '完美日记 Dior同款平替口红'),
                     ('自然堂', '自然堂冰肌水'), ('唐魅可', 'tommark唐魅可气垫'), ('吉列', '吉列维纳斯刮毛刀'), ('', '后跟贴防磨脚'), ('', '宝丽来相纸')]:
            self.assertIsNone(BB.hit(b, n), n)

    def test_3c_short_alias_not_filtered(self):
        self.assertIsNone(BB.hit('', '闪迪TF卡128G', module='3C数码'))
        self.assertIsNone(BB.hit('', '适用MAC笔记本键盘膜', module='3C数码'))

    def test_supplement_build_drops_imported(self):
        cat = pd.DataFrame([{'商品ID': 'X1', '69条码': '6900000000011', '备用条码': '', '品名': '雅诗兰黛小棕瓶7ml小样', '品牌': '雅诗兰黛', '规格': '7ml', '模块': '彩妆护肤',
                             '得库供货价_num': 50.0, '参考零售价_num': 99.0, '迷你橙4320码': '', '商品ID_': ''},
                            {'商品ID': 'X2', '69条码': '6900000000028', '备用条码': '', '品名': '珀莱雅双抗精华30ml', '品牌': '珀莱雅', '规格': '30ml', '模块': '彩妆护肤',
                             '得库供货价_num': 50.0, '参考零售价_num': 99.0, '迷你橙4320码': '', '商品ID_': ''}])
        e8 = pd.DataFrame({'条形码(upc/ean等)': [], '商品名称': [], '规格名称': []})
        out, st = SUP.build(e8, cat, total=100)
        self.assertEqual(st['dropped']['进口一二线美妆品牌（t323）'], 1)
        self.assertEqual(list(out['商品名称']), ['珀莱雅双抗精华30ml'])

    def test_gate_blocks_package_on_hit(self):
        t3 = pd.DataFrame([{'分区': '新品推荐·常规补充', '商品名称': '兰蔻小黑瓶旅行装7ml', '品牌': '兰蔻', '板块': '彩妆护肤'},
                           {'分区': '新品推荐·超值单品区', '商品名称': '珀莱雅面膜', '品牌': '珀莱雅', '板块': '彩妆护肤'}])
        bad = BB.gate_tables({'single': {'3_新品推荐待执行': t3}}, '3_新品推荐待执行')
        self.assertTrue(bad and '不出包' in bad[0] and '兰蔻' in bad[0])

    def test_gate_english_alias_blocks(self):
        t3 = pd.DataFrame([{'分区': '新品推荐·新品可用', '商品名称': 'Estee Lauder Advanced Night Repair 7ml', '品牌': '待查', '板块': '彩妆护肤'}])
        self.assertTrue(BB.gate_tables({'single': {'3_x': t3}}, '3_x'))

    def test_gate_passes_domestic_and_relist(self):
        t3 = pd.DataFrame([{'分区': '新品推荐·常规补充', '商品名称': '薇诺娜舒敏霜', '品牌': '薇诺娜', '板块': '彩妆护肤'},
                           {'分区': '建议重新上架', '商品名称': '本店自有兰蔻小样', '品牌': '兰蔻', '板块': '彩妆护肤'}])
        self.assertEqual(BB.gate_tables({'single': {'3_x': t3}}, '3_x'), [])

    def test_gate_hook_in_item54(self):
        src = Path(__file__).with_name('gates_wa08.py').read_text(encoding='utf-8')
        i = src.index('_BBg.gate_tables(tables,NINE[2])'); j = src.index('if _npbad:put(R,54,False')
        self.assertLess(i, j)

    def test_v2_pallet_has_no_hits(self):
        if not Path(H.V1_20261110_V2).is_file(): self.skipTest('v2 file absent')
        self.assertEqual(BB.filter_df(H.load_catalog(H.V1_20261110_V2))[1], [])


class PalletV2(unittest.TestCase):
    def test_label_and_predecessor(self):
        self.assertEqual(H.version_label(H.V1_20261110_V2), '小新热销品库v1可用版20261110_v2')
        self.assertEqual(H.version_label(H.V1_20261110), '小新热销品库v1可用版20261110')
        self.assertEqual(H.PREDECESSOR[Path(H.V1_20261110_V2).name], H.V1_20261110)


class E9Exempt(unittest.TestCase):
    def _mk(self, **over):
        d = Path(tempfile.mkdtemp()); (d/'page_reads').mkdir()
        src = d/'dec.json'; src.write_text(json.dumps({'store_id': '30122669', 'E9': '后台无导出入口，按无入口豁免（#11/#12）'}, ensure_ascii=False), encoding='utf-8')
        png = d/'page_reads'/'E9.png'; png.write_bytes(PNG)
        a = {'mt_id': '30122669', 'approved_by': 'Suwa', 'authorization': 't322', 'no_export_entry': True, 'source_file': str(src),
             'source_sha256': sha(src), 'screenshot': 'E9.png', 'screenshot_sha256': sha(png)}
        a.update(over); (d/P.E9_AUTH).write_text(json.dumps(a), encoding='utf-8'); return d

    def test_ok(self): self.assertTrue(P.e9_exempt(self._mk(), '30122669')[0])
    def test_other_store(self): self.assertFalse(P.e9_exempt(self._mk(), '25499190')[0])
    def test_not_suwa(self): self.assertFalse(P.e9_exempt(self._mk(approved_by='店长'), '30122669')[0])
    def test_sha_mismatch(self): self.assertFalse(P.e9_exempt(self._mk(source_sha256='0' * 64), '30122669')[0])
    def test_no_screenshot(self): self.assertFalse(P.e9_exempt(self._mk(screenshot=None), '30122669')[0])
    def test_missing_file(self): self.assertFalse(P.e9_exempt(Path(tempfile.mkdtemp()), '30122669')[0])



class Rule519FirstReportOff(unittest.TestCase):
    def test_default_off(self):
        import sv_pick_wa08 as SP
        self.assertFalse(SP.first_report_unlisted({'sv_activity_pick': {'total': 20}}))
        self.assertFalse(SP.first_report_unlisted({'sv_activity_pick': {'total': 20, 'unlisted_first_report': False}}))
        self.assertFalse(SP.first_report_unlisted({}))
        self.assertTrue(SP.first_report_unlisted({'sv_activity_pick': {'total': 20, 'unlisted_first_report': True}}))

    def test_dongjiao_config_off(self):
        import sv_pick_wa08 as SP
        c = json.loads(Path(__file__).with_name('configs').joinpath('dongjiao_20261110.json').read_text(encoding='utf-8'))
        self.assertFalse(SP.first_report_unlisted(c))

    def test_gate37_a4_never_passes(self):
        src = Path(__file__).with_name('gates_wa08.py').read_text(encoding='utf-8')
        self.assertIn("状态=候选待Suwa确认（Suwa确认前不算通过）", src)
        i = src.index("if _a4ok:bad.append("); self.assertLess(i, src.index("A2命中UPC全集、活动全集及超值确认候选逐行覆盖"))


if __name__ == '__main__':
    unittest.main()
