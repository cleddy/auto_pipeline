import asyncio
from pathlib import Path
from typing import Dict, Any, Optional, List
from playwright.async_api import async_playwright, Playwright, Page
from fabu.uploaders.utils.log import bilibili_logger
from fabu.uploaders.utils.base_social_media import set_init_script
from fabu.uploaders.conf import LOCAL_CHROME_PATH, LOCAL_CHROME_HEADLESS


class TwitterUploader:
    def __init__(self, cookies_path: str = "cookies/twitter_uploader/account.json"):
        self.cookies_path = Path(cookies_path)
        self.local_executable_path = LOCAL_CHROME_PATH
        self.headless = LOCAL_CHROME_HEADLESS

    async def upload(self, video_path: str, title: str, description: str = "", tags: Optional[List[str]] = None) -> Dict[str, Any]:
        try:
            if not self.cookies_path.exists():
                bilibili_logger.error(f"Cookie文件不存在: {self.cookies_path}")
                return {"success": False, "message": f"Cookie文件不存在，请先获取X(Twitter) Cookie"}

            video_file = Path(video_path)
            if not video_file.exists():
                return {"success": False, "message": f"视频文件不存在: {video_path}"}

            bilibili_logger.info(f"[+] 正在上传到X(Twitter): {title}")
            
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
        await page.goto("https://twitter.com/compose/post")
        bilibili_logger.info(f'[-] 正在打开X发布页面...')
        
        await page.wait_for_load_state("domcontentloaded", timeout=30000)
        
        await asyncio.sleep(2)
        
        try:
            media_button = page.locator('[data-testid="fileInput"]').or_(page.locator('input[type="file"]'))
            await media_button.set_input_files(str(video_file))
        except Exception as e:
            bilibili_logger.error(f"无法找到文件上传按钮: {e}")
            upload_input = page.locator('input[type="file"]').first
            await upload_input.set_input_files(str(video_file))
        
        bilibili_logger.info(f'[-] 正在上传视频...')
        
        max_retries = 120
        retry_count = 0
        while retry_count < max_retries:
            try:
                uploading_indicator = await page.locator('[data-testid=" uploading" ]').count()
                if uploading_indicator == 0:
                    media_indicator = await page.locator('[data-testid="mediaPreview"]').count()
                    if media_indicator > 0:
                        bilibili_logger.success("[+] 视频上传完成")
                        break
            except:
                pass
            
            await asyncio.sleep(2)
            retry_count += 1
            if retry_count % 10 == 0:
                bilibili_logger.info(f"  [-] 等待上传中... ({retry_count}/{max_retries})")

        await asyncio.sleep(1)
        
        bilibili_logger.info(f'[-] 正在填写推文内容...')
        
        text_area = page.locator('[data-testid="tweetTextInput"]').or_(page.locator('div[contenteditable="true"]'))
        if await text_area.count() > 0:
            full_text = title
            if description:
                full_text += "\n" + description
            for tag in tags:
                full_text += f" #{tag}"
            await text_area.fill(full_text[:280])
        
        bilibili_logger.info(f'[-] 正在点击发布按钮...')
        
        post_button = page.locator('[data-testid="tweetButton"]')
        await post_button.click()
        
        await asyncio.sleep(3)
        
        bilibili_logger.success("[+] 推文发布成功!")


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
            
            await page.goto("https://twitter.com/home")
            await page.wait_for_load_state("domcontentloaded", timeout=10000)
            
            await asyncio.sleep(2)
            
            current_url = page.url
            await context.close()
            await browser.close()
            
            return "twitter.com" in current_url and "login" not in current_url
    except:
        return False
