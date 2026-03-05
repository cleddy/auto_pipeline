import asyncio
import os
from pathlib import Path
from typing import Dict, Any, Optional, List
from playwright.async_api import async_playwright, Playwright, Page
from fabu.uploaders.utils.log import douyin_logger
from fabu.uploaders.utils.base_social_media import set_init_script
from fabu.uploaders.conf import LOCAL_CHROME_PATH, LOCAL_CHROME_HEADLESS


class DouyinUploader:
    def __init__(self, cookies_path: str = "cookies/douyin_uploader/account.json"):
        self.cookies_path = Path(cookies_path)
        self.local_executable_path = LOCAL_CHROME_PATH
        self.headless = LOCAL_CHROME_HEADLESS
        self.title = ""
        self.file_path = ""

    async def upload(self, video_path: str, title: str, description: str = "", tags: Optional[List[str]] = None) -> Dict[str, Any]:
        try:
            if not self.cookies_path.exists():
                douyin_logger.error(f"Cookie文件不存在: {self.cookies_path}")
                return {"success": False, "message": f"Cookie文件不存在，请先获取抖音Cookie"}

            video_file = Path(video_path)
            if not video_file.exists():
                return {"success": False, "message": f"视频文件不存在: {video_path}"}

            self.title = title
            self.file_path = video_file

            douyin_logger.info(f"[+] 正在上传到抖音: {title}")

            async with async_playwright() as p:
                await self._upload_video(p, video_file, title, description, tags or [])

            douyin_logger.success(f"[+] {video_file.name} 上传成功")
            return {"success": True, "message": "上传成功"}
        except Exception as e:
            douyin_logger.error(f"上传失败: {str(e)}")
            return {"success": False, "message": str(e)}

    async def _launch_browser(self, playwright: Playwright):
        if self.local_executable_path:
            return await playwright.chromium.launch(
                headless=self.headless,
                executable_path=self.local_executable_path
            )
        return await playwright.chromium.launch(headless=self.headless)

    async def _goto_upload_page(self, page: Page):
        await page.goto("https://creator.douyin.com/creator-micro/content/upload")
        douyin_logger.info(f"[-] 正在打开上传页面...")

        await page.wait_for_url("https://creator.douyin.com/creator-micro/content/upload", timeout=30000)

        await asyncio.sleep(2)

        if await page.get_by_text('手机号登录').count() > 0 or await page.get_by_text('扫码登录').count() > 0:
            douyin_logger.error("[-] Cookie已失效，需要重新登录")
            raise Exception("Cookie已失效，请重新获取抖音Cookie")

    async def _upload_video(self, playwright: Playwright, video_file: Path, title: str, description: str, tags: List[str]):
        browser = await self._launch_browser(playwright)
        context = await browser.new_context(storage_state=str(self.cookies_path))
        context = await set_init_script(context)
        page = await context.new_page()

        await self._goto_upload_page(page)

        await self._upload(page, video_file)

        await self._wait_upload_done(page)

        await self._fill_title_tags(page, title, description, tags)

        await self._publish(page)

        await context.storage_state(path=str(self.cookies_path))
        await context.close()
        await browser.close()

    async def _upload(self, page: Page, video_file: Path):
        try:
            await page.locator("div[class^='container'] input").set_input_files(str(video_file))
            douyin_logger.info("[+] 已选择视频文件")
        except Exception as e:
            douyin_logger.warning(f"  [!] 选择文件失败: {e}")
            raise

    async def _wait_upload_done(self, page: Page):
        while True:
            try:
                await page.wait_for_url(
                    "https://creator.douyin.com/creator-micro/content/publish?enter_from=publish_page",
                    timeout=3000
                )
                douyin_logger.info("[+] 成功进入发布页面!")
                break
            except:
                try:
                    await page.wait_for_url(
                        "https://creator.douyin.com/creator-micro/content/post/video?enter_from=publish_page",
                        timeout=3000
                    )
                    douyin_logger.info("[+] 成功进入发布页面 v2!")
                    break
                except:
                    douyin_logger.info("  [-] 等待进入发布页面...")
                    await asyncio.sleep(0.5)

        while True:
            try:
                number = await page.locator('[class^="long-card"] div:has-text("重新上传")').count()
                if number > 0:
                    douyin_logger.success("  [-]视频上传完毕")
                    break
                else:
                    douyin_logger.info("  [-] 正在上传视频中...")
                    await asyncio.sleep(2)

                    if await page.locator('div.progress-div > div:has-text("上传失败")').count():
                        douyin_logger.error("  [-] 发现上传出错了...准备重试")
                        await self._handle_upload_error(page)
            except:
                douyin_logger.info("  [-] 正在上传视频中...")
                await asyncio.sleep(2)

    async def _handle_upload_error(self, page: Page):
        douyin_logger.info('视频出错了，重新上传中')
        await page.locator('div.progress-div [class^="upload-btn-input"]').set_input_files(str(self.file_path))

    async def _fill_title_tags(self, page: Page, title: str, description: str, tags: List[str]):
        await asyncio.sleep(1)
        douyin_logger.info(f"[-] 正在填充标题、描述、话题...")

        await page.locator('div.publish-mention-wrapper-LWv5ed input.semi-input.semi-input-default').fill(title[:30])
        
        await page.locator(".zone-container").click()
        await page.keyboard.type(description)
        await page.keyboard.press("Enter")
        for tag in tags:
            await page.keyboard.type("#" + tag)
            await page.keyboard.press("Space")

        douyin_logger.info(f"总共添加{len(tags)}个话题")
        await asyncio.sleep(1)

    async def _handle_auto_video_cover(self, page: Page):
        if await page.get_by_text("请设置封面后再发布").first.is_visible():
            douyin_logger.info("  [-] 检测到需要设置封面提示...")

            recommend_cover = page.locator('[class^="recommendCover-"]').first

            if await recommend_cover.count():
                douyin_logger.info("  [-] 正在选择第一个推荐封面...")
                try:
                    await recommend_cover.click()
                    await asyncio.sleep(1)

                    confirm_text = "是否确认应用此封面？"
                    if await page.get_by_text(confirm_text).first.is_visible():
                        douyin_logger.info(f"  [-] 检测到确认弹窗: {confirm_text}")
                        await page.get_by_role("button", name="确定").click()
                        await asyncio.sleep(1)

                    douyin_logger.info("  [-] 已完成封面选择流程")
                    return True
                except Exception as e:
                    douyin_logger.error(f"  [-] 选择封面失败: {e}")

        return False

    async def _publish(self, page: Page):
        while True:
            try:
                publish_button = page.get_by_role('button', name="发布", exact=True)
                if await publish_button.count():
                    await publish_button.click()
                await page.wait_for_url("https://creator.douyin.com/creator-micro/content/manage**", timeout=3000)
                douyin_logger.success("  [-]视频发布成功")
                break
            except:
                await self._handle_auto_video_cover(page)
                douyin_logger.info("  [-] 视频正在发布中...")
                await asyncio.sleep(0.5)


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

            await page.goto("https://creator.douyin.com/creator-micro/content/upload")
            try:
                await page.wait_for_url("https://creator.douyin.com/creator-micro/content/upload", timeout=5000)
            except:
                douyin_logger.info("[+] 等待5秒 cookie 失效")
                await context.close()
                await browser.close()
                return False
            
            if await page.get_by_text('手机号登录').count() or await page.get_by_text('扫码登录').count():
                douyin_logger.info("[+] 等待5秒 cookie 失效")
                return False
            else:
                douyin_logger.info("[+] cookie 有效")
                return True
    except Exception as e:
        douyin_logger.error(f"Cookie验证失败: {e}")
        return False
