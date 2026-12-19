"""TrackNet network from TrackNetV3 (https://github.com/qaz812345/TrackNetV3).

Copied from TrackNetV3's model.py. Copyright (c) 2024 qaz812345, MIT License; see THIRD_PARTY_NOTICES.md.
Only the TrackNet heatmap network is included; the trajectory inpainting network is not used here.
"""

import torch
from torch import nn


class Conv2DBlock(nn.Module):
    """Conv2D + BatchNorm + ReLU."""

    def __init__(self, in_dim: int, out_dim: int) -> None:
        super().__init__()
        self.conv = nn.Conv2d(in_dim, out_dim, kernel_size=3, padding="same", bias=False)
        self.bn = nn.BatchNorm2d(out_dim)
        self.relu = nn.ReLU()

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.relu(self.bn(self.conv(x)))


class Double2DConv(nn.Module):
    def __init__(self, in_dim: int, out_dim: int) -> None:
        super().__init__()
        self.conv_1 = Conv2DBlock(in_dim, out_dim)
        self.conv_2 = Conv2DBlock(out_dim, out_dim)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.conv_2(self.conv_1(x))


class Triple2DConv(nn.Module):
    def __init__(self, in_dim: int, out_dim: int) -> None:
        super().__init__()
        self.conv_1 = Conv2DBlock(in_dim, out_dim)
        self.conv_2 = Conv2DBlock(out_dim, out_dim)
        self.conv_3 = Conv2DBlock(out_dim, out_dim)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.conv_3(self.conv_2(self.conv_1(x)))


class TrackNet(nn.Module):
    """U-Net that maps a stack of frames (plus a background frame) to one ball heatmap per frame."""

    def __init__(self, in_dim: int, out_dim: int) -> None:
        super().__init__()
        self.down_block_1 = Double2DConv(in_dim, 64)
        self.down_block_2 = Double2DConv(64, 128)
        self.down_block_3 = Triple2DConv(128, 256)
        self.bottleneck = Triple2DConv(256, 512)
        self.up_block_1 = Triple2DConv(768, 256)
        self.up_block_2 = Double2DConv(384, 128)
        self.up_block_3 = Double2DConv(192, 64)
        self.predictor = nn.Conv2d(64, out_dim, (1, 1))
        self.sigmoid = nn.Sigmoid()

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        pool = nn.MaxPool2d((2, 2), stride=(2, 2))
        upsample = nn.Upsample(scale_factor=2)
        x1 = self.down_block_1(x)
        x2 = self.down_block_2(pool(x1))
        x3 = self.down_block_3(pool(x2))
        x = self.bottleneck(pool(x3))
        x = self.up_block_1(torch.cat([upsample(x), x3], dim=1))
        x = self.up_block_2(torch.cat([upsample(x), x2], dim=1))
        x = self.up_block_3(torch.cat([upsample(x), x1], dim=1))
        return self.sigmoid(self.predictor(x))
