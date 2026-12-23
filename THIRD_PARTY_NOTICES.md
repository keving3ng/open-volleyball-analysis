# Third-party notices

## TrackNetV3

`src/vball_footage/tracknet_model.py` is adapted from TrackNetV3, https://github.com/qaz812345/TrackNetV3.

MIT License

Copyright (c) 2024 qaz812345

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software, pretrained model checkpoints, and associated documentation
files (the "Software"), to deal in the Software without restriction, including
without limitation the rights to use, copy, modify, merge, publish, distribute,
sublicense, and/or sell copies of the Software, and to permit persons to whom
the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

## Ball model weights

The default ball weights are the beach-volleyball fine-tune of TrackNetV3 published at
https://huggingface.co/deadfast/beach-volley-vision-models (MIT, per that page). They are not
included in this repository; download them as described in the README.

## OSNet-AIN (person re-identification)

`src/vball_footage/osnet.py` is a trimmed port of `torchreid/models/osnet_ain.py` from Torchreid,
https://github.com/KaiyangZhou/deep-person-reid, MIT License, Copyright (c) 2018 Kaiyang Zhou. The full
licence text is in that file's header.

The weights (`osnet_ain_x1_0.pt`, SHA-256 `34c24e98b6b70c8b62480f846fd0d581aa2fd1535bc0276aecf1f10430b731d1`)
are Torchreid's multi-source OSNet-AIN checkpoint as converted to a plain state dict by LibreYOLO,
https://huggingface.co/LibreYOLO/LibreReID-osnet (MIT). They are downloaded on first use, not shipped
here. The upstream checkpoints were trained on research re-identification datasets (MSMT17,
DukeMTMC-reID, CUHK03), which carry their own research-oriented terms.

## ViTPose (body poses, optional)

Joints are found with ViTPose, https://github.com/ViTAE-Transformer/ViTPose (Apache-2.0), run through Hugging Face
Transformers (Apache-2.0). The weights are https://huggingface.co/usyd-community/vitpose-base-simple (Apache-2.0, per that
page), checked by SHA-256 and downloaded only on request, not shipped here.
