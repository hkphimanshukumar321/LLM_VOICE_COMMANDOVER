"""
Vosk Model Auto-Downloader.

Downloads the lightweight English Vosk model (~40MB) and extracts it
into host/models/ for offline speech-to-text recognition.

Usage:
    python utilities/download_vosk_model.py
"""

from __future__ import annotations
import os
import sys
import urllib.request
import zipfile
from pathlib import Path

# Safe UTF-8 output
if sys.platform == "win32" and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

MODEL_URL = "https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip"
TARGET_DIR = Path("host/models")
ZIP_NAME = "vosk_model_temp.zip"


def download_and_extract():
    TARGET_DIR.mkdir(parents=True, exist_ok=True)
    zip_path = TARGET_DIR / ZIP_NAME

    print("-" * 60)
    print("Downloading Vosk Speech Recognition Model (~40 MB)...")
    print(f"URL: {MODEL_URL}")
    print("-" * 60)

    def progress_callback(block_num, block_size, total_size):
        downloaded = block_num * block_size
        if total_size > 0:
            percent = min(100, (downloaded / total_size) * 100)
            mb = downloaded / (1024 * 1024)
            tot_mb = total_size / (1024 * 1024)
            sys.stdout.write(f"\r  Progress: [{percent:5.1f}%] {mb:.1f} MB / {tot_mb:.1f} MB")
            sys.stdout.flush()

    try:
        urllib.request.urlretrieve(MODEL_URL, zip_path, reporthook=progress_callback)
        print("\n\nExtracting model files...")

        with zipfile.ZipFile(zip_path, 'r') as zip_ref:
            zip_ref.extractall(TARGET_DIR)

        # Cleanup zip file
        zip_path.unlink(missing_ok=True)

        # Look for extracted folder
        extracted_dirs = [d for d in TARGET_DIR.iterdir() if d.is_dir()]
        print(f"[OK] Model downloaded and ready at: {extracted_dirs[0] if extracted_dirs else TARGET_DIR}")
        print("Set environment variable if desired: $env:BHAVANA_VOSK_MODEL=\"host/models/vosk-model-small-en-us-0.15\"")

    except Exception as e:
        print(f"\n[FAIL] Download failed: {e}")
        if zip_path.exists():
            zip_path.unlink()
        sys.exit(1)


if __name__ == "__main__":
    download_and_extract()
