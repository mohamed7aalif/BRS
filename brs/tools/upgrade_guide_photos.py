"""Find licensed, taxon-matched, high-resolution field-guide photographs.

Collects only reference illustrations. Never edits training data or checkpoints.
Cached results make interrupted collection resumable. Run from the project root.
Use --apply only after reviewing the contact sheets and collection report.
"""
import argparse
import csv
import hashlib
import html
import io
import json
import math
import re
import shutil
import threading
import time
import urllib.parse
import urllib.request
import urllib.error
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from PIL import Image, ImageOps, ImageFilter, ImageStat, ImageDraw

ROOT=Path(__file__).resolve().parents[2]
APP=ROOT/'brs'
WORK=ROOT/'output/field_guide_photo_upgrade_20261115'
UA={'User-Agent':'BRS-FieldGuide/1.0 (https://github.com/mohamed7aalif/BRS; educational reference photo collector)'}
LOCK=threading.Lock()
LAST={}
MODEL_LOCK=threading.Lock()
DETECTOR=None
DEVICE=None
BIRD=None

def plain(value):
    return html.unescape(re.sub('<[^>]+>',' ',str(value or ''))).strip()

def normal(value):
    return re.sub(r'\s+',' ',plain(value).replace('_',' ')).casefold()

def fetch(url,api=False):
    if api:
        host=urllib.parse.urlparse(url).hostname
        with LOCK:
            wait=max(0,1.05-(time.monotonic()-LAST.get(host,0)))
            if wait:time.sleep(wait)
            LAST[host]=time.monotonic()
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url,headers=UA),timeout=22) as response:
                data=response.read(20*1024*1024+1)
            if len(data)>20*1024*1024:raise ValueError('Image exceeds 20MB limit')
            return data
        except urllib.error.HTTPError as error:
            if error.code in {429,503}:
                delay=max(5,int(error.headers.get('Retry-After','10')))
                print(f'Source requests a {delay}s pause: {urllib.parse.urlparse(url).hostname}',flush=True)
                with LOCK:
                    LAST[urllib.parse.urlparse(url).hostname]=time.monotonic()+delay
                time.sleep(delay)
            elif attempt>=1:raise
            if attempt==2:raise
        except Exception:
            if attempt>=1:raise
            time.sleep(1)

def api(base,params):
    return json.loads(fetch(base+'?'+urllib.parse.urlencode(params),True))

def allowed(url):
    return bool(re.fullmatch(r'https?://creativecommons.org/(?:licenses/(?:by|by-sa)/[\d.]+|publicdomain/(?:zero|mark)/1.0)/?',url or ''))

def commons(record):
    name=record['scientific_name']
    query=record.get('_photo_query',name)
    aliases=record.get('_photo_aliases',[name])
    params=dict(action='query',format='json',generator='search',gsrsearch=f'"{query}" filetype:bitmap',
        gsrnamespace=6,gsrlimit=record.get('_search_limit',7),prop='imageinfo',iiprop='url|size|extmetadata',iiurlwidth=1600)
    data=api('https://commons.wikimedia.org/w/api.php',params)
    candidates=[]
    for page in sorted(data.get('query',{}).get('pages',{}).values(),key=lambda p:p.get('index',99)):
        info=page.get('imageinfo',[{}])[0];meta=info.get('extmetadata',{})
        get=lambda k:plain(meta.get(k,{}).get('value',''))
        licence=get('LicenseUrl')
        if licence.startswith('//'):licence='https:'+licence
        if licence.startswith('http:'):licence='https:'+licence[5:]
        if not licence and get('LicenseShortName').casefold() in {'public domain','cc0'}:
            licence='https://creativecommons.org/publicdomain/'+('zero' if get('LicenseShortName').casefold()=='cc0' else 'mark')+'/1.0/'
        if not allowed(licence):continue
        identity=normal(' '.join([page['title'],get('ImageDescription'),get('Categories')]))
        matched=next((alias for alias in aliases if normal(alias) in identity),None)
        if not matched:continue
        conflicts={'Tribonyx mortierii':['Corvus tasmanicus'],
            'Euplectes franciscanus':['Euplectes orix'],
            'Liocichla ripponi':['Liocichla phoenicea']}
        if any(normal(other) in normal(page['title']) for other in conflicts.get(name,[])):continue
        # A detector can also recognise a bird in a painting. Metadata exclusions
        # are essential: the guide requires photographs, not historical plates.
        art=normal(' '.join([page['title'],get('ImageDescription'),get('Categories'),get('Artist')]))
        if re.search(r'illustrat|\bdrawings?\b|\bpaintings?\b|engraving|lithograph|watercolou?r|iconographia|monograph|bhl\d|\bprint\b|john gould|wytsman|keulemans|joseph wolf|joseph smit|mounted specimen|taxiderm',art):continue
        description=normal(page['title']+' '+get('ImageDescription'))
        if re.search(r'\b(egg|eggs|skeleton|skull|taxidermy|specimen|stamp|illustration|drawing|map|dead|carcass|roadkill)\b',description):continue
        if min(info.get('width',0),info.get('height',0))<600 or max(info.get('width',0),info.get('height',0))<1000:continue
        candidates.append(dict(download_url=info.get('thumburl') or info['url'],original_url=info['url'],
            source_url=info['descriptionurl'],credit=get('Artist') or get('Credit') or 'Creator listed on source page',
            license=get('LicenseShortName') or 'Public domain',license_url=licence,
            source='Wikimedia Commons',title=page['title'],identity_evidence=matched+' occurs in file title/description/category'+(' (catalogue synonym/population label)' if matched!=name else ''),
            original_dimensions=[info['width'],info['height']],assessment=get('Assessments')))
    # Prefer community-assessed quality images, then search relevance.
    candidates.sort(key=lambda p:not bool(p['assessment']))
    return candidates[:record.get('_candidate_limit',4)]

def gbif(record):
    key=record.get('gbif_taxon_key')
    if not key:return []
    candidates=[]
    for licence in ['CC_BY_4_0','CC0_1_0']:
        data=api('https://api.gbif.org/v1/occurrence/search',dict(taxon_key=key,media_type='StillImage',license=licence,limit=35))
        for row in data.get('results',[]):
            if key not in {row.get('speciesKey'),row.get('taxonKey'),row.get('acceptedTaxonKey')}:continue
            for media in row.get('media',[]):
                url=media.get('identifier','');lic=media.get('license','').replace('http:','https:')
                if media.get('type')!='StillImage' or not url.startswith('https://') or not allowed(lic):continue
                if 'inaturalist' in url and '/original.' in url:download=url.replace('/original.','/large.')
                else:download=url
                candidates.append(dict(download_url=download,original_url=url,source_url=f'https://www.gbif.org/occurrence/{row["key"]}',
                    credit=media.get('creator') or media.get('rightsHolder') or 'Creator listed on source page',
                    license=('CC0' if '/zero/' in lic else ('CC BY-SA' if '/by-sa/' in lic else 'CC BY'))+' '+lic.rstrip('/').split('/')[-1],
                    license_url=lic,source='GBIF / '+media.get('publisher','occurrence media'),
                    title=record['english_name'],identity_evidence=f'GBIF taxon key {key}; occurrence {row["key"]}',
                    matched_taxon_key=key))
                if len(candidates)>=4:return candidates
        if candidates:return candidates
    return candidates

def load_detector():
    global DETECTOR,DEVICE,BIRD
    import torch
    from torchvision.models.detection import ssdlite320_mobilenet_v3_large,SSDLite320_MobileNet_V3_Large_Weights
    torch.set_num_threads(2)
    DEVICE='cuda' if torch.cuda.is_available() else 'cpu'
    DETECTOR=ssdlite320_mobilenet_v3_large(weights=None,weights_backbone=None)
    DETECTOR.load_state_dict(torch.load(APP/'models/ssdlite320_mobilenet_v3_large_coco-a79551df.pth',map_location='cpu',weights_only=True))
    DETECTOR.to(DEVICE).eval()
    BIRD=SSDLite320_MobileNet_V3_Large_Weights.DEFAULT.meta['categories'].index('bird')

def screen(candidate):
    import torch
    from torchvision.transforms.functional import to_tensor
    data=fetch(candidate['download_url'])
    with Image.open(io.BytesIO(data)) as source:
        if source.width*source.height>60_000_000:raise ValueError('Oversized source')
        image=ImageOps.exif_transpose(source).convert('RGB')
    source_size=list(image.size)
    if min(image.size)<600 or max(image.size)<1000:raise ValueError('Not sufficiently high resolution')
    preview=image.copy();preview.thumbnail((1200,1200))
    with MODEL_LOCK,torch.inference_mode():
        result=DETECTOR([to_tensor(preview).to(DEVICE)])[0]
    birds=[(float(s),b.tolist()) for s,b,c in zip(result['scores'],result['boxes'],result['labels']) if int(c)==BIRD and float(s)>=.55]
    if not birds:raise ValueError('Bird visibility not confirmed')
    def prominence(item):
        s,(x1,y1,x2,y2)=item
        return s*math.sqrt((x2-x1)*(y2-y1)/(preview.width*preview.height))
    confidence,box=max(birds,key=prominence)
    x1,y1,x2,y2=box;area=(x2-x1)*(y2-y1)/(preview.width*preview.height)
    if area<.08:raise ValueError('Bird too small in photograph')
    # A conservative context crop improves framing, without stretching the bird.
    margin=.22
    dx=(x2-x1)*margin;dy=(y2-y1)*margin
    bounds=[int(max(0,x1-dx)/preview.width*image.width),int(max(0,y1-dy)/preview.height*image.height),
        int(min(preview.width,x2+dx)/preview.width*image.width),int(min(preview.height,y2+dy)/preview.height*image.height)]
    crop=image.crop(bounds)
    if min(crop.size)<500 or max(crop.size)<800:raise ValueError('Bird crop would be too low resolution')
    gray=ImageOps.fit(crop,(320,320)).convert('L')
    sharpness=ImageStat.Stat(gray.filter(ImageFilter.FIND_EDGES)).var[0]
    if sharpness<130:raise ValueError('Insufficient visible detail')
    histogram=gray.histogram();exposure=(sum(histogram[:10])+sum(histogram[246:]))/sum(histogram)
    if exposure>.58:raise ValueError('Over/underexposed')
    # Prefer single, prominent birds with detail, avoiding clipped framing where possible.
    edge=sum([x1<3,y1<3,x2>preview.width-3,y2>preview.height-3])
    score=2*confidence+math.log1p(min(sharpness,2200))/5+math.log1p(min(min(crop.size),1600))/7-.12*edge-.15*(len(birds)-1)-exposure
    crop.thumbnail((1600,1200),Image.Resampling.LANCZOS)
    candidate.update(source_dimensions=source_size,width=crop.width,height=crop.height,
        crop_bounds=bounds,bird_confidence=confidence,bird_area_fraction=area,detail_score=sharpness,
        quality_score=score,source_sha256=hashlib.sha256(data).hexdigest(),
        modifications='Cropped with context, resized without upscaling; metadata removed.',
        rights_status='Explicit reuse licence from source media metadata',retrieved_date='2026-11-15')
    return crop,candidate

def collect(index,record):
    result_path=WORK/'results'/f'{index:03}.json'
    if result_path.exists():return json.loads(result_path.read_text(encoding='utf-8'))
    result=dict(index=index,class_label=record['class_label'],scientific_name=record['scientific_name'],english_name=record['english_name'],attempts=[])
    best=None
    exclusion_path=APP/'research/guide_photo_source_exclusions.json'
    exclusions=json.loads(exclusion_path.read_text(encoding='utf-8')) if exclusion_path.exists() else {}
    for source_function in ([gbif] if record.get('_skip_commons') else [commons,gbif]):
        try:candidates=source_function(record)
        except Exception as error:
            result['attempts'].append(dict(source=source_function.__name__,reason=type(error).__name__));continue
        for candidate in candidates:
            if candidate['source_url'] in exclusions:continue
            if candidate['source_url'] in record.get('_exclude_urls',[]):continue
            try:
                image,photo=screen(candidate)
                if best is None or photo['quality_score']>best[1]['quality_score']:best=(image,photo)
            except Exception as error:result['attempts'].append(dict(source=candidate['source'],url=candidate['source_url'],reason=str(error)[:140]))
            # Two strong candidates are enough; avoid unnecessary large downloads.
            if best and best[1]['quality_score']>4.2:break
        if best:break
    if best:
        image,photo=best
        image.save(WORK/'selected'/f'{index:03}.jpg','JPEG',quality=90,optimize=True)
        thumb=image.copy();thumb.thumbnail((480,360),Image.Resampling.LANCZOS)
        thumb.save(WORK/'thumbs'/f'{index:03}.jpg','JPEG',quality=86,optimize=True)
        photo.update(scientific_name=record['scientific_name'],url=f'/static/guide-photos/hd/{index:03}.jpg',
            thumb_url=f'/static/guide-photos/hd/thumbs/{index:03}.jpg',source_dataset=photo['source'],
            credits_url=f'/static/guide-photos/hd/PHOTO_CREDITS.html#photo-{index:03}')
        result.update(status='replacement_ready',photo=photo)
    else:result.update(status='keep_existing',reason='No candidate passed identity, licence, resolution and visibility screening.')
    result_path.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    return result

def report(results):
    summary=dict(total=len(results),replacements=sum(r['status']=='replacement_ready' for r in results),
        retained=[dict(english_name=r['english_name'],scientific_name=r['scientific_name'],reason=r.get('reason')) for r in results if r['status']!='replacement_ready'],
        note='Source identifications plus generic visibility screening; not independent expert verification. Downloaded only for the field guide, not training.')
    sizes=[r['photo'] for r in results if r['status']=='replacement_ready']
    summary['sources']={source:sum(p['source']==source for p in sizes) for source in sorted({p['source'] for p in sizes})}
    if sizes:
        summary['display_dimensions']=dict(min_short_side=min(min(p['width'],p['height']) for p in sizes),
            max_long_side=max(max(p['width'],p['height']) for p in sizes))
    (WORK/'REPORT.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
    with (WORK/'PHOTO_REVIEW.csv').open('w',encoding='utf-8-sig',newline='') as stream:
        fields=['index','english_name','scientific_name','status','source','width','height','credit','license','source_url']
        writer=csv.DictWriter(stream,fieldnames=fields,extrasaction='ignore');writer.writeheader()
        for r in sorted(results,key=lambda r:r['index']):writer.writerow(dict(r,**{k:v for k,v in r.get('photo',{}).items() if k not in r}))
    good=sorted([r for r in results if r['status']=='replacement_ready'],key=lambda r:r['index'])
    for first in range(0,len(good),60):
        batch=good[first:first+60];sheet=Image.new('RGB',(1200,math.ceil(len(batch)/8)*130),'#f7f8f1');draw=ImageDraw.Draw(sheet)
        for i,r in enumerate(batch):
            x=i%8*150;y=i//8*130
            with Image.open(WORK/'thumbs'/f'{r["index"]:03}.jpg') as im:
                im.thumbnail((145,105));sheet.paste(im,(x+(150-im.width)//2,y))
            draw.text((x+2,y+107),f'{r["index"]:03} '+r['english_name'][:20],fill='black')
        sheet.save(WORK/'contact_sheets'/f'sheet-{first//60+1:02}.jpg',quality=94)
    return summary

def apply():
    current=APP/'guide_photos.json'
    backup=WORK/'original_guide_photos.json'
    if not backup.exists():shutil.copy2(current,backup)
    manifest=json.loads(current.read_text(encoding='utf-8'))
    results=[json.loads(p.read_text(encoding='utf-8')) for p in sorted((WORK/'results').glob('*.json'))]
    for result in results:
        if result['status']!='replacement_ready':continue
        i=result['index'];photo=result['photo']
        photo['credits_url']=f'/static/guide-photos/hd/PHOTO_CREDITS.html#photo-{i:03}'
        manifest[result['class_label']]=photo
        for source,target in [(WORK/'selected'/f'{i:03}.jpg',APP/'static/guide-photos/hd'/f'{i:03}.jpg'),(WORK/'thumbs'/f'{i:03}.jpg',APP/'static/guide-photos/hd/thumbs'/f'{i:03}.jpg')]:
            target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source,target)
    current.write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    fields=['class_label','scientific_name','url','source_dataset','width','height','credit','source_url','license','license_url','rights_status','modifications']
    with (APP/'static/guide-photos/ATTRIBUTION.csv').open('w',encoding='utf-8-sig',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=fields,extrasaction='ignore');writer.writeheader();writer.writerows(dict(class_label=k,**v) for k,v in manifest.items())
    credits=['<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>BRS photo credits</title><style>body{font:16px/1.6 system-ui,sans-serif;max-width:850px;margin:32px auto;padding:0 20px;color:#173c33;background:#f7f8f1}article{padding:20px 0;border-top:1px solid #dde4d8}h2{font-size:21px}a{color:#174f40}small{display:block}</style><h1>Field-guide photo credits</h1><p>Each photograph retains its source licence. BRS crops include context and are resized without upscaling; metadata is removed. No image content is generated. Adapted CC BY-SA images are available under the same licence as their source.</p>']
    for result in sorted(results,key=lambda r:r['index']):
        if result['status']!='replacement_ready':continue
        p=result['photo'];i=result['index'];e=html.escape
        credits.append(f'<article id="photo-{i:03}"><h2>{e(result["english_name"])}</h2><p><i>{e(p["scientific_name"])}</i><br>{e(p["credit"])}</p><p><a href="{e(p["source_url"],quote=True)}">Original photo and source information</a> · <a href="{e(p["license_url"],quote=True)}">{e(p["license"])}</a> · <a href="{e(p["url"],quote=True)}">BRS adapted photograph</a></p><small>{e(p["modifications"])} Display: {p["width"]} × {p["height"]} pixels. Retrieved {e(p["retrieved_date"])}.</small></article>')
    credits.append('</html>')
    (APP/'static/guide-photos/hd/PHOTO_CREDITS.html').write_text('\n'.join(credits),encoding='utf-8')
    summary=report(results)
    (APP/'research/guide_photo_internet_upgrade.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
    print(json.dumps(summary,indent=2),flush=True)

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--apply',action='store_true');parser.add_argument('--limit',type=int);parser.add_argument('--retry-retained',action='store_true');args=parser.parse_args()
    for folder in ['results','selected','thumbs','contact_sheets']:(WORK/folder).mkdir(parents=True,exist_ok=True)
    if args.apply:return apply()
    records=json.loads((APP/'catalogue_combined634.json').read_text(encoding='utf-8'))['records']
    if args.limit:records=records[:args.limit]
    targets=list(enumerate(records))
    if args.retry_retained:
        targets=[]
        backup=WORK/'first_pass_retained';backup.mkdir(exist_ok=True)
        for index,record in enumerate(records):
            path=WORK/'results'/f'{index:03}.json'
            if not path.exists():continue
            previous=json.loads(path.read_text(encoding='utf-8'))
            if previous['status']!='keep_existing':continue
            # Use only synonyms already tied to the catalogue's resolved GBIF
            # key; older broad split-species concepts are not accepted blindly.
            alias=record.get('gbif_query_name') if record.get('gbif_taxon_key') else None
            record['_photo_aliases']=[record['scientific_name']]
            if alias and alias not in record['_photo_aliases']:record['_photo_aliases'].append(alias)
            if record['class_label']=='Gracula enganensis':record['_photo_aliases'].append('Gracula enganensis');alias='Gracula enganensis'
            record['_photo_query']=alias if alias and alias!=record['scientific_name'] else record['english_name']
            if index==597:record['_skip_commons']=True
            record['_search_limit']=20;record['_candidate_limit']=10
            record['_exclude_urls']=[a['url'] for a in previous['attempts'] if a.get('url')]
            if (backup/path.name).exists():shutil.copy2(path,backup/(path.stem+'-later.json'));path.unlink()
            else:path.rename(backup/path.name)
            targets.append((index,record))
    load_detector();results=[]
    with ThreadPoolExecutor(max_workers=3) as pool:
        futures=[pool.submit(collect,index,record) for index,record in targets]
        for future in as_completed(futures):
            result=future.result();results.append(result)
            if len(results)%10==0 or len(results)==len(targets):
                print(f'{len(results)}/{len(targets)} reviewed; {sum(r["status"]=="replacement_ready" for r in results)} replacements ready',flush=True)
    all_results=[json.loads(p.read_text(encoding='utf-8')) for p in sorted((WORK/'results').glob('*.json'))]
    print(json.dumps(report(all_results),indent=2),flush=True)

if __name__=='__main__':main()
