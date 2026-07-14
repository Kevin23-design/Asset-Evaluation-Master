from pathlib import Path
from typing import List


SUPPORTED_EXTENSIONS = {
    ".bmp",
    ".heic",
    ".heif",
    ".jpeg",
    ".jpg",
    ".png",
    ".tif",
    ".tiff",
    ".webp",
}


class ImageScanner:
    """Scan one directory for image files without descending into subdirectories."""

    def scan_directory(self, input_dir: str) -> List[str]:
        if not str(input_dir or "").strip():
            raise ValueError("--input-dir is required")
        directory = Path(input_dir).expanduser().resolve()
        if not directory.exists():
            raise FileNotFoundError(f"Input directory not found: {directory}")
        if not directory.is_dir():
            raise ValueError(f"Input path is not a directory: {directory}")
        return sorted(
            str(path)
            for path in directory.iterdir()
            if path.is_file() and path.suffix.lower() in SUPPORTED_EXTENSIONS
        )
