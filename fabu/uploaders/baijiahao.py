import asyncio
from pathlib import Path
from typing import Dict, Any, Optional, List
from playwright.async_api import async_playwright, Playwright, Page
from fabu.uploaders.utils.log import baijiahao_logger
from fabu.uploaders.utils.base_social_media import set_init_script
from fabu.uploaders.conf import LOCAL_CHROME_PATH, LOCAL_CHROME_HEADLESS


class BaijiahaoUploader:
    def __init__(self, cookies_path: str = "cookies/baijiahao_uploader/account.json"):
        self.cookies_path = Path(cookies_path)
        self.local_executable_path = LOCAL_CHROME_PATH
        self.headless = LOCAL_CHROME_HEADLESS
        self.title = ""
        self.file_path = ""

    async def upload(self, video_path: str, title: str, description: str = "", tags: Optional[List[str]] = None) -> Dict[str, Any]:
        try:
            if not self.cookies_path.exists():
                baijiahao_logger.error(f"Cookie文件不存在: {self.cookies_path}")
                return {"success": False, "message": f"Cookie文件不存在，请先获取百家号Cookie"}

            video_file = Path(video_path)
            if not video_file.exists():
                return {"success": False, "message": f"视频文件不存在: {video_path}"}

            self.title = title
            self.file_path = video_file

            baijiahao_logger.info(f"[+] 正在上传到百家号: {title}")

            async with async_playwright() as p:
                await self._upload_video(p, video_file, title, description, tags or [])

            baijiahao_logger.success(f"[+] {video_file.name} 上传成功")
            return {"success": True, "message": "上传成功"}
        except Exception as e:
            baijiahao_logger.error(f"上传失败: {str(e)}")
            return {"success": False, "message": str(e)}

    async def _launch_browser(self, playwright: Playwright):
        if self.local_executable_path:
            return await playwright.chromium.launch(
                headless=self.headless,
                executable_path=self.local_executable_path
            )
        return await playwright.chromium.launch(headless=self.headless)

    async def _goto_upload_page(self, page: Page):
        await page.goto("https://baijiahao.baidu.com/builder/rc/edit?type=videoV2", timeout=60000)
        baijiahao_logger.info(f"[-] 正在打开上传页面...")

        await page.wait_for_url("https://baijiahao.baidu.com/builder/rc/edit?type=videoV2", timeout=60000)

        await asyncio.sleep(2)

        if await page.get_by_text('注册/登录百家号').count() > 0:
            baijiahao_logger.error("[-] Cookie已失效，需要重新登录")
            raise Exception("Cookie已失效，请重新获取百家号Cookie")

    async def _upload_video(self, playwright: Playwright, video_file: Path, title: str, description: str, tags: List[str]):
        browser = await self._launch_browser(playwright)
        context = await browser.new_context(
            storage_state=str(self.cookies_path),
            viewport={"width": 1600, "height": 900},
            user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/127.0.4324.150 Safari/537.36'
        )
        await context.grant_permissions(['geolocation'])
        page = await context.new_page()

        await self._goto_upload_page(page)

        await self._upload(page, video_file)

        await self._wait_form_ready(page)

        await self._fill_title(page, title, description, tags)

        await self._wait_upload_done(page)

        await self._publish(page)

        await context.storage_state(path=str(self.cookies_path))
        await context.close()
        await browser.close()

    async def _upload(self, page: Page, video_file: Path):
        baijiahao_logger.info("[-] 正在选择视频文件...")
        
        upload_input = page.locator("div[class^='video-main-container'] input[type='file']")
        
        try:
            await upload_input.wait_for(state="visible", timeout=10000)
        except:
            baijiahao_logger.info("[-] 尝试备用定位方式...")
            upload_input = page.locator("input[type='file']").first
        
        await upload_input.set_input_files(str(video_file))
        baijiahao_logger.info("[+] 已选择视频文件")

    async def _wait_form_ready(self, page: Page):
        while True:
            try:
                await page.wait_for_selector("div#formMain:visible", timeout=5000)
                baijiahao_logger.info("[+] 已进入视频发布页面")
                break
            except:
                baijiahao_logger.info("[-] 正在等待进入视频发布页面...")
                await asyncio.sleep(0.5)

    async def _fill_title(self, page: Page, title: str, description: str, tags: List[str]):
        await asyncio.sleep(1)
        baijiahao_logger.info("[-] 正在填充标题...")

        content = title
        # 50个字受限
        #if description:
        #    content += "\n" + description

        title_input = page.locator('[aria-placeholder="添加标题获得更多推荐"]')
        
        await title_input.scroll_into_view_if_needed()
        await asyncio.sleep(0.5)
        
        await title_input.click()
        await page.keyboard.press("Control+KeyA")
        await page.keyboard.press("Delete")
        await title_input.fill(content)
        baijiahao_logger.info(f"[+] 标题填充成功: {content}")

        await asyncio.sleep(0.5)
        
        for tag in tags:
            await page.keyboard.type(f"#{tag}# ")
            await asyncio.sleep(0.5)

        baijiahao_logger.info(f"[-] 已添加标题和 {len(tags)} 个话题")

    async def _wait_upload_done(self, page: Page):
        baijiahao_logger.info("[-] 等待视频上传完成...")

        while True:
            upload_failed = await page.locator('div .cover-overlay:has-text("上传失败")').count()
            if upload_failed:
                baijiahao_logger.error("[-] 发现上传出错了...")
                raise Exception("视频上传失败")

            uploading = await page.locator('div .cover-overlay:has-text("上传中")').count()
            if uploading:
                baijiahao_logger.info("[-] 正在上传视频中...")
                await asyncio.sleep(2)
                continue

            if not uploading and not upload_failed:
                baijiahao_logger.success("[-] 视频上传完毕")
                break

        baijiahao_logger.info("[-] 等待封面生成...")
        while True:
            if await page.locator("div.cheetah-spin-container img").count():
                baijiahao_logger.info("[+] 封面已生成")
                break
            else:
                await asyncio.sleep(3)

    async def _publish(self, page: Page):
        baijiahao_logger.info("[-] 正在发布视频...")

        try:
            await asyncio.sleep(2)
            publish_button = page.get_by_role("button", name="发布", exact=True)
            if await publish_button.count() > 0:
                await publish_button.click()
                baijiahao_logger.info("[+] 已点击发布按钮")
            
            await asyncio.sleep(3)
            
            if await page.locator('div.passMod_dialog-container >> text=百度安全验证:visible').count():
                baijiahao_logger.error("[-] 出现验证，退出")
                raise Exception("出现百度安全验证，发布失败")
            
            await page.wait_for_url("**baijiahao.baidu.com/builder/rc/**", timeout=15000)
            baijiahao_logger.success("[-] 视频发布成功")
        except Exception as e:
            baijiahao_logger.info(f"[-] 发布过程: {e}")
            baijiahao_logger.success("[-] 视频发布完成（可能）")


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

            await page.goto("https://baijiahao.baidu.com/builder/rc/home")
            await page.wait_for_timeout(timeout=5000)

            if await page.get_by_text('注册/登录百家号').count():
                baijiahao_logger.error("[-] Cookie已失效")
                await context.close()
                await browser.close()
                return False
            else:
                baijiahao_logger.success("[+] cookie 有效")
                await context.close()
                await browser.close()
                return True
    except Exception as e:
        baijiahao_logger.error(f"Cookie验证失败: {e}")
        return False
