import logging
from pathlib import Path
from fabu.uploaders.conf import BASE_DIR

LOG_DIR = BASE_DIR / "logs"
LOG_DIR.mkdir(exist_ok=True)


class Logger:
    def __init__(self, name: str):
        self.logger = logging.getLogger(name)
        self.logger.setLevel(logging.INFO)
        
        if not self.logger.handlers:
            log_file = LOG_DIR / f"{name}.log"
            fh = logging.FileHandler(log_file, encoding='utf-8')
            fh.setLevel(logging.INFO)
            
            ch = logging.StreamHandler()
            ch.setLevel(logging.INFO)
            
            formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
            fh.setFormatter(formatter)
            ch.setFormatter(formatter)
            
            self.logger.addHandler(fh)
            self.logger.addHandler(ch)
    
    def info(self, msg: str):
        self.logger.info(msg)
    
    def success(self, msg: str):
        self.logger.info(f"[SUCCESS] {msg}")
    
    def error(self, msg: str):
        self.logger.error(f"[ERROR] {msg}")
    
    def warning(self, msg: str):
        self.logger.warning(msg)


bilibili_logger = Logger("bilibili")
douyin_logger = Logger("douyin")
xiaohongshu_logger = Logger("xiaohongshu")
kuaishou_logger = Logger("kuaishou")
zhihu_logger = Logger("zhihu")
twitter_logger = Logger("twitter")
youtube_logger = Logger("youtube")
baijiahao_logger = Logger("baijiahao")
weixinshipinhao_logger = Logger("weixinshipinhao")
