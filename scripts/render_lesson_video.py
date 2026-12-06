#!/usr/bin/env python3
"""Render a short narrated teaching animation from a JSON lesson config.

Usage:
    python render_lesson_video.py <lesson_config.json>

Requires: pillow, edge-tts, ffmpeg, ffprobe.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import math
import shutil
import subprocess
import sys
from pathlib import Path

try:
    import edge_tts
    from PIL import Image, ImageDraw, ImageFont
except ImportError as exc:
    raise SystemExit("Missing dependency. Run: python -m pip install pillow edge-tts") from exc


HERE = Path(__file__).resolve().parent
SKILL_ROOT = HERE.parent


def run(cmd):
    subprocess.run(cmd, check=True)


def probe_duration(path: Path) -> float:
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", str(path)], text=True
    )
    return float(out.strip())


def ensure_tools():
    for tool in ("ffmpeg", "ffprobe"):
        if shutil.which(tool) is None:
            raise SystemExit(f"Required tool not found on PATH: {tool}")


def clamp(x, a=0.0, b=1.0):
    return max(a, min(b, x))


def ease(x):
    x = clamp(x)
    return 1 - (1 - x) ** 3


def blend_hex(c1, c2, t):
    t = clamp(t)
    a = tuple(int(c1[i:i + 2], 16) for i in (1, 3, 5))
    b = tuple(int(c2[i:i + 2], 16) for i in (1, 3, 5))
    return tuple(round(a[i] * (1 - t) + b[i] * t) for i in range(3))


class Renderer:
    def __init__(self, config_path: Path):
        self.config_path = config_path.resolve()
        self.config = json.loads(self.config_path.read_text(encoding="utf-8"))
        self.project = self.config["project"]
        self.scenes = self.config["scenes"]
        # Layout coordinates are authored against a fixed 1600x900 canvas.
        # The renderer always exports 1920x1080 to keep text spacing consistent.
        self.W, self.H = 1600, 900
        self.FPS = int(self.project.get("fps", 30))
        self.tail = float(self.project.get("tail_pause", 2.2))
        self.out_dir = (self.config_path.parent / self.project.get("output_dir", ".")).resolve()
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.audio_dir = self.out_dir / "audio"
        self.audio_dir.mkdir(exist_ok=True)
        self.voice = self.project.get("voice", "zh-CN-XiaoxiaoNeural")
        self.rate = self.project.get("rate", "+20%")
        self.style = self.load_style()

        title = self.project.get("filename") or f"{self.project.get('title', 'lesson')}.mp4"
        self.output = self.out_dir / title
        self.durations = []
        self.narration_durations = []
        self.audio_paths = []

    def load_style(self):
        preset_name = self.project.get("style_preset", "classroom-warm")
        preset_path = SKILL_ROOT / "assets" / "style_presets.json"
        presets = json.loads(preset_path.read_text(encoding="utf-8"))["presets"] if preset_path.exists() else {}
        style = dict(presets.get(preset_name, presets.get("classroom-warm", {})))
        for key in ("background", "ink", "muted", "positive", "negative", "highlight", "line", "card",
                    "font_regular", "font_bold"):
            if key in self.project:
                style[key] = self.project[key]
        defaults = {
            "background": "#F7F5EF", "ink": "#17324D", "muted": "#607487",
            "positive": "#E76F51", "negative": "#2A9D8F", "highlight": "#F4C95D",
            "line": "#D9E1E6", "card": "#FFFFFF",
            "font_regular": "C:/Windows/Fonts/msyh.ttc",
            "font_bold": "C:/Windows/Fonts/msyhbd.ttc",
        }
        for k, v in defaults.items():
            style.setdefault(k, v)
        return style

    def font(self, size, bold=False):
        path = self.style["font_bold" if bold else "font_regular"]
        if not Path(path).exists():
            path = "DejaVuSans.ttf"
        return ImageFont.truetype(path, size)

    def color(self, name):
        return self.style.get(name, name if isinstance(name, str) and name.startswith("#") else self.style["ink"])

    def rr(self, d, box, radius=24, fill=None, outline=None, width=2):
        d.rounded_rectangle(tuple(map(int, box)), radius=radius,
                            fill=fill or self.style["card"], outline=outline, width=width)

    def text_center(self, d, xy, s, size=40, fill=None, bold=False):
        d.text(xy, str(s), font=self.font(size, bold), fill=fill or self.style["ink"], anchor="mm")

    def text_lines(self, d, center, lines, size=36, fill=None, bold=False, gap=1.35):
        fill = fill or self.style["ink"]
        y = center[1] - (len(lines) - 1) * size * gap / 2
        for line in lines:
            self.text_center(d, (center[0], y), line, size, fill, bold)
            y += size * gap

    def fit_font(self, d, s, maxw, start=40, minsize=22, bold=False):
        for size in range(start, minsize - 1, -1):
            if d.textbbox((0, 0), str(s), font=self.font(size, bold))[2] <= maxw:
                return self.font(size, bold)
        return self.font(minsize, bold)

    def header(self, d, idx, title):
        d.ellipse((75, 52, 103, 80), fill=self.style["negative"])
        # 左上角只显示知识点名称（project.title），不再拼接 course_label
        d.text((120, 45), f"{self.project.get('title', '')}",
               font=self.font(28, True), fill=self.style["ink"])
        self.text_center(d, (self.W - 170, 68), f"{idx + 1:02d} / {len(self.scenes):02d}  {title}",
                         25, self.style["muted"])

    def footer(self, d, idx, t, duration):
        box = (65, self.H - 85, self.W - 65, self.H - 24)
        self.rr(d, box, 18, self.style["ink"])
        caps = self.scenes[idx].get("captions") or [self.scenes[idx]["narration"]]
        weights = [max(1, len(str(x))) for x in caps]
        total = sum(weights)
        cap = caps[-1]
        pos = 0.0
        for s, w in zip(caps, weights):
            if t <= pos + w / total * duration:
                cap = s
                break
            pos += w / total * duration
        f = self.fit_font(d, cap, self.W - 200, 31, 24)
        d.text((self.W // 2, self.H - 55), str(cap), font=f, fill="#FFFFFF", anchor="mm")

    def draw_number_line(self, d, x1, x2, y, data, progress=1.0, points_visible=None):
        lo = int(data.get("min", -5)); hi = int(data.get("max", 5))
        if hi <= lo:
            hi = lo + 1
        zero = -lo / (hi - lo)
        end = x1 + (x2 - x1) * ease(progress)
        d.line((x1, y, end, y), fill=self.style["ink"], width=5)
        if progress > .92:
            d.polygon([(x2, y), (x2 - 22, y - 11), (x2 - 22, y + 11)], fill=self.style["ink"])
        for n in range(lo, hi + 1):
            xx = x1 + (n - lo) / (hi - lo) * (x2 - x1)
            if xx > end + 2:
                continue
            major = n == 0 or n in (lo, hi)
            ln = 28 if major else 17
            d.line((xx, y - ln, xx, y + ln), fill=self.style["ink"], width=4 if n == 0 else 3)
            s = "0" if n == 0 else (f"+{n}" if n > 0 else f"−{abs(n)}")
            self.text_center(d, (xx, y + 58), s, 29, self.style["ink"], n == 0)
        visible = len(data.get("points", [])) if points_visible is None else points_visible
        for i, p in enumerate(data.get("points", [])[:visible]):
            val = float(p.get("value", 0))
            xx = x1 + (val - lo) / (hi - lo) * (x2 - x1)
            c = self.color(p.get("color", "positive"))
            d.ellipse((xx - 15, y - 15, xx + 15, y + 15), fill=c, outline="#FFFFFF", width=4)
            if p.get("label"):
                self.text_center(d, (xx, y - 48), p["label"], 26, c, True)
        return x1 + zero * (x2 - x1)

    def layout_bullets(self, d, t, data):
        lines = data.get("lines", [])
        cy0 = 250
        for i, line in enumerate(lines):
            a = ease((t - i * .35) / .6)
            x = 200 + (1 - a) * 60
            self.rr(d, (x, cy0 + i * 105, self.W - 200, cy0 + i * 105 + 82), 20,
                    self.style["card"], self.style["line"], 2)
            d.ellipse((x + 28, cy0 + i * 105 + 28, x + 52, cy0 + i * 105 + 52),
                      fill=self.style["highlight"])
            font = self.fit_font(d, line, 870, 36, 27)
            d.text((x + 82, cy0 + i * 105 + 41), line, font=font, fill=self.style["ink"], anchor="lm")
        if t > 1.6 and data.get("question"):
            self.text_center(d, (self.W // 2, 690), data["question"], 40, self.style["positive"], True)

    def layout_compare(self, d, t, data):
        self.rr(d, (110, 205, 770, 665), 30, self.style["card"], self.style["line"], 2)
        self.rr(d, (830, 205, 1490, 665), 30, self.style["card"], self.style["line"], 2)
        self.text_center(d, (440, 275), data.get("left_title", "正数"), 38, self.style["ink"], True)
        self.text_center(d, (1160, 275), data.get("right_title", "负数"), 38, self.style["ink"], True)
        if t > .8:
            self.text_center(d, (440, 410), data.get("left_value", "+5"), 100, self.style["positive"], True)
        if t > 2.0:
            self.text_center(d, (1160, 410), data.get("right_value", "−5"), 100, self.style["negative"], True)
        self.text_center(d, (440, 545), data.get("left_note", ""), 30, self.style["positive"])
        self.text_center(d, (1160, 545), data.get("right_note", ""), 30, self.style["negative"])
        if data.get("question"):
            self.text_center(d, (800, 735), data["question"], 33, self.style["muted"], True)

    def layout_cards(self, d, t, data):
        items = data.get("items", [])[:3]
        xs = [(120, 540), (590, 1010), (1060, 1480)]
        for i, item in enumerate(items):
            a = ease((t - i * .3) / .7)
            x1, x2 = xs[i]
            y1 = 250 + (1 - a) * 60
            y2 = 650 if i != 1 else 690
            c = self.color(item.get("color", ["positive", "ink", "negative"][i % 3]))
            self.rr(d, (x1, y1, x2, y2), 30, self.style["card"], c, 4 if i == 1 else 2)
            self.text_center(d, ((x1 + x2) // 2, y1 + 85), item.get("title", ""), 66, c, True)
            if item.get("value"):
                self.text_center(d, ((x1 + x2) // 2, y1 + 220), item["value"], 52, c, True)
            note = str(item.get("note", ""))
            self.text_lines(d, ((x1 + x2) // 2, y2 - 95), note.split("\n"), 29, self.style["muted"])
        if t > 2.5 and data.get("conclusion"):
            self.rr(d, (390, 725, 1210, 785), 20, "#FFF3CF")
            self.text_center(d, (800, 755), data["conclusion"], 29, self.style["ink"], True)

    def layout_number_line(self, d, t, data):
        zero = self.draw_number_line(d, 180, 1420, 430, data, ease(t / 1.2), points_visible=0)
        if t > 1.0:
            self.text_center(d, (zero, 525), "原点 0", 27, self.style["muted"])
        if t > 1.5:
            self.rr(d, (195, 585, 765, 655), 20, "#E7F3EF")
            self.rr(d, (835, 585, 1405, 655), 20, "#FBE9E3")
            self.text_center(d, (480, 620), data.get("left_label", "左边：负数"), 30, self.style["negative"], True)
            self.text_center(d, (1120, 620), data.get("right_label", "右边：正数"), 30, self.style["positive"], True)
        npoints = len(data.get("points", []))
        for i in range(1, npoints + 1):
            start = 2.2 + (i - 1) * 1.3
            if t > start:
                self.draw_number_line(d, 180, 1420, 430, data, 1.0, points_visible=i)
        if t > 4.5 and data.get("conclusion"):
            self.text_center(d, (800, 735), data["conclusion"], 34, self.style["ink"], True)

    def layout_quiz(self, d, t, data):
        # 问题卡片
        self.rr(d, (90, 200, 1510, 470), 28, self.style["card"], self.style["line"], 2)
        if data.get("given"):
            self.text_center(d, (800, 265), data["given"], 30, self.style["muted"], True)
        self.text_center(d, (800, 360), data.get("question", "？"), 50, self.style["ink"], True)
        # 错误答案短暂显示
        if 2.4 < t <= 3.6 and data.get("wrong_answer"):
            self.rr(d, (1090, 405, 1460, 455), 18, "#FBE9E3")
            self.text_center(d, (1275, 430), data["wrong_answer"], 34, self.style["muted"], True)
        # 揭示正确答案（清空旧区域后再绘制）
        if t > 3.6:
            self.rr(d, (560, 400, 1040, 460), 18, "#E7F3EF")
            self.text_center(d, (800, 430), data.get("answer", "√"), 44, self.style["negative"], True)
        # 说明卡片
        self.rr(d, (90, 525, 1510, 770), 28, self.style["card"], self.style["line"], 2)
        if data.get("note"):
            self.text_center(d, (800, 600), data["note"], 30, self.style["ink"], True)
        if data.get("second_question"):
            self.text_center(d, (800, 655), data["second_question"], 30, self.style["ink"], True)
        if t > 4.6 and data.get("second_answer"):
            self.text_center(d, (800, 715), data["second_answer"], 32, self.style["negative"], True)

    def layout_summary(self, d, t, data):
        a = ease(t / .8)
        items = data.get("items", [])[:3]
        colors = [self.style["negative"], self.style["positive"], self.style["ink"]]
        for i, item in enumerate(items):
            x = 130 + i * 470
            y = 330 + (1 - a) * 50
            self.rr(d, (x, y, x + 400, y + 205), 28, self.style["card"], colors[i], 3)
            self.text_center(d, (x + 65, y + 62), item.get("num", str(i + 1)), 45, colors[i], True)
            self.text_center(d, (x + 235, y + 65), item.get("title", ""), 38, self.style["ink"], True)
            self.text_center(d, (x + 200, y + 140), item.get("sub", ""), 27, self.style["muted"])
        if t > 1.2 and data.get("note"):
            self.rr(d, (300, 600, 1300, 660), 20, "#FFF3CF")
            self.text_center(d, (800, 630), data["note"], 30, self.style["ink"], True)
        if t > 2.0 and data.get("closing"):
            self.text_center(d, (800, 730), data["closing"], 38, self.style["ink"], True)

    def layout_equation(self, d, t, data):
        if data.get("heading"):
            self.text_center(d, (800, 220), data["heading"], 44, self.style["ink"], True)
        rows = data.get("rows", [])[:4]
        row_h = 100 if len(rows) >= 4 else 118
        y0 = 300 if len(rows) >= 4 else 320
        for i, row in enumerate(rows):
            a = ease((t - i * .5) / .7)
            y = y0 + i * row_h
            self.rr(d, (220 + (1 - a) * 60, y - 44, 1380 - (1 - a) * 60, y + 44), 24,
                    self.style["card"], self.style["line"], 2)
            f = self.fit_font(d, row, 1050, 46, 30, True)
            d.text((800, y), row, font=f, fill=self.style["ink"], anchor="mm")
        if t > 2.2 and data.get("note"):
            self.text_center(d, (800, 742), data["note"], 33, self.style["positive"], True)

    def make_frame(self, idx, t, duration):
        scene = self.scenes[idx]
        im = Image.new("RGB", (self.W, self.H), self.style["background"])
        d = ImageDraw.Draw(im)
        d.ellipse((self.W - 130, -130, self.W + 110, 110), fill="#EDF2ED")
        d.ellipse((-110, self.H - 130, 90, self.H + 70), fill="#F3E9DD")
        self.header(d, idx, scene.get("title", ""))
        layout = scene.get("layout", "bullets")
        data = scene.get("data", {})
        drawer = {
            "bullets": self.layout_bullets, "compare": self.layout_compare,
            "cards": self.layout_cards, "number_line": self.layout_number_line,
            "quiz": self.layout_quiz, "summary": self.layout_summary,
            "equation": self.layout_equation,
        }.get(layout)
        if drawer is None:
            raise ValueError(f"Unsupported layout '{layout}' in scene {idx + 1}")
        drawer(d, t, data)
        self.footer(d, idx, t, max(.1, duration - self.tail))
        fade = min(clamp(t / .22), clamp((duration - t) / .18))
        if fade < 1:
            im = Image.blend(Image.new("RGB", (self.W, self.H), self.style["background"]), im, fade)
        return im

    async def synthesize(self, text, path):
        await edge_tts.Communicate(text, self.voice, rate=self.rate).save(str(path))

    def generate_audio(self):
        print("Generating AI narration...", flush=True)
        for i, scene in enumerate(self.scenes):
            digest = hashlib.md5((scene["narration"] + self.voice + self.rate).encode("utf-8")).hexdigest()[:10]
            raw = self.audio_dir / f"scene_{i+1}_{digest}.mp3"
            if not raw.exists() or raw.stat().st_size < 1000:
                asyncio.run(self.synthesize(scene["narration"], raw))
            dur = probe_duration(raw)
            self.narration_durations.append(dur)
            scene_len = round(dur + self.tail, 3)
            self.durations.append(scene_len)
            self.audio_paths.append(raw)
            print(f"Scene {i+1}: {dur:.2f}s narration, {scene_len:.2f}s scene", flush=True)

    def build_full_audio(self):
        padded = []
        for i, (src, dur) in enumerate(zip(self.audio_paths, self.durations)):
            out = self.audio_dir / f"padded_{i+1}.m4a"
            run(["ffmpeg", "-y", "-v", "error", "-i", str(src),
                 "-af", f"apad=pad_dur={dur + .1}", "-t", str(dur),
                 "-c:a", "aac", "-b:a", "160k", str(out)])
            padded.append(out)
        list_file = self.audio_dir / "concat.txt"
        list_file.write_text("".join(f"file '{p.as_posix()}'\n" for p in padded), encoding="utf-8")
        full = self.audio_dir / "narration.m4a"
        run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0",
             "-i", str(list_file), "-c", "copy", str(full)])
        return full

    def render(self, full_audio):
        cmd = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
               "-s", f"{self.W}x{self.H}", "-r", str(self.FPS), "-i", "-",
               "-i", str(full_audio), "-vf", "scale=1920:1080:flags=lanczos",
               "-c:v", "libx264", "-preset", "medium", "-crf", "19",
               "-pix_fmt", "yuv420p", "-c:a", "copy", "-shortest",
               "-movflags", "+faststart", str(self.output)]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        try:
            for i, dur in enumerate(self.durations):
                print(f"Rendering scene {i + 1}/{len(self.scenes)}...", flush=True)
                for frame in range(round(dur * self.FPS)):
                    proc.stdin.write(self.make_frame(i, frame / self.FPS, dur).tobytes())
            proc.stdin.close()
            code = proc.wait()
            if code:
                raise RuntimeError(f"ffmpeg exited with {code}")
        except Exception:
            proc.kill()
            raise

    def write_documents(self):
        (self.out_dir / "timing.json").write_text(json.dumps({
            "scene_durations": self.durations,
            "narration_durations": self.narration_durations,
            "total": round(sum(self.durations), 3),
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        rows = []
        for i, scene in enumerate(self.scenes):
            rows.append(f"| {i+1} | {scene.get('title','')} | {scene.get('layout','')} | "
                        f"{scene['narration']} |")
        doc = f"""# {self.project.get('title','课件')} 制作说明与分镜

- 目标学生：{self.project.get('audience','未指定')}
- 成片时长：{sum(self.durations):.1f} 秒
- 画面：1920×1080，{self.FPS}fps
- 配音：{self.voice}，语速 {self.rate}
- 视觉风格：{self.project.get('style_preset','classroom-warm')}

## 分镜

| 镜头 | 标题 | 布局 | 旁白 |
|---|---|---|---|
{chr(10).join(rows)}

## 可编辑文件

- `lesson_config.json`：旁白、字幕、布局与颜色。
- 本目录中的 `audio/`：语音缓存。
- 重新生成：修改配置后运行 `python render_lesson_video.py lesson_config.json`。
"""
        (self.out_dir / "制作说明与分镜.md").write_text(doc, encoding="utf-8")

    def run(self):
        ensure_tools()
        self.generate_audio()
        full = self.build_full_audio()
        self.render(full)
        self.write_documents()
        print(f"Saved: {self.output}", flush=True)
        print(f"Video duration: {probe_duration(self.output):.2f}s", flush=True)


def main():
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python render_lesson_video.py <lesson_config.json>")
    Renderer(Path(sys.argv[1])).run()


if __name__ == "__main__":
    main()
