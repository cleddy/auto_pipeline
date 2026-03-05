import asyncio
import json
import time
from pathlib import Path
from typing import Dict, Any, Optional
from playwright.async_api import async_playwright, Playwright, Page
from jimeng.uploaders.conf import (
    LOCAL_CHROME_PATH,
    LOCAL_CHROME_HEADLESS,
    COOKIES_DIR,
    OUTPUT_DIR,
    DEFAULT_PROMPT,
    DEFAULT_NEGATIVE_PROMPT
)
from jimeng.uploaders.utils.base_social_media import set_init_script
from jimeng.uploaders.utils.log import jimeng_video_logger
import httpx


def normalize_url(url: str) -> str:
    if url.startswith('//'):
        return 'https:' + url
    return url


JIMENG_VIDEO_URL = "https://jimeng.jianying.com/ai-tool/generate?type=video"


class JimengVideoUploader:
    def __init__(
        self,
        cookies_path: str = None,
        local_executable_path: str = None,
        headless: bool = None
    ):
        if cookies_path:
            self.cookies_path = Path(cookies_path)
        else:
            self.cookies_path = COOKIES_DIR / "jimeng_video_uploader" / "account.json"

        self.local_executable_path = local_executable_path or LOCAL_CHROME_PATH
        self.headless = headless if headless is not None else LOCAL_CHROME_HEADLESS
        self.browser = None
        self.context = None
        self.page = None
        self._initial_button_count = 0
        self._initial_img_count = 0
        self._seq_id = 3
        self._current_prompt = ""
        self._original_prompt = ""

    async def upload(self, image_path: str, prompt: str, negative_prompt: str = "", 
                     model: str = "seedance_2.0", mode: str = "all") -> Dict[str, Any]:
        try:
            if not self.cookies_path.exists():
                jimeng_video_logger.error(f"Cookie文件不存在: {self.cookies_path}")
                return {"success": False, "message": f"Cookie文件不存在，请先获取即梦AI Cookie"}

            image_file = Path(image_path)
            if not image_file.exists():
                return {"success": False, "message": f"素材文件不存在: {image_path}"}

            jimeng_video_logger.info(f"[+] 正在上传到即梦AI视频: {image_file.name}")
            jimeng_video_logger.info(f"    模型: {model}, 模式: {mode}")

            async with async_playwright() as p:
                result = await self._process_video(p, image_file, prompt, negative_prompt, model, mode)
                if result.get("saved_paths"):
                    result["success"] = True
                    result["message"] = "处理完成"
                    jimeng_video_logger.success(f"[+] {image_file.name} 处理完成")
                    return result

            jimeng_video_logger.success(f"[+] {image_file.name} 处理完成")
            return {"success": True, "message": "处理完成"}
        except Exception as e:
            jimeng_video_logger.error(f"处理失败: {str(e)}")
            return {"success": False, "message": str(e)}

    async def _launch_browser(self, playwright: Playwright):
        if self.local_executable_path:
            return await playwright.chromium.launch(
                headless=self.headless,
                executable_path=self.local_executable_path
            )
        return await playwright.chromium.launch(headless=self.headless)

    async def _process_video(self, playwright: Playwright, image_file: Path, prompt: str, negative_prompt: str, model: str = "seedance_2.0", mode: str = "all"):
        browser = await self._launch_browser(playwright)
        context = await browser.new_context(
            storage_state=str(self.cookies_path),
            viewport={"width": 1280, "height": 720}
        )
        context = await set_init_script(context)
        page = await context.new_page()
        
        page.on("dialog", lambda dialog: dialog.dismiss())

        await self._goto_generation_page(page)

        await self._select_model_and_mode(page, model, mode)

        await self._upload_video(page, image_file)

        await self._fill_prompt(page, prompt, negative_prompt)

        await self._submit_generation(page)

        result = await self._wait_for_result(page)

        if not result.get("success"):
            jimeng_video_logger.error(f"[-] 生成失败: {result.get('message')}")
            await context.storage_state(path=str(self.cookies_path))
            await context.close()
            await browser.close()
            return result

        if result.get("videos"):
            saved_paths = []
            safe_prompt = "".join(c for c in self._original_prompt if c.isalnum() or c in (' ', '-', '_')).strip()[:20]
            for idx, video_url in enumerate(result["videos"]):
                save_path = OUTPUT_DIR / f"[{self._seq_id}]{safe_prompt}_{idx}.mp4"
                try:
                    path = await self._download_video(video_url, str(save_path), page)
                    saved_paths.append(path)
                except Exception as e:
                    jimeng_video_logger.error(f"下载第{idx+1}个视频失败: {e}")

            result["saved_paths"] = saved_paths

        self._seq_id += 1
        
        await context.storage_state(path=str(self.cookies_path))
        await context.close()
        await browser.close()

        return result

    async def _goto_generation_page(self, page: Page):
        await page.goto(JIMENG_VIDEO_URL)
        jimeng_video_logger.info(f"[-] 正在打开即梦AI视频生成页面...")

        try:
            await page.wait_for_load_state("networkidle", timeout=60000)
        except:
            jimeng_video_logger.warning("等待网络空闲超时，尝试继续...")
            try:
                await page.wait_for_load_state("domcontentloaded", timeout=30000)
            except:
                jimeng_video_logger.warning("等待DOM加载超时")
        
        await asyncio.sleep(3)

        login_indicators = await page.query_selector_all('text=登录')
        if login_indicators:
            jimeng_video_logger.error("[-] Cookie已失效，需要重新登录")
            raise Exception("Cookie已失效，请重新获取即梦AI Cookie")

        jimeng_video_logger.info("[+] 页面加载完成")

    async def _select_model_and_mode(self, page: Page, model: str = "seedance_2.0", mode: str = "all"):
        jimeng_video_logger.info(f"[-] 正在选择模型和模式: {model}, {mode}")
        
        await asyncio.sleep(2)
        
        model_selectors = [
            'div[role="button"]:has-text("Seedance 2.0")',
            'div:has-text("Seedance 2.0")',
            '[class*="model"]:has-text("Seedance")',
            'span:has-text("Seedance 2.0")',
        ]
        
        if model == "seedance_2.0":
            for selector in model_selectors:
                try:
                    elem = await page.query_selector(selector)
                    if elem and await elem.is_visible():
                        await elem.click()
                        jimeng_video_logger.info(f"[+] 已选择模型: Seedance 2.0")
                        await asyncio.sleep(1)
                        break
                except:
                    continue
        
        mode_mapping = {
            "all": ["全能参考", "全部参考"],
            "first_last": ["首尾帧", "首帧+尾帧"],
            "first": ["首帧"],
            "last": ["尾帧"]
        }
        
        target_modes = mode_mapping.get(mode, ["全能参考"])
        
        for target_mode in target_modes:
            mode_selectors = [
                f'div[role="button"]:has-text("{target_mode}")',
                f'div:has-text("{target_mode}")',
                f'span:has-text("{target_mode}")',
                f'button:has-text("{target_mode}")',
            ]
            for selector in mode_selectors:
                try:
                    elem = await page.query_selector(selector)
                    if elem and await elem.is_visible():
                        await elem.click()
                        jimeng_video_logger.info(f"[+] 已选择模式: {target_mode}")
                        await asyncio.sleep(1)
                        break
                except:
                    continue

    async def _upload_video(self, page: Page, image_file: Path):
        jimeng_video_logger.info(f"[-] 正在上传素材: {image_file.name}")

        upload_selectors = [
            'input[type="file"]',
            'div[class*="upload"] input',
            'input[class*="upload"]',
        ]

        uploaded = False
        for selector in upload_selectors:
            try:
                elements = await page.query_selector_all(selector)
                for elem in elements:
                    is_visible = await elem.is_visible()
                    if is_visible:
                        await elem.set_input_files(str(image_file))
                        jimeng_video_logger.info(f"[+] 已选择素材文件")
                        uploaded = True
                        break
                if uploaded:
                    break
            except:
                continue

        if not uploaded:
            jimeng_video_logger.warning("未找到上传输入框，尝试点击上传区域...")
            click_selectors = [
                'div[class*="upload"]',
                'button[class*="upload"]',
                'span:has-text("上传")',
                'div:has-text("上传")',
            ]
            for selector in click_selectors:
                try:
                    element = await page.query_selector(selector)
                    if element and await element.is_visible():
                        await element.click()
                        jimeng_video_logger.info(f"[+] 点击上传区域成功")
                        await asyncio.sleep(1)
                        break
                except:
                    continue

            file_input = page.locator('input[type="file"]').first
            await file_input.set_input_files(str(image_file))

        jimeng_video_logger.info("[-] 等待素材上传完成...")

        upload_done = False
        for _ in range(60):
            await asyncio.sleep(1)
            try:
                uploaded_indicator = await page.query_selector_all('text=上传成功')
                if uploaded_indicator:
                    jimeng_video_logger.info("[+] 素材上传成功!")
                    upload_done = True
                    break

                progress = await page.query_selector_all('text=上传中')
                if progress:
                    jimeng_video_logger.info("  [-] 素材上传中...")
                
                check_icon = await page.query_selector_all('.check-icon, [class*="success"], svg[class*="check"]')
                if check_icon:
                    jimeng_video_logger.info("[+] 检测到成功标识!")
                    upload_done = True
                    break
                    
                img_preview = await page.query_selector_all('img[src*="blob"], image[src*="blob"]')
                if img_preview and len(img_preview) > 0:
                    for img in img_preview:
                        if await img.is_visible():
                            jimeng_video_logger.info("[+] 检测到图片预览，上传完成!")
                            upload_done = True
                            break
                    if upload_done:
                        break
                        
            except Exception as e:
                pass
                
        if not upload_done:
            jimeng_video_logger.warning("未检测到上传成功标识，尝试继续...")
        
        await asyncio.sleep(3)

        try:
            close_btn = page.locator('button[class*="close"], div[class*="close"], [class*="close-btn"], button:has-text("取消")')
            if await close_btn.count() > 0:
                await close_btn.first.click(force=True)
                jimeng_video_logger.info("[+] 已关闭文件选择框")
                await asyncio.sleep(1)
        except:
            pass

    async def _fill_prompt(self, page: Page, prompt: str, negative_prompt: str = ""):
        # marked_prompt = f"[{self._seq_id}]{prompt}"
        marked_prompt = prompt
        self._current_prompt = marked_prompt
        self._original_prompt = prompt
        
        jimeng_video_logger.info(f"[-] 正在填写提示词: {prompt[:50]}...")

        prompt_input = None
        prompt_selectors = [
            'textarea[placeholder*="描述"]',
            'input[placeholder*="描述"]',
            'textarea[class*="prompt"]',
            'div[contenteditable="true"]',
            'textarea',
        ]

        for selector in prompt_selectors:
            try:
                elements = await page.query_selector_all(selector)
                for elem in elements:
                    is_visible = await elem.is_visible()
                    if is_visible:
                        prompt_input = elem
                        break
                if prompt_input:
                    break
            except:
                continue

        if prompt_input:
            await prompt_input.fill(marked_prompt)
            jimeng_video_logger.info("[+] 提示词填写成功")
        else:
            jimeng_video_logger.warning("未找到提示词输入框")

        if negative_prompt:
            jimeng_video_logger.info(f"[-] 正在填写负面提示词...")
            negative_selectors = [
                'textarea[placeholder*="不要"]',
                'input[placeholder*="不要"]',
                'textarea[class*="negative"]',
            ]

            for selector in negative_selectors:
                try:
                    elem = await page.query_selector(selector)
                    if elem and await elem.is_visible():
                        await elem.fill(negative_prompt)
                        jimeng_video_logger.info("[+] 负面提示词填写成功")
                        break
                except:
                    continue

    async def _submit_generation(self, page: Page):
        jimeng_video_logger.info("[-] 正在点击生成按钮...")

        generate_button = None
        button_selectors = [
            'button.lv-btn-primary',
            'button.lv-btn-primary:not([disabled])',
            'button[class*="lv-btn-primary"]',
            'button:has-text("生成")',
            'button:has-text("开始生成")',
            '.lv-btn-primary',
        ]

        for selector in button_selectors:
            try:
                elements = await page.query_selector_all(selector)
                for elem in elements:
                    is_visible = await elem.is_visible()
                    is_disabled = await elem.is_disabled()
                    if is_visible:
                        jimeng_video_logger.info(f"找到按钮: {selector}, disabled={is_disabled}")
                        if not is_disabled:
                            generate_button = elem
                            break
                if generate_button:
                    break
            except Exception as e:
                jimeng_video_logger.debug(f"尝试选择器 {selector} 失败: {e}")
                continue

        if generate_button:
            await generate_button.click()
            jimeng_video_logger.info("[+] 已点击生成按钮")
        else:
            jimeng_video_logger.warning("未找到可点击的生成按钮，尝试等待...")
            await asyncio.sleep(2)
            all_buttons = await page.query_selector_all("button")
            for btn in all_buttons:
                try:
                    text = await btn.inner_text()
                    cls = await btn.get_attribute("class")
                    if "lv-btn-primary" in (cls or ""):
                        disabled = await btn.is_disabled()
                        if not disabled:
                            await btn.click()
                            jimeng_video_logger.info(f"[+] 点击按钮成功: {text[:20]}")
                            break
                except:
                    pass

        await self._record_initial_state(page)

    async def _record_initial_state(self, page: Page):
        reedit_buttons = await page.query_selector_all('text=重新编辑')
        again_buttons = await page.query_selector_all('text=再次生成')
        self._initial_button_count = len(reedit_buttons) + len(again_buttons)
        
        all_imgs = await page.query_selector_all('img')
        self._initial_img_count = 0
        for img in all_imgs:
            try:
                src = await img.get_attribute('src')
                if src and 'http' in src and 'data:' not in src:
                    self._initial_img_count += 1
            except:
                pass
        
        jimeng_video_logger.info(f"[-] 记录初始状态: 按钮数量={self._initial_button_count}")

    async def _wait_for_result(self, page: Page, timeout: int = 600) -> Dict[str, Any]:
        start_time = time.time()

        jimeng_video_logger.info("[-] 等待视频生成完成...")

        while time.time() - start_time < timeout:
            await asyncio.sleep(5)

            try:
                complete_indicators = await page.query_selector_all('text=生成完成')
                if complete_indicators:
                    jimeng_video_logger.info("[+] 检测到生成完成!")
                    break
                
                target_div = await page.query_selector('div[data-index="0"]')
                if target_div:
                    reedit_btn = await target_div.query_selector('text=重新编辑')
                    if reedit_btn:
                        is_visible = await reedit_btn.is_visible()
                        if is_visible:
                            jimeng_video_logger.info("[+] 检测到生成成功! 在data-index=0区块中找到'重新编辑'按钮")
                            break

                progress_texts = await page.query_selector_all('text=生成中')
                if progress_texts:
                    elapsed = int(time.time() - start_time)
                    if elapsed % 30 == 0:
                        jimeng_video_logger.info(f"  [-] 正在生成... ({elapsed}s)")
            except Exception as e:
                jimeng_video_logger.debug(f"检查进度时出错: {e}")

        if time.time() - start_time >= timeout:
            jimeng_video_logger.warning("等待生成结果超时")
            return {"success": False, "message": "等待生成结果超时"}

        jimeng_video_logger.info("[+] 等待视频渲染完成...")
        await asyncio.sleep(5)

        return await self._extract_result(page)

    async def _extract_result(self, page: Page) -> Dict[str, Any]:
        jimeng_video_logger.info("[-] 正在提取生成结果...")

        try:
            result_videos = []
            
            target_div = await page.query_selector('div[data-index="0"]')
            if target_div:
                jimeng_video_logger.info("[+] 找到 data-index=0 区块，正在提取视频...")
                video_elements = await target_div.query_selector_all('video')
                
                for video in video_elements:
                    try:
                        video_visible = await video.is_visible()
                        if not video_visible:
                            continue
                        src = await video.get_attribute('src')
                        if src:
                            src = normalize_url(src)
                            if src not in result_videos:
                                result_videos.append(src)
                                is_blob = src.startswith('blob:')
                                jimeng_video_logger.info(f"[+] 在data-index=0区块中找到视频: {'blob URL' if is_blob else src[:80]}...")
                    except:
                        continue
                
                if not result_videos:
                    source_elements = await target_div.query_selector_all('video source')
                    for source in source_elements:
                        try:
                            src = await source.get_attribute('src')
                            if src:
                                src = normalize_url(src)
                                if src not in result_videos:
                                    result_videos.append(src)
                                    jimeng_video_logger.info(f"[+] 在data-index=0区块中找到视频(source): {src[:80]}...")
                        except:
                            continue
            else:
                jimeng_video_logger.warning("未找到 data-index=0 区块")

            if result_videos:
                jimeng_video_logger.info(f"[+] 共找到 {len(result_videos)} 个结果视频")
                return {
                    "success": True,
                    "message": "获取结果成功",
                    "videos": result_videos
                }
            else:
                jimeng_video_logger.warning("未找到生成的视频")
                return {"success": False, "message": "未找到生成的视频"}

        except Exception as e:
            jimeng_video_logger.error(f"提取结果失败: {str(e)}")
            return {"success": False, "message": str(e)}

    async def _download_video(self, url: str, save_path: str, page: Page = None) -> str:
        save_path = Path(save_path)
        save_path.parent.mkdir(parents=True, exist_ok=True)

        if url.startswith('blob:'):
            if page:
                jimeng_video_logger.info("[+] 检测到blob URL，尝试通过浏览器下载...")
                try:
                    video_blob_data = await page.evaluate(f"""
                        async () => {{
                            const response = await fetch('{url}');
                            const blob = await response.blob();
                            return await new Promise((resolve) => {{
                                const reader = new FileReader();
                                reader.onloadend = () => resolve(reader.result);
                                reader.readAsDataURL(blob);
                            }});
                        }}
                    """)
                    if video_blob_data and video_blob_data.startswith('data:video'):
                        import base64
                        header, b64data = video_blob_data.split(',', 1)
                        video_bytes = base64.b64decode(b64data)
                        with open(save_path, 'wb') as f:
                            f.write(video_bytes)
                        jimeng_video_logger.info(f"[+] Blob视频已保存到: {save_path}")
                        return str(save_path)
                except Exception as e:
                    jimeng_video_logger.error(f"Blob下载失败: {str(e)}")
                    raise
            else:
                jimeng_video_logger.error("Blob URL需要浏览器上下文才能下载")
                raise Exception("Blob URL需要浏览器上下文才能下载")

        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(url, timeout=120.0)
                response.raise_for_status()

                with open(save_path, 'wb') as f:
                    f.write(response.content)

            jimeng_video_logger.info(f"[+] 视频已保存到: {save_path}")
            return str(save_path)

        except Exception as e:
            jimeng_video_logger.error(f"视频下载失败: {str(e)}")
            raise

    async def auto_generate(
        self,
        image_path: str,
        prompt: str = None,
        negative_prompt: str = None,
        timeout: int = 300
    ) -> Dict[str, Any]:
        try:
            if not prompt:
                prompt = DEFAULT_PROMPT
            if not negative_prompt:
                negative_prompt = DEFAULT_NEGATIVE_PROMPT

            if not prompt:
                return {"success": False, "message": "请提供提示词(prompt)"}

            jimeng_video_logger.info(f"[+] 开始生成流程: {Path(image_path).name}")

            return await self.upload(image_path, prompt, negative_prompt)

        except Exception as e:
            jimeng_video_logger.error(f"自动生成失败: {str(e)}")
            return {"success": False, "message": str(e)}


async def cookie_auth(cookies_path: str = None) -> bool:
    if not cookies_path:
        cookies_path = COOKIES_DIR / "jimeng_video_uploader" / "account.json"
    else:
        cookies_path = Path(cookies_path)

    if not cookies_path.exists():
        return False

    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=LOCAL_CHROME_HEADLESS)
            context = await browser.new_context(storage_state=str(cookies_path))
            context = await set_init_script(context)
            page = await context.new_page()

            await page.goto(JIMENG_VIDEO_URL)
            try:
                await page.wait_for_load_state("networkidle", timeout=5000)
            except:
                jimeng_video_logger.info("[+] 等待5秒 cookie 失效")
                await context.close()
                await browser.close()
                return False

            login_elements = await page.query_selector_all('text=登录')
            if login_elements:
                jimeng_video_logger.info("[+] Cookie已失效")
                return False
            else:
                jimeng_video_logger.info("[+] Cookie有效")
                return True
    except Exception as e:
        jimeng_video_logger.error(f"Cookie验证失败: {e}")
        return False
