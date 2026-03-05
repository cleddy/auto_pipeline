import asyncio
from pathlib import Path
from typing import Dict, Any, Optional, List
from playwright.async_api import async_playwright, Playwright, Page, expect
from fabu.uploaders.utils.log import xiaohongshu_logger
from fabu.uploaders.utils.base_social_media import set_init_script
from fabu.uploaders.conf import LOCAL_CHROME_PATH, LOCAL_CHROME_HEADLESS


class XiaohongshuUploader:
    def __init__(self, cookies_path: str = "cookies/xiaohongshu_uploader/account.json"):
        self.cookies_path = Path(cookies_path)
        self.local_executable_path = LOCAL_CHROME_PATH
        self.headless = LOCAL_CHROME_HEADLESS

    async def upload(self, video_path: str, title: str, description: str = "", tags: Optional[List[str]] = None) -> Dict[str, Any]:
        try:
            if not self.cookies_path.exists():
                xiaohongshu_logger.error(f"Cookie文件不存在: {self.cookies_path}")
                return {"success": False, "message": f"Cookie文件不存在，请先获取小红书Cookie"}

            video_file = Path(video_path)
            if not video_file.exists():
                return {"success": False, "message": f"视频文件不存在: {video_path}"}

            xiaohongshu_logger.info(f"[+] 正在上传到小红书: {title}")
            
            async with async_playwright() as p:
                browser = await self._launch_browser(p)
                context = await browser.new_context(
                    viewport={"width": 1600, "height": 900},
                    storage_state=str(self.cookies_path)
                )
                context = await set_init_script(context)
                page = await context.new_page()

                await self._upload_video(page, video_file, title, description, tags or [])
                
                await context.storage_state(path=str(self.cookies_path))
                await context.close()
                await browser.close()

            xiaohongshu_logger.success(f"[+] {video_file.name} 上传成功")
            return {"success": True, "message": "上传成功"}
        except Exception as e:
            xiaohongshu_logger.error(f"上传失败: {str(e)}")
            return {"success": False, "message": str(e)}

    async def _launch_browser(self, playwright: Playwright):
        if self.local_executable_path:
            return await playwright.chromium.launch(
                headless=self.headless,
                executable_path=self.local_executable_path
            )
        return await playwright.chromium.launch(headless=self.headless)

    async def _upload_video(self, page: Page, video_file: Path, title: str, description: str, tags: List[str]):
        await page.goto("https://creator.xiaohongshu.com/publish/publish?from=homepage&target=video")
        xiaohongshu_logger.info(f'[-] 正在打开上传页面...')
        
        await page.wait_for_url("https://creator.xiaohongshu.com/publish/publish?from=homepage&target=video", timeout=30000)
        
        await page.locator("div[class^='upload-content'] input[class='upload-input']").set_input_files(str(video_file))
        
        xiaohongshu_logger.info(f'  [-] 等待视频上传完成...')
        
        max_wait = 300
        waited = 0
        while waited < max_wait:
            try:
                await asyncio.sleep(2)
                waited += 2
                
                preview_new = page.locator('.preview-new, [class*="preview"]')
                if await preview_new.count() > 0:
                    stage_elements = await preview_new.locator('div.stage, [class*="stage"]').all()
                    for stage in stage_elements:
                        text_content = await stage.text_content() or ""
                        if '上传成功' in text_content or '视频' in text_content:
                            xiaohongshu_logger.info("[+] 检测到上传成功标识!")
                            break
                    else:
                        xiaohongshu_logger.info(f"  [-] 等待上传完成... ({waited}s)")
                        continue
                    break
                
                edit_container = page.locator('.edit-container, [class*="edit-container"]')
                if await edit_container.count() > 0:
                    xiaohongshu_logger.info("[+] 检测到编辑区域，上传完成!")
                    break
                
                cover_preview = page.locator('.cover-preview, [class*="cover"], img[src*="blob"]')
                if await cover_preview.count() > 0:
                    xiaohongshu_logger.info("[+] 检测到封面预览，上传完成!")
                    break
                
                xiaohongshu_logger.info(f"  [-] 等待上传完成... ({waited}s)")
                    
            except Exception as e:
                xiaohongshu_logger.info(f"  [-] 检测过程: {str(e)[:50]}")
                await asyncio.sleep(1)
                waited += 1


        await asyncio.sleep(1)
        xiaohongshu_logger.info(f'  [-] 正在填充标题和话题...')
        
        title_container = page.locator('div.edit-container').locator('input.d-text')
        if await title_container.count():
            await title_container.fill(title)
            xiaohongshu_logger.info("[+] 标题填充成功")
        else:
            xiaohongshu_logger.info("[+] 标题填充不成功(请检查官网元素更新)")


        content_container = page.locator('.tiptap.ProseMirror')
        if await content_container.count():
            await content_container.click()
            await page.keyboard.press("Control+KeyA")
            await page.keyboard.press("Delete")
            await page.keyboard.type(description)
            await page.keyboard.press("Enter")
            
            for tag in tags:
                await page.keyboard.type(f"#{tag}")
                await page.keyboard.press("Space")
            
            xiaohongshu_logger.info(f"[+] 内容填充成功")
        else:
            xiaohongshu_logger.info("[+] 内容填充不成功(请检查官网元素更新)")

        xiaohongshu_logger.info(f'总共添加{len(tags)}个话题')

        await asyncio.sleep(2)
        
        try:
            original_switch = page.locator('.original-wrapper .d-switch-simulator')
            if await original_switch.count() > 0:
                await original_switch.click(force=True)
                xiaohongshu_logger.info("[+] 模拟点击原创声明")
                await asyncio.sleep(0.5)
        except Exception as e:
            xiaohongshu_logger.info(f"[+] 原创声明点击失败: {str(e)[:50]}")
        
        try:
            checkbox = page.locator('.originalContainer .d-checkbox-simulator')
            if await checkbox.count() > 0:
                await checkbox.click(force=True)
                await asyncio.sleep(0.5)
        except:
            pass
            
        try:
            original_btn = page.locator('button:has-text("声明原创")')
            if await original_btn.count() > 0:
                await original_btn.click(force=True)
                await asyncio.sleep(0.5)
        except:
            pass
        
        xiaohongshu_logger.info("[+] 等待发布按钮可用...")
        await asyncio.sleep(3)
        
        max_publish_retry = 30
        for i in range(max_publish_retry):
            try:
                publish_btn = page.locator('button:has-text("发布")')
                if await publish_btn.count() > 0:
                    is_disabled = await publish_btn.is_disabled()
                    if not is_disabled:
                        await publish_btn.click(force=True)
                        xiaohongshu_logger.info("[+] 点击发布按钮")
                        await asyncio.sleep(2)
                        
                        try:
                            await page.wait_for_url(
                                "https://creator.xiaohongshu.com/publish/success?**",
                                timeout=5000
                            )
                            xiaohongshu_logger.success("  [-] 视频发布成功")
                            return
                        except:
                            xiaohongshu_logger.info(f"  [-] 等待发布确认... ({i+1})")
                    else:
                        xiaohongshu_logger.info(f"  [-] 发布按钮仍被禁用，等待... ({i+1})")
                else:
                    xiaohongshu_logger.info(f"  [-] 未找到发布按钮... ({i+1})")
                    
                await asyncio.sleep(1)
            except Exception as e:
                xiaohongshu_logger.info(f"  [-] 发布过程出错: {str(e)[:50]}")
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
            
            await page.goto("https://creator.xiaohongshu.com/creator-micro/content/upload")
            try:
                await page.wait_for_url("https://creator.xiaohongshu.com/creator-micro/content/upload", timeout=5000)
                if await page.get_by_text('手机号登录').count() or await page.get_by_text('扫码登录').count():
                    return False
                return True
            except:
                return False
            finally:
                await context.close()
                await browser.close()
    except:
        return False
