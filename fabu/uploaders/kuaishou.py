import asyncio
from pathlib import Path
from typing import Dict, Any, Optional, List
from playwright.async_api import async_playwright, Playwright, Page
from fabu.uploaders.utils.log import kuaishou_logger
from fabu.uploaders.utils.base_social_media import set_init_script
from fabu.uploaders.conf import LOCAL_CHROME_PATH, LOCAL_CHROME_HEADLESS


class KuaishouUploader:
    def __init__(self, cookies_path: str = "cookies/ks_uploader/account.json"):
        self.cookies_path = Path(cookies_path)
        self.local_executable_path = LOCAL_CHROME_PATH
        self.headless = LOCAL_CHROME_HEADLESS
        self.title = ""
        self.file_path = ""

    async def upload(self, video_path: str, title: str, description: str = "", tags: Optional[List[str]] = None) -> Dict[str, Any]:
        try:
            if not self.cookies_path.exists():
                kuaishou_logger.error(f"Cookie文件不存在: {self.cookies_path}")
                return {"success": False, "message": f"Cookie文件不存在，请先获取快手Cookie"}

            video_file = Path(video_path)
            if not video_file.exists():
                return {"success": False, "message": f"视频文件不存在: {video_path}"}

            self.title = title
            self.file_path = video_file

            kuaishou_logger.info(f"[+] 正在上传到快手: {title}")

            async with async_playwright() as p:
                await self._upload_video(p, video_file, title, description, tags or [])

            kuaishou_logger.success(f"[+] {video_file.name} 上传成功")
            return {"success": True, "message": "上传成功"}
        except Exception as e:
            kuaishou_logger.error(f"上传失败: {str(e)}")
            return {"success": False, "message": str(e)}

    async def _launch_browser(self, playwright: Playwright):
        if self.local_executable_path:
            return await playwright.chromium.launch(
                headless=self.headless,
                executable_path=self.local_executable_path
            )
        return await playwright.chromium.launch(headless=self.headless)

    async def _goto_upload_page(self, page: Page):
        await page.goto("https://cp.kuaishou.com/article/publish/video")
        kuaishou_logger.info(f"[-] 正在打开上传页面...")

        await page.wait_for_url("https://cp.kuaishou.com/article/publish/video", timeout=30000)

        await asyncio.sleep(2)

        if await page.locator("div.names div.container div.name:text('机构服务')").count() > 0:
            kuaishou_logger.error("[-] Cookie已失效，需要重新登录")
            raise Exception("Cookie已失效，请重新获取快手Cookie")

    async def _upload_video(self, playwright: Playwright, video_file: Path, title: str, description: str, tags: List[str]):
        browser = await self._launch_browser(playwright)
        context = await browser.new_context(storage_state=str(self.cookies_path))
        context = await set_init_script(context)
        page = await context.new_page()

        await self._goto_upload_page(page)

        await self._upload(page, video_file)

        await self._fill_title_tags(page, title, description, tags)

        await self._wait_upload_done(page)

        await self._publish(page)

        await context.storage_state(path=str(self.cookies_path))
        await context.close()
        await browser.close()

    async def _upload(self, page: Page, video_file: Path):
        upload_button = page.locator("button[class^='_upload-btn']")
        await upload_button.wait_for(state='visible')

        async with page.expect_file_chooser() as fc_info:
            await upload_button.click()
        file_chooser = await fc_info.value
        await file_chooser.set_files(str(video_file))

        await asyncio.sleep(2)

        new_feature_button = page.locator('button[type="button"] span:text("我知道了")')
        if await new_feature_button.count() > 0:
            await new_feature_button.click()

    async def _fill_title_tags(self, page: Page, title: str, description: str, tags: List[str]):
        await asyncio.sleep(1)
        kuaishou_logger.info("[-] 正在填充标题和话题...")

        desc_input = page.get_by_placeholder("作品描述不会写")
        #await desc_input.wait_for(state='visible')
        
        if await desc_input.count() > 0:
            await desc_input.click()
        else:
            await page.locator("textarea[placeholder*='作品描述不会写']").first.click()
        
        await page.keyboard.press("Control+KeyA")
        await page.keyboard.press("Delete")
        
        content = title
        if description:
            content += "\n" + description
        
        await page.keyboard.type(content)
        await page.keyboard.press("Enter")

        for tag in tags[:3]:
            await page.keyboard.type(f"#{tag} ")
            await asyncio.sleep(0.5)

        kuaishou_logger.info(f"[-] 已添加标题、描述和 {len(tags[:3])} 个话题")

    async def _wait_upload_done(self, page: Page):
        max_retries = 60
        retry_count = 0

        while retry_count < max_retries:
            try:
                number = await page.locator("text=上传中").count()
                if number == 0:
                    kuaishou_logger.success("[-] 视频上传完毕")
                    break
                else:
                    if retry_count % 5 == 0:
                        kuaishou_logger.info("[-] 正在上传视频中...")
                    await asyncio.sleep(2)
            except Exception as e:
                kuaishou_logger.error(f"[-] 检查上传状态时发生错误: {e}")
                await asyncio.sleep(2)
            retry_count += 1

        if retry_count == max_retries:
            kuaishou_logger.warning("[-] 超过最大重试次数，视频上传可能未完成。")

    async def _handle_upload_error(self, page: Page):
        kuaishou_logger.error("[-] 视频出错了，重新上传中")
        await page.locator('div.progress-div [class^="upload-btn-input"]').set_input_files(str(self.file_path))

    async def _publish(self, page: Page):
        while True:
            try:
                publish_button = page.get_by_text("发布", exact=True)
                if await publish_button.count() > 0:
                    await publish_button.click()

                await asyncio.sleep(1)
                confirm_button = page.get_by_text("确认发布")
                if await confirm_button.count() > 0:
                    await confirm_button.click()

                await page.wait_for_url(
                    "https://cp.kuaishou.com/article/manage/video?status=2&from=publish",
                    timeout=5000,
                )
                kuaishou_logger.success("[-] 视频发布成功")
                break
            except Exception as e:
                kuaishou_logger.info(f"[-] 视频正在发布中... 错误: {e}")
                await asyncio.sleep(1)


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

            await page.goto("https://cp.kuaishou.com/article/publish/video")
            try:
                await page.wait_for_selector("div.names div.container div.name:text('机构服务')", timeout=5000)
                kuaishou_logger.info("[-] Cookie已失效")
                return False
            except:
                kuaishou_logger.success("[+] cookie 有效")
                return True
            finally:
                await context.close()
                await browser.close()
    except Exception as e:
        kuaishou_logger.error(f"Cookie验证失败: {e}")
        return False
