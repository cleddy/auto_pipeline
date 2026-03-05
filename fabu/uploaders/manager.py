import os
from typing import Dict, Any, Optional, List
from fabu.uploaders.bilibili import BilibiliUploader
from fabu.uploaders.xiaohongshu import XiaohongshuUploader
from fabu.uploaders.douyin import DouyinUploader
from fabu.uploaders.kuaishou import KuaishouUploader
from fabu.uploaders.zhihu import ZhihuUploader
from fabu.uploaders.twitter import TwitterUploader
from fabu.uploaders.youtube import YouTubeUploader
from fabu.uploaders.weixinshipinhao import WeixinshipinhaoUploader
from fabu.uploaders.baijiahao import BaijiahaoUploader
import fabu.uploaders.bilibili as bilibili
import fabu.uploaders.xiaohongshu as xiaohongshu
import fabu.uploaders.douyin as douyin
import fabu.uploaders.kuaishou as kuaishou
import fabu.uploaders.zhihu as zhihu
import fabu.uploaders.twitter as twitter
import fabu.uploaders.youtube as youtube
import fabu.uploaders.weixinshipinhao as weixinshipinhao
import fabu.uploaders.baijiahao as baijiahao


class UploadManager:
    def __init__(self, cookies_dir: str = "cookies"):
        self.cookies_dir = cookies_dir
    
    def get_uploader(self, platform: str):
        platform_map = {
            "bilibili": BilibiliUploader,
            "xiaohongshu": XiaohongshuUploader,
            "douyin": DouyinUploader,
            "kuaishou": KuaishouUploader,
            "zhihu": ZhihuUploader,
            "twitter": TwitterUploader,
            "youtube": YouTubeUploader,
            "weixinshipinhao": WeixinshipinhaoUploader,
            "baijiahao": BaijiahaoUploader
        }
        
        if platform not in platform_map:
            return None
        
        cookies_path = os.path.join(self.cookies_dir, f"{platform}_uploader", "account.json")
        return platform_map[platform](cookies_path)
    
    async def upload_to_platform(self, platform: str, video_path: str, title: str, description: str = "", tags: Optional[List[str]] = None) -> Dict[str, Any]:
        uploader = self.get_uploader(platform)
        if not uploader:
            return {"success": False, "message": f"不支持的平台: {platform}"}
        
        if not os.path.exists(video_path):
            return {"success": False, "message": f"视频文件不存在: {video_path}"}
        
        try:
            result = await uploader.upload(video_path, title, description, tags)
            return result
        except Exception as e:
            return {"success": False, "message": f"上传失败: {str(e)}"}
    
    async def upload_to_all(self, video_path: str, title: str, description: str = "", tags: Optional[List[str]] = None, enabled_platforms: Optional[List[str]] = None) -> Dict[str, Any]:
        results = {}
        platforms = enabled_platforms or ["bilibili", "xiaohongshu", "douyin", "kuaishou", "zhihu", "twitter", "youtube", "weixinshipinhao"]
        
        for platform in platforms:
            results[platform] = await self.upload_to_platform(platform, video_path, title, description, tags)
        
        return results
    
    async def check_cookie_status(self, platform: str) -> Dict[str, Any]:
        cookie_auth_map = {
            "bilibili": bilibili.cookie_auth,
            "xiaohongshu": xiaohongshu.cookie_auth,
            "douyin": douyin.cookie_auth,
            "kuaishou": kuaishou.cookie_auth,
            "zhihu": zhihu.cookie_auth,
            "twitter": twitter.cookie_auth,
            "youtube": youtube.cookie_auth,
            "weixinshipinhao": weixinshipinhao.cookie_auth
        }
        
        if platform not in cookie_auth_map:
            return {"valid": False, "message": f"不支持的平台: {platform}"}
        
        cookies_path = os.path.join(self.cookies_dir, f"{platform}_uploader", "account.json")
        
        try:
            is_valid = await cookie_auth_map[platform](cookies_path)
            return {
                "valid": is_valid,
                "message": "Cookie有效" if is_valid else "Cookie无效或不存在"
            }
        except Exception as e:
            return {"valid": False, "message": f"检查失败: {str(e)}"}
    
    async def check_all_cookie_status(self) -> Dict[str, Any]:
        platforms = ["bilibili", "xiaohongshu", "douyin", "kuaishou", "zhihu", "twitter", "youtube", "weixinshipinhao"]
        results = {}
        
        for platform in platforms:
            results[platform] = await self.check_cookie_status(platform)
        
        return results
