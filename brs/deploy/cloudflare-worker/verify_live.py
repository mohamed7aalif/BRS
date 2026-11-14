"""Check the deployed Worker against the real BRS app without training."""
import argparse, http.cookiejar, io, json, time, urllib.request, urllib.error
from pathlib import Path
from datetime import datetime, timezone
from PIL import Image

parser=argparse.ArgumentParser()
parser.add_argument('url')
args=parser.parse_args()
base=args.url.rstrip('/')
if not base.startswith('https://') or not base.endswith('.workers.dev'):
    parser.error('Use the deployed HTTPS workers.dev origin without a path')
root=Path(__file__).resolve().parents[3]
out=root/'output/cloudflare-worker-deployment'
out.mkdir(parents=True,exist_ok=True)
op=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
csrf=''; checks=[]
def call(path,data=None,method=None,headers=None,expect=200):
    h={'User-Agent':'BRS-developer-verification/1.0'}
    if data is not None:
        h.update({'Origin':base,'X-CSRF-Token':csrf,'Content-Type':'application/json'})
    h.update(headers or {})
    req=urllib.request.Request(base+path,data=data,method=method,headers=h)
    start=time.perf_counter()
    try:
        with op.open(req,timeout=180) as r:code=r.status;body=r.read();rh=dict(r.headers)
    except urllib.error.HTTPError as e:
        code=e.code;body=e.read();rh=dict(e.headers)
    elapsed=time.perf_counter()-start
    try:decoded=json.loads(body)
    except (ValueError,UnicodeDecodeError):decoded=None
    checks.append(dict(path=path.split('?')[0],method=method or ('POST' if data is not None else 'GET'),
        http=code,expected=expect,passed=code==expect,seconds=elapsed))
    print(checks[-1],flush=True)
    return decoded,body,rh

_,home,_=call('/')
session,_,headers=call('/api/session');csrf=session['csrf']
catalogue,_,_=call('/api/species');assert catalogue['total']==634
call('/static/faruma.ttf')
buffer=io.BytesIO();Image.new('RGB',(320,240),'white').save(buffer,format='PNG')
blank,_,_=call('/api/upload',buffer.getvalue(),headers={'Content-Type':'image/png'})
assert not blank['boxes']
photo=root/'test/Kentish-Plover-2.webp'
upload,_,_=call('/api/upload',photo.read_bytes(),headers={'Content-Type':'image/webp'})
assert upload['boxes']
q=upload['boxes'][0]['box'];dx=(q[2]-q[0])*.08;dy=(q[3]-q[1])*.08
crop=[max(0,q[0]-dx),max(0,q[1]-dy),min(1,q[2]+dx),min(1,q[3]+dy)]
prediction,_,_=call('/api/recognize',json.dumps({'token':upload['token'],'box':crop}).encode())
assert prediction.get('predictions')
call('/api/upload',b'',headers={'Content-Type':'image/png'},expect=400)
call('/api/upload',b'x',headers={'Content-Type':'image/png','Origin':'https://unrelated.invalid'},expect=403)
call('/api/upload',b'x',headers={'Content-Type':'image/png','X-CSRF-Token':''},expect=403)
call('/api/login',b'{}',expect=403)
call('/api/species/0',b'{}',method='PUT',expect=403)
call('/api/export-species',expect=403)
call('/api/image/'+upload['token'],method='DELETE',data=b'{}')
call('/api/image/'+upload['token'],expect=404)
assert all(c['passed'] for c in checks)
payload=dict(url=base,verified_utc=datetime.now(timezone.utc).isoformat(),checks=checks,
    catalogue_total=catalogue['total'],blank_upload_no_bird=not blank['boxes'],
    actual_photo=photo.name,prediction_status=prediction['status'],
    top_suggestion=dict(label=prediction['predictions'][0]['class_label'],confidence=prediction['predictions'][0]['confidence']),
    csrf_cookie_roundtrip=True,weights_changed=False,all_passed=True)
(out/'LIVE_VERIFICATION.json').write_text(json.dumps(payload,indent=2),encoding='utf-8')
print('All live checks passed; saved',out/'LIVE_VERIFICATION.json',flush=True)
