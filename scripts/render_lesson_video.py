#!/usr/bin/env python3
"""Render a narrated teaching animation from a JSON lesson config."""
from __future__ import annotations
import asyncio, hashlib, json, shutil, subprocess, sys
from pathlib import Path
try:
    import edge_tts
    from PIL import Image, ImageDraw, ImageFont
except ImportError as exc:
    raise SystemExit("Missing dependency. Run: python -m pip install pillow edge-tts") from exc
W, H, FPS = 1600, 900, 30
def run(cmd): subprocess.run(cmd, check=True)
def duration(path):
    return float(subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration","-of","default=nw=1:nk=1",str(path)], text=True).strip())
def clamp(x,a=0,b=1): return max(a,min(b,x))
def ease(x): return 1-(1-clamp(x))**3
def mix(a,b,t):
    t=clamp(t); ca=tuple(int(a[i:i+2],16) for i in (1,3,5)); cb=tuple(int(b[i:i+2],16) for i in (1,3,5))
    return tuple(round(ca[i]*(1-t)+cb[i]*t) for i in range(3))
class R:
    def __init__(self, cfg):
        self.cfg=json.loads(Path(cfg).read_text(encoding="utf-8")); self.p=self.cfg["project"]; self.scenes=self.cfg["scenes"]
        self.out=(Path(cfg).parent/self.p.get("output_dir",".")).resolve(); self.out.mkdir(parents=True,exist_ok=True)
        self.audio=self.out/"audio"; self.audio.mkdir(exist_ok=True)
        self.voice=self.p.get("voice","zh-CN-XiaoxiaoNeural"); self.rate=self.p.get("rate","+20%"); self.tail=float(self.p.get("tail_pause",2.2))
        self.file=self.out/self.p.get("filename","lesson.mp4")
        self.s={"bg":"#F7F5EF","ink":"#17324D","muted":"#607487","pos":"#E76F51","neg":"#2A9D8F","hi":"#F4C95D","line":"#D9E1E6","card":"#FFFFFF","font":"C:/Windows/Fonts/msyh.ttc","bold":"C:/Windows/Fonts/msyhbd.ttc"}
        self.durs=[]; self.nd=[]; self.paths=[]
    def font(self,n,b=False):
        p=self.s["bold" if b else "font"]; return ImageFont.truetype(p if Path(p).exists() else "DejaVuSans.ttf",n)
    def c(self,n): return self.s.get(n,n if str(n).startswith("#") else self.s["ink"])
    def rr(self,d,b,r=24,fill=None,outline=None,w=2): d.rounded_rectangle(tuple(map(int,b)),radius=r,fill=fill or self.s["card"],outline=outline,width=w)
    def tc(self,d,xy,s,n=40,fill=None,b=False): d.text(xy,str(s),font=self.font(n,b),fill=fill or self.s["ink"],anchor="mm")
    def fit(self,d,s,maxw,start=38,minsize=24,b=False):
        for n in range(start,minsize-1,-1):
            if d.textbbox((0,0),str(s),font=self.font(n,b))[2]<=maxw: return self.font(n,b)
        return self.font(minsize,b)
    def header(self,d,i,title):
        d.ellipse((75,52,103,80),fill=self.s["neg"]); d.text((120,45),f"{self.p.get('course_label','')}  {self.p.get('title','')}",font=self.font(28,True),fill=self.s["ink"])
        self.tc(d,(1430,68),f"{i+1:02d}/{len(self.scenes):02d}  {title}",25,self.s["muted"])
    def footer(self,d,i,t,dur):
        self.rr(d,(65,815,1535,876),18,self.s["ink"])
        caps=self.scenes[i].get("captions") or [self.scenes[i]["narration"]]
        weights=[max(1,len(str(x))) for x in caps]; total=sum(weights); pos=0; cap=caps[-1]
        for s,w in zip(caps,weights):
            if t<=pos+w/total*dur: cap=s; break
            pos+=w/total*dur
        d.text((800,845),str(cap),font=self.fit(d,cap,1380,31,24),fill="#FFFFFF",anchor="mm")
    def line(self,d,x1,x2,y,data,prog=1,show=99):
        lo=int(data.get("min",-5)); hi=int(data.get("max",5)); end=x1+(x2-x1)*ease(prog)
        d.line((x1,y,end,y),fill=self.s["ink"],width=5)
        if prog>.92: d.polygon([(x2,y),(x2-22,y-11),(x2-22,y+11)],fill=self.s["ink"])
        for n in range(lo,hi+1):
            xx=x1+(n-lo)/(hi-lo)*(x2-x1)
            if xx>end+2: continue
            ln=28 if n in (0,lo,hi) else 17; d.line((xx,y-ln,xx,y+ln),fill=self.s["ink"],width=4 if n==0 else 3)
            self.tc(d,(xx,y+58),"0" if n==0 else (f"+{n}" if n>0 else f"−{abs(n)}"),29,self.s["ink"],n==0)
        for p in data.get("points",[])[:show]:
            xx=x1+(float(p.get("value",0))-lo)/(hi-lo)*(x2-x1); col=self.c(p.get("color","pos"))
            d.ellipse((xx-15,y-15,xx+15,y+15),fill=col,outline="#FFFFFF",width=4)
            if p.get("label"): self.tc(d,(xx,y-48),p["label"],26,col,True)
    def layout(self,d,i,t,data):
        L=data.get("layout","bullets")
        if L=="bullets":
            for j,s in enumerate(data.get("lines",[])):
                a=ease((t-j*.35)/.6); x=180+(1-a)*60; y=250+j*105
                self.rr(d,(x,y,1420,y+82),20,self.s["card"],self.s["line"],2)
                d.ellipse((x+28,y+28,x+52,y+52),fill=self.s["hi"])
                d.text((x+82,y+41),s,font=self.fit(d,s,850,36,27),fill=self.s["ink"],anchor="lm")
            if t>1.6 and data.get("question"): self.tc(d,(800,690),data["question"],40,self.s["pos"],True)
        elif L=="compare":
            for x in (110,830): self.rr(d,(x,205,x+660,665),30,self.s["card"],self.s["line"],2)
            self.tc(d,(440,275),data.get("left_title",""),38,self.s["ink"],True); self.tc(d,(1160,275),data.get("right_title",""),38,self.s["ink"],True)
            if t>.8: self.tc(d,(440,410),data.get("left_value",""),100,self.s["pos"],True)
            if t>2: self.tc(d,(1160,410),data.get("right_value",""),100,self.s["neg"],True)
            self.tc(d,(440,545),data.get("left_note",""),30,self.s["pos"]); self.tc(d,(1160,545),data.get("right_note",""),30,self.s["neg"])
            if data.get("question"): self.tc(d,(800,735),data["question"],33,self.s["muted"],True)
        elif L=="cards":
            xs=[(120,540),(590,1010),(1060,1480)]
            for j,item in enumerate(data.get("items",[])[:3]):
                a=ease((t-j*.3)/.7); x1,x2=xs[j]; y1=250+(1-a)*60; y2=650 if j!=1 else 690
                col=self.c(item.get("color",["pos","ink","neg"][j])); self.rr(d,(x1,y1,x2,y2),30,self.s["card"],col,4 if j==1 else 2)
                self.tc(d,((x1+x2)//2,y1+85),item.get("title",""),66,col,True)
                if item.get("value"): self.tc(d,((x1+x2)//2,y1+205),item["value"],52,col,True)
                d.text(((x1+x2)//2,y2-90),item.get("note",""),font=self.font(29),fill=self.s["muted"],anchor="mm")
            if t>2.5 and data.get("conclusion"):
                self.rr(d,(390,725,1210,785),20,"#FFF3CF"); self.tc(d,(800,755),data["conclusion"],29,self.s["ink"],True)
        elif L=="number_line":
            lo=int(data.get("min",-5)); hi=int(data.get("max",5)); zero=180+(-lo/(hi-lo))*1240
            self.line(d,180,1420,430,data,ease(t/1.2),0)
            if t>1: self.tc(d,(zero,525),"原点 0",27,self.s["muted"])
            if t>1.5:
                self.rr(d,(195,585,765,655),20,"#E7F3EF"); self.rr(d,(835,585,1405,655),20,"#FBE9E3")
                self.tc(d,(480,620),data.get("left_label","0 左边：负数"),30,self.s["neg"],True); self.tc(d,(1120,620),data.get("right_label","0 右边：正数"),30,self.s["pos"],True)
            for j in range(1,len(data.get("points",[]))+1):
                if t>2.2+(j-1)*1.3: self.line(d,180,1420,430,data,1,j)
            if t>4.5 and data.get("conclusion"): self.tc(d,(800,735),data["conclusion"],34,self.s["ink"],True)
        elif L=="quiz":
            self.rr(d,(90,205,1510,460),28,self.s["card"],self.s["line"],2)
            if data.get("given"): self.tc(d,(235,300),data["given"],28,self.s["neg"],True)
            self.tc(d,(760,320),data.get("question","？"),46,self.s["ink"],True)
            if t>2.4 and data.get("wrong_answer"):
                self.rr(d,(1080,260,1450,395),22,"#E7F3EF"); self.tc(d,(1265,327),data["wrong_answer"],38,self.s["muted"],True)
                if data.get("note"): self.tc(d,(900,430),data["note"],27,self.s["neg"],True)
            if t>3.6:
                self.rr(d,(1080,260,1450,395),22,"#E7F3EF"); self.tc(d,(1265,327),data.get("answer",""),55,self.s["neg"],True)
            self.rr(d,(90,500,1510,760),28,self.s["card"],self.s["line"],2)
            if data.get("second_question"): self.tc(d,(320,565),data["second_question"],36,self.s["ink"],True)
            show=0 if t<5.4 else (1 if t<6.3 else 2); self.line(d,470,1370,640,data,ease((t-4.4)/1),show)
            if t>6.3 and data.get("second_answer"): self.tc(d,(900,565),data["second_answer"],30,self.s["neg"],True)
        elif L=="summary":
            if t<3.2:
                ld={"min":-5,"max":5,"points":data.get("points",[{"value":-3,"color":"neg"},{"value":-1,"color":"pos"}])}
                self.line(d,350,1250,330,ld,1,2); self.tc(d,(800,440),"−3 在 −1 左边  →  −3 < −1",38,self.s["ink"],True)
            a=ease((t-2.5)/.8); cols=[self.s["neg"],self.s["pos"],self.s["ink"]]
            for j,item in enumerate(data.get("items",[])[:3]):
                x=130+j*470; y=510+(1-a)*50; self.rr(d,(x,y,x+400,y+205),28,self.s["card"],cols[j],3)
                self.tc(d,(x+65,y+62),item.get("num",str(j+1)),45,cols[j],True); self.tc(d,(x+235,y+65),item.get("title",""),38,self.s["ink"],True); self.tc(d,(x+200,y+140),item.get("sub",""),27,self.s["muted"])
            if t>4.6 and data.get("closing"): self.tc(d,(800,775),data["closing"],38,self.s["ink"],True)
        elif L=="equation":
            if data.get("heading"): self.tc(d,(800,220),data["heading"],44,self.s["ink"],True)
            for j,row in enumerate(data.get("rows",[])):
                a=ease((t-j*.5)/.7); y=330+j*125; self.rr(d,(220+(1-a)*60,y-50,1380-(1-a)*60,y+50),24,self.s["card"],self.s["line"],2)
                d.text((800,y),row,font=self.fit(d,row,1050,46,30,True),fill=self.s["ink"],anchor="mm")
            if t>2.2 and data.get("note"): self.tc(d,(800,735),data["note"],33,self.s["pos"],True)
    def frame(self,i,t,dur):
        scene=self.scenes[i]; im=Image.new("RGB",(W,H),self.s["bg"]); d=ImageDraw.Draw(im)
        d.ellipse((1470,-130,1710,110),fill="#EDF2ED"); d.ellipse((-110,770,90,970),fill="#F3E9DD")
        self.header(d,i,scene.get("title","")); data=dict(scene.get("data",{})); data["layout"]=scene.get("layout","bullets")
        self.layout(d,i,t,data); self.footer(d,i,t,max(.1,dur-self.tail))
        fade=min(clamp(t/.22),clamp((dur-t)/.18))
        if fade<1: im=Image.blend(Image.new("RGB",(W,H),self.s["bg"]),im,fade)
        return im
    async def tts(self,text,path): await edge_tts.Communicate(text,self.voice,rate=self.rate).save(str(path))
    def audio_build(self):
        for i,s in enumerate(self.scenes):
            h=hashlib.md5((s["narration"]+self.voice+self.rate).encode()).hexdigest()[:10]; raw=self.audio/f"s{i+1}_{h}.mp3"
            if not raw.exists() or raw.stat().st_size<1000: asyncio.run(self.tts(s["narration"],raw))
            dd=duration(raw); self.nd.append(dd); self.durs.append(round(dd+self.tail,3)); self.paths.append(raw)
        pads=[]
        for i,(src,dd) in enumerate(zip(self.paths,self.durs)):
            out=self.audio/f"p{i+1}.m4a"; run(["ffmpeg","-y","-v","error","-i",str(src),"-af",f"apad=pad_dur={dd+.1}","-t",str(dd),"-c:a","aac","-b:a","160k",str(out)]); pads.append(out)
        lst=self.audio/"concat.txt"; lst.write_text("".join(f"file '{p.as_posix()}'\n" for p in pads),encoding="utf-8")
        full=self.audio/"narration.m4a"; run(["ffmpeg","-y","-v","error","-f","concat","-safe","0","-i",str(lst),"-c","copy",str(full)]); return full
    def render(self,full):
        cmd=["ffmpeg","-y","-v","error","-f","rawvideo","-pix_fmt","rgb24","-s",f"{W}x{H}","-r",str(FPS),"-i","-","-i",str(full),"-vf","scale=1920:1080:flags=lanczos","-c:v","libx264","-preset","medium","-crf","19","-pix_fmt","yuv420p","-c:a","copy","-shortest","-movflags","+faststart",str(self.file)]
        p=subprocess.Popen(cmd,stdin=subprocess.PIPE)
        try:
            for i,dd in enumerate(self.durs):
                print(f"Rendering scene {i+1}/{len(self.scenes)}",flush=True)
                for f in range(round(dd*FPS)): p.stdin.write(self.frame(i,f/FPS,dd).tobytes())
            p.stdin.close(); code=p.wait()
            if code: raise RuntimeError(f"ffmpeg exited {code}")
        except Exception: p.kill(); raise
    def docs(self):
        (self.out/"timing.json").write_text(json.dumps({"scene_durations":self.durs,"narration_durations":self.nd,"total":round(sum(self.durs),3)},ensure_ascii=False,indent=2),encoding="utf-8")
        rows="\n".join(f"| {i+1} | {s.get('title','')} | {s.get('layout','')} | {s['narration']} |" for i,s in enumerate(self.scenes))
        (self.out/"制作说明与分镜.md").write_text(f"# {self.p.get('title','课件')} 制作说明与分镜\n\n- 目标学生：{self.p.get('audience','未指定')}\n- 成片时长：{sum(self.durs):.1f} 秒\n- 配音：{self.voice}，语速 {self.rate}\n\n| 镜头 | 标题 | 布局 | 旁白 |\n|---|---|---|---|\n{rows}\n",encoding="utf-8")
    def run(self):
        for t in ("ffmpeg","ffprobe"):
            if not shutil.which(t): raise SystemExit(f"Required tool not found: {t}")
        self.audio_build(); self.render(self.audio/"narration.m4a"); self.docs(); print(f"Saved: {self.file}  Duration: {duration(self.file):.2f}s")
if __name__=="__main__":
    if len(sys.argv)!=2: raise SystemExit("Usage: python render_lesson_video.py <lesson_config.json>")
    R(sys.argv[1]).run()
