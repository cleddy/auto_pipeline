# Auto Pipeline

Auto Pipeline 是一个自动化流水线项目，用于串联 auto_jimeng 和 auto_fabu，实现从AI内容生成到多平台发布的完整流程。

## 功能特性

- **内容生成**: 使用 auto_jimeng 根据提示词生成视频或图像
- **多平台发布**: 使用 auto_fabu 将生成的内容上传到多个社交媒体平台
- **一键执行**: 通过简单的配置，实现从生成到发布的全自动化流程

## 目录结构

```
auto_pipeline/
├── main.py          # 主入口文件
├── requirements.txt # 依赖文件
├── README.md        # 说明文档
├── output/          # 生成内容的输出目录
└── cookies/         # 各平台的Cookie文件
```

## 环境准备

1. **确保 auto_jimeng 和 auto_fabu 已配置完成**
   - auto_jimeng 需要配置即梦AI的Cookie
   - auto_fabu 需要配置各平台的Cookie

2. **安装依赖**
   ```
   pip install -r requirements.txt
   ```

3. **配置Cookie**
   - 将各平台的Cookie文件复制到 `auto_pipeline/cookies/` 目录下

## 使用方法

1. **修改 main.py 中的配置参数**
   - `image_path`: 输入图片路径
   - `prompt`: 生成提示词
   - `negative_prompt`: 负面提示词
   - `title`: 发布标题
   - `description`: 发布描述
   - `tags`: 标签列表
   - `platforms`: 要发布的平台列表

2. **运行流水线**
   ```
   python main.py
   ```

## 支持的平台

- bilibili (B站)
- xiaohongshu (小红书)
- douyin (抖音)
- kuaishou (快手)
- weixinshipinhao (视频号)
- zhihu (知乎)
- twitter (X)
- youtube (YouTube)
- baijiahao (百家号)

## 注意事项

1. 确保网络连接稳定
2. 确保各平台的Cookie有效
3. 生成内容可能需要一定时间，请耐心等待
