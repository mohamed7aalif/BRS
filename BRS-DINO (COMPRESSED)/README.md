# BRS

[Open BRS](https://mohamed7aalif.github.io/BRS/brs/) | [User manual](USER_MANUAL.txt)

I created this version so people can identify birds with the original DINOv3
classifier while my laptop is off. Photos are processed on the visitor's device.

I exported the frozen DINOv3 encoder and trained multilayer perceptron to ONNX.
Storing large weights at half precision reduced the model from 1.22 GB to
610 MB. I split it into ten parts for GitHub. The browser verifies each part
with SHA-256 and joins them in memory. ONNX Runtime Web uses WebGPU when
available and WebAssembly as a fallback.

On 10,194 held-out photos, the browser classifier correctly identified 9,893
(97.05%). The original identified 9,889 (97.01%). This test used full images
and excluded automatic detection.

The Pages workflow publishes this folder at /BRS/brs/ and shares the field
guide assets and SSDLite detector with BRS-2. See DINOv3-LICENSE.md for
Meta's model terms and ORT-LICENSE.txt for ONNX Runtime.
