import asyncio
from playwright.async_api import BrowserContext
from jimeng.uploaders.conf import LOCAL_CHROME_PATH, LOCAL_CHROME_HEADLESS

async def set_init_script(context: BrowserContext) -> BrowserContext:
    """设置浏览器初始化脚本"""
    # 禁用webrtc
    init_script = '''
    // 禁用webrtc
    Object.defineProperty(navigator, 'webdriver', {
        get: () => undefined
    });
    
    // 模拟浏览器特征
    Object.defineProperty(navigator, 'platform', {
        get: () => 'Win32'
    });
    
    // 禁用某些检测
    window.chrome = {
        runtime: {},
        loadTimes: function() {}
    };
    
    // 禁用自动化检测
    Object.defineProperty(navigator, 'languages', {
        get: () => ['zh-CN', 'zh', 'en']
    });
    
    // 禁用webrtc泄漏
    Object.defineProperty(navigator, 'mediaDevices', {
        get: () => ({
            getUserMedia: () => Promise.reject(new Error('Not allowed'))
        })
    });
    '''
    
    try:
        await context.add_init_script(init_script)
    except Exception as e:
        print(f"设置初始化脚本失败: {e}")
    
    return context
