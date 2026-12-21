"""검증된 gfx-classifier 체크포인트를 안전한 state_dict 형식으로 변환.

원본 전체-object pickle은 고정 SHA-256을 확인한 뒤 한 번만 로드한다. 생성된
모델은 ``models/``에 저장되며 git에는 포함하지 않는다.
"""

from __future__ import annotations

import hashlib
import os
import sys
import tempfile
import types
import urllib.request
from pathlib import Path

import torch
import torch.nn as nn
import torch.nn.functional as functional

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "models" / "gfx_fxnet_mono_disc_state_dict.pt"
MODEL_COMMIT = "8ec68b7e3c498d77c4095c4d5376485f88107680"
MODEL_URL = (
    "https://raw.githubusercontent.com/"
    "mcomunita/gfx_classifier_models_and_results/"
    f"{MODEL_COMMIT}/models/20201027_fxnet_mono_disc_best"
)
MODEL_SHA256 = "2dd8ead56d6dd5281b26f071132c1f945d6cdea010d4ca24ab2434ae5fb7a24b"
LABELS = [
    "808",
    "BD2",
    "BMF",
    "DPL",
    "DS1",
    "FFC",
    "MGS",
    "OD1",
    "RAT",
    "RBM",
    "SD1",
    "TS9",
    "VTB",
]


class LegacyFxNet(nn.Module):
    """원본 pickle의 ``model.models.FxNet`` 해석 전용 클래스."""

    def __init__(self, n_classes: int = 13) -> None:
        super().__init__()
        self.n_classes = n_classes
        self.conv1 = nn.Conv2d(1, 6, 5)
        self.batchNorm1 = nn.BatchNorm2d(6)
        self.conv2 = nn.Conv2d(6, 12, 5)
        self.batchNorm2 = nn.BatchNorm2d(12)
        self.fc1 = nn.Linear(12 * 29 * 18, 120)
        self.batchNorm3 = nn.BatchNorm1d(120)
        self.fc2 = nn.Linear(120, 60)
        self.batchNorm4 = nn.BatchNorm1d(60)
        self.out = nn.Linear(60, n_classes)

    def forward(self, tensor):
        tensor = functional.max_pool2d(
            functional.relu(self.batchNorm1(self.conv1(tensor))), 2
        )
        tensor = functional.max_pool2d(
            functional.relu(self.batchNorm2(self.conv2(tensor))), 2
        )
        tensor = tensor.reshape(-1, 12 * 29 * 18)
        tensor = functional.relu(self.batchNorm3(self.fc1(tensor)))
        tensor = functional.relu(self.batchNorm4(self.fc2(tensor)))
        return self.out(tensor)


def _install_legacy_module_alias() -> None:
    package = types.ModuleType("model")
    module = types.ModuleType("model.models")
    module.FxNet = LegacyFxNet
    package.models = module
    sys.modules["model"] = package
    sys.modules["model.models"] = module


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> None:
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="tonelens-gfx-") as tmp:
        source = Path(tmp) / "legacy_model"
        print(f"download: {MODEL_URL}")
        urllib.request.urlretrieve(MODEL_URL, source)
        actual = _sha256(source)
        if actual != MODEL_SHA256:
            raise RuntimeError(
                f"체크포인트 SHA-256 불일치: expected={MODEL_SHA256}, actual={actual}"
            )

        _install_legacy_module_alias()
        try:
            legacy = torch.load(source, map_location="cpu", weights_only=False)
        except TypeError:
            legacy = torch.load(source, map_location="cpu")
        if not isinstance(legacy, nn.Module):
            raise RuntimeError("원본 체크포인트가 PyTorch 모델이 아닙니다.")
        if int(getattr(legacy, "n_classes", -1)) != len(LABELS):
            raise RuntimeError("원본 체크포인트의 클래스 수가 13이 아닙니다.")

        payload = {
            "state_dict": legacy.state_dict(),
            "labels": list(LABELS),
            "source_url": MODEL_URL,
            "source_sha256": MODEL_SHA256,
            "source_revision": MODEL_COMMIT,
        }
        temp_output = OUTPUT.with_suffix(".tmp")
        torch.save(payload, temp_output)
        os.replace(temp_output, OUTPUT)
    print(f"ready: {OUTPUT}")
    print(f"sha256: {_sha256(OUTPUT)}")


if __name__ == "__main__":
    main()
