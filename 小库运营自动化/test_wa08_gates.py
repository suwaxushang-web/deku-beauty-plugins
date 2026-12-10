#!/usr/bin/env python3
"""Offline regression. No external services. Mutations only under test dir."""
import unittest,tempfile,json,sys,subprocess,shutil
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent;sys.path.insert(0,str(HERE))
from run_wa07_store import publish,run_transaction
from wa08_text import scan
from nine_sheets import NINE
import openpyxl

def false_gate(i):
    return {'ok':False,'total':71,'passed':70,'items':[{'id':j,'status':'FAIL' if j==i else 'PASS'} for j in range(1,72)]}
class HardGateTests(unittest.TestCase):
    def setUp(self):self.base=Path(tempfile.mkdtemp(prefix='wa08_negative_',dir='/workspace/test_wa08_20261107'))
    def test_each_71_status_prevents_publication(self):
        # Every status is an AND condition; no unchecked/soft item is exempt.
        for i in range(1,72):
            target=self.base/f'gate_{i}'
            with self.assertRaises(RuntimeError):publish(self.base/'work',target,{},false_gate(i))
            self.assertFalse(target.exists())
    def test_selfcheck_nonzero_aborts_before_publication_and_cleans_packages(self):
        cfg={'out':str(self.base/'published'),'raw':'/workspace/feidong_20261106/pipeline_raw','store_short':'肥东店','store_full':'新罗印象美妆集合店（肥东店）','mt_id':'32454665','date8':'20261106'}
        def fake_worker(cmd,**kw):
            cf=Path(cmd[cmd.index('--config')+1]);c=json.loads(cf.read_text());w=Path(c['out'])
            (w/'stage/internal').mkdir(parents=True);(w/'stage/internal/failed.pdf').write_bytes(b'PDF selfcheck fail artifact')
            (w/'failed.zip').write_bytes(b'zip selfcheck fail artifact')
            (w/'review/自检结果.txt').write_text('FAIL\tforced nonzero self-check\n')
            return subprocess.CompletedProcess(cmd,2)
        # Input fixture acceptance is injected ONLY in unit test; production has no skip flag.
        with patch('prepare_wa08_local.prepare',return_value={'unit_test_fixture':True}),patch('run_wa07_store.audit',return_value={'ok':True,'passed':37,'total':37}),patch('run_wa07_store.subprocess.run',side_effect=fake_worker):
            self.assertEqual(run_transaction(cfg,'unused'),2)
        self.assertFalse(Path(cfg['out']).exists())
        self.assertFalse(list(self.base.rglob('*.pdf')));self.assertFalse(list(self.base.rglob('*.zip')))
    def test_nan_and_wrong_match_detected(self):
        d=self.base/'stage/internal';d.mkdir(parents=True)
        (d/'运营看板.html').write_text('<h1>Price ¥nan 参考成本匹配 30/30</h1>')
        h=scan(d,[(6,30)]);self.assertTrue(any('禁词' in s for s in h));self.assertTrue(any('匹配声明' in s for s in h))
        gate=false_gate(42);gate['detail']=h
        with self.assertRaises(RuntimeError):publish(self.base,self.base/'published',{},gate)
        self.assertFalse((self.base/'published').exists())
    def test_pdf_extraction_scan_is_not_skipped(self):
        from reportlab.pdfgen.canvas import Canvas
        d=self.base/'pdf';d.mkdir();p=d/'运营看板.pdf';c=Canvas(str(p));c.drawString(50,700,'Price nan');c.save()
        h=scan(d,[]);self.assertTrue(any('nan' in s for s in h),h)
    def test_required_sheet_removed_detected(self):
        wb=openpyxl.Workbook();wb.remove(wb.active)
        for sn in NINE:wb.create_sheet(sn)
        d=self.base/'stage/single';d.mkdir(parents=True)
        p=d/'nine.xlsx';wb.save(p)
        w=openpyxl.load_workbook(p);w.remove(w[NINE[4]]);w.save(p)
        names=openpyxl.load_workbook(p,read_only=True).sheetnames
        self.assertNotEqual(names,NINE)
        from gates_wa08 import workbook_contract
        books,tables,bad=workbook_contract(self.base)
        self.assertTrue(any('集合/顺序' in x for x in bad),bad)
        with self.assertRaises(RuntimeError):publish(self.base,self.base/'published',{},false_gate(50))
        self.assertFalse((self.base/'published').exists())
    def test_fake_summary_pass_cannot_override_failed_item(self):
        g=false_gate(43);g.update(ok=True,passed=71)
        with self.assertRaises(RuntimeError):publish(self.base,self.base/'published',{},g)
    def test_existing_delivered_output_is_never_overwritten(self):
        target=self.base/'delivered';target.mkdir();p=target/'old.zip';p.write_bytes(b'untouched')
        g={'ok':True,'total':71,'passed':71,'items':[{'id':i,'status':'PASS'} for i in range(1,72)]}
        with self.assertRaises(RuntimeError):publish(self.base,target,{},g)
        self.assertEqual(p.read_bytes(),b'untouched')
    def test_xichang_only_required_when_suwa_explicitly_requested(self):
        # WA08·2026-11-09 按5.18：未指定送审→不要求西厂；Suwa明确指定→缺PASS仍阻断
        from singlepack import zip_single
        g={'ok':True,'total':71,'passed':71,'items':[{'id':i,'status':'PASS'} for i in range(1,72)]}
        work=self.base/'work_req';(work/'stage/single').mkdir(parents=True);(work/'stage/single/a.txt').write_text('fixture')
        zip_single(work,{'store_short':'测试店','date8':'20261109'})
        (work/'delivery_policy.json').write_text(json.dumps({'external_delivery_disabled':True,'franchisee_sent':False,'requires_suwa_approval':True,'xichang_review_requested_by_suwa':{'requested':True,'suwa_message_id':'t999u'}}))
        target=self.base/'published_req'
        with self.assertRaisesRegex(RuntimeError,'缺西厂有效PASS'):publish(work,target,{},g)
        self.assertFalse(target.exists())
        work2=self.base/'work_noreq';(work2/'stage/single').mkdir(parents=True);(work2/'stage/single/a.txt').write_text('fixture')
        zip_single(work2,{'store_short':'测试店','date8':'20261109'})
        (work2/'delivery_policy.json').write_text(json.dumps({'external_delivery_disabled':True,'franchisee_sent':False,'requires_suwa_approval':True,'xichang_review_requested_by_suwa':{'requested':False}}))
        target2=self.base/'published_noreq';publish(work2,target2,{'store_short':'测试店','score_history_path':str(self.base/'h.json')},g)
        self.assertTrue((target2/'stage/single/a.txt').is_file());self.assertFalse((target2/'xichang_review.json').exists())

    def test_xichang_identity_and_changed_files_require_resubmission(self):
        from gates_wa08 import xichang_review,review_files,XICHANG_REVIEWER_ID
        work=self.base/'reviewed';(work/'stage/internal').mkdir(parents=True)
        f=work/'stage/internal/sample.txt';f.write_text('review fixture only')
        report={'status':'PASS','reviewer_id':'wrong','files':review_files(work)}
        p=work/'xichang_review.json';p.write_text(json.dumps(report))
        self.assertFalse(xichang_review(work)[0])
        report['reviewer_id']=XICHANG_REVIEWER_ID;p.write_text(json.dumps(report))
        self.assertTrue(xichang_review(work)[0])
        f.write_text('changed after review');self.assertFalse(xichang_review(work)[0])

    def test_seventy_pass_waits_in_staging_only_when_suwa_requested_review(self):
        cfg={'out':str(self.base/'published'),'raw':str(self.base/'raw'),'store_short':'test','xichang_review_requested_by_suwa':{'requested':True,'suwa_message_id':'t999u'}}
        def worker(cmd,**kw):
            cf=Path(cmd[cmd.index('--config')+1]);w=Path(json.loads(cf.read_text())['out'])
            (w/'stage/internal').mkdir(parents=True)
            (w/'stage/internal/review.pdf').write_bytes(b'fixture for reviewer')
            (w/'fixture.zip').write_bytes(b'fixture for reviewer')
            return subprocess.CompletedProcess(cmd,0)
        final={'ok':False,'passed':70,'total':71,'items':[{'id':i,'status':'PASS' if i<=70 else 'FAIL'} for i in range(1,72)]}
        with patch('prepare_wa08_local.prepare',return_value={}),patch('run_wa07_store.audit',side_effect=[{'ok':True},final]),patch('run_wa07_store.subprocess.run',side_effect=worker):
            self.assertEqual(run_transaction(cfg,'unused'),3)
        self.assertFalse(Path(cfg['out']).exists())
        pending=next(self.base.glob('.wa08_pending_*'))
        self.assertTrue((pending/'STAGING_NOT_DELIVERABLE.txt').exists())
        self.assertTrue((pending/'stage/internal/review.pdf').exists())
        self.assertTrue((pending/'xichang_review_manifest.json').exists())
        self.assertFalse((pending/'xichang_review.json').exists())

    def test_valid_review_and_all_71_pass_can_publish_local_fixture(self):
        from gates_wa08 import review_files,XICHANG_REVIEWER_ID
        import zipfile
        work=self.base/'fixture';work.mkdir()
        d=work/'stage/single';d.mkdir(parents=True);(d/'sample.txt').write_text('unit test fixture only')
        from singlepack import zip_single
        zip_single(work,{'store_short':'测试店','date8':'20261107'})
        (work/'xichang_review.json').write_text(json.dumps({'status':'PASS','reviewer_id':XICHANG_REVIEWER_ID,'files':review_files(work)}))
        gate={'ok':True,'passed':71,'total':71,'items':[{'id':i,'status':'PASS'} for i in range(1,72)]}
        target=self.base/'published';publish(work,target,{},gate)
        self.assertTrue((target/'xichang_review.json').is_file())
        self.assertEqual((target/'stage/single/sample.txt').read_text(),'unit test fixture only')

if __name__=='__main__':unittest.main(verbosity=2)
