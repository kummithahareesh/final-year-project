"""Safe model constructors and preprocessing for the project abstract's architectures.

PyTorch and timm are optional runtime dependencies so the API can start gracefully
before ML packages or trusted checkpoints are provisioned.
"""

from __future__ import annotations

import io


def build_url_bilstm(vocab_size: int = 257, embedding_dim: int = 32, hidden_size: int = 64):
    try:
        import torch
    except ImportError as exc:
        raise RuntimeError("Install the optional ML dependencies to load the BiLSTM") from exc

    class URLBiLSTM(torch.nn.Module):
        def __init__(self):
            super().__init__()
            self.embedding = torch.nn.Embedding(vocab_size, embedding_dim, padding_idx=0)
            self.lstm = torch.nn.LSTM(
                embedding_dim, hidden_size, batch_first=True, bidirectional=True
            )
            self.dropout = torch.nn.Dropout(0.25)
            self.classifier = torch.nn.Linear(hidden_size * 2, 1)

        def forward(self, token_ids):
            embedded = self.embedding(token_ids)
            _, (hidden, _) = self.lstm(embedded)
            representation = torch.cat((hidden[-2], hidden[-1]), dim=1)
            return self.classifier(self.dropout(representation)).squeeze(1)

    return URLBiLSTM()


def encode_url(url: str, max_length: int = 256) -> list[int]:
    """Encode an untrusted URL as bounded UTF-8 byte IDs (padding ID is zero)."""
    if not 8 <= max_length <= 2048:
        raise ValueError("URL model max_length is outside the supported range")
    return [byte + 1 for byte in url.strip().encode("utf-8")[:max_length]]


def build_screenshot_densenet(num_classes: int = 2, classifier_hidden_size: int = 0):
    try:
        import timm
    except ImportError as exc:
        raise RuntimeError("Install the optional ML dependencies to load DenseNet121") from exc
    model = timm.create_model("densenet121", pretrained=False, num_classes=num_classes)
    if classifier_hidden_size:
        import torch

        if not 16 <= classifier_hidden_size <= 1024:
            raise ValueError("Screenshot classifier head size is incompatible")
        model.classifier = torch.nn.Sequential(
            torch.nn.Linear(model.num_features, classifier_hidden_size),
            torch.nn.ReLU(inplace=True),
            torch.nn.Dropout(p=0.35),
            torch.nn.Linear(classifier_hidden_size, num_classes),
        )
    return model


def build_screenshot_mobilenetv2():
    try:
        import timm
        import torch
    except ImportError as exc:
        raise RuntimeError("Install the optional ML dependencies to load MobileNetV2") from exc
    model = timm.create_model("mobilenetv2_100", pretrained=False, num_classes=2)
    model.classifier = torch.nn.Sequential(
        torch.nn.Dropout(p=0.3),
        torch.nn.Linear(model.num_features, 1),
    )
    return model


def preprocess_screenshot(image_bytes: bytes, input_size: int = 224):
    try:
        import numpy as np
        import torch
        from PIL import Image, ImageOps
    except ImportError as exc:
        raise RuntimeError("Install the optional ML dependencies to analyze screenshots") from exc
    if not 96 <= input_size <= 512:
        raise ValueError("Screenshot model input size is outside the supported range")
    with Image.open(io.BytesIO(image_bytes)) as source:
        # Preserve the full webpage viewport. Center-cropping a wide desktop
        # screenshot discards most of the URL bar/content and mismatches training.
        image = ImageOps.contain(
            source.convert("RGB"), (input_size, input_size), method=Image.Resampling.BILINEAR
        )
        canvas = Image.new("RGB", (input_size, input_size), (124, 116, 104))
        canvas.paste(image, ((input_size - image.width) // 2, (input_size - image.height) // 2))
        pixels = np.asarray(canvas, dtype=np.float32) / 255.0
    tensor = torch.from_numpy(pixels).permute(2, 0, 1)
    mean = torch.tensor([0.485, 0.456, 0.406], dtype=tensor.dtype).view(3, 1, 1)
    std = torch.tensor([0.229, 0.224, 0.225], dtype=tensor.dtype).view(3, 1, 1)
    return ((tensor - mean) / std).unsqueeze(0)


def preprocess_mobilenetv2_screenshot(image_bytes: bytes, input_size: int = 224):
    try:
        import numpy as np
        import torch
        from PIL import Image, ImageOps
    except ImportError as exc:
        raise RuntimeError("Install the optional ML dependencies to analyze screenshots") from exc
    if not 96 <= input_size <= 512:
        raise ValueError("Screenshot model input size is outside the supported range")
    with Image.open(io.BytesIO(image_bytes)) as source:
        image = ImageOps.contain(
            source.convert("RGB"), (input_size, input_size), method=Image.Resampling.BILINEAR
        )
        mean_values = (0.485, 0.456, 0.406)
        pad_color = tuple(round(value * 255) for value in mean_values)
        canvas = Image.new("RGB", (input_size, input_size), pad_color)
        canvas.paste(image, ((input_size - image.width) // 2, (input_size - image.height) // 2))
        pixels = np.asarray(canvas, dtype=np.float32) / 255.0
    tensor = torch.from_numpy(pixels).permute(2, 0, 1)
    mean = torch.tensor(mean_values, dtype=tensor.dtype).view(3, 1, 1)
    std = torch.tensor((0.229, 0.224, 0.225), dtype=tensor.dtype).view(3, 1, 1)
    return ((tensor - mean) / std).unsqueeze(0)
