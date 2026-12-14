from pathlib import Path
import json


class ModelUnavailable(RuntimeError):
    pass


class InferenceService:
    """Loads only locally provisioned, trusted model artifacts. Never fabricates scores."""

    def __init__(self, url_path: Path, screenshot_path: Path):
        self.url_path, self.screenshot_path = url_path, screenshot_path
        self._neural_models: dict[tuple[str, str], object] = {}

    def url_probability(
        self, features: dict, submitted_url: str | None = None
    ) -> tuple[float, str, float]:
        manifest_file = self.url_path / "manifest.json"
        if not manifest_file.is_file():
            raise ModelUnavailable("URL model artifact is not installed")
        try:
            manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
            threshold = float(manifest["threshold"])
            model_id = str(manifest["model_id"])
            if not 0 <= threshold <= 1:
                raise ValueError("Incompatible URL decision threshold")
            if manifest.get("model_type") == "url-bilstm":
                if submitted_url is None:
                    raise ValueError("BiLSTM inference requires the submitted URL sequence")
                return (
                    self._bilstm_probability(manifest, model_id, submitted_url),
                    model_id,
                    threshold,
                )
            model_file = self.url_path / "model.json"
            feature_names = manifest["feature_names"]
            if not model_file.is_file() or set(feature_names) != set(features):
                raise ValueError("Incompatible URL preprocessing manifest")
            from xgboost import XGBClassifier
            import pandas as pd

            model = self._neural_models.get(("url-xgboost", model_id))
            if model is None:
                model = XGBClassifier()
                model.load_model(str(model_file))
                self._neural_models[("url-xgboost", model_id)] = model
            row = pd.DataFrame([{name: features[name] for name in feature_names}])
            return float(model.predict_proba(row)[0][1]), model_id, threshold
        except Exception as exc:
            raise ModelUnavailable("URL model artifact could not be loaded") from exc

    def screenshot_probability(self, image_bytes: bytes) -> tuple[float, str, float]:
        model_file = self.screenshot_path / "model.pt"
        manifest_file = self.screenshot_path / "manifest.json"
        if not model_file.is_file() or not manifest_file.is_file():
            raise ModelUnavailable("Screenshot model artifact is not installed")
        try:
            import torch

            manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
            model_id = str(manifest["model_id"])
            classes = manifest["class_order"]
            threshold = float(manifest["threshold"])
            model_type = manifest.get("model_type")
            if model_type not in {"screenshot-densenet121", "screenshot-mobilenetv2"} or "phishing" not in classes:
                raise ValueError("Screenshot manifest has an incompatible architecture or labels")
            if not 0 <= threshold <= 1:
                raise ValueError("Screenshot manifest has an invalid decision threshold")
            key = (model_type, model_id)
            model = self._neural_models.get(key)
            if model is None:
                if model_type == "screenshot-mobilenetv2":
                    from app.services.neural_models import build_screenshot_mobilenetv2

                    model = build_screenshot_mobilenetv2()
                else:
                    from app.services.neural_models import build_screenshot_densenet

                    model = build_screenshot_densenet(
                        num_classes=len(classes),
                        classifier_hidden_size=int(manifest.get("classifier_hidden_size", 0)),
                    )
                state = torch.load(model_file, map_location="cpu", weights_only=True)
                model.load_state_dict(state, strict=True)
                model.eval()
                self._neural_models[key] = model
            input_size = int(manifest.get("input_size", 224))
            if model_type == "screenshot-mobilenetv2":
                from app.services.neural_models import preprocess_mobilenetv2_screenshot

                input_tensor = preprocess_mobilenetv2_screenshot(image_bytes, input_size)
            else:
                from app.services.neural_models import preprocess_screenshot

                input_tensor = preprocess_screenshot(image_bytes, input_size)
            with torch.inference_mode():
                logits = model(input_tensor)
                if model_type == "screenshot-mobilenetv2":
                    probability = torch.sigmoid(logits.reshape(-1)[0]).item()
                else:
                    probability = torch.softmax(logits, dim=1)[0, classes.index("phishing")].item()
            return float(probability), model_id, threshold
        except Exception as exc:
            raise ModelUnavailable("Screenshot DenseNet121 model could not be loaded") from exc

    def _bilstm_probability(self, manifest: dict, model_id: str, submitted_url: str) -> float:
        import torch

        from app.services.neural_models import build_url_bilstm, encode_url

        checkpoint = self.url_path / "model.pt"
        if (
            not checkpoint.is_file()
            or manifest.get("preprocessing_version") != "url-byte-sequence-v1"
        ):
            raise ValueError("BiLSTM artifact or preprocessing is incompatible")
        key = ("url-bilstm", model_id)
        model = self._neural_models.get(key)
        if model is None:
            model = build_url_bilstm(
                vocab_size=int(manifest.get("vocab_size", 257)),
                embedding_dim=int(manifest.get("embedding_dim", 32)),
                hidden_size=int(manifest.get("hidden_size", 64)),
            )
            state = torch.load(checkpoint, map_location="cpu", weights_only=True)
            model.load_state_dict(state, strict=True)
            model.eval()
            self._neural_models[key] = model
        token_ids = encode_url(submitted_url, int(manifest.get("max_length", 256)))
        tokens = torch.tensor([token_ids], dtype=torch.long)
        with torch.inference_mode():
            return float(torch.sigmoid(model(tokens))[0].item())
