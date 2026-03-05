import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
BASE_DIR_MAIN = Path(__file__).resolve().parent.parent.parent

load_dotenv(BASE_DIR / ".env")

LOCAL_CHROME_PATH = os.environ.get('LOCAL_CHROME_PATH', '')
LOCAL_CHROME_HEADLESS = os.environ.get('LOCAL_CHROME_HEADLESS', 'false').lower() == 'true'

COOKIES_DIR = BASE_DIR / "cookies"
COOKIES_DIR.mkdir(exist_ok=True)

IMAGES_DIR = BASE_DIR / os.environ.get('IMAGES_DIR', 'images')
IMAGES_DIR.mkdir(exist_ok=True)

OUTPUT_DIR = BASE_DIR_MAIN / os.environ.get('OUTPUT_DIR', 'output')
OUTPUT_DIR.mkdir(exist_ok=True)

DEFAULT_PROMPT = os.environ.get('DEFAULT_PROMPT', '')
DEFAULT_NEGATIVE_PROMPT = os.environ.get('DEFAULT_NEGATIVE_PROMPT', '')

JIMENG_URL = "https://jimeng.jianying.com/ai-tool/generate?type=image"
