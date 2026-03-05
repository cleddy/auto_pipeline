import json
import random
from pathlib import Path
from typing import Dict, Any, Optional, List
from biliup.plugins.bili_webup import BiliBili, Data
from fabu.uploaders.utils.log import bilibili_logger


def extract_keys_from_json(data: Dict) -> Dict:
    keys_to_extract = ["SESSDATA", "bili_jct", "DedeUserID__ckMd5", "DedeUserID", "access_token"]
    extracted_data = {}

    if isinstance(data, list):
        cookies_list = []
        for cookie in data:
            if cookie.get('name') in keys_to_extract:
                cookies_list.append({"name": cookie['name'], "value": cookie['value']})
        extracted_data = {
            "cookie_info": {
                "cookies": cookies_list
            }
        }
    elif isinstance(data, dict):
        if 'cookie_info' in data:
            extracted_data = data
        elif 'cookies' in data:
            keys_to_extract = ["SESSDATA", "bili_jct", "DedeUserID__ckMd5", "DedeUserID", "access_token"]
            cookies_list = []
            for cookie in data.get('cookies', []):
                if cookie.get('name') in keys_to_extract:
                    cookies_list.append({"name": cookie['name'], "value": cookie['value']})
            extracted_data = {
                "cookie_info": {
                    "cookies": cookies_list
                }
            }
        else:
            extracted_data = data

    return extracted_data


def read_cookie_json_file(filepath: Path) -> Dict:
    with open(filepath, 'r', encoding='utf-8') as file:
        return json.load(file)


def random_emoji() -> str:
    emoji_list = ["🍏", "🍎", "🍊", "🍋", "🍌", "🍉", "🍇", "🍓", "🍈", "🍒", "🍑", "🍍", "🥭", "🥥", "🥝",
                  "🍅", "🍆", "🥑", "🥦", "🥒", "🥬", "🌶", "🌽", "🥕", "🥔", "🍠", "🥐", "🍞", "🥖", "🥨", "🥯", "🧀", "🥚", "🍳", "🥞",
                  "🥓", "🥩", "🍗", "🍖", "🌭", "🍔", "🍟", "🍕", "🥪", "🥙", "🌮", "🌯", "🥗", "🥘", "🥫", "🍝", "🍜", "🍲", "🍛", "🍣",
                  "🍱", "🥟", "🍤", "🍙", "🍚", "🍘", "🍥", "🥮", "🥠", "🍢", "🍡", "🍧", "🍨", "🍦", "🥧", "🍰", "🎂", "🍮", "🍭", "🍬",
                  "🍫", "🍿", "🧂", "🍩", "🍪", "🌰", "🥜", "🍯", "🥛", "🍼", "☕️", "🍵", "🥤", "🍶", "🍻", "🥂", "🍷", "🥃", "🍸", "🍹",
                  "🍾", "🥄", "🍴", "🍽", "🥣", "🥡", "🥢"]
    return random.choice(emoji_list)


class BilibiliUploader:
    def __init__(self, cookies_path: str = "cookies/bilibili_uploader/account.json"):
        self.cookies_path = Path(cookies_path)
        self.upload_thread_num = 3
        self.copyright = 1
        self.lines = 'AUTO'
        self.tid = 17

    def _init_data(self, title: str, desc: str, tags: Optional[List[str]], dtime: Optional[str] = None) -> Data:
        data = Data()
        data.copyright = self.copyright
        data.title = title[:80]
        data.desc = desc[:2000]
        data.tid = self.tid
        if tags:
            data.set_tag(tags)
        if dtime:
            data.dtime = dtime
        return data

    async def upload(self, video_path: str, title: str, description: str = "", tags: Optional[List[str]] = None) -> Dict[str, Any]:
        try:
            if not self.cookies_path.exists():
                bilibili_logger.error(f"Cookie文件不存在: {self.cookies_path}")
                return {"success": False, "message": f"Cookie文件不存在，请先获取B站Cookie"}

            cookie_data = read_cookie_json_file(self.cookies_path)
            extracted_cookies = extract_keys_from_json(cookie_data)

            if not extracted_cookies:
                bilibili_logger.error("Cookie数据解析失败")
                return {"success": False, "message": "Cookie数据解析失败"}

            video_file = Path(video_path)
            if not video_file.exists():
                return {"success": False, "message": f"视频文件不存在: {video_path}"}

            bilibili_logger.info(f"[+] 正在上传到B站: {title}")

            result = await self._upload_async(video_file, title, description, tags)
            return result
        except Exception as e:
            bilibili_logger.error(f"上传失败: {str(e)}")
            return {"success": False, "message": str(e)}

    def _upload_sync(self, video_path: str, title: str, description: str, tags: Optional[List[str]]) -> Dict[str, Any]:
        cookie_data = read_cookie_json_file(self.cookies_path)
        extracted_cookies = extract_keys_from_json(cookie_data)
        
        video_file = Path(video_path)
        data = self._init_data(title, description, tags)
        
        with BiliBili(data) as bili:
            bili.login_by_cookies(extracted_cookies)
            video_part = bili.upload_file(
                str(video_file),
                lines=self.lines,
                tasks=self.upload_thread_num
            )
            if not video_part:
                bilibili_logger.error("视频上传失败，无法获取视频信息")
                return {"success": False, "message": "视频上传失败"}
            video_part['title'] = title
            data.append(video_part)
            ret = bili.submit()

            if ret.get('code') == 0:
                bilibili_logger.success(f'[+] {video_file.name} 上传成功')
                return {
                    "success": True,
                    "message": "上传成功",
                    "data": ret
                }
            else:
                bilibili_logger.error(f'[-] {video_file.name} 上传失败: {ret.get("message")}')
                return {"success": False, "message": ret.get('message', '上传失败')}

    async def _upload_async(self, video_path: str, title: str, description: str, tags: Optional[List[str]]) -> Dict[str, Any]:
        import asyncio
        return await asyncio.get_event_loop().run_in_executor(
            None, self._upload_sync, video_path, title, description, tags
        )


async def cookie_auth(cookies_path: str) -> bool:
    cookies_file = Path(cookies_path)
    if not cookies_file.exists():
        return False
    
    try:
        cookie_data = read_cookie_json_file(cookies_file)
        
        if isinstance(cookie_data, list):
            for cookie in cookie_data:
                if cookie.get('name') == 'SESSDATA':
                    return bool(cookie.get('value'))
        elif isinstance(cookie_data, dict):
            cookies = cookie_data.get('cookie_info', {}).get('cookies', [])
            if not cookies:
                cookies = cookie_data.get('cookies', [])
            for cookie in cookies:
                if cookie.get('name') == 'SESSDATA':
                    return bool(cookie.get('value'))
        return False
    except:
        return False
