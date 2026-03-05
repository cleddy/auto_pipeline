import asyncio
from pathlib import Path
from typing import Dict, Any, Optional, List
from playwright.async_api import async_playwright, Playwright, Page
from fabu.uploaders.utils.log import bilibili_logger
from fabu.uploaders.utils.base_social_media import set_init_script
from fabu.uploaders.conf import LOCAL_CHROME_PATH, LOCAL_CHROME_HEADLESS


class YouTubeUploader:
    def __init__(self, cookies_path: str = "cookies/youtube_uploader/account.json"):
        self.cookies_path = Path(cookies_path)
        self.local_executable_path = LOCAL_CHROME_PATH
        self.headless = LOCAL_CHROME_HEADLESS

    async def upload(self, video_path: str, title: str, description: str = "", tags: Optional[List[str]] = None) -> Dict[str, Any]:
        try:
            if not self.cookies_path.exists():
                bilibili_logger.error(f"Cookie文件不存在: {self.cookies_path}")
                return {"success": False, "message": f"Cookie文件不存在，请先获取YouTube Cookie"}

            video_file = Path(video_path)
            if not video_file.exists():
                return {"success": False, "message": f"视频文件不存在: {video_path}"}

            bilibili_logger.info(f"[+] 正在上传到YouTube: {title}")
            
            async with async_playwright() as p:
                browser = await self._launch_browser(p)
                context = await browser.new_context(
                    viewport={"width": 1280, "height": 720},
                    storage_state=str(self.cookies_path)
                )
                context = await set_init_script(context)
                page = await context.new_page()

                await self._upload_video(page, video_file, title, description, tags or [])
                
                await context.storage_state(path=str(self.cookies_path))
                await context.close()
                await browser.close()

            bilibili_logger.success(f"[+] {video_file.name} 上传成功")
            return {"success": True, "message": "上传成功"}
        except Exception as e:
            bilibili_logger.error(f"上传失败: {str(e)}")
            return {"success": False, "message": str(e)}

    async def _launch_browser(self, playwright: Playwright):
        if self.local_executable_path:
            return await playwright.chromium.launch(
                headless=self.headless,
                executable_path=self.local_executable_path
            )
        return await playwright.chromium.launch(headless=self.headless)

    async def _upload_video(self, page: Page, video_file: Path, title: str, description: str, tags: List[str]):
        await page.goto("https://www.youtube.com/upload")
        bilibili_logger.info(f'[-] 正在打开YouTube上传页面...')
        
        await page.wait_for_load_state("domcontentloaded", timeout=30000)
        
        await asyncio.sleep(2)
        
        file_input = page.locator('input[type="file"]')
        await file_input.set_input_files(str(video_file))
        
        bilibili_logger.info(f'[-] 正在上传视频...')
        
        max_retries = 180
        retry_count = 0
        while retry_count < max_retries:
            try:
                uploading_text = await page.locator('text=上传中').count()
                processing_text = await page.locator('text=处理中').count()
                if uploading_text == 0 and processing_text == 0:
                    ready_indicator = await page.locator('text=视频已可以观看').count()
                    if ready_indicator > 0:
                        bilibili_logger.success("[+] 视频处理完成")
                        break
                    check_indicator = await page.locator('.ytcp-video-upload-progress').count()
                    if check_indicator > 0:
                        pass
                    else:
                        break
            except:
                pass
            
            await asyncio.sleep(2)
            retry_count += 1
            if retry_count % 15 == 0:
                bilibili_logger.info(f"  [-] 等待上传/处理中... ({retry_count}/{max_retries})")

        await asyncio.sleep(2)
        
        bilibili_logger.info(f'[-] 正在填写视频详情...')
        
        title_input = page.locator('textarea[name="title"]').or_(page.locator('input[name="title"]'))
        if await title_input.count() > 0:
            await title_input.fill(title[:100])
        
        await asyncio.sleep(1)
        
        desc_input = page.locator('textarea[name="description"]')
        if await desc_input.count() > 0:
            full_desc = description
            if tags:
                full_desc += "\n\nTags: " + ", ".join([f"#{tag}" for tag in tags])
            await desc_input.fill(full_desc[:5000])
        
        await asyncio.sleep(1)
        
        bilibili_logger.info(f'[-] 正在设置缩略图...')
        
        thumbnail_input = page.locator('input[type="image"]')
        if await thumbnail_input.count() > 0:
            video_name = video_file.stem
            thumbnail_path = video_file.parent / f"{video_name}.jpg"
            if thumbnail_path.exists():
                await thumbnail_input.set_input_files(str(thumbnail_path))
                bilibili_logger.info("[+] 缩略图已设置")
        
        await asyncio.sleep(1)
        
        bilibili_logger.info(f'[-] 正在设置播放列表...')
        
        playlist_button = page.locator('text=添加到播放列表')
        if await playlist_button.count() > 0:
            bilibili_logger.info("[!] 如需设置播放列表，请手动添加")
        
        await asyncio.sleep(1)
        
        bilibili_logger.info(f'[-] 正在点击下一步...')
        
        next_button = page.locator('button:has-text("下一步")').or_(page.locator('ytcp-button:has-text("下一步")'))
        if await next_button.count() > 0:
            await next_button.click()
            await asyncio.sleep(2)
            
            await page.wait_for_load_state("domcontentloaded")
            
            bilibili_logger.info(f'[-] 正在设置视频元素...')
            
            visibility_select = page.locator('select[name="videoVisibility"]')
            if await visibility_select.count() > 0:
                await visibility_select.select_option("PUBLIC")
            
            await asyncio.sleep(1)
            
            bilibili_logger.info(f'[-] 正在发布视频...')
            
            publish_button = page.locator('button:has-text("发布")').or_(page.locator('ytcp-button:has-text("发布")'))
            if await publish_button.count() > 0:
                await publish_button.click()
                
                await asyncio.sleep(3)
                
                done_button = page.locator('button:has-text("完成")').or_(page.locator('ytcp-button:has-text("完成")'))
                if await done_button.count() > 0:
                    await done_button.click()
        
        bilibili_logger.success("[+] YouTube视频发布完成!")


async def cookie_auth(cookies_path: str) -> bool:
    cookies_file = Path(cookies_path)
    if not cookies_file.exists():
        return False
    
    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=LOCAL_CHROME_HEADLESS)
            context = await browser.new_context(storage_state=str(cookies_file))
            context = await set_init_script(context)
            page = await context.new_page()
            
            await page.goto("https://www.youtube.com/upload")
            await page.wait_for_load_state("domcontentloaded", timeout=10000)
            
            await asyncio.sleep(2)
            
            current_url = page.url
            await context.close()
            await browser.close()
            
            return "youtube.com" in current_url and "upload" in current_url
    except:
        return False
