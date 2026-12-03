'use strict';
const $ = id => document.getElementById(id);
const state = {csrf:'', owner:false, upload:null, selection:null, manual:false, activeBox:0, busy:false, catalogue:[], detail:null, map:null};
function node(tag, attributes={}, ...children) {
  const result=document.createElement(tag);
  for (const [key,value] of Object.entries(attributes)) {
    if (key.startsWith('on')) result.addEventListener(key.slice(2),value);
    else if (key==='class') result.className=value;
    else if (value!==null && value!==undefined) result.setAttribute(key,value);
  }
  for (const child of children.flat()) if(child!==null && child!==undefined) result.append(child instanceof Node ? child : document.createTextNode(String(child)));
  return result;
}
function icon(name) {
  const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
  svg.setAttribute('class','icon');svg.setAttribute('aria-hidden','true');svg.setAttribute('focusable','false');
  const use=document.createElementNS('http://www.w3.org/2000/svg','use');
  use.setAttribute('href','/static/icons.svg#'+name);svg.append(use);return svg;
}
function guidePhoto(record, detailed=false) {
  const frame=node(detailed?'figure':'div',{class:detailed?'guide-photo-detail':'guide-photo'});
  if(record.photo){
    const image=node('img',{src:detailed?record.photo.url:(record.photo.thumb_url||record.photo.url),alt:detailed?record.english_name+' — reference photograph':'',loading:'lazy',decoding:'async',width:record.photo.width||640,height:record.photo.height||480});
    if(record.photo.width)image.style.maxWidth=record.photo.width+'px';
    image.addEventListener('error',()=>frame.replaceChildren(icon('image'),node('span',{},'Photo unavailable')),{once:true});
    frame.append(detailed?node('a',{class:'guide-photo-open',href:record.photo.url,target:'_blank',rel:'noopener noreferrer','aria-label':'Open larger photo of '+record.english_name},image):image);
    if(detailed)frame.append(node('figcaption',{},'Reference photo · '+record.photo.credit+' · ',safeLink(record.photo.license,record.photo.license_url),' · ',safeLink('Photo source',record.photo.source_url),record.photo.credits_url?node('span',{},' · ',node('a',{href:'/static/guide-photos/hd/PHOTO_CREDITS.html#photo-'+String(record.id).padStart(3,'0'),target:'_blank',rel:'noopener noreferrer'},'Photo credits')):null));
  }else frame.append(icon('image'),node('span',{},'Photo not available'));
  return frame;
}
function safeLink(title,url) {
  try {if(new URL(url).protocol==='https:') return node('a',{href:url,target:'_blank',rel:'noopener noreferrer'},title); } catch (_) {}
  return node('span',{},title);
}
async function api(url, options={}, retried=false) {
  const headers={...(options.headers||{})};
  if(options.method && options.method!=='GET') headers['X-CSRF-Token']=state.csrf;
  const response=await fetch(url,{...options,headers,credentials:'same-origin'});
  const data=await response.json().catch(()=>({error:'Unexpected server response. Please try again.'}));
  if(response.status===403 && !retried && String(data.error||'').startsWith('Session expired')) {
    await refreshSession();
    return api(url,options,true);
  }
  if(!response.ok) throw new Error(data.error||'The request could not be completed.');
  return data;
}
const jsonRequest=(url,method,data)=>api(url,{method,headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
function status(message, type='') {
  $('upload-status').hidden=!message;
  $('upload-status').textContent=message;
  $('upload-status').className='status '+type;
}
function busy(value,message='') {
  state.busy=value;
  $('identify-button').disabled=value||!state.selection;
  $('photo-input').disabled=value;
  $('new-photo').disabled=value;
  $('clear-photo').disabled=value;
  $('manual-crop').disabled=value;
  $('reset-selection').disabled=value||!state.upload?.boxes.length;
  $('reset-selection').title=state.upload?.boxes.length?'Restore the automatically suggested bird crop':'No automatic crop available. Use Draw a crop instead.';
  if(message)status(message,value?'busy':'');
}
function step(name) {
  for(const s of ['upload','select','result']) $('step-'+s).classList.toggle('current',s===name);
}
function route() {
  const page=['identify','guide','about'].includes(location.hash.slice(1))?location.hash.slice(1):'identify';
  for(const id of ['identify','guide','about']) $('page-'+id).hidden=id!==page;
  document.querySelectorAll('[data-page]').forEach(a=>a.classList.toggle('active',a.dataset.page===page));
  if(page==='guide') loadCatalogue();
}
async function refreshSession() {
  const data=await api('/api/session');state.csrf=data.csrf;state.owner=data.owner;
  $('creator-button').textContent=data.owner?'Creator notebook':'Creator sign in';
  $('export-button').hidden=!data.owner;$('logout-button').hidden=!data.owner;
}
function padBox(box, amount=.08) {
  const [a,b,c,d]=box, dx=(c-a)*amount,dy=(d-b)*amount;
  return [Math.max(0,a-dx),Math.max(0,b-dy),Math.min(1,c+dx),Math.min(1,d+dy)];
}
function chooseBird(index) {
  if(state.busy)return;
  state.activeBox=index;state.manual=false;
  state.selection=padBox(state.upload.boxes[index].box);
  $('selection-canvas').classList.remove('cropping');
  const edge=state.upload.boxes[index].touches_edge;
  $('selection-message').textContent=(edge?'This bird touches an image edge and may be cut off. ':'')+'Check the highlighted bird, then confirm. You can select another bird or draw a crop.';
  updateSelection();
}
function updateSelection() {
  const box=state.selection;
  $('identify-button').disabled=!box||state.busy;
  if(box) ['left','top','right','bottom'].forEach((key,index)=>$('crop-'+key).value=Math.round(box[index]*100));
  document.querySelectorAll('#bird-choices button').forEach((button,index)=>button.classList.toggle('selected',!state.manual&&index===state.activeBox));
  draw();
}
function draw() {
  const canvas=$('selection-canvas'),ctx=canvas.getContext('2d');
  const w=canvas.width,h=canvas.height;ctx.clearRect(0,0,w,h);
  if(!state.upload)return;
  const scale=w/600;
  state.upload.boxes.forEach((item,index)=>{
    const [x1,y1,x2,y2]=item.box;
    ctx.strokeStyle='rgba(255,255,255,.75)';ctx.lineWidth=1.5*scale;
    ctx.setLineDash([5*scale,5*scale]);ctx.strokeRect(x1*w,y1*h,(x2-x1)*w,(y2-y1)*h);ctx.setLineDash([]);
    ctx.fillStyle='rgba(20,60,45,.85)';ctx.fillRect(x1*w,Math.max(0,y1*h-24*scale),57*scale,24*scale);
    ctx.fillStyle='white';ctx.font=`${12*scale}px Segoe UI`;ctx.fillText('Bird '+(index+1),x1*w+7*scale,Math.max(16*scale,y1*h-8*scale));
  });
  if(state.selection){
    const [a,b,c,d]=state.selection;
    ctx.fillStyle='rgba(10,35,20,.28)';ctx.beginPath();ctx.rect(0,0,w,h);ctx.rect(c*w,b*h,-(c-a)*w,(d-b)*h);ctx.fill('evenodd');
    ctx.strokeStyle='#d9ee9e';ctx.lineWidth=3*scale;ctx.strokeRect(a*w,b*h,(c-a)*w,(d-b)*h);
    for(const [x,y] of [[a,b],[c,b],[a,d],[c,d]]){ctx.fillStyle='#d9ee9e';ctx.fillRect(x*w-4*scale,y*h-4*scale,8*scale,8*scale);}
  }
}
async function clearPhoto() {
  if(state.busy)return;
  if(state.upload) await api('/api/image/'+state.upload.token,{method:'DELETE'}).catch(()=>{});
  state.upload=null;state.selection=null;state.manual=false;
  $('photo-input').value='';$('photo-work').hidden=true;$('drop-zone').hidden=false;
  $('result-empty').hidden=false;$('result-content').hidden=true;$('result-content').replaceChildren();
  status('');step('upload');
}
async function upload(file) {
  if(!file||state.busy)return;
  if(!['image/jpeg','image/png','image/webp'].includes(file.type)){status('Choose a JPEG, PNG, or WebP photo. HEIC photos need to be exported as JPEG first.','error');return;}
  if(file.size>12*1024*1024){status('Use a photo smaller than 12 MB.','error');return;}
  await clearPhoto();busy(true,'Looking for birds… The first request also loads the models.');
  try {
    const data=await api('/api/upload',{method:'POST',headers:{'Content-Type':file.type},body:file});
    state.upload=data;
    $('uploaded-image').onload=()=>{const c=$('selection-canvas');c.width=$('uploaded-image').naturalWidth;c.height=$('uploaded-image').naturalHeight;draw();};
    $('uploaded-image').src='/api/image/'+data.token;
    $('drop-zone').hidden=true;$('photo-work').hidden=false;
    $('bird-choices').replaceChildren(...data.boxes.map((box,i)=>node('button',{type:'button',onclick:()=>chooseBird(i)},'Bird '+(i+1))));
    busy(false);step('select');
    if(data.boxes.length){
      chooseBird(0);
      status(data.ambiguous?'Several birds are similarly prominent. Please choose the one you intend to identify.':data.message);
    }else{
      state.selection=null;startCrop();status(data.message);
    }
  }catch(error){busy(false);status(error.message,'error');}
}
function startCrop() {
  if(!state.upload||state.busy)return;
  state.manual=true;state.activeBox=-1;state.selection=null;
  $('selection-canvas').classList.add('cropping');
  $('selection-message').textContent='Drag a rectangle around one bird, leaving a small margin. On a phone, drag with one finger. You can also enter crop coordinates below.';
  updateSelection();
}
let dragStart=null;
function pointerPosition(event) {
  const rect=$('selection-canvas').getBoundingClientRect();
  return [Math.max(0,Math.min(1,(event.clientX-rect.left)/rect.width)),Math.max(0,Math.min(1,(event.clientY-rect.top)/rect.height))];
}
$('selection-canvas').addEventListener('pointerdown',event=>{
  if(state.busy||!state.upload)return;
  const point=pointerPosition(event);
  if(!state.manual){
    const index=state.upload.boxes.findIndex(({box:[a,b,c,d]})=>point[0]>=a&&point[0]<=c&&point[1]>=b&&point[1]<=d);
    if(index>=0)chooseBird(index);return;
  }
  dragStart=point;$('selection-canvas').setPointerCapture(event.pointerId);event.preventDefault();
});
$('selection-canvas').addEventListener('pointermove',event=>{
  if(!dragStart)return;const point=pointerPosition(event);
  state.selection=[Math.min(dragStart[0],point[0]),Math.min(dragStart[1],point[1]),Math.max(dragStart[0],point[0]),Math.max(dragStart[1],point[1])];draw();
});
function endDrag(){if(!dragStart)return;dragStart=null;const b=state.selection;if(b&&(b[2]-b[0]<.015||b[3]-b[1]<.015))state.selection=null;updateSelection();}
$('selection-canvas').addEventListener('pointerup',endDrag);$('selection-canvas').addEventListener('pointercancel',endDrag);
$('apply-coordinates').addEventListener('click',()=>{
  const b=['left','top','right','bottom'].map(key=>Number($('crop-'+key).value)/100);
  if(b.every(Number.isFinite)&&0<=b[0]&&b[0]<b[2]&&b[2]<=1&&0<=b[1]&&b[1]<b[3]&&b[3]<=1){state.manual=true;state.selection=b;updateSelection();status('Crop updated. Check the selection, then confirm.');}
  else status('Enter a valid crop: left before right, top before bottom, all between 0 and 100.','error');
});
function confidenceBlock(confidence) {
  const meter=node('div',{class:'confidence-meter'},node('div',{style:`width:${Math.max(0,Math.min(100,confidence*100))}%`}));
  return [node('div',{class:'confidence-line'},node('span',{},'MODEL CONFIDENCE'),node('strong',{},confidence>=.9995?'>99.9%':(confidence*100).toFixed(1)+'%')),meter,
    node('p',{class:'confidence-note'},'A model score, not a guarantee of accuracy. Species outside the trained list may receive incorrect confident predictions.')];
}
function nameBlock(record) {
  const names=node('div',{class:'dhivehi-names'});
  if(record.dhivehi_name)names.append(node('span',{class:'thaana',lang:'dv',dir:'rtl'},record.dhivehi_name));
  if(!record.dhivehi_name)names.append(node('span',{},'Not found'));
  return [node('h2',{},record.english_name),node('p',{class:'scientific-name'},record.scientific_name||'Scientific identity awaiting review'),
    record.review_summary?node('p',{class:'review-note'},record.review_summary):record.scientific_status!=='verified'?node('p',{class:'review-note'},'Scientific identity needs review'):null,
    node('div',{class:'dhivehi-block'},node('span',{},'DHIVEHI NAME'),names)].filter(Boolean);
}
function renderResult(data) {
  $('result-empty').hidden=true;$('result-content').hidden=false;step('result');
  const container=$('result-content');container.replaceChildren();
  if(!data.predictions.length){
    const titles={no_bird:'No bird confirmed.',too_small:'A little closer, please.',multiple_birds:'One bird at a time.'};
    container.append(node('div',{class:'result-error'},node('span',{class:'eyebrow'},'LET’S TAKE ANOTHER LOOK'),node('h2',{},titles[data.status]||'Unable to identify.'),node('p',{},data.message),node('button',{class:'button primary',onclick:startCrop},'Adjust the crop')));return;
  }
  const first=data.predictions[0],card=node('div',{class:'result-card'});
  card.append(node('span',{class:'eyebrow'},data.status==='label_only'?'BROAD TRAINING LABEL · SPECIES UNCONFIRMED':data.status==='uncertain'?'POSSIBLE MATCH · UNCERTAIN':'A POSSIBLE IDENTIFICATION'));
  if(data.status==='uncertain'||data.status==='label_only')card.append(node('div',{class:'warning-note'},data.message));
  card.append(...nameBlock(first.species),...confidenceBlock(first.confidence));
  const actions=node('div',{class:'result-actions'},node('button',{class:'button primary',onclick:()=>openSpecies(first.id)},'Species & locations',icon('arrow-up-right')),node('button',{class:'button subtle',onclick:startCrop},'Adjust crop'));
  card.append(actions);
  const alternatives=node('div',{class:'alternatives'},node('h3',{},'OTHER POSSIBLE MATCHES'));
  for(const item of data.predictions.slice(1))alternatives.append(node('button',{class:'alternative',onclick:()=>openSpecies(item.id)},node('span',{},item.species.english_name),node('span',{},(item.confidence*100).toFixed(1)+'%')));
  card.append(alternatives);container.append(card);
}
async function identify() {
  if(!state.upload||!state.selection||state.busy)return;
  busy(true,'Checking your selected bird and estimating its species…');
  try{
    const result=await jsonRequest('/api/recognize','POST',{token:state.upload.token,box:state.selection});
    renderResult(result);status(result.status==='identified'?'':result.message);busy(false);
    if(window.innerWidth<650)$('result-content').scrollIntoView({behavior:'smooth',block:'start'});
  }catch(error){busy(false);status(error.message,'error');}
}
async function loadCatalogue() {
  const requestId=++catalogueRequest;
  try{
    $('catalogue-status').textContent='Opening the field guide…';
    const maldivesOnly=$('maldives-filter').getAttribute('aria-pressed')==='true';
    const filter=maldivesOnly?'&region=MV':'';
    const data=await api('/api/species?q='+encodeURIComponent($('species-search').value)+filter);
    if(requestId!==catalogueRequest)return;
    $('catalogue-count').textContent=data.records.length+' of '+data.total+(maldivesOnly?' Maldives bird labels':' bird labels');
    $('catalogue-status').textContent=data.records.length?'':'No matching species. Try another name.';
    $('catalogue-grid').replaceChildren(...data.records.map(record=>node('button',{class:'catalogue-item',onclick:()=>openSpecies(record.id)},
      guidePhoto(record),node('small',{},String(record.id+1).padStart(3,'0')+' / FIELD GUIDE'),node('h2',{},record.english_name),node('p',{},record.scientific_name||'Scientific name awaiting review'),
      record.scientific_status!=='verified'?node('span',{class:'review-tag'},'Identity needs review'):null)));
  }catch(error){$('catalogue-status').textContent=error.message;}
}
function maldivesStatusLabel(value='') {
  const status=(value||'').trim();
  const categories=['Breeding resident','Seasonal visitor','Passage migrant','Rare visitor','Introduced','Unknown'];
  const category=categories.find(label=>label.toLowerCase()===status.toLowerCase());
  if(category)return category;
  if(/\(Introduced species\)/i.test(status))return 'Introduced';
  if(/\(Rare\/Accidental\b/i.test(status))return 'Rare visitor';
  return 'Unknown';
}

async function openSpecies(id) {
  try{
    const record=await api('/api/species/'+id);state.detail=record;
    if(state.map){state.map.remove();state.map=null;}
    const detail=$('species-detail');detail.replaceChildren();
    const header=node('div',{class:'species-detail-header'},node('p',{class:'eyebrow'},'FIELD NOTES / '+String(id+1).padStart(3,'0')),...nameBlock(record));
    detail.append(header,guidePhoto(record,true));
    if(record.identity_scope==='domestic_breed')detail.append(node('p',{class:'review-note'},'Domestic breed — scientific name identifies the parent species.'));
    if(record.identity_scope==='subspecies')detail.append(node('p',{class:'review-note'},'Subspecies — distribution refers to this subspecies, rather than the entire parent species.'));
    if(record.dhivehi_review && !/spelling (?:supplied|checked) by (?:the )?(?:BRS )?creator/i.test(record.dhivehi_review.source||'')){
      const review=record.dhivehi_review;
      detail.append(node('p',{class:'review-note'},review.url?safeLink(review.source,review.url):review.source,review.status?' · '+review.status:'',review.note?' · '+review.note:''));
    }
    detail.append(node('section',{class:'detail-section'},node('h3',{},'General distribution'),node('p',{},record.distribution||'A general range has not been confirmed for this exact identity. This is a gap in the information, not evidence that the bird has no geographic range.')));
    detail.append(node('section',{class:'detail-section'},
      node('h3',{},'Status in the Maldives'),
      node('p',{},maldivesStatusLabel(record.maldives_status)),
      node('p',{class:'review-note'},'This describes the species in the Maldives. Tracking or banding evidence is needed to determine where an individual bird came from.')));
    const mapSection=node('section',{class:'detail-section'},node('h3',{},'Recorded locations'),node('p',{},'Explore published GBIF location records. These can include historical, introduced or captive individuals; they are not a native range or the location of your photo.'));
    const checklist=record.sources?.find(source=>source.title.startsWith('Avibase Maldives checklist'));
    if(checklist && record.maldives_status?.startsWith('Listed by Avibase')){
      mapSection.append(node('p',{},'Maldives checklist evidence: ',safeLink('Avibase Maldives checklist',checklist.url)));
    }
    const location=record.maldives_location_evidence;
    if(record.maldives_location_not_found)mapSection.append(node('p',{},'Specific Maldives location: Not found'));
    if(location)mapSection.append(node('p',{},location.text+' ',safeLink(location.source,location.url)));
    const ebird=record.maldives_ebird_evidence;
    if(ebird)mapSection.append(node('p',{},ebird.text+' ',safeLink(ebird.source,ebird.url)));
    const select=node('select',{id:'map-region','aria-label':'Sightings region'},node('option',{value:'WORLD'},'Worldwide'),node('option',{value:'MV'},'Maldives'));
    select.addEventListener('change',()=>loadMap(record.id));
    const mapButton=node('button',{class:'button subtle',onclick:()=>loadMap(record.id)},'Load records');
    mapSection.append(node('div',{class:'map-controls'},select,mapButton),node('div',{id:'sightings-map',class:'map-container',hidden:true}),node('p',{id:'map-status',class:'map-status','aria-live':'polite'},'Loads location records from GBIF and map tiles from OpenStreetMap when requested.'));
    detail.append(mapSection);
    if(record.notes)detail.append(node('section',{class:'detail-section'},node('h3',{},'Review notes'),node('p',{},record.notes)));
    const sources=node('section',{class:'detail-section'},node('h3',{},'Sources & attribution'));
    const list=node('ul',{class:'source-list'});
    for(const source of record.sources||[])list.append(node('li',{},safeLink(source.title,source.url)));
    sources.append(list.children.length?list:node('p',{},'Sources have not been added for this record.'));
    if(record.updated_at)sources.append(node('p',{},'Record updated: '+new Date(record.updated_at).toLocaleDateString()));
    detail.append(sources);
    if(state.owner)detail.append(node('button',{class:'button primary full',onclick:()=>openEditor(record)},'Edit this species record'));
    if(!$('species-dialog').open)$('species-dialog').showModal();
  }catch(error){status(error.message,'error');}
}
async function loadMap(id) {
  const region=$('map-region').value;
  $('map-status').textContent='Loading recorded sightings…';
  if(state.map){state.map.remove();state.map=null;}$('sightings-map').hidden=true;
  try{
    const data=await api(`/api/species/${id}/sightings?country=${region}`);
    if(!state.detail||state.detail.id!==id||$('map-region').value!==region)return;
    const emptyMaldives=region==='MV'&&data.total_records===0;
    $('map-status').replaceChildren(document.createTextNode((emptyMaldives?'No mapped Maldives records available from GBIF.':data.message)+' '));
    if(data.source_url)$('map-status').append(safeLink('View source records',data.source_url));
    if(!data.points.length)return;
    if(!window.L){$('map-status').append(document.createTextNode(' The map library is unavailable. Use the source link to view the records.'));return;}
    $('sightings-map').hidden=false;
    state.map=L.map('sightings-map',{scrollWheelZoom:false}).setView(region==='MV'?[3.2,73]:[15,0],region==='MV'?5:2);
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:18,attribution:'&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors · Records: <a href="https://www.gbif.org">GBIF</a>'}).addTo(state.map);
    const bounds=[];
    for(const p of data.points){
      bounds.push([p.lat,p.lon]);
      const popup=node('div',{},node('strong',{},p.country||'Recorded observation'),node('p',{},'Year: '+(p.year||'Not provided')),node('p',{},p.attribution||''),safeLink('GBIF observation','https://www.gbif.org/occurrence/'+p.key));
      if(p.license)popup.append(node('br'),safeLink('Record licence',p.license));
      L.circleMarker([p.lat,p.lon],{radius:4,color:'#174f40',weight:1,fillColor:'#a6bc71',fillOpacity:.75}).addTo(state.map).bindPopup(popup);
    }
    state.map.fitBounds(bounds,{padding:[20,20],maxZoom:9});
    $('map-status').prepend(document.createTextNode(`${data.points.length} of ${data.total_records} coordinate records shown. Retrieved ${data.retrieved_at.slice(0,10)}. `));
    setTimeout(()=>state.map?.invalidateSize(),100);
  }catch(error){
    if(state.detail?.id===id&&$('map-region')?.value===region)$('map-status').textContent=error.message;
  }
}
function openEditor(record) {
  $('edit-id').value=record.id;
  for(const key of ['english_name','scientific_name','scientific_status','gbif_taxon_key','dhivehi_name','distribution','maldives_status','notes'])$('edit-'+key).value=record[key]??'';
  $('edit-sources').value=(record.sources||[]).map(s=>s.title+' | '+s.url).join('\n');
  $('edit-status').textContent='';$('species-dialog').close();$('edit-dialog').showModal();
}
$('edit-form').addEventListener('submit',async event=>{
  event.preventDefault();$('edit-status').textContent='Saving…';
  const data={};for(const key of ['english_name','scientific_name','scientific_status','dhivehi_name','distribution','maldives_status','notes'])data[key]=$('edit-'+key).value.trim();
  data.gbif_taxon_key=$('edit-gbif_taxon_key').value?Number($('edit-gbif_taxon_key').value):null;
  try{
    data.sources=$('edit-sources').value.split('\n').filter(line=>line.trim()).map(line=>{const i=line.indexOf('|');if(i<1)throw new Error('Each source needs a title, a | separator, and an HTTPS URL.');return {title:line.slice(0,i).trim(),url:line.slice(i+1).trim()};});
    const record=await jsonRequest('/api/species/'+$('edit-id').value,'PUT',data);
    $('edit-dialog').close();await openSpecies(record.id);if(location.hash==='#guide')loadCatalogue();
  }catch(error){$('edit-status').textContent=error.message;}
});
$('login-form').addEventListener('submit',async event=>{
  event.preventDefault();$('login-status').textContent='Signing in…';
  try{
    const data=await jsonRequest('/api/login','POST',{password:$('owner-password').value});
    state.csrf=data.csrf;$('owner-password').value='';$('login-dialog').close();await refreshSession();await clearPhoto();location.hash='#guide';loadCatalogue();
  }catch(error){$('login-status').textContent=error.message;}
});
$('creator-button').addEventListener('click',()=>{if(state.owner){location.hash='#guide';loadCatalogue();}else{$('login-status').textContent='';$('login-dialog').showModal();}});
$('logout-button').addEventListener('click',async()=>{try{await api('/api/logout',{method:'POST'});await refreshSession();await clearPhoto();$('species-dialog').close();}catch(error){status(error.message,'error');}});
$('export-button').addEventListener('click',()=>{window.location='/api/export-species';});
document.querySelectorAll('[data-close]').forEach(button=>button.addEventListener('click',()=>$(button.dataset.close).close()));
$('species-dialog').addEventListener('close',()=>{if(state.map){state.map.remove();state.map=null;}state.detail=null;});
$('photo-input').addEventListener('change',event=>upload(event.target.files[0]));
$('manual-crop').addEventListener('click',startCrop);$('new-photo').addEventListener('click',()=>{if(!state.busy)$('photo-input').click();});
$('clear-photo').addEventListener('click',clearPhoto);
$('reset-selection').addEventListener('click',()=>{if(state.upload?.boxes.length)chooseBird(0);else startCrop();});
$('identify-button').addEventListener('click',identify);
for(const type of ['dragenter','dragover'])$('drop-zone').addEventListener(type,event=>{event.preventDefault();$('drop-zone').classList.add('dragging');});
for(const type of ['dragleave','drop'])$('drop-zone').addEventListener(type,event=>{event.preventDefault();$('drop-zone').classList.remove('dragging');});
$('drop-zone').addEventListener('drop',event=>upload(event.dataTransfer.files[0]));
let searchTimer;
let catalogueRequest=0;
$('species-search').addEventListener('input',()=>{
  clearTimeout(searchTimer);
  searchTimer=setTimeout(loadCatalogue,200);
});
$('guide-search').addEventListener('submit',event=>{
  event.preventDefault();
  clearTimeout(searchTimer);
  loadCatalogue();
});
$('maldives-filter').addEventListener('click',event=>{
  const button=event.currentTarget;
  const enabled=button.getAttribute('aria-pressed')==='true';
  button.setAttribute('aria-pressed',String(!enabled));
  button.textContent=enabled?'Maldives birds only':'Show all birds';
  clearTimeout(searchTimer);
  loadCatalogue();
});
window.addEventListener('hashchange',route);
refreshSession().then(route).catch(error=>status('Could not connect to the server: '+error.message,'error'));
