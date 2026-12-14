import torch.nn as nn
from torchvision import models, transforms

IMG_SIZE = 224
MEAN, STD = [0.485, 0.456, 0.406], [0.229, 0.224, 0.225]
CLASS_NAMES = ["legitimate", "phishing"]


def build_densenet121(pretrained: bool = True) -> nn.Module:
    w = models.DenseNet121_Weights.IMAGENET1K_V1 if pretrained else None
    m = models.densenet121(weights=w)
    m.classifier = nn.Sequential(nn.Dropout(0.4), nn.Linear(m.classifier.in_features, 1))
    return m


def freeze_backbone(m: nn.Module, freeze: bool = True):
    for p in m.features.parameters():
        p.requires_grad = not freeze


# Identical for training-eval and inference. Full page is squashed (not cropped) so
# below-the-fold content and banners are preserved.
eval_tf = transforms.Compose(
    [
        transforms.Resize((IMG_SIZE, IMG_SIZE)),
        transforms.ToTensor(),
        transforms.Normalize(MEAN, STD),
    ]
)
train_tf = transforms.Compose(
    [
        transforms.Resize((IMG_SIZE + 16, IMG_SIZE + 16)),
        transforms.RandomResizedCrop(IMG_SIZE, scale=(0.85, 1.0), ratio=(0.9, 1.1)),
        transforms.ColorJitter(0.15, 0.15, 0.1),
        transforms.ToTensor(),
        transforms.Normalize(MEAN, STD),
    ]
)  # no horizontal flip: layout matters
