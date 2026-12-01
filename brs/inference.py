"""Bird localization and species inference using the selected DINOv3 classifier.
Supports legacy checkpoints. Never updates model weights.
"""
import math
import threading
from pathlib import Path

import bootstrap
import torch
from torchvision.models.detection import (SSDLite320_MobileNet_V3_Large_Weights,
                                         ssdlite320_mobilenet_v3_large)
from torchvision.transforms.functional import to_tensor

from common import image_transform, load_checkpoint
from common import read_json
from review_policy import apply_prediction_policy

HERE = Path(__file__).resolve().parent
DEFAULT_CHECKPOINT = None
DETECTOR_NAME = "ssdlite320_mobilenet_v3_large_coco-a79551df.pth"


def rank_boxes(boxes):
    """Favor prominent, central birds; this does not measure full visibility."""
    for box in boxes:
        x1, y1, x2, y2 = box["box"]
        area = (x2-x1)*(y2-y1)
        distance = math.hypot((x1+x2)/2-0.5, (y1+y2)/2-0.5) / math.sqrt(0.5)
        box["prominence"] = 0.65 * math.sqrt(area) + 0.35 * (1-distance)
        box["touches_edge"] = x1 < 0.015 or y1 < 0.015 or x2 > 0.985 or y2 > 0.985
    return sorted(boxes, key=lambda b: b["prominence"], reverse=True)


def crop_box(image, box, padding=0):
    if not isinstance(box, list) or len(box) != 4 or not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in box):
        raise ValueError("Select a valid rectangular crop.")
    x1, y1, x2, y2 = box
    if not (0 <= x1 < x2 <= 1 and 0 <= y1 < y2 <= 1):
        raise ValueError("Crop must be inside the image.")
    width, height = image.size
    if (x2-x1)*width < 24 or (y2-y1)*height < 24:
        raise ValueError("The selection is too small. Select a larger area around the bird.")
    dx, dy = (x2-x1)*padding, (y2-y1)*padding
    bounds = (int(max(0,x1-dx)*width), int(max(0,y1-dy)*height),
              int(min(1,x2+dx)*width), int(min(1,y2+dy)*height))
    return image.crop(bounds)


def analyze_crop(engine, crop):
    """Shared production/evaluation decision path with provisional thresholds."""
    detections=engine.detect(crop,threshold=0.25)
    if not detections:
        return dict(status="no_bird",message="A bird could not be confirmed in this selection. Try a clearer crop or another photo.",predictions=[])
    x1,y1,x2,y2=detections[0]["box"]
    if min((x2-x1)*crop.width,(y2-y1)*crop.height)<32:
        return dict(status="too_small",message="The bird is too small to identify reliably. Try a closer photo.",predictions=[])
    if len(detections)>1 and detections[0]["prominence"]-detections[1]["prominence"]<0.12:
        return dict(status="multiple_birds",message="More than one prominent bird remains. Crop around one bird and try again.",predictions=[])
    predictions=engine.classify(crop)
    uncertain=predictions[0]["confidence"]<0.70 or predictions[0]["confidence"]-predictions[1]["confidence"]<0.15
    return apply_prediction_policy(dict(status="uncertain" if uncertain else "identified",predictions=predictions,
                message="Unable to identify reliably. These are possible matches." if uncertain else "Suggested identification — please verify important observations.",
                caveat="Confidence is not measured accuracy. Unsupported species can receive confident incorrect predictions."))


class Recognizer:
    def __init__(self, checkpoint=DEFAULT_CHECKPOINT, cpu=False):
        self.checkpoint = Path(checkpoint) if checkpoint is not None else None
        self.catalogue_profile = "combined634" if self.checkpoint is None else "legacy525"
        self.device = torch.device("cuda" if torch.cuda.is_available() and not cpu else "cpu")
        self.lock = threading.Lock()
        self.classifier = self.detector = None

    def load_classifier(self):
        if self.classifier is None:
            if self.catalogue_profile == "combined634":
                from combined_model import SelectedDINO
                classifier = SelectedDINO()
                self.classes = classifier.classes
                self.preprocess = classifier.preprocess
            else:
                classifier, data = load_checkpoint(self.checkpoint, self.device)
                self.classes = data["classes"]
                if self.classes != read_json(bootstrap.LEGACY_PROJECT / "data/classes.json"):
                    raise RuntimeError("Checkpoint labels do not match the legacy species catalogue.")
                self.preprocess = image_transform()
            self.classifier = classifier.to(self.device).eval()

    def load(self):
        self.load_classifier()
        self.load_detector()

    def load_detector(self):
        if self.detector is None:
            weights_path = HERE / "models" / DETECTOR_NAME
            if not weights_path.exists():
                raise RuntimeError("Bird detector weights are missing. Run: python setup_app.py --download-detector")
            self.detector = ssdlite320_mobilenet_v3_large(weights=None, weights_backbone=None)
            self.detector.load_state_dict(torch.load(weights_path, map_location="cpu", weights_only=True))
            self.detector.to(self.device).eval()

    def detect(self, image, threshold=0.35):
        with self.lock, torch.inference_mode():
            self.load_detector()
            scaled = image.copy()
            scaled.thumbnail((1200, 1200))
            w, h = scaled.size
            output = self.detector([to_tensor(scaled).to(self.device)])[0]
            bird_id = SSDLite320_MobileNet_V3_Large_Weights.DEFAULT.meta["categories"].index("bird")
            found = []
            for box, label, score in zip(output["boxes"].cpu().tolist(), output["labels"].cpu().tolist(), output["scores"].cpu().tolist()):
                if label == bird_id and score >= threshold:
                    x1,y1,x2,y2 = box
                    found.append({"box": [max(0,x1/w),max(0,y1/h),min(1,x2/w),min(1,y2/h)], "score": round(score,4)})
            return rank_boxes(found)[:12]

    def classify(self, image):
        with self.lock, torch.inference_mode():
            self.load_classifier()
            logits = self.classifier(self.preprocess(image).unsqueeze(0).to(self.device))
            scores, indices = logits.softmax(1).topk(3)
            return [{"id": i, "class_label": self.classes[i], "confidence": float(s)}
                    for i,s in zip(indices[0].cpu().tolist(),scores[0].cpu().tolist())]
