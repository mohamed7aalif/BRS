"""Choose clear dataset examples for the guide without altering any source image.

Quality ranking is a screening aid, not a guarantee of correct species identity.
All labels follow the final model's existing mapping. No new training is done.
"""
import csv
import json
import math
from collections import defaultdict
from pathlib import Path
from PIL import Image, ImageOps, ImageFilter, ImageStat

ROOT=Path(__file__).resolve().parents[2]
APP=ROOT/'brs'
OUT=APP/'static/guide-photos'
SOURCE='https://huggingface.co/datasets/yashikota/birds-525-species-image-classification'

def main():
    records=json.loads((APP/'catalogue_combined634.json').read_text(encoding='utf-8'))['records']
    classes=json.loads((ROOT/'birds524_maldives/data/species_only_classes.json').read_text(encoding='utf-8'))
    assert len(classes)==len(records)==634
    candidates=defaultdict(list)
    with (ROOT/'birds524_maldives/data/species_only_manifest.csv').open(encoding='utf-8-sig',newline='') as stream:
        for row in csv.DictReader(stream):
            index=int(row['label'])
            assert row['class_name']==classes[index]
            candidates[index].append(row)
    # Additional licensed Maldives examples can provide a larger/clearer photo
    # for a species whose selected training source contains only 224px images.
    local=defaultdict(list)
    with (ROOT/'maldives_birds/collection/manifest.csv').open(encoding='utf-8-sig',newline='') as stream:
        for row in csv.DictReader(stream):
            local[row['scientific_name']].append(row)

    manifest={}
    override_path=APP/'research/guide_photo_overrides.json'
    overrides=json.loads(override_path.read_text(encoding='utf-8')) if override_path.exists() else {}
    for index,record in enumerate(records):
        options=[]
        rows=candidates[index]
        # Avoid over/underexposed examples. Balance clarity and useful resolution.
        def score(row):
            sharp=max(1,float(row['sharpness_224']))
            side=min(int(row['width']),int(row['height']))
            exposure=float(row['dark_fraction'])+float(row['bright_fraction'])
            return math.log1p(min(sharp,2000))+1.3*math.log1p(min(side,1000))-6*exposure
        for row in sorted(rows,key=score,reverse=True)[:8]:
            options.append((ROOT/'birds524_maldives/data'/row['path'],row,None))
        extras=local.get(record['scientific_name'],[])
        extras=sorted(extras,key=lambda r:min(int(r['width']),int(r['height'])),reverse=True)[:12]
        for row in extras:
            options.append((ROOT/'maldives_birds/collection'/row['path'],None,row))
        override=overrides.get(record['class_label'])
        if override:
            row=next(r for r in rows if 'birds524_maldives/data/'+r['path']==override)
            options=[(ROOT/override,row,None)]
        best=None
        for path,combined,mv in options:
            with Image.open(path) as source:
                image=ImageOps.exif_transpose(source).convert('RGB')
            small=image.copy();small.thumbnail((224,224))
            gray=small.convert('L')
            # Bounded edge detail prevents noisy backgrounds dominating selection.
            sharp=ImageStat.Stat(gray.filter(ImageFilter.FIND_EDGES)).var[0]
            histogram=gray.histogram();count=sum(histogram)
            exposure=(sum(histogram[:12])+sum(histogram[244:]))/count
            useful=min(image.size)
            value=math.log1p(min(sharp,1600))+1.3*math.log1p(min(useful,1000))-6*exposure
            if best is None or value>best[0]:best=(value,image,path,combined,mv)
        _,image,path,combined,mv=best
        original_size=list(image.size)
        image.thumbnail((1200,900),Image.Resampling.LANCZOS) # never upsample
        destination=OUT/f'{index:03}.jpg'
        image.save(destination,'JPEG',quality=95,subsampling=0,optimize=True)
        if combined and combined['source']=='maldives':
            mv=json.loads(combined['source_metadata'])
        photo=dict(scientific_name=record['scientific_name'],url=f'/static/guide-photos/{index:03}.jpg',
            width=image.width,height=image.height,source_dimensions=original_size,
            source_dataset='Maldives collection' if mv else 'Birds524 dataset',
            source_image=str(path.relative_to(ROOT)).replace('\\','/'),
            modifications='Resized only if needed; original proportions retained; metadata removed. No AI upscaling.',
            selection='Resolution, edge detail and exposure screening; illustrative dataset label.')
        if mv:
            photo.update(credit=mv.get('attribution') or f'iNaturalist observer {mv.get("observer_id", "not supplied")}',
                source_url=mv.get('observation_url') or 'https://www.inaturalist.org',
                license=mv.get('license','Source terms').upper(),
                license_url=mv.get('license_family_reference_url') or 'https://www.inaturalist.org/pages/terms',
                rights_status='Recorded collection licence; consult source for version')
        else:
            photo.update(credit='Birds524 dataset reference photograph',source_url=SOURCE,
                license='Dataset source',license_url=SOURCE,
                rights_status='Original per-photo photographer/licence not recorded; public redistribution rights not independently verified')
        manifest[record['class_label']]=photo
    (APP/'guide_photos.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    report=dict(total=634,illustrated=len(manifest),missing=[],
        dataset_sources={source:sum(p['source_dataset']==source for p in manifest.values()) for source in ['Maldives collection','Birds524 dataset']},
        min_width=min(p['width'] for p in manifest.values()),max_width=max(p['width'] for p in manifest.values()),
        note='Source quality limits retained: 224px photos are not HD. Quality ranking does not independently verify species identity. Dataset photos are used at the creator\'s request; original Birds524 per-photo redistribution rights remain unverified.')
    (APP/'research/guide_photo_coverage.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    fields=['class_label','scientific_name','url','source_dataset','source_image','width','height','credit','source_url','license','license_url','rights_status','modifications']
    with (OUT/'ATTRIBUTION.csv').open('w',encoding='utf-8-sig',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=fields,extrasaction='ignore');writer.writeheader()
        writer.writerows(dict(class_label=label,**photo) for label,photo in manifest.items())
    print(json.dumps(report,indent=2))

if __name__=='__main__':main()
