#!/usr/bin/env python3
"""WA08 transactional entry: EVERY gate PASS or publish NOTHING.
WA08·2026-11-09：按5.18（t265u）发布不再要求西厂PASS；#71为按需送审策略项——仅 Suwa 本人明确指定送审本文件
（config.xichang_review_requested_by_suwa={"requested":true,"suwa_message_id":"..."}）时才要求真实西厂PASS；否则70项全过即出正式包交Suwa。脚本无任何外发实现。
All profiles run inside .wa08_pending_*; failed transaction removes PDFs/zips,
retains diagnostics/xlsx as non-deliverable evidence. Never overwrites an existing output dir.
"""
from pathlib import Path
import argparse,json,os,subprocess,sys,tempfile,shutil,datetime
from gates_wa08 import audit,xichang_review,review_files,xichang_policy,xichang_requested
HERE=Path(__file__).resolve().parent

def cleanup_packages(work):
    # Only our new private transaction, never delivered directories.
    work=Path(work)
    for p in work.rglob('*'):
        if p.is_file() and p.suffix.lower() in ('.zip','.pdf'):p.unlink()

def publish(work,target,cfg,gate):
    if not gate.get('ok'):raise RuntimeError('FAIL: 71项未全部PASS，不准发布')
    if gate.get('total')!=71 or gate.get('passed')!=71:raise RuntimeError('FAIL: 不接受缺项/跳过的门禁报告')
    _items=gate.get('items') or []
    if len(_items)!=71 or sorted(x.get('id',0) for x in _items)!=list(range(1,72)) or any(x.get('status')!='PASS' for x in _items):raise RuntimeError('FAIL: 逐项71条状态不全PASS，拒绝汇总数字冒充')
    work=Path(work);target=Path(target)
    reviewed,reason=xichang_policy(work)
    if not reviewed:raise RuntimeError(reason)
    if target.exists():raise RuntimeError('输出已存在，拒绝覆盖已交付文件；请用新目录')
    from wa07.scan_franchisee_wa08 import scan as scan_public
    violations=scan_public(work/"stage/single")
    if violations:raise RuntimeError("最终单包方法/条款号泄漏："+";".join(violations[:8]))
    # 单包逐字节/CRC校验，任何多包均拒绝。
    if list((work/'stage/single').rglob('*.pdf')) or list(work.glob('*.pdf')):raise RuntimeError('Suwa t244u：不得发布PDF')
    from singlepack import verify_single_zip
    verify_single_zip(work)
    # only deliver stage, review, report, final PDF/zip; drafts remain private evidence
    release=Path(tempfile.mkdtemp(prefix='.wa08_release_',dir=target.parent))
    try:
        for p in work.iterdir():
            if p.name in ('stage','review','BATCH_SUMMARY.json','delivery_policy.json','WA08_70_gate.json','WA08_71_gate.json','xichang_review.json') or p.suffix in ('.zip',):
                if p.is_dir():shutil.copytree(p,release/p.name)
                else:shutil.copy2(p,release/p.name)
        os.rename(release,target)  # same filesystem: atomic visibility only after complete copy
        # global persistent history updated only after validated publish (own box, never sending)
        hist=work/'_internal_evidence/评分历史.json'
        if hist.exists():
            dest=Path(cfg.get('score_history_path',f'/cursor/stores/store-769d212c-e669-44c1-8aa8-1b32be09a23d/knowledge/门店诊断包/{cfg["store_short"]}/评分历史.json'))
            dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(hist,dest)
    except Exception:
        if release.exists():shutil.rmtree(release)
        if target.exists():shutil.rmtree(target)
        raise

def run_transaction(cfg,cfgp,skip_prepare=False,staging_only=False):
    target=Path(cfg['out']).resolve()
    if target.exists():raise RuntimeError(f'拒绝覆盖已存在输出 {target}；必须指定新测试/新版本目录')
    target.parent.mkdir(parents=True,exist_ok=True)
    work=Path(tempfile.mkdtemp(prefix='.wa08_pending_',dir=target.parent))
    (work/'intended_target.json').write_text(json.dumps({'out':str(target)},ensure_ascii=False),encoding='utf-8')
    from wa08_rule_policy import POLICY
    c=dict(cfg,out=str(work)+'/',_review_staging_only=bool(staging_only),standing_rule_policy=POLICY);cfile=work/'transaction_config.json';cfile.write_text(json.dumps(c,ensure_ascii=False,indent=1),encoding='utf-8')
    root=Path(c['raw']);root=root.parent if root.name=='pipeline_raw' else root
    (work/'review').mkdir();(work/'delivery_policy.json').write_text(json.dumps({'external_delivery_disabled':True,'franchisee_sent':False,'requires_suwa_approval':True,'xichang_auto_send':False,'xichang_review_requested_by_suwa':cfg.get('xichang_review_requested_by_suwa') or {'requested':False,'note':'5.18：仅Suwa本人明确指定送审本文件时才送；未指定一律不送'}},ensure_ascii=False),encoding='utf-8')
    env=os.environ.copy();env['WA08_TRANSACTION']='1'
    if staging_only:env['WA08_REVIEW_STAGING']='1'
    try:
        from prepare_wa08_local import prepare
        prep=prepare(root,c);(work/'local_completion_status.json').write_text(json.dumps(prep,ensure_ascii=False,indent=1))
        initial=audit(str(root),str(work),c,phase='inputs');(work/'WA08_input_gate.json').write_text(json.dumps(initial,ensure_ascii=False,indent=1,default=str),encoding='utf-8')
        c['_input_gate_result']={'ok':initial['ok'],'passed':initial.get('passed'),'total':initial.get('total')}
        cfile.write_text(json.dumps(c,ensure_ascii=False,indent=1),encoding='utf-8')
        if staging_only:
            print(f'EXPLICIT REVIEW STAGING: inputs {initial["passed"]}/{initial["total"]}; failures remain FAIL; no publish/history/send')
        if not initial['ok'] and not staging_only:raise RuntimeError(f'输入硬门禁 {initial["passed"]}/{initial["total"]}，不构建；详见 {work}/WA08_input_gate.json')
        cmd=[sys.executable,str(HERE/'wa08_worker.py'),'--config',str(cfile)]
        if skip_prepare:cmd.append('--skip-prepare')
        _worker_start=datetime.datetime.now().astimezone().isoformat()
        r=subprocess.run(cmd,cwd=HERE,env=env)
        import hashlib
        _bound=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
        _checks={str(p.relative_to(work)):_bound(p) for p in (work/'review').glob('自检结果*.txt')}
        (work/'worker_process_result.json').write_text(json.dumps({'command':cmd,'returncode':r.returncode,'started_Asia_Shanghai':_worker_start,'finished_Asia_Shanghai':datetime.datetime.now().astimezone().isoformat(),'worker_script':str(HERE/'wa08_worker.py'),'worker_script_sha256':_bound(HERE/'wa08_worker.py'),'config_file':str(cfile),'config_sha256':_bound(cfile),'selfchecks':_checks,'script_bindings':{str(HERE/n):_bound(HERE/n) for n in (['run_wa07_store.py','wa08_worker.py','wa08_render.py','singlepack.py','gates_wa08.py','wa08_text.py','wa08_cleanup.py','nine_sheets.py']+([c['profile']] if c.get('profile') else []))}},ensure_ascii=False,indent=2),encoding='utf-8')
        if r.returncode:raise RuntimeError(f'worker/self-check exit={r.returncode}，不准继续打包或发布')
        _summary=work/'BATCH_SUMMARY.json'
        if _summary.exists():_summary.write_text(_summary.read_text(encoding='utf-8').replace(str(work),str(target)),encoding='utf-8')
        final=audit(str(root),str(work),c);(work/'WA08_70_gate.json').write_text(json.dumps(final,ensure_ascii=False,indent=1,default=str),encoding='utf-8')
        (work/'WA08_71_gate.json').write_text(json.dumps(final,ensure_ascii=False,indent=1,default=str),encoding='utf-8')
        if staging_only:
            # Explicit user-requested local review construction, NOT the strict publish path.
            # Real gates stay unchanged; no self-signed review or persistent history update.
            (work/'STAGING_NOT_DELIVERABLE.txt').write_text(f'REVIEW STAGING ONLY — {final["passed"]}/71. Not released, not delivered.\n',encoding='utf-8')
            (work/'staging_mode.json').write_text(json.dumps({'mode':'explicit_review_staging','release_gate_unchanged':True,'published':False,'external_delivery_disabled':True,'gate_passed':final['passed'],'gate_total':71},indent=2),encoding='utf-8')
            if target.exists():raise RuntimeError('Staging target already exists; refusing overwrite')
            os.rename(work,target)
            print(f'STAGING ONLY {final["passed"]}/71: {target}; never published or sent')
            return 3
        if all(x['status']=='PASS' for x in final['items'] if x['id']<=70) and not final['ok'] and xichang_requested(work):
            # 仅 Suwa 明确指定送审时才会走到这里；脚本本身不发送，送审由 Suwa 指令下人工进行。
            (work/'xichang_review_manifest.json').write_text(json.dumps({'files':review_files(work)},ensure_ascii=False,indent=2),encoding='utf-8')
            (work/'STAGING_NOT_DELIVERABLE.txt').write_text('70项自检通过；Suwa已明确指定本文件送西厂，待西厂终验。不要伪造审核PASS。修正后须重新送审。\n',encoding='utf-8')
            print(f'STAGING 待西厂终验，不交付：{work}')
            return 3
        if not final['ok']:raise RuntimeError(f'71项硬门禁 {final["passed"]}/71，拒绝发布；见 {work}/WA08_71_gate.json')
        publish(work,target,c,final)
        print(f'PASS 71/71 published {target}（交Suwa；未送西厂、无外发）')
        return 0
    except Exception as e:
        cleanup_packages(work)
        (work/'FAILED_NO_PACK.txt').write_text(str(e)+'\nFAIL — NOT A DELIVERABLE. All PDFs/zip removed.\n',encoding='utf-8')
        print(f'FAIL 不出包: {e}\n审计工作目录 {work}',file=sys.stderr)
        return 2

def resume_review(work):
    work=Path(work).resolve()
    if not (work/'STAGING_NOT_DELIVERABLE.txt').is_file():raise RuntimeError('不是待西厂终验的暂存目录（仅Suwa明确指定送审时才会产生）')
    cfg=json.loads((work/'transaction_config.json').read_text(encoding='utf-8'))
    target=Path(json.loads((work/'intended_target.json').read_text(encoding='utf-8'))['out'])
    root=Path(cfg['raw']);root=root.parent if root.name=='pipeline_raw' else root
    gate=audit(str(root),str(work),cfg)
    (work/'WA08_71_gate.json').write_text(json.dumps(gate,ensure_ascii=False,indent=1,default=str),encoding='utf-8')
    if not gate['ok']:
        print(f'STAGING 仍不可交付 {gate["passed"]}/71：{work}')
        return 3
    publish(work,target,cfg,gate)
    return 0

def main():
    p=argparse.ArgumentParser();p.add_argument('--config');p.add_argument('--review-staging',help='西厂写入真实审核结果后重跑全71项并发布暂存目录');p.add_argument('--skip-prepare',action='store_true');p.add_argument('--skip-build',action='store_true',help='已禁用：不能复用未过门禁的旧包')
    p.add_argument('--staging-only',action='store_true',help='Explicit local review construction with honest failed gates; never publish/send/update history')
    a=p.parse_args()
    if a.review_staging:raise SystemExit(resume_review(a.review_staging))
    if not a.config:p.error('--config or --review-staging required')
    if a.skip_build:raise SystemExit('禁止 --skip-build 绕过自检；请完整重跑到新目录')
    cp=Path(a.config);cp=cp if cp.is_absolute() else HERE/cp
    c=json.loads(cp.read_text(encoding='utf-8'));raise SystemExit(run_transaction(c,str(cp),a.skip_prepare,staging_only=a.staging_only))
if __name__=='__main__':main()
