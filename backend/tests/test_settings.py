from pathlib import Path

from app.settings import PROJECT_ROOT, Settings


def test_relative_storage_and_artifact_paths_are_anchored_to_project_root():
    settings = Settings(
        _env_file=None,
        session_secret="unit-test-secret-that-is-long-enough-12345",
        data_dir=Path("./test-data"),
        url_model_path=Path("./test-artifacts/url"),
        screenshot_model_path=Path("./test-artifacts/screenshot"),
    )
    assert settings.data_dir == (PROJECT_ROOT / "test-data").resolve()
    assert settings.url_model_path == (PROJECT_ROOT / "test-artifacts/url").resolve()
