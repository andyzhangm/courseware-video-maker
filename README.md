# 课件视频制作 Skill（Courseware Video Maker）

把课件、教案、教材知识点、讲稿或一个课程主题，转换为带 AI 配音和同步字幕的简洁动画微课。

作者：碧海蓝天  
版本：1.0.0

## 功能

- 自动提取和重组教学内容，形成 4–6 个教学镜头。
- 支持生活情境、概念引入、易错辨析、数学建模、快问快答和方法总结。
- 使用 AI 中文语音生成旁白，并按每段音频实际时长对齐动画。
- 内置 7 种画面布局：对照、卡片、数轴、互动题、总结、要点列表、公式推导。
- 输出 1920×1080 MP4、分镜说明、时间配置和可修改 JSON 配置。
- 默认面向初一学生，语速 1.2 倍，简洁生活动画，无背景音乐。

## 安装

### 方法一：下载 ZIP

1. 下载本仓库的 ZIP 压缩包。
2. 解压后确认顶层目录为 `courseware-video-maker`，其中直接包含 `SKILL.md`。
3. 将整个目录复制到 WorkBuddy 用户技能目录：

```bash
~/.workbuddy/skills/courseware-video-maker/
```

4. 重启 WorkBuddy 或开启新对话，让技能列表刷新。

### 方法二：Git 克隆

```bash
git clone https://github.com/andyzhangm/courseware-video-maker.git ~/.workbuddy/skills/courseware-video-maker
```

## 使用方式

在 WorkBuddy 中直接说：

- “把这份课件做成 2 分钟微课”
- “根据这个知识点生成教学动画视频”
- “把讲稿转成带 AI 配音的课堂视频”
- “用 courseware-video-maker 处理这一课”

## 依赖

- Python 3.9+
- `pillow`
- `edge-tts`
- `ffmpeg` 与 `ffprobe`
- AI 配音需要联网

安装 Python 依赖：

```bash
python -m pip install pillow edge-tts
```

## 直接渲染示例

```bash
python scripts/render_lesson_video.py assets/lesson_config.example.json
```

实际使用时，先复制示例配置并填写课程内容，再运行渲染脚本。

## 质量检查

渲染完成后应检查：视频时长、字幕重叠、答案揭示、学科准确性和音画同步。详细规则见 `references/quality_checklist.md`。

## 许可与素材

使用者应确保自己上传的课件、教材内容和参考资料具有合法使用权。AI 配音服务的使用条款以实际服务商规定为准。
