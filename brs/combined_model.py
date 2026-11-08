"""Load the selected DINOv3 species classifier and its exact image preprocessing."""
import hashlib
import json
from pathlib import Path

from PIL import Image, ImageOps
import torch
from torch import nn
from torchvision import transforms

PROJECT = Path(__file__).resolve().parent.parent
RUN = PROJECT / 'birds524_maldives/experiments/dinov3/runs/experiment_01'
PRETRAINED = PROJECT / 'combined_birds/experiments/dinov3/runs/experiment_01'


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def verify(path, expected):
    with path.open('rb') as stream:
        if hashlib.file_digest(stream, 'sha256').hexdigest() != expected:
            raise RuntimeError(f'Unexpected file checksum: {path}')


def classes():
    return read(RUN / 'classes.json')


class SelectedDINO(nn.Module):
    def __init__(self):
        super().__init__()
        try:
            from transformers import AutoModel
        except ImportError as exc:
            raise RuntimeError("Launch the app with the DINOv3 experiment's Python environment.") from exc

        selected = read(RUN / 'SELECTED.json')
        if (selected['candidate'], selected['kind'], selected['algorithm']) != ('augmented_mlp', 'frozen', 'mlp'):
            raise RuntimeError('The deployment expects the reviewed augmented MLP checkpoint.')
        self.config = read(RUN / 'config.json')
        self.classes = classes()
        if self.classes != self.config['classes']:
            raise RuntimeError('The DINOv3 class mapping differs from the experiment configuration.')
        verify(RUN / 'config.json', selected['config_sha256'])
        verify(PRETRAINED / 'PRETRAINED.json', self.config['pretrained_manifest_sha256'])
        meta = read(PRETRAINED / 'PRETRAINED.json')
        for name, digest in meta['files_sha256'].items():
            verify(PRETRAINED / 'backbone' / name, digest)
        candidate = RUN / 'candidates' / selected['candidate']
        verify(candidate / 'recipe.json', selected['recipe_sha256'])
        verify(candidate / 'best.pt', selected['checkpoint_sha256'])

        self.backbone = AutoModel.from_pretrained(
            PRETRAINED / 'backbone', local_files_only=True, use_safetensors=True,
            attn_implementation='sdpa',
        )
        self.head = nn.Module()
        dimension = meta['descriptor_dimension']
        self.head.register_buffer('mean', torch.zeros(dimension))
        self.head.register_buffer('scale', torch.ones(dimension))
        self.head.layers = nn.Sequential(nn.Linear(dimension, 512), nn.GELU(), nn.Dropout(.4),
                                         nn.Linear(512, len(self.classes)))
        state = torch.load(candidate / 'best.pt', map_location='cpu', weights_only=True)
        self.head.load_state_dict(state['state_dict'])
        self.normalize = transforms.Compose([
            transforms.ToTensor(), transforms.Normalize(self.config['image_mean'], self.config['image_std']),
        ])

    def preprocess(self, image):
        size = self.config['image_size']
        frame = ImageOps.contain(ImageOps.exif_transpose(image).convert('RGB'), (size, size), Image.Resampling.BICUBIC)
        canvas = Image.new('RGB', (size, size), (124, 116, 104))
        canvas.paste(frame, ((size - frame.width) // 2, (size - frame.height) // 2))
        return self.normalize(canvas)

    def forward(self, images):
        device = images.device.type
        with torch.autocast(device, dtype=torch.bfloat16, enabled=device == 'cuda' and torch.cuda.is_bf16_supported()):
            tokens = self.backbone(pixel_values=images).last_hidden_state
        start = 1 + self.backbone.config.num_register_tokens
        features = torch.cat((tokens[:, 0].float(), tokens[:, start:].float().mean(dim=1)), dim=1)
        features = features.half().float()
        return self.head.layers((features - self.head.mean) / self.head.scale)
