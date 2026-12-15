'use strict';

// The existing UI calls this adapter. Photos and model computations stay on this device.
const browserBRS = (() => {
  const cache = new Map();
  const load = (name, create) => {
    if (!cache.has(name)) cache.set(name, create().catch(error => {
      cache.delete(name);
      throw error;
    }));
    return cache.get(name);
  };
  const json = async url => {
    const response = await fetch(url);
    if (!response.ok) throw new Error('Could not load ' + url);
    return response.json();
  };
  async function readModel() {
    const parts = await json('./parts/manifest.json');
    const model = new Uint8Array(parts.reduce((sum, part) => sum + part.size, 0));
    let offset = 0;
    for (const part of parts) {
      const response = await fetch('./parts/' + part.name);
      if (!response.ok) throw new Error('Model download interrupted. Please retry.');
      const bytes = model.subarray(offset, offset + part.size);
      const reader = response.body.getReader();
      let received = 0;
      while (true) {
        const {done, value} = await reader.read();
        if (done) break;
        bytes.set(value, received);
        received += value.length;
      }
      const digest = await crypto.subtle.digest('SHA-256', bytes);
      const hash = Array.from(new Uint8Array(digest), b => b.toString(16).padStart(2,'0')).join('');
      if (received !== part.size || hash !== part.sha256) {
        throw new Error('Model verification failed. Refresh the page and try again.');
      }

      offset += part.size;
    }
    return model;
  }
  const session = name => load(name, async () => {
    ort.env.wasm.numThreads = globalThis.crossOriginIsolated ? Math.min(4,navigator.hardwareConcurrency || 1) : 1;
    ort.env.wasm.proxy = false;
    const gpu = name === 'dino' && navigator.gpu;
    const url = name === 'dino' ? await readModel() : '../models/ssdlite.onnx';
    if (gpu) {
      try {
        if (!ort.env.webgpu.adapter) {
          const adapter = await navigator.gpu.requestAdapter({powerPreference: 'high-performance'});
          if (adapter) ort.env.webgpu.adapter = adapter;
        }
        return await ort.InferenceSession.create(url, {executionProviders:['webgpu']});
      } catch (error) {
        console.warn('WebGPU unavailable, switching to CPU', error);
      }
    }
    return ort.InferenceSession.create(url,{executionProviders:['wasm']});
  });
  const catalogue = () => load('catalogue', () => json('./catalogue.json'));
  const config = () => load('config', () => json('./classifier.json'));
  let photo = null;

  function canvas(width,height) {
    const target = document.createElement('canvas');
    target.width = width;
    target.height = height;
    return target;
  }

  function tensor(image,size,mean=null,std=null) {
    const square = canvas(size,size);
    const ctx = square.getContext('2d');
    ctx.imageSmoothingQuality = 'high';
    const ratio = Math.min(size/image.width,size/image.height);
    const w = mean ? Math.min(size,Math.round(image.width*ratio)) : size;
    const h = mean ? Math.min(size,Math.round(image.height*ratio)) : size;
    ctx.fillStyle = mean ? 'rgb(124,116,104)' : '#000';
    ctx.fillRect(0,0,size,size);
    ctx.drawImage(image,Math.floor((size-w)/2),Math.floor((size-h)/2),w,h);
    const {data} = ctx.getImageData(0,0,size,size);
    const area = size*size;
    const pixels = new Float32Array(area*3);
    for(let channel=0;channel<3;channel++){
      for(let i=0;i<area;i++){
        const value=data[i*4+channel]/255;
        pixels[channel*area+i]=mean?(value-mean[channel])/std[channel]:value;
      }
    }
    return new ort.Tensor('float32',pixels,[1,3,size,size]);
  }

  async function detect(image,threshold) {
    const detector=await session('ssdlite');
    const output=await detector.run({image:tensor(image,320)});
    const hits=[];
    for(let i=0;i<output.labels.data.length;i++){
      const score=output.scores.data[i];
      if(Number(output.labels.data[i])!==16||score<threshold)continue;
      const box=Array.from(output.boxes.data.slice(4*i,4*i+4),v=>Math.max(0,Math.min(1,v/320)));
      const [a,b,c,d]=box;
      const distance=Math.hypot((a+c)/2-.5,(b+d)/2-.5)/Math.sqrt(.5);
      hits.push({box,score,prominence:.65*Math.sqrt((c-a)*(d-b))+.35*(1-distance),
        touches_edge:a<.015||b<.015||c>.985||d>.985});
    }
    return hits.sort((a,b)=>b.prominence-a.prominence).slice(0,12);
  }

  async function upload(file) {
    const bitmap=await createImageBitmap(file);
    let image;
    try {
      if(Math.min(bitmap.width,bitmap.height)<48||bitmap.width*bitmap.height>24000000)
        throw new Error('Choose a photo at least 48 pixels on each side and no larger than 24 megapixels.');
      const scale=Math.min(1,1800/Math.max(bitmap.width,bitmap.height));
      image=canvas(Math.round(bitmap.width*scale),Math.round(bitmap.height*scale));
      image.getContext('2d').drawImage(bitmap,0,0,image.width,image.height);
    } finally { bitmap.close(); }
    const boxes=await detect(image,.35);
    const blob=await new Promise(resolve=>image.toBlob(resolve,'image/jpeg',.95));
    if(!blob)throw new Error('The photo could not be prepared.');
    if(photo)URL.revokeObjectURL(photo.url);
    const url=URL.createObjectURL(blob);
    photo={image,url};
    return {token:'local',imageUrl:url,width:image.width,height:image.height,boxes,
      ambiguous:boxes.length>1&&boxes[0].prominence-boxes[1].prominence<.12,
      message:boxes.length?'Check the highlighted bird, then confirm.':'No automatic crop found. Draw a crop around one clear bird.'};
  }

  async function recognize(box) {
    if(!photo)throw new Error('Choose a photo first.');
    if(!Array.isArray(box)||box.length!==4||box.some(v=>!Number.isFinite(v)||v<0||v>1))
      throw new Error('Choose a valid crop.');
    const image=photo.image;
    const [a,b,c,d]=box;
    const x=Math.floor(a*image.width), y=Math.floor(b*image.height);
    const w=Math.floor(c*image.width)-x, h=Math.floor(d*image.height)-y;
    if(Math.min(w,h)<24)throw new Error('Draw a larger crop.');
    const crop=canvas(w,h);
    crop.getContext('2d').drawImage(image,x,y,w,h,0,0,w,h);
    const hits=await detect(crop,.25);
    const reject=(status,message)=>({status,message,predictions:[]});
    if(!hits.length)return reject('no_bird','A bird could not be confirmed in this selection. Try a clearer crop or another photo.');
    const [l,t,r,bottom]=hits[0].box;
    if(Math.min((r-l)*w,(bottom-t)*h)<32)return reject('too_small','Try a closer photo of the bird.');
    if(hits.length>1&&hits[0].prominence-hits[1].prominence<.12)
      return reject('multiple_birds','Crop around one bird and try again.');
    return classify(crop);
  }
  async function classify(crop) {
    const [settings,model,records]=await Promise.all([config(),session('dino'),catalogue()]);
    const output=await model.run({image:tensor(crop,settings.image_size,settings.image_mean,settings.image_std)});
    const logits=Array.from(output.logits.data);
    if(logits.length!==records.length)throw new Error('The model and catalogue do not match.');
    const maximum=Math.max(...logits);
    const weights=logits.map(value=>Math.exp(value-maximum));
    const total=weights.reduce((sum,value)=>sum+value,0);
    const predictions=weights.map((value,id)=>({id,confidence:value/total,species:records[id]}))
      .sort((a,b)=>b.confidence-a.confidence).slice(0,3);
    const uncertain=predictions[0].confidence<.70||predictions[0].confidence-predictions[1].confidence<.15;
    return {status:uncertain?'uncertain':'identified',predictions,
      message:uncertain?'Unable to identify reliably. These are possible matches.':''};
  }

  async function sightings(record,country) {
    const key=record.gbif_col_key||record.gbif_taxon_key;
    if(!key||record.scientific_status!=='verified'||record.identity_scope==='domestic_breed'||record.gbif_status==='taxon_match_review')return {points:[],message:'Mapped sightings are unavailable for this identity.'};
    const rank=record.identity_scope==='subspecies'?'SUBSPECIES':'SPECIES';
    const name=record.gbif_query_name||record.scientific_name;
    const checklist='7ddf754f-d193-4cc9-b351-99906754a03b';
    const query=new URLSearchParams({class:'Aves',strict:'true'});
    let valid;
    if(record.gbif_col_key){
      query.set('scientificName',name);
      query.set('checklistKey',checklist);
      const match=await load('taxon:'+key,()=>json('https://api.gbif.org/v2/species/match?'+query));
      valid=match.diagnostics?.matchType==='EXACT'&&!match.synonym&&match.usage?.key===key&&
        match.usage?.canonicalName===name&&match.usage?.rank===rank&&match.usage?.status==='ACCEPTED'&&
        match.classification?.some(item=>item.rank==='CLASS'&&item.name==='Aves');
    }else{
      query.set('name',name);
      const match=await load('taxon:'+key,()=>json('https://api.gbif.org/v1/species/match?'+query));
      valid=match.matchType==='EXACT'&&match.class==='Aves'&&match.rank===rank&&
        !match.acceptedUsageKey&&String(match.usageKey)===String(key);
    }
    if(!valid)return {points:[],message:'GBIF could not verify the reviewed identity for this map.'};
    const params=new URLSearchParams({taxonKey:key,hasCoordinate:'true',hasGeospatialIssue:'false',occurrenceStatus:'PRESENT',limit:'100'});
    if(record.gbif_col_key)params.set('checklistKey',checklist);
    if(country==='MV')params.set('country','MV');
    const data=await load('map:'+key+':'+country,()=>json('https://api.gbif.org/v1/occurrence/search?'+params));
    const points=data.results.filter(r=>Number.isFinite(r.decimalLatitude)&&Number.isFinite(r.decimalLongitude))
      .map(r=>({lat:r.decimalLatitude,lon:r.decimalLongitude,country:r.country,year:r.year,key:r.key,license:r.license,attribution:r.datasetName||'GBIF'}));
    return {points,total_records:data.count,retrieved_at:new Date().toISOString(),
      source_url:'https://www.gbif.org/occurrence/search?'+params,message:points.length?'Recorded sightings.':'No mapped records available from GBIF.'};
  }

  return async (url,options={})=>{
    const route=new URL(url,location.origin);
    const path=route.pathname;
    if(path==='/api/session')return {owner:false};
    if(path.startsWith('/api/image/')&&options.method==='DELETE'){
      if(photo)URL.revokeObjectURL(photo.url);
      photo=null;
      return {};
    }
    if(path==='/api/upload')return upload(options.body);
    if(path==='/api/recognize')return recognize(JSON.parse(options.body).box);
    const records=await catalogue();
    if(path==='/api/species'){
      const q=(route.searchParams.get('q')||'').trim().toLowerCase();
      const rows=route.searchParams.get('region')==='MV'?records.filter(r=>r.maldives_evidence_status==='recorded'):records;
      return {records:rows.filter(r=>[r.english_name,r.scientific_name,r.dhivehi_name,r.dhivehi_latin].some(v=>String(v||'').toLowerCase().includes(q))),total:rows.length};
    }
    const match=path.match(/^\/api\/species\/(\d+)(\/sightings)?$/);
    if(match&&records[Number(match[1])]){
      const record=records[Number(match[1])];
      return match[2]?sightings(record,route.searchParams.get('country')):record;
    }
    throw new Error('This action is unavailable in the browser edition.');
  };
})();





