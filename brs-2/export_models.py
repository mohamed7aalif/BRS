"""Export the selected BRS-2 models from the private training workspace."""
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import onnxruntime as ort
import torch
from torchvision.models.detection import ssdlite320_mobilenet_v3_large

root = Path.cwd()
experiment = root / "birds524_maldives/experiments/b3"
sys.path.insert(0, str(experiment))
from heads import make_head
from models import BirdModel, Encoder, DIM

run = experiment / "runs/experiment_01"
target = root / "output/brs-github/brs-2/models"
target.mkdir(parents=True, exist_ok=True)
config = json.loads((run / "config.json").read_text())
selection = json.loads((run / "SELECTED.json").read_text())
checkpoint = run / "candidates" / selection["candidate"] / "best.pt"
assert hashlib.file_digest(checkpoint.open("rb"), "sha256").hexdigest() == selection["checkpoint_sha256"]
model = BirdModel(Encoder(), make_head(selection["algorithm"], DIM, len(config["classes"])))
model.load_state_dict(torch.load(checkpoint, map_location="cpu", weights_only=True)["state_dict"])


class BirdDetector(torch.nn.Module):
    def __init__(self):
        super().__init__()
        self.detector = ssdlite320_mobilenet_v3_large(weights=None, weights_backbone=None)
        weights = next((root / "brs/models").glob("ssdlite320*.pth"))
        self.detector.load_state_dict(torch.load(weights, map_location="cpu", weights_only=True))

    def forward(self, image):
        result = self.detector([image[0]])[0]
        return result["boxes"], result["labels"], result["scores"]


def export(model, name, size, names):
    model.eval()
    sample = torch.rand(1, 3, size, size)
    file = target / (name + ".onnx")
    with torch.no_grad():
        expected = model(sample)
        torch.onnx.export(model, sample, str(file), input_names=["image"],
                          output_names=names, opset_version=17, dynamo=False)
    if isinstance(expected, torch.Tensor):
        expected = (expected,)
    session = ort.InferenceSession(str(file), providers=["CPUExecutionProvider"])
    for ref, actual in zip(expected, session.run(None, {"image": sample.numpy()})):
        np.testing.assert_allclose(actual, ref.numpy(), atol=0.002, rtol=0.002)
    print(name, file.stat().st_size, "parity verified", flush=True)


torch.set_num_threads(2)
export(model, "efficientnet-b3", config["image_size"], ["logits"])
export(BirdDetector(), "ssdlite", 320, ["boxes", "labels", "scores"])
(target / "classifier.json").write_text(json.dumps({key: config[key] for key in
    ("classes", "image_size", "image_mean", "image_std")}, indent=2), encoding="utf-8")
