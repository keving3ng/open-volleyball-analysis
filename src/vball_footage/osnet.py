"""OSNet-AIN x1.0: a person re-identification network (inference only).

Ported from Torchreid (https://github.com/KaiyangZhou/deep-person-reid, torchreid/models/osnet_ain.py),
trimmed to the x1.0 network without its training classifier. Layer names match the original so its
weights load unchanged. Reference: Zhou et al., Learning Generalisable Omni-Scale Representations for
Person Re-Identification, TPAMI 2021.

Original code: MIT License, Copyright (c) 2018 Kaiyang Zhou.

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and
associated documentation files (the "Software"), to deal in the Software without restriction, including
without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the
following conditions: The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software. THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY
KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A
PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY
CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF
OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.

Imported only by reid.py, which loads it lazily: torch is an optional extra.
"""

import torch
from torch import nn
from torch.nn import functional

CHANNELS = (64, 256, 384, 512)
FEATURE_DIM = 512
GATE_REDUCTION = 16
BOTTLENECK_REDUCTION = 4
STREAMS = 4  # receptive-field scales mixed in each block


class ConvLayer(nn.Module):
    """7x7 stem convolution + instance norm + relu."""

    def __init__(self, in_channels: int, out_channels: int) -> None:
        super().__init__()
        self.conv = nn.Conv2d(in_channels, out_channels, 7, stride=2, padding=3, bias=False)
        self.bn = nn.InstanceNorm2d(out_channels, affine=True)
        self.relu = nn.ReLU()

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.relu(self.bn(self.conv(x)))


class Conv1x1(nn.Module):
    """1x1 convolution + batch norm + relu."""

    def __init__(self, in_channels: int, out_channels: int) -> None:
        super().__init__()
        self.conv = nn.Conv2d(in_channels, out_channels, 1, bias=False)
        self.bn = nn.BatchNorm2d(out_channels)
        self.relu = nn.ReLU()

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.relu(self.bn(self.conv(x)))


class Conv1x1Linear(nn.Module):
    """1x1 convolution, optionally + batch norm, no relu."""

    def __init__(self, in_channels: int, out_channels: int, with_norm: bool) -> None:
        super().__init__()
        self.conv = nn.Conv2d(in_channels, out_channels, 1, bias=False)
        self.bn = nn.BatchNorm2d(out_channels) if with_norm else None

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        x = self.conv(x)
        return x if self.bn is None else self.bn(x)


class LightConv3x3(nn.Module):
    """1x1 linear convolution then a depthwise 3x3 + batch norm + relu."""

    def __init__(self, in_channels: int, out_channels: int) -> None:
        super().__init__()
        self.conv1 = nn.Conv2d(in_channels, out_channels, 1, bias=False)
        self.conv2 = nn.Conv2d(out_channels, out_channels, 3, padding=1, bias=False, groups=out_channels)
        self.bn = nn.BatchNorm2d(out_channels)
        self.relu = nn.ReLU()

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.relu(self.bn(self.conv2(self.conv1(x))))


class LightConvStream(nn.Module):
    def __init__(self, channels: int, depth: int) -> None:
        super().__init__()
        self.layers = nn.Sequential(*[LightConv3x3(channels, channels) for _ in range(depth)])

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.layers(x)


class ChannelGate(nn.Module):
    """Per-channel weights from the input itself (squeeze and excitation)."""

    def __init__(self, channels: int) -> None:
        super().__init__()
        self.global_avgpool = nn.AdaptiveAvgPool2d(1)
        self.fc1 = nn.Conv2d(channels, channels // GATE_REDUCTION, 1, bias=True)
        self.relu = nn.ReLU()
        self.fc2 = nn.Conv2d(channels // GATE_REDUCTION, channels, 1, bias=True)
        self.gate_activation = nn.Sigmoid()

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        gates = self.gate_activation(self.fc2(self.relu(self.fc1(self.global_avgpool(x)))))
        return x * gates


class OSBlock(nn.Module):
    """Omni-scale block: several receptive-field streams, gated and summed, plus a residual.
    `instance_norm` adds instance normalisation inside the residual (the AIN variant's OSBlockINin)."""

    def __init__(self, in_channels: int, out_channels: int, instance_norm: bool) -> None:
        super().__init__()
        mid = out_channels // BOTTLENECK_REDUCTION
        self.conv1 = Conv1x1(in_channels, mid)
        self.conv2 = nn.ModuleList([LightConvStream(mid, depth) for depth in range(1, STREAMS + 1)])
        self.gate = ChannelGate(mid)
        self.conv3 = Conv1x1Linear(mid, out_channels, with_norm=not instance_norm)
        self.downsample = Conv1x1Linear(in_channels, out_channels, with_norm=True) if in_channels != out_channels else None
        self.IN = nn.InstanceNorm2d(out_channels, affine=True) if instance_norm else None  # noqa: N815 - weight name

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        middle = self.conv1(x)
        mixed = sum(self.gate(stream(middle)) for stream in self.conv2)
        out = self.conv3(mixed)
        if self.IN is not None:
            out = self.IN(out)
        identity = x if self.downsample is None else self.downsample(x)
        return functional.relu(out + identity)


def _stage(in_channels: int, out_channels: int, instance_norms: tuple[bool, bool]) -> nn.Sequential:
    first, second = instance_norms
    return nn.Sequential(OSBlock(in_channels, out_channels, first), OSBlock(out_channels, out_channels, second))


class OSNetAIN(nn.Module):
    """Maps a 256x128 person crop (ImageNet-normalised RGB) to a 512-number appearance vector."""

    def __init__(self) -> None:
        super().__init__()
        c0, c1, c2, c3 = CHANNELS
        self.conv1 = ConvLayer(3, c0)
        self.maxpool = nn.MaxPool2d(3, stride=2, padding=1)
        self.conv2 = _stage(c0, c1, (True, True))
        self.pool2 = nn.Sequential(Conv1x1(c1, c1), nn.AvgPool2d(2, stride=2))
        self.conv3 = _stage(c1, c2, (False, True))
        self.pool3 = nn.Sequential(Conv1x1(c2, c2), nn.AvgPool2d(2, stride=2))
        self.conv4 = _stage(c2, c3, (True, False))
        self.conv5 = Conv1x1(c3, c3)
        self.global_avgpool = nn.AdaptiveAvgPool2d(1)
        self.fc = nn.Sequential(nn.Linear(c3, FEATURE_DIM), nn.BatchNorm1d(FEATURE_DIM), nn.ReLU())

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        x = self.maxpool(self.conv1(x))
        x = self.pool2(self.conv2(x))
        x = self.pool3(self.conv3(x))
        x = self.conv5(self.conv4(x))
        return self.fc(self.global_avgpool(x).flatten(1))
