"""Photo-review safeguards, independent of checkpoint output indices and names."""
import json
from pathlib import Path

REVIEW_PATH = Path(__file__).with_name('class_review.json')
REVIEWS = json.loads(REVIEW_PATH.read_text(encoding='utf-8')) if REVIEW_PATH.exists() else {}


def decorate(record):
    """Keep creator text editable while exposing immutable dataset-review evidence."""
    if record:
        review = REVIEWS.get(record['class_label'])
        if review:
            record = dict(record, review_status=review['outcome'], review_summary=review['evidence'])
    return record


def public_label(label):
    return label != 'LOONEY BIRDS'


def apply_prediction_policy(result):
    predictions = result.get('predictions', [])
    if not predictions:
        return result
    if not public_label(predictions[0]['class_label']):
        return dict(status='unsupported', predictions=[], message='The model selected an invalid non-bird training class. No species identification can be given. Try another clear bird photo.')
    # Preserve original softmax values. Never promote a runner-up after rejection.
    result['predictions'] = [p for p in predictions if public_label(p['class_label'])]
    if predictions[0]['class_label'] in REVIEWS:
        result['status'] = 'label_only'
        result['message'] = 'Broad or mixed training class: an exact species has not been confirmed. This score measures the training label, not a verified species identity.'
    return result
