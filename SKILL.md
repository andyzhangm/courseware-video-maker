---
name: courseware-video-maker
display_name: 课件视频制作
display_name_en: Courseware Video Maker
description: "This skill should be used when a user asks to turn courseware, lesson plans, textbook content, lecture notes, PPT, PDF, DOCX, or lesson topics into narrated animated teaching videos. It produces short classroom microvideos with AI voiceover, synchronized Chinese subtitles, simple life-based animation, visual quality checks, and editable source files."
description_zh: "将课件、教案、教材内容、讲稿或课程主题转换为带AI配音和同步字幕的动画微课，适用于教师制作课堂短视频。"
description_en: "Turn courseware, lesson notes, textbook topics or lecture material into short animated micro-lessons with AI narration, synchronized subtitles and editable source files."
version: "1.0.0"
author: "碧海蓝天"
examples_zh: ["把这份课件做成2分钟微课", "根据这个知识点生成教学动画视频", "把讲稿转成带AI配音的课堂视频"]
examples_en: ["Turn this courseware into a 2-minute micro-lesson", "Generate an animated teaching video for this topic", "Convert lecture notes into a narrated class video"]
agent_created: true
---

# Courseware Video Maker

## Purpose

Turn courseware or lesson material into a short, classroom-ready narrated animation. Produce a finished MP4, an editable rendering script, a scene/storyboard document, and a timing file. Default to a clear, concise style for middle-school or primary-school students unless the user specifies another audience.

## Default Production Standard

- Student audience: junior middle school, new lesson.
- Duration: about 90–150 seconds; 4–6 scenes.
- Visual style: simple life-based animation, flat shapes, warm neutral background.
- Resolution: 1920×1080, 30 fps.
- Narration: Chinese Mandarin AI female voice, normal speed ×1.2.
- Subtitles: embedded Chinese subtitles synchronized with each scene.
- Music: no background music by default.
- Output: MP4, editable source, `制作说明与分镜.md`, `timing.json`.

## Workflow

1. Collect only essential input: source material, student level, target duration, voice preference, visual style.
2. Use the appropriate office/PDF skill for PPT, PDF or DOCX input. Treat reference videos as style reference only.
3. Design 4–6 scenes: life context, concept introduction, key distinction, mathematical model, interactive question, three-step summary.
4. Write clear spoken Chinese, about 5 characters per second at ×1.2 speed. Split long narration into 2–4 caption chunks.
5. Copy `assets/lesson_config.example.json`, fill metadata and scenes, choose a layout, then run `python scripts/render_lesson_video.py "<output_folder>/lesson_config.json"`.
6. Install missing dependencies with `python -m pip install pillow edge-tts`; require `ffmpeg` and `ffprobe` on PATH.
7. Follow `references/quality_checklist.md`, verify duration, resolution, audio, screenshots, overlap and answer reveal.
8. Present MP4 first, then storyboard and editable source/config.

## Layouts

Supported layouts: `compare`, `cards`, `number_line`, `quiz`, `summary`, `bullets`, `equation`.

## Editing an Existing Generated Video

Edit `lesson_config.json` and rerun the renderer. For layout changes the configuration cannot express, copy the project script, modify only the relevant draw function, and rerender from that project.
