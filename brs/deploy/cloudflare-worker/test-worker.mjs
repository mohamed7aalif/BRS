import assert from 'node:assert/strict';
import {forward} from './worker.mjs';
const env={UPSTREAM_ORIGIN:'https://example-brs.trycloudflare.com'};
const base='https://brs.account.workers.dev';
let calls=0;
const fake=async request=>{
  calls++;
  assert.equal(new URL(request.url).origin,env.UPSTREAM_ORIGIN);
  if(request.method==='POST') {
    assert.equal(request.headers.get('Origin'),env.UPSTREAM_ORIGIN);
    assert.equal(request.headers.get('Cookie'),'session=example');
    assert.equal(request.headers.get('X-CSRF-Token'),'example-csrf');
    assert.equal(await request.text(),'photo-bytes');
  }
  return new Response('ok',{headers:{'Set-Cookie':'session=updated; Path=/; HttpOnly; SameSite=Strict'}});
};
const good=await forward(new Request(base+'/api/upload',{method:'POST',headers:{Origin:base,'X-CSRF-Token':'example-csrf',Cookie:'session=example'},body:'photo-bytes'}),env,fake);
assert.equal(good.status,200);assert.match(good.headers.get('Set-Cookie'),/Secure/);
assert.equal(good.headers.get('Cache-Control'),'no-store');
for(const origin of ['https://evil.invalid','null',null]) {
  const headers={'X-CSRF-Token':'example-csrf'};if(origin)headers.Origin=origin;
  assert.equal((await forward(new Request(base+'/api/upload',{method:'POST',headers,body:'x'}),env,fake)).status,403);
}
assert.equal(calls,1);
assert.equal((await forward(new Request(base+'/api/upload',{method:'POST',headers:{Origin:base},body:'x'}),env,fake)).status,403);
for(const path of ['/api/login','/api/logout','/api/export-species','/api/%6cogin'])
  assert.equal((await forward(new Request(base+path),env,fake)).status,403);
assert.equal((await forward(new Request(base+'/api/species/0',{method:'PUT',body:'{}'}),env,fake)).status,403);
assert.equal((await forward(new Request(base),{UPSTREAM_ORIGIN:'http://127.0.0.1:8000'},fake)).status,503);
assert.equal((await forward(new Request(base),env,async()=>{throw Error('offline')})).status,503);
const read=await forward(new Request(base+'/api/species?q=plover'),env,async r=>{
  assert.equal(new URL(r.url).search,'?q=plover');return new Response('{}');
});assert.equal(read.status,200);
const redirect=await forward(new Request(base+'/hello'),env,async()=>new Response(null,{status:302,headers:{Location:env.UPSTREAM_ORIGIN+'/there'}}));
assert.equal(redirect.headers.get('Location'),base+'/there');
console.log('PASS: same-origin forwarding, CSRF, cookies, query strings, creator-route denial, outage handling, redirects and upstream restriction.');
