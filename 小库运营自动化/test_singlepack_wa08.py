#!/usr/bin/env python3
"""现有门店配置的离线合成空跑；不读真实门店数据，不伪造验收通过。"""
import unittest,tempfile,json,os,sys,zipfile
from pathlib import Path
from unittest.mock import patch
import pandas as pd
import openpyxl
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE));sys.path.insert(0,str(HERE/'wa07'))
from nine_sheets import NINE,DISCOUNT_SHEETS,build_nine,_sanitize_fr
from singlepack import finalize_stage,zip_single,verify_single_zip,package_name
from scan_franchisee_wa08 import scan
from gates_wa08 import output_audit,init,workbook_contract

PUBLIC='得库 国贸 标准库 多店汇总 供货价12.5 采购价10 参考成本9.8 供应商甲 他店乙店销量23'
class SinglePackTests(unittest.TestCase):
    def setUp(self):
        parent=Path(os.environ.get('SINGLEPACK_TEST_ROOT','/workspace/wa08_singlepack_regression_20261107'));parent.mkdir(exist_ok=True)
        self.base=Path(tempfile.mkdtemp(prefix='合成空跑_',dir=parent))
        self.cfg=json.loads((HERE/'configs/feidong_20261106.json').read_text())
        self.cfg.update(out=str(self.base),raw=str(self.base/'synthetic_raw'),score_history_path=str(self.base/'private_history.json'))
        (self.base/'synthetic_raw').mkdir();(self.base/'review').mkdir()
    def seed(self):
        it=self.base/'stage/internal';it.mkdir(parents=True);fr=self.base/'stage/franchisee';fr.mkdir()
        for base in (it,fr):
            (base/(self.cfg['store_short']+'_运营看板.html')).write_text('<html><body>店铺综合评分 货盘评分 货盘诊断 货盘组成 热销覆盖 最缺品类 需补货 货盘体检 为什么 '+PUBLIC+'</body></html>')
            (base/'新品推荐_小新选品.html').write_text('<html><body>新品推荐 '+PUBLIC+'</body></html>')
        (it/'00_给老板的摘要.md').write_text(PUBLIC*3)
        (it/'货盘诊断.json').write_text('{"阈值":85}')
        (it/'评分历史.json').write_text('[]')
        (it/'阈值红字说明_内部.md').write_text('权重40%/阈值85')
        (it/'fill.py').write_text('# 权重40%')
        data=pd.DataFrame([{'商品名称':'测试商品','条形码':'6900000000001','规格名称':'单件','原价':20,'建议活动价':10,'折扣':'5.0折','参考供货价':8,'成本依据':'得库国贸货盘','原因':'复核活动价','备注':'','可执行':'待双确认'}])
        sources={'C':pd.DataFrame([{'板块':'彩妆护肤','商品名称':'测试商品','规格名称':'单件','供应商':'供应商甲','供货价':8,'国贸月销':23,'他店名称':'乙店','推荐理由':'本店缺品','权重':40}]),'off_int':data,'fake_int':data,'restock_int':pd.DataFrame([{'商品名称':'测试商品','库存':0,'备注':'先核实物'}])}
        class CB:
            hot_path='合成测试货盘';hot_rows=1;deku_path='合成测试来源';pinned=False
            def __init__(self,*a,**kw):pass
        disc={sn:data.copy() for sn in DISCOUNT_SHEETS};stats={sn:{'rows':1,'basis_hot':1,'basis_deku':0} for sn in DISCOUNT_SHEETS}
        with patch('nine_sheets.load_sources',return_value=(sources,{})),patch('nine_sheets.CostBasis',CB),patch('nine_sheets.build_discount_tables',return_value=(disc,stats)):
            build_nine(str(self.base),self.cfg,str(self.base/'synthetic_raw'))
        finalize_stage(self.base,self.cfg)
        return self.base/'stage/single'
    def gate69(self):
        return output_audit(init(),self.base/'synthetic_raw',self.base,self.cfg,rules=self.base/'no_rules')[69]
    def test_existing_config_synthetic_dry_run_one_zip_and_public_costs(self):
        base=self.seed();zp=Path(zip_single(self.base,self.cfg,gaps=True))
        verify_single_zip(self.base)
        self.assertEqual(len(list(self.base.glob('*.zip'))),1)
        books,tables,bad=workbook_contract(self.base);self.assertFalse(bad,bad)
        self.assertEqual(list(tables['single']),NINE)
        d=tables['single'][NINE[2]];self.assertIn('供应商',d);self.assertIn('供货价',d);self.assertIn('国贸月销',d);self.assertIn('他店名称',d);self.assertNotIn('权重',d)
        self.assertEqual(tables['single'][NINE[3]].iloc[0]['参考供货价'],8)
        h=scan(base);self.assertEqual(h,[],h)
        g=self.gate69();self.assertEqual(g['status'],'PASS',g)
        with zipfile.ZipFile(zp) as z:
            self.assertFalse(any(n.endswith(('.py','.pdf')) or '阈值' in n for n in z.namelist()))
            self.assertTrue(any(n.endswith('数据/货盘诊断.json') for n in z.namelist()))
            for n in z.namelist():
                if n.endswith('.json'):self.assertNotIn('阈值',z.read(n).decode())
        proof={'类型':'合成空跑，非真实店包、未发布、未送审','配置':'feidong_20261106.json','单包':str(zp),'zip数量':1,'xlsx数量':len(books),'九表':NINE,'公开字段':list(d.columns),'门禁69':g}
        (self.base/'空跑证据.json').write_text(json.dumps(proof,ensure_ascii=False,indent=2))
        print('单包证据：zip数量=1，xlsx数量=1，九板块=9；'+str(zp))
        print('货盘可见证据：参考供货价=8；供应商/国贸月销/他店名称保留；#69 PASS')
    def test_scoring_words_still_fail_gate69(self):
        base=self.seed();(base/'假文件.txt').write_text('权重40%/阈值85')
        g=self.gate69();self.assertEqual(g['status'],'FAIL',g)
        self.assertIn('权重',g['detail']);self.assertIn('阈值',g['detail'])
        (self.base/'负向69证据.json').write_text(json.dumps(g,ensure_ascii=False,indent=2))
        print('规则拦截证据：假文件=权重40%/阈值85；#69 FAIL')
    def test_allowed_names_are_not_erased(self):
        from wa08_cleanup import external
        self.assertEqual(external(PUBLIC),PUBLIC)
        d=_sanitize_fr(pd.DataFrame([{'供货价':12,'供应商':'得库','他店销量':5,'阈值':85}]))
        self.assertEqual(list(d),['供货价','供应商','他店销量'])
    def test_forbidden_files_formula_versions_and_numeric_similarity(self):
        base=self.seed()
        for text in ['WA08','条款5.13.4','新5.12.4口径','5.12.4','见4.9','相似度85','等级≥85','权重40%','满分100','公式A+B']:
            p=base/'假文件.txt';p.write_text(text);self.assertTrue(scan(p),text)
        p.unlink();p=base/'伪装.sh';p.write_text('true');self.assertTrue(scan(base));p.unlink()
        p=base/'formula.xlsx';w=openpyxl.Workbook();w.active['A1']='=SUM(1,2)';w.save(p);self.assertTrue(any('公式' in h for h in scan(p)))
    def test_extra_zip_or_changed_bytes_are_rejected(self):
        base=self.seed();zp=Path(zip_single(self.base,self.cfg));verify_single_zip(self.base)
        (base/'README.txt').write_text('changed')
        with self.assertRaises(RuntimeError):verify_single_zip(self.base)
        zip_single(self.base,self.cfg);(self.base/'extra.zip').write_bytes(b'bad')
        with self.assertRaises(RuntimeError):verify_single_zip(self.base)
    def test_no_pdf_and_unknown_json(self):
        base=self.seed();(base/'假文件.pdf').write_bytes(b'bad');self.assertTrue(scan(base))
        with self.assertRaises(RuntimeError):zip_single(self.base,self.cfg)
        (base/'假文件.pdf').unlink();(base/'未知.json').write_text('{}');self.assertTrue(scan(base))
    def test_actual_prices_not_clause_ids(self):
        from wa08_text import RULE_CITATION
        for t in ['活动价4.9元','售价5.12','14.9元','进店4.9%','5.12折']:
            self.assertIsNone(RULE_CITATION.search(t),t)
    def test_names(self):
        c={'store_short':'任意店','date8':'20261107','supplement_v2':True}
        self.assertEqual(package_name(c,True),'任意店_整套包_20261107_缺口版_补采v2')
if __name__=='__main__':unittest.main(verbosity=2)
