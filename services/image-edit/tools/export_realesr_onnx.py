#!/usr/bin/env python3
"""Export realesr-general-x4v3 to ONNX, once, in a pinned build step.

This is the build step Jay's 2026-12-09 engine answers for #4491
prescribe: the service never ships a community ONNX upload. The
input is the official Real-ESRGAN release artifact, pinned here by
URL + sha256; the output is the ONNX the image-edit service bundles,
whose sha256 is pinned in image_edit/weights.py.

    python3 -m venv /tmp/export-venv
    /tmp/export-venv/bin/pip install --index-url https://download.pytorch.org/whl/cpu torch==2.16.0+cpu && /tmp/export-venv/bin/pip install onnx
    /tmp/export-venv/bin/python export_realesr_onnx.py realesr-general-x4v3.pth realesr-general-x4v3.onnx

torch is needed only here, never in the service venv. The network
definition below is SRVGGNetCompact from the Real-ESRGAN project
(BSD-3-Clause), written out so the export needs nothing but torch;
load_state_dict(strict=True) proves it matches the release weights
key for key.
"""

from __future__ import annotations

import hashlib
import sys

import torch
from torch import nn
from torch.nn import functional as F

PTH_URL = (
    "https://github.com/xinntao/Real-ESRGAN/releases/download/"
    "v0.2.5.0/realesr-general-x4v3.pth"
)
PTH_SHA256 = "8dc7edb9ac80ccdc30c3a5dca6616509367f05fbc184ad95b731f05bece96292"
PTH_SIZE = 4_885_111


class SRVGGNetCompact(nn.Module):
    """The realesr-general-x4v3 network (Real-ESRGAN, BSD-3-Clause)."""

    def __init__(self, num_in_ch=3, num_out_ch=3, num_feat=64, num_conv=32,
                 upscale=4, act_type="prelu"):
        super().__init__()
        self.upscale = upscale
        self.body = nn.ModuleList()
        self.body.append(nn.Conv2d(num_in_ch, num_feat, 3, 1, 1))
        self.body.append(nn.PReLU(num_parameters=num_feat))
        for _ in range(num_conv):
            self.body.append(nn.Conv2d(num_feat, num_feat, 3, 1, 1))
            self.body.append(nn.PReLU(num_parameters=num_feat))
        self.body.append(nn.Conv2d(num_feat, num_out_ch * upscale * upscale, 3, 1, 1))
        self.upsampler = nn.PixelShuffle(upscale)

    def forward(self, x):
        out = x
        for layer in self.body:
            out = layer(out)
        out = self.upsampler(out)
        base = F.interpolate(x, scale_factor=self.upscale, mode="nearest")
        return out + base


def main() -> None:
    pth_path, onnx_path = sys.argv[1], sys.argv[2]
    data = open(pth_path, "rb").read()
    assert len(data) == PTH_SIZE, f"{pth_path}: {len(data)} bytes, expected {PTH_SIZE}"
    digest = hashlib.sha256(data).hexdigest()
    assert digest == PTH_SHA256, f"{pth_path}: sha256 {digest}, expected {PTH_SHA256}"
    print(f"input verified: {pth_path} sha256 {digest}")

    checkpoint = torch.load(pth_path, map_location="cpu", weights_only=True)
    state = checkpoint.get("params_ema") or checkpoint["params"]
    model = SRVGGNetCompact()
    model.load_state_dict(state, strict=True)
    model.eval()

    dummy = torch.rand(1, 3, 64, 64)
    with torch.no_grad():
        reference = model(dummy)
    assert reference.shape == (1, 3, 256, 256), reference.shape

    torch.onnx.export(
        model,
        dummy,
        onnx_path,
        input_names=["input"],
        output_names=["output"],
        dynamic_axes={"input": {2: "height", 3: "width"},
                      "output": {2: "height_x4", 3: "width_x4"}},
        opset_version=17,
        dynamo=False,
    )
    out = open(onnx_path, "rb").read()
    print(f"exported: {onnx_path} {len(out)} bytes sha256 {hashlib.sha256(out).hexdigest()}")


if __name__ == "__main__":
    main()
