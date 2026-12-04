# Download the original DINOv3 backbone

The original BRS uses Meta's DINOv3 ViT-L/16 pretrained on LVD-1689M. Anyone
who wants the original backbone can download it from the official model
repository using their own Hugging Face account.

1. Sign in to [the official DINOv3 model page](https://huggingface.co/facebook/dinov3-vitl16-pretrain-lvd1689m)
   and complete the access form after reviewing the model terms.
2. When access is available, open the
   [exact revision used by BRS](https://huggingface.co/facebook/dinov3-vitl16-pretrain-lvd1689m/tree/ea8dc2863c51be0a264bab82070e3e8836b02d51).
3. Download model.safetensors, config.json and preprocessor_config.json from that
   revision. Allow about 1.21 GB for the weights. Keep the files together.

## BRS classifier and label order

The repository includes the [trained classifier checkpoint](birds524_maldives/experiments/dinov3/runs/experiment_01/candidates/augmented_mlp/best.pt),
the [634-label mapping](birds524_maldives/experiments/dinov3/runs/experiment_01/classes.json)
and the associated experiment configuration. A Git clone includes these files
at the paths used by the app. Keep the class order unchanged.

The backbone extracts image features and the classifier predicts the species.
The repository also includes the [SSDLite detector weights](brs/models/ssdlite320_mobilenet_v3_large_coco-a79551df.pth). The original app needs the local DINOv3 backbone export. BRS checks the hashes of its local backbone export against the
included manifest. Keep the supplied export and manifest together when
transferring a working installation. See [the restoration guide](brs/FULL_SYSTEM_BACKUP.md).
