"""Inference facade for the existing FastAPI routes. Only loads artifacts whose manifest status is
'active'. Missing/incompatible models give status='unavailable' - never a made-up score."""

from __future__ import annotations
import json
import io
from pathlib import Path
from ml.models.fusion import fuse
from ml.models.url_encoding import encode_url, ENCODING_VERSION, MAX_LEN


class ModelRegistry:
    def __init__(self, root: str | Path):
        self.root = Path(root)
        self._cache = {}

    def _manifest(self, name):
        p = self.root / name / "manifest.json"
        if not p.exists():
            return None
        try:
            m = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        return m if m.get("status") == "active" else None  # candidates are NOT served

    def predict_screenshot(self, image_bytes: bytes) -> dict:
        m = self._manifest("densenet121")
        if not m:
            return dict(status="unavailable", reason="no active screenshot model")
        try:
            import torch
            from PIL import Image
            from ml.models.screenshot_densenet import build_densenet121, eval_tf

            if "densenet" not in self._cache:
                net = build_densenet121(False)
                net.load_state_dict(
                    torch.load(
                        self.root / "densenet121" / "model.pt",
                        map_location="cpu",
                        weights_only=True,
                    )
                )
                self._cache["densenet"] = net.eval()
            with Image.open(io.BytesIO(image_bytes)) as im:
                x = eval_tf(im.convert("RGB")).unsqueeze(0)
            with torch.no_grad():
                p = float(torch.sigmoid(self._cache["densenet"](x))[0])
            return dict(
                status="ok",
                probability=p,
                label=int(p >= m["threshold"]),
                model="densenet121",
                model_version=m.get("model_id", "densenet121"),
                threshold=m["threshold"],
            )
        except Exception as e:
            return dict(status="unavailable", reason=f"{type(e).__name__}")

    def predict_url(self, url: str) -> dict:
        m = self._manifest("bilstm")
        if not m:
            return dict(status="unavailable", reason="no active URL model")
        if m.get("encoding_version") != ENCODING_VERSION or int(m.get("max_len", -1)) != MAX_LEN:
            return dict(status="unavailable", reason="incompatible URL encoding version")
        try:
            import torch
            from ml.models.url_bilstm import URLBiLSTM

            if "bilstm" not in self._cache:
                net = URLBiLSTM()
                net.load_state_dict(
                    torch.load(
                        self.root / "bilstm" / "model.pt", map_location="cpu", weights_only=True
                    )
                )
                self._cache["bilstm"] = net.eval()
            x = torch.tensor([encode_url(url, MAX_LEN)], dtype=torch.long)
            with torch.no_grad():
                p = float(torch.sigmoid(self._cache["bilstm"](x))[0])
            return dict(
                status="ok",
                probability=p,
                label=int(p >= m["threshold"]),
                model="bilstm",
                model_version=m.get("model_id", "bilstm"),
                threshold=m["threshold"],
            )
        except Exception as e:
            return dict(status="unavailable", reason=f"{type(e).__name__}")

    def predict_hybrid(self, url: str, image_bytes: bytes) -> dict:
        u, s = self.predict_url(url), self.predict_screenshot(image_bytes)
        fm = self._fusion_cfg()
        pu = u.get("probability") if u["status"] == "ok" else None
        ps = s.get("probability") if s["status"] == "ok" else None
        if fm is None:
            return dict(
                url=u,
                screenshot=s,
                fusion=dict(
                    status="unmeasured",
                    probability=None,
                    label=None,
                    note="No validated fusion configuration is installed; hybrid performance has not been measured.",
                ),
            )
        f = fuse(pu, ps, fm["w_url"], fm["threshold"])
        return dict(url=u, screenshot=s, fusion=f)

    def fuse_probabilities(self, p_url: float | None, p_image: float | None) -> dict:
        config = self._fusion_cfg()
        if config is None:
            return dict(
                status="unmeasured",
                probability=None,
                label=None,
                note="No validated fusion configuration is installed; hybrid performance has not been measured.",
            )
        return fuse(p_url, p_image, config["w_url"], config["threshold"])

    def _fusion_cfg(self):
        p = self.root / "fusion.json"
        if not p.is_file():
            return None
        try:
            config = json.loads(p.read_text(encoding="utf-8"))
            weight, threshold = float(config["w_url"]), float(config["threshold"])
            if not (0 <= weight <= 1 and 0 <= threshold <= 1):
                return None
            url_manifest = self._manifest("bilstm")
            image_manifest = self._manifest("densenet121")
            if not url_manifest or not image_manifest:
                return None
            if config.get("url_model_id") != url_manifest.get("model_id"):
                return None
            if config.get("screenshot_model_id") != image_manifest.get("model_id"):
                return None
            return {**config, "w_url": weight, "threshold": threshold}
        except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError):
            return None  # only a validated, model-version-matched file may enable fusion
