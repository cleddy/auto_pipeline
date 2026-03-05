import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent

LOCAL_CHROME_PATH = os.environ.get('LOCAL_CHROME_PATH', '')
LOCAL_CHROME_HEADLESS = False

COOKIES_DIR = BASE_DIR / "cookies"
COOKIES_DIR.mkdir(exist_ok=True)

VIDEOS_DIR = BASE_DIR / "videos"
VIDEOS_DIR.mkdir(exist_ok=True)
