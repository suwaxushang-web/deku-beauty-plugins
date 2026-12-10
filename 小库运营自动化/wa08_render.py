"""Offline local-HTML PNG renderer. Real Chrome output only; never reuse stale screenshots.
Ordinary-profile CLI hangs under this box's restore-session startup path. A fresh
incognito context avoids restoring any session without changing managed policies.
"""
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
from urllib.parse import urlsplit, unquote
import hashlib,json,os,re,signal,subprocess,tempfile,time,uuid
from PIL import Image,ImageStat

def digest(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()

def render_png(html,output,width=1280,height=1600,timeout=90,log_path=None):
    html=Path(html).resolve();output=Path(output).resolve()
    if html.suffix.lower() not in ('.html','.htm') or not html.is_file():
        raise ValueError('Renderer accepts existing local HTML only')
    body=html.read_text(encoding='utf-8')
    if re.search(r"<(?:script|iframe)\b|(?:src|href)\s*=\s*[\"']https?://|@import|url\(\s*[\"']?https?://",body,re.I):
        raise ValueError('Offline renderer refuses executable frames/scripts or network assets')
    if output.suffix.lower()!='.png' or width<100 or height<100:raise ValueError('PNG target and real viewport required')
    output.parent.mkdir(parents=True,exist_ok=True)
    tmp=output.with_name(output.stem+'.render-'+uuid.uuid4().hex+'.png')
    log_path=Path(log_path or output.parent/'local_render.jsonl')
    record={'started_Asia_Shanghai':datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(),'html':str(html),'html_sha256':digest(html),'output':str(output),'viewport':[width,height],'timeout_s':timeout,'status':'FAIL'}
    start=time.monotonic()
    try:
        with tempfile.TemporaryDirectory(prefix='wa08-local-render-') as profile:
            cmd=['google-chrome','--headless=new','--incognito','--no-sandbox','--disable-gpu','--disable-dev-shm-usage','--disable-background-networking','--disable-component-update','--disable-sync','--no-first-run','--no-default-browser-check','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE 127.0.0.1','--force-device-scale-factor=1','--user-data-dir='+profile,f'--window-size={width},{height}','--screenshot='+str(tmp),html.as_uri()]
            record['command']=cmd
            with output.with_suffix('.chrome.log').open('w') as log:
                proc=subprocess.Popen(cmd,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
                try:rc=proc.wait(timeout=timeout)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid,signal.SIGKILL);proc.wait();record['returncode']=proc.returncode
                    raise RuntimeError(f'Local Chrome render timeout after {timeout}s')
            record['returncode']=rc
            if rc:raise RuntimeError(f'Local Chrome exit={rc}')
            if not tmp.is_file():raise RuntimeError('Chrome exit 0 but no NEW PNG: refuse false success')
            with Image.open(tmp) as im:
                im.load();record['actual_size']=list(im.size);record['pixel_variance']=sum(ImageStat.Stat(im.convert('RGB')).var)
                if im.format!='PNG' or im.size!=(width,height) or record['pixel_variance']<=1:
                    raise RuntimeError(f'Invalid/blank/wrong-size Chrome image: {record}')
            os.replace(tmp,output);record['png_sha256']=digest(output);record['png_bytes']=output.stat().st_size;record['status']='PASS'
    except Exception as e:
        record['error']=str(e);raise
    finally:
        record['elapsed_s']=round(time.monotonic()-start,3)
        log_path.parent.mkdir(parents=True,exist_ok=True)
        with log_path.open('a') as f:f.write(json.dumps(record,ensure_ascii=False)+'\n')
    return record

def render_args(args,log_path=None):
    """Compatibility adapter for the existing THREE screenshot arguments, not arbitrary Chrome flags."""
    files=[x for x in args if x.startswith('file:')];shots=[x.split('=',1)[1] for x in args if x.startswith('--screenshot=')];sizes=[x.split('=',1)[1] for x in args if x.startswith('--window-size=')]
    if len(args)!=3 or len(files)!=1 or len(shots)!=1 or len(sizes)!=1:raise ValueError('Only one local HTML PNG capture is allowed; no PDF or network navigation')
    uri=urlsplit(files[0])
    if uri.scheme!='file' or uri.netloc:raise ValueError('Local file URI required')
    width,height=map(int,sizes[0].split(','))
    return render_png(unquote(uri.path),shots[0],width,height,log_path=log_path)
