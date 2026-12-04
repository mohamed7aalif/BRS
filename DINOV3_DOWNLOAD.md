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

The backbone extracts image features. Running the original BRS also requires
the trained BRS classifier, its ordered labels and associated configuration,
and the SSDLite detector. BRS checks the hashes of its local exported model
bundle. Keep the supplied export and its manifest together when transferring a
working installation. See [the restoration guide](brs/FULL_SYSTEM_BACKUP.md).
