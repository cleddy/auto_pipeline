# -*- coding: utf-8 -*-
import asyncio
import os
from datetime import datetime
from pathlib import Path
from typing import Dict, Any, Optional, List
from playwright.async_api import Playwright, async_playwright, Page, TimeoutError as PlaywrightTimeoutError
from fabu.uploaders.utils.log import weixinshipinhao_logger
from fabu.uploaders.utils.base_social_media import set_init_script
from fabu.uploaders.conf import LOCAL_CHROME_PATH, LOCAL_CHROME_HEADLESS


def format_str_for_short_title(origin_title: str) -> str:
    allowed_special_chars = "《》“\":+?%°"
    filtered_chars = [char if char.isalnum() or char in allowed_special_chars else ' ' if char == ',' else '' for
                      char in origin_title]
    formatted_string = ''.join(filtered_chars)

    if len(formatted_string) > 16:
        formatted_string = formatted_string[:16]
    elif len(formatted_string) < 6:
        formatted_string += ' ' * (6 - len(formatted_string))

    return formatted_string


class WeixinshipinhaoUploader:
    def __init__(self, cookies_path: str = "cookies/weixinshipinhao_uploader/account.json"):
        self.cookies_path = Path(cookies_path)
        self.local_executable_path = LOCAL_CHROME_PATH
        self.headless = LOCAL_CHROME_HEADLESS
        self.title = ""
        self.file_path = ""

    async def upload(self, video_path: str, title: str, description: str = "", tags: Optional[List[str]] = None) -> Dict[str, Any]:
        try:
            if not self.cookies_path.exists():
                weixinshipinhao_logger.error(f"Cookie文件不存在: {self.cookies_path}")
                return {"success": False, "message": f"Cookie文件不存在，请先获取视频号Cookie"}

            video_file = Path(video_path)
            if not video_file.exists():
                return {"success": False, "message": f"视频文件不存在: {video_path}"}

            weixinshipinhao_logger.info(f"[+] 正在上传到视频号: {title}")

            self.title = title
            self.file_path = video_file

            async with async_playwright() as p:
                await self._upload_video(p, video_file, title, description, tags or [])

            weixinshipinhao_logger.success(f"[+] {video_file.name} 上传成功")
            return {"success": True, "message": "上传成功"}
        except Exception as e:
            weixinshipinhao_logger.error(f"上传失败: {str(e)}")
            return {"success": False, "message": str(e)}

    async def _launch_browser(self, playwright: Playwright):
        if self.local_executable_path:
            return await playwright.chromium.launch(
                headless=self.headless,
                executable_path=self.local_executable_path
            )
        return await playwright.chromium.launch(headless=self.headless)

    async def _upload_video(self, playwright: Playwright, video_file: Path, title: str, description: str, tags: List[str]):
        weixinshipinhao_logger.info(f"[-] 正在打开上传页面...")

        browser = await self._launch_browser(playwright)
        context = await browser.new_context(storage_state=str(self.cookies_path))
        context = await set_init_script(context)
        page = await context.new_page()

        await page.goto("https://channels.weixin.qq.com/platform/post/create")
        weixinshipinhao_logger.info(f"[+] 正在上传-------{title}.mp4")

        await page.wait_for_url("https://channels.weixin.qq.com/platform/post/create")

        await self._set_input_files(page, video_file)

        await self._add_title_tags(page, description, tags)

        await self._add_collection(page)

        await self._add_original(page)

        await self._detect_upload_status(page)

        await self._add_short_title(page)

        await self._click_publish(page)

        await context.storage_state(path=str(self.cookies_path))
        weixinshipinhao_logger.success('  [-]cookie更新完毕！')

        await asyncio.sleep(2)
        await context.close()
        await browser.close()

    async def _set_input_files(self, page: Page, video_file: Path):
        file_input = page.locator('input[type="file"]')
        await file_input.set_input_files(str(video_file))

    async def _add_title_tags(self, page: Page, description: str, tags: List[str]):
        await page.locator("div.input-editor").click()
        await page.keyboard.type(self.title)
        await page.keyboard.type(description)
        await page.keyboard.press("Enter")
        for tag in tags:
            await page.keyboard.type("#" + tag)
            await page.keyboard.press("Space")
        weixinshipinhao_logger.info(f"成功添加hashtag: {len(tags)}")
        
    async def _add_collection(self, page: Page):
        collection_elements = page.get_by_text("添加到合集").locator("xpath=following-sibling::div").locator(
            '.option-list-wrap > div')
        if await collection_elements.count() > 1:
            await page.get_by_text("添加到合集").locator("xpath=following-sibling::div").click()
            await collection_elements.first.click()

    async def _add_original(self, page: Page):
        try:
            checkbox = page.locator("div.declare-original-checkbox input.ant-checkbox-input").first
            if await checkbox.count() > 0:
                await checkbox.click()
        except:
            pass
        
        try:
            dialog_checkbox = page.locator("div.declare-original-dialog input.ant-checkbox-input").first
            if await dialog_checkbox.count() > 0:
                await dialog_checkbox.click()
        except:
            pass
        
        try:
            submit_btn = page.locator("div.declare-original-dialog button.weui-desktop-btn.weui-desktop-btn_primary").first
            if await submit_btn.count() > 0:
                await submit_btn.click()
                weixinshipinhao_logger.success('  [-] 原创声明成功！')
        except:
            pass

    async def _detect_upload_status(self, page: Page):
        while True:
            try:
                btn_class = await page.get_by_role("button", name="发表").get_attribute('class') or ""
                if "weui-desktop-btn_disabled" not in btn_class:
                    weixinshipinhao_logger.info("  [-] 视频上传完毕")
                    break
                else:
                    weixinshipinhao_logger.info("  [-] 正在上传视频中...")
                    await asyncio.sleep(2)
                    if await page.locator('div.status-msg.error').count() and await page.locator(
                            'div.media-status-content div.tag-inner:has-text("删除")').count():
                        weixinshipinhao_logger.error("  [-] 发现上传出错了...准备重试")
                        await self._handle_upload_error(page)
            except:
                weixinshipinhao_logger.info("  [-] 正在上传视频中...")
                await asyncio.sleep(2)

    async def _handle_upload_error(self, page: Page):
        weixinshipinhao_logger.info("视频出错了，重新上传中")
        await page.locator('div.media-status-content div.tag-inner:has-text("删除")').click()
        await page.get_by_role('button', name="删除", exact=True).click()
        file_input = page.locator('input[type="file"]')
        await file_input.set_input_files(self.file_path)

    async def _add_short_title(self, page: Page):
        short_title_element = page.get_by_text("短标题", exact=True).locator("..").locator(
            "xpath=following-sibling::div").locator('span input[type="text"]')
        if await short_title_element.count():
            short_title = format_str_for_short_title(self.title)
            await short_title_element.fill(short_title)

    async def _click_publish(self, page: Page):
        while True:
            try:
                publish_button = page.locator('div.form-btns button:has-text("发表")')
                if await publish_button.count():
                    await publish_button.click()
                await page.wait_for_url("https://channels.weixin.qq.com/platform/post/list", timeout=5000)
                weixinshipinhao_logger.success("  [-]视频发布成功")
                break
            except Exception as e:
                current_url = page.url
                if "https://channels.weixin.qq.com/platform/post/list" in current_url:
                    weixinshipinhao_logger.success("  [-]视频发布成功")
                    break
                weixinshipinhao_logger.error(f"  [-] Exception: {e}")
                weixinshipinhao_logger.info("  [-] 视频正在发布中...")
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

            await page.goto("https://channels.weixin.qq.com/platform/post/create")
            try:
                await page.wait_for_selector('div.title-name:has-text("微信小店")', timeout=5000)
                weixinshipinhao_logger.error("[+] 等待5秒 cookie 失效")
                return False
            except:
                weixinshipinhao_logger.success("[+] cookie 有效")
                return True
    except Exception as e:
        weixinshipinhao_logger.error(f"Cookie验证失败: {e}")
        return False
