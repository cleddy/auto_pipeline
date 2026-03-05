import asyncio
import os
import sys
from pathlib import Path

from jimeng.uploaders.jimeng import JimengUploader
from jimeng.uploaders.jimengvideo import JimengVideoUploader
from fabu.uploaders.manager import UploadManager

class AutoPipeline:
    def __init__(self):
        self.jimeng_image_uploader = JimengUploader()
        self.jimeng_video_uploader = JimengVideoUploader(
            cookies_path=str(Path(__file__).parent / "cookies" / "jimeng_uploader" / "account.json")
        )
        self.fabu_manager = UploadManager(cookies_dir=str(Path(__file__).parent / "cookies"))
        self.output_dir = Path(__file__).parent / "output"
        self.output_dir.mkdir(exist_ok=True, parents=True)

    async def run_pipeline(self, image_path: str, prompt: str, negative_prompt: str = "", title: str = "", description: str = "", tags: list = [], platforms: list = None, generate_type: str = "video"):
        try:
            print("\n=== 开始生成内容 ===")

            if generate_type == "video":
                print("生成类型: 视频")
                generate_result = await self.jimeng_video_uploader.upload(
                    image_path=image_path,
                    prompt=prompt,
                    negative_prompt=negative_prompt
                )
            else:
                print("生成类型: 图片")
                generate_result = await self.jimeng_image_uploader.upload(
                    image_path=image_path,
                    prompt=prompt,
                    negative_prompt=negative_prompt
                )

            if not generate_result.get("success"):
                print(f"生成失败: {generate_result.get('message')}")
                return generate_result

            saved_paths = generate_result.get("saved_paths", [])
            if not saved_paths:
                print("生成成功但未找到保存的文件路径")
                return {"success": False, "message": "生成成功但未找到保存的文件路径"}

            print(f"生成成功，保存了 {len(saved_paths)} 个文件")
            for path in saved_paths:
                print(f"- {path}")

            print("\n=== 开始上传到平台 ===")
            upload_results = {}

            if not platforms:
                platforms = ["bilibili", "xiaohongshu", "douyin", "kuaishou", "weixinshipinhao"]

            for platform in platforms:
                print(f"\n上传到 {platform}...")
                for file_path in saved_paths:
                    result = await self.fabu_manager.upload_to_platform(
                        platform=platform,
                        video_path=file_path,
                        title=title or f"AI生成内容 - {Path(file_path).stem}",
                        description=description,
                        tags=tags
                    )
                    upload_results[f"{platform}_{Path(file_path).name}"] = result
                    status = "成功" if result.get("success") else "失败"
                    msg = result.get("message", "")
                    print(f"  {Path(file_path).name}: {status} - {msg}")

            return {
                "success": True,
                "message": "流水线执行完成",
                "generate_result": generate_result,
                "upload_results": upload_results
            }

        except Exception as e:
            print(f"流水线执行失败: {str(e)}")
            return {"success": False, "message": str(e)}

async def main():
    pipeline = AutoPipeline()

    image_path = str(Path(__file__).parent / "images/cat.jpg")
    prompt = "让小猫站起来跳舞"
    negative_prompt = "不要模糊"
    title = "萌宠跳舞"
    description = "一只可爱的小猫站起来欢快跳舞的可爱画面"
    tags = ["萌宠", "小猫", "跳舞", "可爱", "宠物"]
    platforms = ["bilibili", "xiaohongshu", "douyin", "kuaishou", "weixinshipinhao"]
    generate_type = "video"

    result = await pipeline.run_pipeline(
        image_path=image_path,
        prompt=prompt,
        negative_prompt=negative_prompt,
        title=title,
        description=description,
        tags=tags,
        platforms=platforms,
        generate_type=generate_type
    )

    print("\n=== 流水线执行结果 ===")
    status = "成功" if result.get("success") else "失败"
    msg = result.get("message", "")
    print(f"状态: {status}")
    print(f"消息: {msg}")

if __name__ == "__main__":
    asyncio.run(main())
