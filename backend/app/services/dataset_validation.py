import io
import zipfile
from pathlib import PurePosixPath

import pandas as pd


def inspect_dataset(
    filename: str,
    data: bytes,
    max_rows: int = 250_000,
    max_archive_unpacked_mb: int = 500,
) -> dict:
    if max_rows < 1 or max_archive_unpacked_mb < 1:
        raise ValueError("Dataset inspection limits must be positive")
    ext = PurePosixPath(filename).suffix.lower()
    if ext == ".csv":
        frame = pd.read_csv(io.BytesIO(data), nrows=max_rows + 1)
    elif ext == ".xlsx":
        frame = pd.read_excel(io.BytesIO(data), nrows=max_rows + 1)
    elif ext in {".json", ".jsonl"}:
        frame = pd.read_json(io.BytesIO(data), lines=ext == ".jsonl")
    elif ext == ".zip":
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            infos = archive.infolist()
            unpacked = 0
            names = []
            for info in infos:
                path = PurePosixPath(info.filename)
                if (
                    path.is_absolute()
                    or ".." in path.parts
                    or "\\" in info.filename
                    or info.flag_bits & 1
                ):
                    raise ValueError("Archive contains an unsafe path or encrypted member")
                unpacked += info.file_size
                if unpacked > max_archive_unpacked_mb * 1024 * 1024:
                    raise ValueError("Archive expanded size exceeds the configured limit")
                if not info.is_dir():
                    names.append(info.filename)
            return {
                "format": "zip",
                "file_count": len(names),
                "files_preview": names[:100],
                "unpacked_bytes": unpacked,
                "warnings": [],
            }
    else:
        raise ValueError("Unsupported dataset format")
    if len(frame.index) > max_rows:
        raise ValueError("Dataset exceeds the maximum row limit")
    return {
        "format": ext[1:],
        "row_count": len(frame),
        "columns": [str(c) for c in frame.columns],
        "preview": frame.head(8).where(pd.notna(frame.head(8)), None).to_dict(orient="records"),
        "missing_values": {str(k): int(v) for k, v in frame.isna().sum().items()},
        "duplicate_rows": int(frame.duplicated().sum()),
        "class_distribution": {
            str(k): int(v) for k, v in frame.iloc[:, -1].value_counts(dropna=False).items()
        }
        if len(frame.columns)
        else {},
        "warnings": ["Label mapping must be supplied explicitly before training."],
    }
