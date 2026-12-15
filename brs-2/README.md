# BRS-2 browser prototype

[Open BRS-2 in your browser](https://mohamed7aalif.github.io/BRS/)

BRS-2 runs recognition inside the visitor's browser. It uses the existing
634-label EfficientNet-B3 checkpoint and the original SSDLite bird detector
exported to ONNX. Both Auto Crop and manual crop are available, with a second
detector check on the selected crop. The original BRS remains in brs/.

The first use downloads about 61 MB of model files plus the ONNX Runtime Web
runtime. The prototype uses WebAssembly for compatibility. Speed depends on the
visitor's device. The 95.16% held-out result was measured on the original Python
B3 pipeline. The browser uses canvas resizing and needs its own accuracy and
phone performance evaluation.

The Field guide is built from the repository's public catalogue and reference
photos. Edit the catalogue source and redeploy to publish changes. GBIF lookups
and OpenStreetMap tiles need internet access. Photos stay within the browser.

## Publish with GitHub Pages

In the repository's Settings > Pages, choose GitHub Actions as the source.
Run Publish BRS-2 from the Actions tab if the first deployment has not started.
The published URL is shown by the deployment job. The Pages workflow builds a
static copy of the existing interface and publishes it with the two ONNX files.

To preview locally from the repository root, run:

    python brs-2/build_site.py ../brs2-preview
    python -m http.server 8080 --directory ../brs2-preview

Then open http://127.0.0.1:8080. The build reads the committed ONNX files. The
optional export_models.py script regenerates them from the original private
training workspace. Run that script from the Bird Recog Project root with
PyTorch, TorchVision, ONNX and ONNX Runtime installed. It verifies the checkpoint
hash and compares the exported outputs against PyTorch.
