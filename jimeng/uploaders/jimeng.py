import asyncio
import json
import time
from pathlib import Path
from typing import Dict, Any, Optional
from playwright.async_api import async_playwright, Playwright, Page
from .conf import (
    LOCAL_CHROME_PATH,
    LOCAL_CHROME_HEADLESS,
    JIMENG_URL,
    COOKIES_DIR,
    OUTPUT_DIR,
    DEFAULT_PROMPT,
    DEFAULT_NEGATIVE_PROMPT
)
from .utils.base_social_media import set_init_script
from .utils.log import jimeng_logger
import httpx


class JimengUploader:
    def __init__(
        self,
        cookies_path: str = None,
        local_executable_path: str = None,
        headless: bool = None
    ):
        if cookies_path:
            self.cookies_path = Path(cookies_path)
        else:
            self.cookies_path = COOKIES_DIR / "jimeng_uploader" / "account.json"

        self.local_executable_path = local_executable_path or LOCAL_CHROME_PATH
        self.headless = headless if headless is not None else LOCAL_CHROME_HEADLESS
        self.browser = None
        self.context = None
        self.page = None
        self._initial_button_count = 0
        self._initial_img_count = 0
        self._seq_id = 2
        self._current_prompt = ""
        self._original_prompt = ""

    async def upload(self, image_path: str, prompt: str, negative_prompt: str = "") -> Dict[str, Any]:
        try:
            if not self.cookies_path.exists():
                jimeng_logger.error(f"Cookie文件不存在: {self.cookies_path}")
                return {"success": False, "message": f"Cookie文件不存在，请先获取即梦AI Cookie"}

            image_file = Path(image_path)
            if not image_file.exists():
                return {"success": False, "message": f"图片文件不存在: {image_path}"}

            jimeng_logger.info(f"[+] 正在上传到即梦AI: {image_file.name}")

            async with async_playwright() as p:
                result = await self._process_image(p, image_file, prompt, negative_prompt)
                if result.get("saved_paths"):
                    result["success"] = True
                    result["message"] = "处理完成"
                    jimeng_logger.success(f"[+] {image_file.name} 处理完成")
                    return result

            jimeng_logger.success(f"[+] {image_file.name} 处理完成")
            return {"success": True, "message": "处理完成"}
        except Exception as e:
            jimeng_logger.error(f"处理失败: {str(e)}")
            return {"success": False, "message": str(e)}

    async def _launch_browser(self, playwright: Playwright):
        if self.local_executable_path:
            return await playwright.chromium.launch(
                headless=self.headless,
                executable_path=self.local_executable_path
            )
        return await playwright.chromium.launch(headless=self.headless)

    async def _process_image(self, playwright: Playwright, image_file: Path, prompt: str, negative_prompt: str):
        browser = await self._launch_browser(playwright)
        context = await browser.new_context(
            storage_state=str(self.cookies_path),
            viewport={"width": 1280, "height": 720}
        )
        context = await set_init_script(context)
        page = await context.new_page()
        
        page.on("dialog", lambda dialog: dialog.dismiss())

        await self._goto_generation_page(page)

        await self._upload_image(page, image_file)

        await self._fill_prompt(page, prompt, negative_prompt)

        await self._submit_generation(page)

        result = await self._wait_for_result(page)

        if result.get("images"):
            saved_paths = []
            safe_prompt = "".join(c for c in self._original_prompt if c.isalnum() or c in (' ', '-', '_')).strip()[:20]
            for idx, img_url in enumerate(result["images"]):
                save_path = OUTPUT_DIR / f"[{self._seq_id}]{safe_prompt}_{idx}.jpg"
                try:
                    path = await self._download_image(img_url, str(save_path))
                    saved_paths.append(path)
                except Exception as e:
                    jimeng_logger.error(f"下载第{idx+1}张图片失败: {e}")

            result["saved_paths"] = saved_paths

        self._seq_id += 1
        
        await context.storage_state(path=str(self.cookies_path))
        await context.close()
        await browser.close()

        return result

    async def _goto_generation_page(self, page: Page):
        await page.goto(JIMENG_URL)
        jimeng_logger.info(f"[-] 正在打开即梦AI图片生成页面...")

        try:
            await page.wait_for_load_state("networkidle", timeout=60000)
        except:
            jimeng_logger.warning("等待网络空闲超时，尝试继续...")
            try:
                await page.wait_for_load_state("domcontentloaded", timeout=30000)
            except:
                jimeng_logger.warning("等待DOM加载超时")
        
        await asyncio.sleep(3)

        login_indicators = await page.query_selector_all('text=登录')
        if login_indicators:
            jimeng_logger.error("[-] Cookie已失效，需要重新登录")
            raise Exception("Cookie已失效，请重新获取即梦AI Cookie")

        jimeng_logger.info("[+] 页面加载完成")

    async def _upload_image(self, page: Page, image_file: Path):
        jimeng_logger.info(f"[-] 正在上传图片: {image_file.name}")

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
                        jimeng_logger.info(f"[+] 已选择图片文件")
                        uploaded = True
                        break
                if uploaded:
                    break
            except:
                continue

        if not uploaded:
            jimeng_logger.warning("未找到上传输入框，尝试点击上传区域...")
            click_selectors = [
                'div[class*="upload"]',
                'button[class*="upload"]',
                'span:has-text("上传图片")',
                'div:has-text("上传图片")',
            ]
            for selector in click_selectors:
                try:
                    element = await page.query_selector(selector)
                    if element and await element.is_visible():
                        await element.click()
                        jimeng_logger.info(f"[+] 点击上传区域成功")
                        await asyncio.sleep(1)
                        break
                except:
                    continue

            file_input = page.locator('input[type="file"]').first
            await file_input.set_input_files(str(image_file))

        jimeng_logger.info("[-] 等待图片上传完成...")

        file_input = None
        for selector in ['input[type="file"]']:
            try:
                file_input = page.locator(selector).first
                if await file_input.count() > 0:
                    break
            except:
                pass

        for _ in range(30):
            await asyncio.sleep(1)

            try:
                await page.keyboard.press('Escape')
            except:
                pass

            try:
                dialog_overlay = await page.query_selector('[class*="dialog"], [class*="modal"], [class*="overlay"]')
                if dialog_overlay:
                    await dialog_overlay.click(position={"x": 10, "y": 10})
            except:
                pass

            try:
                body = await page.query_selector('body')
                if body:
                    await body.click(position={"x": 10, "y": 10})
            except:
                pass

            try:
                uploaded_indicator = await page.query_selector_all('text=上传成功')
                if uploaded_indicator:
                    jimeng_logger.info("[+] 图片上传成功!")
                    for _ in range(3):
                        try:
                            await page.keyboard.press('Escape')
                            await asyncio.sleep(0.3)
                        except:
                            pass
                    break

                progress = await page.query_selector_all('text=上传中')
                if progress:
                    jimeng_logger.info("  [-] 图片上传中...")
            except:
                pass
        else:
            jimeng_logger.warning("未检测到上传成功标识，继续尝试...")
            for _ in range(3):
                try:
                    await page.keyboard.press('Escape')
                    await asyncio.sleep(0.3)
                except:
                    pass

        for _ in range(5):
            try:
                await page.keyboard.press('Escape')
                await asyncio.sleep(0.2)
            except:
                pass

        try:
            await page.click('body', position={"x": 10, "y": 10})
        except:
            pass

        await asyncio.sleep(2)

    async def _fill_prompt(self, page: Page, prompt: str, negative_prompt: str = ""):
        marked_prompt = prompt
        self._current_prompt = marked_prompt
        self._original_prompt = prompt
        
        jimeng_logger.info(f"[-] 正在填写提示词: {prompt[:50]}...")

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
            jimeng_logger.info("[+] 提示词填写成功")
        else:
            jimeng_logger.warning("未找到提示词输入框")

        if negative_prompt:
            jimeng_logger.info(f"[-] 正在填写负面提示词...")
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
                        jimeng_logger.info("[+] 负面提示词填写成功")
                        break
                except:
                    continue

    async def _submit_generation(self, page: Page):
        jimeng_logger.info("[-] 正在点击生成按钮...")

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
                        jimeng_logger.info(f"找到按钮: {selector}, disabled={is_disabled}")
                        if not is_disabled:
                            generate_button = elem
                            break
                if generate_button:
                    break
            except Exception as e:
                jimeng_logger.debug(f"尝试选择器 {selector} 失败: {e}")
                continue

        if generate_button:
            await generate_button.click()
            jimeng_logger.info("[+] 已点击生成按钮")
        else:
            jimeng_logger.warning("未找到可点击的生成按钮，尝试等待...")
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
                            jimeng_logger.info(f"[+] 点击按钮成功: {text[:20]}")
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
        
        jimeng_logger.info(f"[-] 记录初始状态: 按钮数量={self._initial_button_count}, 图片数量={self._initial_img_count}")

    async def _wait_for_result(self, page: Page, timeout: int = 300) -> Dict[str, Any]:
        start_time = time.time()

        jimeng_logger.info("[-] 等待图片生成完成...")

        while time.time() - start_time < timeout:
            await asyncio.sleep(3)

            try:
                complete_indicators = await page.query_selector_all('text=生成完成')
                if complete_indicators:
                    jimeng_logger.info("[+] 检测到生成完成!")
                    break
                
                reedit_buttons = await page.query_selector_all('text=重新编辑')
                again_buttons = await page.query_selector_all('text=再次生成')
                current_button_count = len(reedit_buttons) + len(again_buttons)
                
                if current_button_count > self._initial_button_count:
                    jimeng_logger.info(f"[+] 检测到生成成功! 新增按钮数量: {current_button_count - self._initial_button_count}")
                    break

                progress_texts = await page.query_selector_all('text=生成中')
                if progress_texts:
                    elapsed = int(time.time() - start_time)
                    if elapsed % 10 == 0:
                        jimeng_logger.info(f"  [-] 正在生成... ({elapsed}s)")
            except Exception as e:
                jimeng_logger.debug(f"检查进度时出错: {e}")

        if time.time() - start_time >= timeout:
            jimeng_logger.warning("等待生成结果超时")
            return {"success": False, "message": "等待生成结果超时"}

        await asyncio.sleep(2)

        return await self._extract_result(page)

    async def _extract_result(self, page: Page) -> Dict[str, Any]:
        jimeng_logger.info("[-] 正在提取生成结果...")

        try:
            result_images = []
            
            prompt_text = self._current_prompt
            jimeng_logger.info(f"[-] 正在查找prompt: {prompt_text[:50]}...")
            
            prompt_elements = await page.query_selector_all(f'text={prompt_text}')
            
            if not prompt_elements:
                jimeng_logger.warning(f"未找到包含prompt的元素，回退到旧方法")
                return await self._extract_result_fallback(page)
            
            prompt_elem = prompt_elements[0]
            prompt_box = await prompt_elem.bounding_box()
            if not prompt_box:
                jimeng_logger.warning("无法获取prompt元素位置，回退到旧方法")
                return await self._extract_result_fallback(page)
            
            jimeng_logger.info(f"[+] 找到prompt元素，位置: top={prompt_box['y']}")
            
            reedit_elements = await page.query_selector_all('text=重新编辑')
            
            nearest_reedit = None
            nearest_distance = float('inf')
            reedit_box = None
            
            for elem in reedit_elements:
                box = await elem.bounding_box()
                if box and box['y'] > prompt_box['y']:
                    distance = box['y'] - prompt_box['y']
                    if distance < nearest_distance:
                        nearest_distance = distance
                        nearest_reedit = elem
                        reedit_box = box
            
            if not nearest_reedit:
                jimeng_logger.warning("未找到prompt下方的'重新编辑'按钮，回退到旧方法")
                return await self._extract_result_fallback(page)
            
            jimeng_logger.info(f"[+] 找到'重新编辑'按钮，位置: top={reedit_box['y']}, 距离: {nearest_distance}")
            
            result_images = await self._find_images_in_range(page, prompt_box['y'], reedit_box['y'] + reedit_box['height'])

            if result_images:
                jimeng_logger.info(f"[+] 共找到 {len(result_images)} 张结果图片")
                return {
                    "success": True,
                    "message": "获取结果成功",
                    "images": result_images
                }
            else:
                jimeng_logger.warning("未找到生成的结果图片，回退到旧方法")
                return await self._extract_result_fallback(page)

        except Exception as e:
            jimeng_logger.error(f"提取结果失败: {str(e)}")
            return {"success": False, "message": str(e)}

    async def _find_images_in_range(self, page: Page, top: float, bottom: float) -> list:
        jimeng_logger.info(f"[-] 正在查找区间内的图片: {top} - {bottom}")
        
        result = []
        
        all_imgs = await page.query_selector_all('img')
        
        for img in all_imgs:
            try:
                src = await img.get_attribute('src')
                if not src or 'http' not in src or 'data:' in src or src.startswith('blob:'):
                    continue
                
                if not src.lower().endswith('.webp'):
                    continue
                
                box = await img.bounding_box()
                if not box:
                    continue
                
                img_center_y = box['y'] + box['height'] / 2
                
                if top <= img_center_y <= bottom:
                    if src not in result:
                        result.append(src)
                        jimeng_logger.info(f"[+] 找到区间内图片: {src[:50]}...")
            except Exception as e:
                jimeng_logger.debug(f"检查图片时出错: {e}")
                continue
        
        return result

    async def _find_image_container(self, prompt_elem):
        try:
            current = prompt_elem
            for _ in range(15):
                parent = await current.evaluate_handle("node => node.parentElement")
                if parent == None:
                    break
                
                tag_name = await parent.evaluate("node => node.tagName")
                class_name = await parent.get_attribute("class")
                
                jimeng_logger.debug(f"检查父元素: {tag_name}, class: {class_name}")
                
                if tag_name in ['DIV', 'SECTION', 'MAIN', 'ARTICLE']:
                    children = await parent.query_selector_all('img')
                    if len(children) > 0:
                        return parent
                
                current = parent
            
            return None
        except Exception as e:
            jimeng_logger.error(f"查找容器失败: {e}")
            return None

    async def _extract_result_fallback(self, page: Page) -> Dict[str, Any]:
        jimeng_logger.info("[-] 使用回退方法提取结果...")

        try:
            img_elements = await page.query_selector_all('img[src*="http"]')
            result_images = []
            initial_srcs = []

            for img in img_elements:
                src = await img.get_attribute('src')
                if src and 'http' in src and 'data:' not in src and not src.startswith('blob:'):
                    initial_srcs.append(src)

            new_images = [src for src in initial_srcs[self._initial_img_count:]]
            
            if not new_images:
                new_images = initial_srcs
                jimeng_logger.warning("未能区分新旧图片，返回所有图片")

            for src in new_images:
                if src not in result_images:
                    result_images.append(src)
                    jimeng_logger.info(f"[+] 找到结果图片: {src[:50]}...")

            if result_images:
                jimeng_logger.info(f"[+] 共找到 {len(result_images)} 张结果图片")
                return {
                    "success": True,
                    "message": "获取结果成功",
                    "images": result_images
                }
            else:
                jimeng_logger.warning("未找到生成的结果图片")
                return {"success": False, "message": "未找到生成的结果图片"}

        except Exception as e:
            jimeng_logger.error(f"提取结果失败: {str(e)}")
            return {"success": False, "message": str(e)}

    async def _download_image(self, url: str, save_path: str) -> str:
        save_path = Path(save_path)
        save_path.parent.mkdir(parents=True, exist_ok=True)

        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(url, timeout=30.0)
                response.raise_for_status()

                with open(save_path, 'wb') as f:
                    f.write(response.content)

            jimeng_logger.info(f"[+] 图片已保存到: {save_path}")
            return str(save_path)

        except Exception as e:
            jimeng_logger.error(f"图片下载失败: {str(e)}")
            raise

    async def auto_generate(
        self,
        image_path: str,
        prompt: str = None,
        negative_prompt: str = None,
        timeout: int = 120
    ) -> Dict[str, Any]:
        try:
            if not prompt:
                prompt = DEFAULT_PROMPT
            if not negative_prompt:
                negative_prompt = DEFAULT_NEGATIVE_PROMPT

            if not prompt:
                return {"success": False, "message": "请提供提示词(prompt)"}

            jimeng_logger.info(f"[+] 开始生成流程: {Path(image_path).name}")

            return await self.upload(image_path, prompt, negative_prompt)

        except Exception as e:
            jimeng_logger.error(f"自动生成失败: {str(e)}")
            return {"success": False, "message": str(e)}


async def cookie_auth(cookies_path: str = None) -> bool:
    if not cookies_path:
        cookies_path = COOKIES_DIR / "jimeng_uploader" / "account.json"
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

            await page.goto(JIMENG_URL)
            try:
                await page.wait_for_load_state("networkidle", timeout=5000)
            except:
                jimeng_logger.info("[+] 等待5秒 cookie 失效")
                await context.close()
                await browser.close()
                return False

            login_elements = await page.query_selector_all('text=登录')
            if login_elements:
                jimeng_logger.info("[+] Cookie已失效")
                return False
            else:
                jimeng_logger.info("[+] Cookie有效")
                return True
    except Exception as e:
        jimeng_logger.error(f"Cookie验证失败: {e}")
        return False
