import torch
import torch.nn as nn
import torch.nn.functional as F
from PIL import Image
import numpy as np
from pathlib import Path


# =========================
# DENOISING MODEL
# =========================

class DenoiseUNet(nn.Module):
    def __init__(self):
        super().__init__()

        self.enc1 = nn.Sequential(
            nn.Conv2d(1, 32, 3, padding=1), nn.ReLU(),
            nn.Conv2d(32, 32, 3, padding=1), nn.ReLU()
        )

        self.enc2 = nn.Sequential(
            nn.Conv2d(32, 64, 3, padding=1), nn.ReLU(),
            nn.Conv2d(64, 64, 3, padding=1), nn.ReLU()
        )

        self.middle = nn.Sequential(
            nn.Conv2d(64, 128, 3, padding=1), nn.ReLU(),
            nn.Conv2d(128, 128, 3, padding=1), nn.ReLU()
        )

        self.up2 = nn.ConvTranspose2d(128, 64, 2, stride=2)

        self.dec2 = nn.Sequential(
            nn.Conv2d(128, 64, 3, padding=1), nn.ReLU(),
            nn.Conv2d(64, 64, 3, padding=1), nn.ReLU()
        )

        self.up1 = nn.ConvTranspose2d(64, 32, 2, stride=2)

        self.dec1 = nn.Sequential(
            nn.Conv2d(64, 32, 3, padding=1), nn.ReLU(),
            nn.Conv2d(32, 32, 3, padding=1), nn.ReLU()
        )

        self.output = nn.Conv2d(32, 1, 1)

    def forward(self, x):
        e1 = self.enc1(x)
        e2 = self.enc2(F.max_pool2d(e1, 2))
        m = self.middle(F.max_pool2d(e2, 2))

        d2 = self.dec2(torch.cat([self.up2(m), e2], 1))
        d1 = self.dec1(torch.cat([self.up1(d2), e1], 1))

        return self.output(d1)


# =========================
# FORGERY MODEL
# =========================

class BasicBlock(nn.Module):
    def __init__(self, inplanes, planes, stride=1, downsample=None):
        super().__init__()

        self.conv1 = nn.Conv2d(
            inplanes, planes, 3,
            stride=stride, padding=1, bias=False
        )
        self.bn1 = nn.BatchNorm2d(planes)

        self.conv2 = nn.Conv2d(
            planes, planes, 3,
            padding=1, bias=False
        )
        self.bn2 = nn.BatchNorm2d(planes)

        self.downsample = downsample

    def forward(self, x):
        identity = x

        out = F.relu(self.bn1(self.conv1(x)))
        out = self.bn2(self.conv2(out))

        if self.downsample:
            identity = self.downsample(x)

        return F.relu(out + identity)


class ForgeryResNet(nn.Module):

    def __init__(self):
        super().__init__()

        self.inplanes = 64

        self.conv1 = nn.Conv2d(
            3, 64, 7,
            stride=2,
            padding=3,
            bias=False
        )

        self.bn1 = nn.BatchNorm2d(64)

        self.layer1 = self._make_layer(64, 2, 1)
        self.layer2 = self._make_layer(128, 2, 2)
        self.layer3 = self._make_layer(256, 2, 2)
        self.layer4 = self._make_layer(512, 2, 2)

        self.avgpool = nn.AdaptiveAvgPool2d((1, 1))

        self.fc = nn.Sequential(
            nn.Dropout(0.5),
            nn.Linear(512, 2)
        )

    def _make_layer(self, planes, blocks, stride):

        downsample = None

        if stride != 1 or self.inplanes != planes:

            downsample = nn.Sequential(
                nn.Conv2d(
                    self.inplanes,
                    planes,
                    1,
                    stride=stride,
                    bias=False
                ),
                nn.BatchNorm2d(planes)
            )

        layers = [
            BasicBlock(
                self.inplanes,
                planes,
                stride,
                downsample
            )
        ]

        self.inplanes = planes

        for _ in range(1, blocks):
            layers.append(
                BasicBlock(
                    self.inplanes,
                    planes
                )
            )

        return nn.Sequential(*layers)

    def forward(self, x):

        x = F.relu(self.bn1(self.conv1(x)))
        x = F.max_pool2d(
            x, 3,
            stride=2,
            padding=1
        )

        x = self.layer1(x)
        x = self.layer2(x)
        x = self.layer3(x)
        x = self.layer4(x)

        x = self.avgpool(x)
        x = x.flatten(1)

        return self.fc(x)


# =========================
# LOAD MODELS
# =========================

DEVICE = torch.device("cuda" if torch.cuda.is_available() else "cpu")
MODEL_DIR = Path(__file__).resolve().parent / "models"


def _load_model(model_class, filename):
    """Load one checkpoint without preventing the rest of the app from starting."""
    model_path = MODEL_DIR / filename
    if not model_path.exists():
        return None, f"Missing checkpoint: {model_path.name}"
    try:
        model = model_class().to(DEVICE)
        state_dict = torch.load(model_path, map_location=DEVICE, weights_only=True)
        model.load_state_dict(state_dict, strict=True)
        model.eval()
        return model, f"Loaded on {DEVICE.type.upper()}"
    except Exception as exc:
        return None, f"Load failed: {exc}"


denoise_model, denoise_status = _load_model(
    DenoiseUNet, "terralens_denoising_model_final.pth"
)
forgery_model, forgery_status = _load_model(
    ForgeryResNet, "terralens_forgery_model_final.pth"
)


def get_model_status():
    """Return safe, user-displayable model loading status."""
    return {
        "device": DEVICE.type.upper(),
        "denoising": denoise_status,
        "forgery": forgery_status,
        "denoising_available": denoise_model is not None,
        "forgery_available": forgery_model is not None,
    }


# =========================
# DENOISE
# =========================

def denoise_image(image):

    if denoise_model is None:
        raise RuntimeError(denoise_status)

    image = image.convert("L")

    arr = np.asarray(image).astype(np.float32) / 255.0

    tensor = torch.from_numpy(arr)
    tensor = tensor.unsqueeze(0).unsqueeze(0)
    height, width = arr.shape
    pad_height = (4 - height % 4) % 4
    pad_width = (4 - width % 4) % 4
    tensor = F.pad(tensor, (0, pad_width, 0, pad_height), mode="replicate")

    tensor = tensor.to(DEVICE)

    with torch.inference_mode():
        output = denoise_model(tensor)

    output = output.squeeze().cpu().numpy()[:height, :width]

    output = np.clip(output, 0, 1)

    return Image.fromarray(
        (output * 255).astype(np.uint8)
    )


# =========================
# FORGERY PREDICTION
# =========================

def detect_forgery(image):

    if forgery_model is None:
        raise RuntimeError(forgery_status)

    image = image.convert("RGB")
    image = image.resize((224, 224))

    arr = np.asarray(image).astype(np.float32) / 255.0

    tensor = torch.from_numpy(arr)
    tensor = tensor.permute(2, 0, 1)
    tensor = tensor.unsqueeze(0)

    tensor = tensor.to(DEVICE)

    with torch.inference_mode():

        logits = forgery_model(tensor)

        probabilities = torch.softmax(
            logits,
            dim=1
        )[0]

    return {
        "logits": logits[0].tolist(),
        "class_0_probability": float(probabilities[0]),
        "class_1_probability": float(probabilities[1]),
        "risk_score": float(probabilities[1])
    }