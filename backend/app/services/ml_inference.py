"""Bridge the versioned BiLSTM/DenseNet registry to the existing API contract."""

from __future__ import annotations

from pathlib import Path

from ml.inference import ModelRegistry
from app.services.inference import (
    InferenceService as LegacyInferenceService,
    ModelUnavailable,
)


class MLInferenceService:
    def __init__(self, artifact_root: Path):
        self.registry = ModelRegistry(artifact_root)
        self.legacy = LegacyInferenceService(artifact_root / "url", artifact_root / "screenshot")

    def url_probability(
        self, _features: dict, submitted_url: str | None = None
    ) -> tuple[float, str, float]:
        if self.registry._manifest("bilstm") is not None:
            if submitted_url is None:
                raise ModelUnavailable("BiLSTM inference requires the submitted URL")
            result = self.registry.predict_url(submitted_url)
            if result.get("status") != "ok":
                raise ModelUnavailable(result.get("reason", "URL BiLSTM model is unavailable"))
            return (
                float(result["probability"]),
                str(result["model_version"]),
                float(result["threshold"]),
            )
        # Preserve the existing active XGBoost URL model until a reviewed BiLSTM is activated.
        return self.legacy.url_probability(_features, submitted_url)

    def screenshot_probability(self, image_bytes: bytes) -> tuple[float, str, float]:
        if self.registry._manifest("densenet121") is not None:
            result = self.registry.predict_screenshot(image_bytes)
            if result.get("status") != "ok":
                raise ModelUnavailable(
                    result.get("reason", "Screenshot DenseNet121 model is unavailable")
                )
            return (
                float(result["probability"]),
                str(result["model_version"]),
                float(result["threshold"]),
            )
        # Keep compatibility with the prior screenshot registry (for example MobileNetV2).
        return self.legacy.screenshot_probability(image_bytes)

    def fuse_probabilities(
        self, url_probability: float | None, screenshot_probability: float | None
    ):
        return self.registry.fuse_probabilities(url_probability, screenshot_probability)

    def readiness(self) -> dict[str, bool]:
        legacy_url = self.legacy.url_path / "manifest.json"
        legacy_screenshot = self.legacy.screenshot_path / "manifest.json"
        return {
            "url": self.registry._manifest("bilstm") is not None or legacy_url.is_file(),
            "screenshot": (
                self.registry._manifest("densenet121") is not None or legacy_screenshot.is_file()
            ),
        }
