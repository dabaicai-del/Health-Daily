"""片段级时序模型：帧级 CNN 主干 + 时序头（GRU / 注意力池化）。

## 为什么是这两种头

单帧分类器把每帧当独立样本，丢掉了"前后发生了什么"。要判「进食十秒 vs 路过食盆」
「抓挠 vs 舔毛」，必须让模型看到一段序列。两种头代表两个成本档：

- **GRU**：576 → 128 隐状态，能捕捉顺序与重复周期。参数 ~9 万，小数据上容易过拟合。
- **注意力池化**：只学"哪些帧更值得看"，参数不到 1000。小数据下更稳，但没有顺序建模。

两个都实现、都测，是为了让「时序到底有没有用」变成一个可比较的实验，而不是选型信仰。

## 主干为什么冻结

训练集只有 59 段（PRS 三分类），解冻主干必然过拟合（`behavior-resolution-and-crop`
文档里 large/320 那组就是这么掉的）。冻结后特征可以**预计算一次**，之后只训几百个头的
参数，几十秒跑完，也让"改头不改干"的对照实验变得廉价。
"""

from __future__ import annotations

from pathlib import Path

import torch
from torch import nn

#: 主干输出维度（mobilenet_v3_small 的 avgpool 之后）
BACKBONE_DIM = {"mobilenet_v3_small": 576, "mobilenet_v3_large": 960}


def build_backbone(arch: str = "mobilenet_v3_small", pretrained: bool = True) -> nn.Module:
    """取主干并把分类头换成 None，输出 (N, dim) 特征。"""
    from torchvision import models

    weights = "DEFAULT" if pretrained else None
    if arch == "mobilenet_v3_small":
        net = models.mobilenet_v3_small(weights=weights)
    elif arch == "mobilenet_v3_large":
        net = models.mobilenet_v3_large(weights=weights)
    else:
        raise ValueError(f"不支持的主干：{arch}")
    return nn.Sequential(net.features, net.avgpool, nn.Flatten())


class GruHead(nn.Module):
    """顺序头。取最后一步隐状态 —— 片段的结尾通常最能说明"做了什么"。"""

    def __init__(self, dim: int, classes: int, hidden: int = 128, dropout: float = 0.4) -> None:
        super().__init__()
        self.dropout = nn.Dropout(dropout)
        self.gru = nn.GRU(dim, hidden, batch_first=True)
        self.fc = nn.Linear(hidden, classes)

    def forward(self, features: torch.Tensor) -> torch.Tensor:  # (B,T,dim)
        output, _ = self.gru(self.dropout(features))
        return self.fc(self.dropout(output[:, -1]))


class AttentionHead(nn.Module):
    """注意力池化头：学每帧的权重，加权求和后分类。参数极少，小数据友好。"""

    def __init__(self, dim: int, classes: int, dropout: float = 0.2) -> None:
        super().__init__()
        self.dropout = nn.Dropout(dropout)
        self.score = nn.Linear(dim, 1)
        self.fc = nn.Linear(dim, classes)

    def forward(self, features: torch.Tensor) -> torch.Tensor:  # (B,T,dim)
        features = self.dropout(features)
        weights = torch.softmax(self.score(features).squeeze(-1), dim=1)   # (B,T)
        pooled = torch.bmm(weights.unsqueeze(1), features).squeeze(1)       # (B,dim)
        return self.fc(pooled)


class SequenceClassifier(nn.Module):
    """主干 + 时序头。输入 (B,T,C,H,W)，输出 (B,classes) logits。"""

    def __init__(self, backbone: nn.Module, head: nn.Module, classes: list[str]) -> None:
        super().__init__()
        self.backbone = backbone
        self.head = head
        self.classes = list(classes)

    def forward(self, frames: torch.Tensor) -> torch.Tensor:
        batch, steps, channels, height, width = frames.shape
        flat = frames.reshape(batch * steps, channels, height, width)
        features = self.backbone(flat).reshape(batch, steps, -1)
        return self.head(features)


def make_head(kind: str, dim: int, classes: int, hidden: int = 128, dropout: float = 0.4) -> nn.Module:
    if kind == "gru":
        return GruHead(dim, classes, hidden=hidden, dropout=dropout)
    if kind == "attn":
        return AttentionHead(dim, classes, dropout=dropout)
    raise ValueError(f"未知的时序头：{kind}")


def freeze(module: nn.Module) -> None:
    for parameter in module.parameters():
        parameter.requires_grad = False
    module.eval()


def save_bundle(path: Path, model: SequenceClassifier, *, arch: str, head_kind: str,
                classes: list[str], size: int, mean, std, frames: int,
                validation: dict | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "sequence": True,
        "architecture": f"{arch}_{head_kind}",
        "backbone": arch,
        "head_kind": head_kind,
        "classes": list(classes),
        "input_size": size,
        "mean": list(mean),
        "std": list(std),
        "frames_per_clip": frames,
        "state_dict": model.state_dict(),
        "validation": validation or {},
    }
    torch.save(payload, path)


def load_bundle(path: Path, device: str = "cpu") -> tuple[SequenceClassifier, dict]:
    """重建模型。主干权重从包里读，不重新下载 —— 评测机可能没有外网。"""
    bundle = torch.load(Path(path), map_location=device, weights_only=True)
    arch = bundle["backbone"]
    head_kind = bundle["head_kind"]
    classes = bundle["classes"]
    dim = BACKBONE_DIM[arch]
    backbone = build_backbone(arch, pretrained=False)
    # dropout 只影响训练，推理时恒等，所以这里给默认值即可
    head = make_head(head_kind, dim, len(classes))
    model = SequenceClassifier(backbone, head, classes)
    model.load_state_dict(bundle["state_dict"])
    model.eval()
    model.to(device)
    return model, bundle


def transform_for(bundle: dict):
    from torchvision import transforms

    size = int(bundle.get("input_size", 224))
    return transforms.Compose([
        transforms.Resize((size, size)),
        transforms.ToTensor(),
        transforms.Normalize(bundle.get("mean", [0.485, 0.456, 0.406]),
                             bundle.get("std", [0.229, 0.224, 0.225])),
    ])


def predict_probs(model: SequenceClassifier, bundle: dict, images: list[Path], device: str = "cpu") -> torch.Tensor:
    """一段片段 → 概率张量 (1, C)。

    注意它是**一行**，不是每帧一行：时序模型已经在内部把多帧聚合成一次判定。
    调用方统一按 (N, C) 处理，单帧模型给 (T, C)、时序模型给 (1, C)，聚合函数对两者都成立。
    """
    import warnings

    from PIL import Image

    expected = int(bundle.get("frames_per_clip", 0) or 0)
    if expected and len(images) != expected:
        # 帧数与训练口径不一致时静默降级最危险：数字会掉，但没人知道为什么。
        warnings.warn(
            f"帧数与训练口径不一致：模型 {expected} 帧，本次 {len(images)} 帧。"
            "结果仍可跑，但不应与同口径的数字并列汇报。",
            RuntimeWarning,
            stacklevel=2,
        )
    transform = transform_for(bundle)
    tensors = [transform(Image.open(image).convert("RGB")) for image in images]
    batch = torch.stack(tensors).unsqueeze(0).to(device)
    with torch.no_grad():
        logits = model(batch)
    return torch.softmax(logits, dim=1)
