"""WA08·5.19 回归测试（2026-11-10，Suwa 02:00 确认）：
活动改价/报名只对本店在售且库存>0 的商品；v3 包里 20 款超值新品（店里没有）若仍在待执行列必须被拦。"""
import sys, unittest, pathlib
import pandas as pd
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import stock_gate_wa08 as G
from activity_wa08 import load_e8

ROOT = '/workspace/out_20261109_洣江店_正式/raw'
V3 = '/workspace/out_20261109_洣江店_正式/v3_格式/洣江店_整套包/stage/single/洣江店_九板块待执行明细_20261107.xlsx'
CONFIRM = '/workspace/out_20261109_洣江店_正式/v3_格式/洣江店_活动改价_待Suwa确认_20261110.xlsx'
HAVE = pathlib.Path(V3).exists() and pathlib.Path(ROOT).exists()


def e8_fake():
    return pd.DataFrame([
        {'店内码/货号': 'A1', '条形码(upc/ean等)': '690001', '规格名称': '50ml', '售卖状态': '售卖中', '库存': '12'},
        {'店内码/货号': 'Z0', '条形码(upc/ean等)': '690002', '规格名称': '30g', '售卖状态': '售卖中', '库存': '0'},
        {'店内码/货号': 'X9', '条形码(upc/ean等)': '690003', '规格名称': '1个', '售卖状态': '已下架', '库存': '5'},
    ])


def rows(*rs):
    return pd.DataFrame([dict(商品名称=n, 店内码=c, 条形码=b, 规格名称=s, 可执行=p) for n, c, b, s, p in rs])


class Synthetic(unittest.TestCase):
    def setUp(self): self.st = G.Store(e8_fake())

    def test_onsale_with_stock_passes(self):
        self.assertEqual(G.check_rows(rows(('好货', 'A1', '690001', '50ml', '待双确认')), self.st, '第4表'), [])

    def test_absent_item_blocked(self):
        b = G.check_rows(rows(('新品', 'NEW', '699999', '', '先上架后报（建议）')), self.st, '第4表')
        self.assertEqual(len(b), 1); self.assertIn('店里没有', b[0])

    def test_stock_zero_blocked(self):
        b = G.check_rows(rows(('没货', 'Z0', '690002', '30g', '待双确认')), self.st, '第9表')
        self.assertEqual(len(b), 1); self.assertIn('库存≤0', b[0])

    def test_offsale_blocked(self):
        self.assertEqual(len(G.check_rows(rows(('下架', 'X9', '690003', '1个', '是')), self.st, '第5表')), 1)

    def test_not_pending_ignored(self):
        for p in ('否', '不提报', '仅采购推荐，上架有货后再报', ''):
            self.assertEqual(G.check_rows(rows(('新品', 'NEW', '699999', '', p)), self.st, '第4表'), [], p)

    def test_newprod_label(self):
        bad = pd.DataFrame([{'分区': '新品推荐·超值', '商品名称': 'n1', '本轮先报超值': '是', '建议超值申报价': '9.9', '待执行动作': '先上架后报'}])
        ok = pd.DataFrame([{'分区': '新品推荐·超值', '商品名称': 'n1', '本轮先报超值': '否', '建议超值申报价': G.LABEL, '待执行动作': G.LABEL}])
        self.assertEqual(len(G.check_newprod(bad)), 1); self.assertEqual(G.check_newprod(ok), [])


@unittest.skipUnless(HAVE, 'v3 包或 11-07 原始取数不在')
class V3Regression(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e8, _ = load_e8(ROOT)
        x = pd.ExcelFile(V3); cls.t = {s: pd.read_excel(x, s, dtype=str) for s in x.sheet_names}

    def test_v3_twenty_sv_new_items_blocked(self):
        d = self.t['4_超值与折扣待执行']; sv = d[d['区块'] == '超值单品']
        self.assertEqual(len(sv), 20)
        bad = G.check_rows(sv.reset_index(drop=True), G.Store(self.e8), '第4表')
        self.assertEqual(len(bad), 20, bad[:3])
        self.assertTrue(all('店里没有' in b for b in bad))

    def test_v3_package_fails_gate(self):
        bad = G.check_nine(self.t, self.e8)
        self.assertGreaterEqual(len(bad), 20)
        self.assertTrue(any(b.startswith('第3表') for b in bad))

    def test_confirm_list_passes(self):
        if not pathlib.Path(CONFIRM).exists(): self.skipTest('确认清单不在')
        self.assertEqual(G.check_confirm(CONFIRM, self.e8), [])

    def test_d_row_with_price_blocked(self):
        import tempfile, shutil, openpyxl
        tmp = tempfile.mkdtemp(); p = pathlib.Path(tmp) / 'c.xlsx'; shutil.copy(CONFIRM, p)
        wb = openpyxl.load_workbook(p); ws = [wb[s] for s in wb.sheetnames if s.startswith('D_')][0]
        hdr = [c.value for c in ws[1]]; ws.cell(2, hdr.index('建议活动价') + 1, 9.9); wb.save(p)
        self.assertGreaterEqual(len(G.check_confirm(str(p), self.e8)), 1); shutil.rmtree(tmp)


if __name__ == '__main__':
    unittest.main()
