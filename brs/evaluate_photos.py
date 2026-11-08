"""Evaluate independent photos without changing the model or tuning thresholds.

CSV columns: path,true_label,x1,y1,x2,y2. Coordinates are optional normalized
user-confirmed crops. Blank coordinates use the automatic main-bird suggestion.
Special true labels: __NON_BIRD__, __UNKNOWN_BIRD__.
"""
import argparse
import csv
import json
from collections import Counter
from datetime import datetime
from pathlib import Path

import bootstrap
from PIL import Image, ImageOps
from common import read_json
from inference import DEFAULT_CHECKPOINT, Recognizer, analyze_crop, crop_box
from review_policy import REVIEWS

HERE=Path(__file__).resolve().parent


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest',required=True,type=Path)
    parser.add_argument('--checkpoint',type=Path,default=DEFAULT_CHECKPOINT)
    parser.add_argument('--cpu',action='store_true')
    args=parser.parse_args()
    with args.manifest.open(newline='',encoding='utf-8-sig') as f:rows=list(csv.DictReader(f))
    if not rows:parser.error('The manifest is empty.')
    if args.checkpoint is None:
        from combined_model import classes as combined_classes
        classes = set(combined_classes())
    else:
        classes = set(read_json(bootstrap.LEGACY_PROJECT/'data/classes.json'))
    for row in rows:
        if row.get('true_label') not in classes|{'__NON_BIRD__','__UNKNOWN_BIRD__'}:
            parser.error('Use exact model labels, __NON_BIRD__, or __UNKNOWN_BIRD__: '+str(row.get('true_label')))
    engine=Recognizer(args.checkpoint,args.cpu)
    output=HERE/datetime.now().strftime('evaluation_%Y%m%d_%H%M%S_%f');output.mkdir()
    results=[]
    for i,row in enumerate(rows,1):
        path=Path(row['path'])
        if not path.is_absolute():path=args.manifest.resolve().parent/path
        result=dict(path=str(path),true_label=row['true_label'],predicted_label='',confidence='',status='',selection='',error='')
        try:
            with Image.open(path) as original:
                image=ImageOps.exif_transpose(original).convert('RGB');image.thumbnail((1800,1800))
            coords=[row.get(k,'').strip() for k in ['x1','y1','x2','y2']]
            if any(coords):
                if not all(coords):raise ValueError('Provide all four crop coordinates or leave all blank')
                box=list(map(float,coords));result['selection']='user_confirmed'
            else:
                boxes=engine.detect(image)
                result['selection']='automatic_unconfirmed'
                if not boxes:
                    result['status']='no_bird';results.append(result);continue
                if len(boxes)>1 and boxes[0]['prominence']-boxes[1]['prominence']<.12:
                    result['status']='selection_needed';results.append(result);continue
                a,b,c,d=boxes[0]['box'];dx=(c-a)*.08;dy=(d-b)*.08
                box=[max(0,a-dx),max(0,b-dy),min(1,c+dx),min(1,d+dy)]
            analyzed=analyze_crop(engine,crop_box(image,box))
            result['status']=analyzed['status']
            if analyzed['predictions']:
                result['predicted_label']=analyzed['predictions'][0]['class_label']
                result['confidence']=analyzed['predictions'][0]['confidence']
        except Exception as exc:result.update(status='error',error=str(exc))
        results.append(result)
        print(f"{i}/{len(rows)}: {path.name} -> {result['status']} {result['predicted_label']}",flush=True)
    with (output/'predictions.csv').open('w',newline='',encoding='utf-8') as f:
        writer=csv.DictWriter(f,fieldnames=list(results[0]));writer.writeheader();writer.writerows(results)
    known=[r for r in results if r['true_label'] in classes and r['true_label'] not in REVIEWS]
    answered=[r for r in known if r['status']=='identified']
    nonbirds=[r for r in results if r['true_label']=='__NON_BIRD__']
    unknown=[r for r in results if r['true_label']=='__UNKNOWN_BIRD__']
    ratio=lambda numerator,denominator:numerator/denominator if denominator else None
    metrics=dict(images=len(results),status_counts=dict(Counter(r['status'] for r in results)),known_species_images=len(known),
        reviewed_group_or_invalid_images=sum(r['true_label'] in REVIEWS for r in results),
        known_end_to_end_accuracy=ratio(sum(r['status']=='identified' and r['predicted_label']==r['true_label'] for r in known),len(known)),
        known_answer_coverage=ratio(len(answered),len(known)),
        known_accuracy_among_answered=ratio(sum(r['predicted_label']==r['true_label'] for r in answered),len(answered)),
        nonbird_images=len(nonbirds),nonbird_false_identification_rate=ratio(sum(r['status']=='identified' for r in nonbirds),len(nonbirds)),
        unknown_bird_images=len(unknown),unknown_bird_false_identification_rate=ratio(sum(r['status']=='identified' for r in unknown),len(unknown)),
        note='Errors, no detections, uncertain results and unresolved selections count as unsuccessful in known end-to-end accuracy. This script does not tune thresholds. Inspect wrong crops and misclassifications before changing models.')
    (output/'metrics.json').write_text(json.dumps(metrics,indent=2),encoding='utf-8')
    print('Results:',output)


if __name__=='__main__':main()
