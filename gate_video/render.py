"""Original diagram renderer and FFmpeg assembly. No hosted media service."""
from __future__ import annotations
from functools import lru_cache
import math
import os
from pathlib import Path
import subprocess
from PIL import Image, ImageDraw, ImageFont

from .speech import audio_seconds, run, split_text

BG="#0b1426"; PANEL="#14243b"; BORDER="#344d68"; WHITE="#f0f6ff"
MUTED="#bdcce0"; TEAL="#54ddd5"; GREEN="#8af0ad"; ORANGE="#ffbd87"; DIM="#59718c"
FONT_ROOT=Path("/usr/share/fonts/truetype/dejavu")

@lru_cache(maxsize=128)
def font(size:int,kind:str):
    default={"bold":"DejaVuSans-Bold.ttf","body":"DejaVuSans.ttf","mono":"DejaVuSansMono.ttf"}[kind]
    override=os.getenv("GATE_FONT_"+kind.upper())
    path=Path(override) if override else FONT_ROOT/default
    if not path.is_file():
        return ImageFont.truetype(default,size)
    return ImageFont.truetype(str(path),size)

class Canvas:
    def __init__(self,orientation:str,quality:int):
        self.landscape=orientation=="landscape"
        self.w,self.h=(1280,720) if self.landscape else (720,1280)
        self.scale=quality/720
        self.image=Image.new("RGB",(round(self.w*self.scale),round(self.h*self.scale)),BG)
        self.draw=ImageDraw.Draw(self.image)
    def xy(self,x,y):return (round(x*self.scale),round(y*self.scale))
    def box(self,rect,fill=PANEL,outline=BORDER,r=14,stroke=1):
        self.draw.rounded_rectangle([*self.xy(rect[0],rect[1]),*self.xy(rect[2],rect[3])],radius=round(r*self.scale),fill=fill,outline=outline,width=max(1,round(stroke*self.scale)))
    def text(self,x,y,text,size=22,color=WHITE,kind="body",anchor=None):
        self.draw.text(self.xy(x,y),str(text),font=font(round(size*self.scale),kind),fill=color,anchor=anchor)
    def width(self,text,size,kind="body"):
        return self.draw.textlength(str(text),font=font(round(size*self.scale),kind))/self.scale
    def line(self,points,color=BORDER,stroke=2):
        self.draw.line([self.xy(x,y) for x,y in points],fill=color,width=max(1,round(stroke*self.scale)))
    def wrap(self,text,size,width,kind):
        output=[]
        for paragraph in str(text).splitlines() or [""]:
            line=""
            for word in paragraph.split():
                proposal=(line+" "+word).strip()
                if line and self.width(proposal,size,kind)>width:
                    output.append(line);line=word
                else:line=proposal
                if self.width(line,size,kind)>width:
                    raise ValueError(f"Text token too wide: {word[:50]}")
            output.append(line)
        return output
    def block(self,x,y,text,width,height,size=26,min_size=16,color=WHITE,kind="body",gap=5):
        for s in range(size,min_size-1,-1):
            try: lines=self.wrap(text,s,width,kind)
            except ValueError:continue
            if len(lines)*(s+gap)<=height:
                for index,line in enumerate(lines):self.text(x,y+index*(s+gap),line,s,color,kind)
                return
        raise ValueError(f"Text does not fit: {str(text)[:100]}")

def render_scene(topic:dict,scene:dict,index:int,total:int,state:dict,quality=1080):
    c=Canvas(topic["orientation"],quality)
    w,h=c.w,c.h
    c.box((24,20,w-24,58),fill="#18334b",outline=None,r=10)
    c.text(40,39,topic.get("series","CS PATHSHALA | DSA"),18,TEAL,"bold","lm")
    c.text(w-40,39,f"{index+1:02d} / {total:02d}",17,MUTED,"bold","rm")
    c.block(34,75,scene["heading"],w-68,66 if c.landscape else 105,37,25,kind="bold")
    if c.landscape:
        top=155;bottom=617
        body=(30,top,430,bottom);visual=(450,top,w-30,bottom)
    else:
        top=190;bottom=1080
        body=(30,top,w-30,460);visual=(30,478,w-30,bottom)
    kind=state.get("kind","text")
    if kind=="text":
        body=(30,top,w-30,bottom)
    c.box(body)
    bx,by,bw,bh=body[0]+24,body[1]+24,body[2]-body[0]-48,body[3]-body[1]-48
    text="\n\n".join(scene["body"]) or scene.get("summary","")
    if text:c.block(bx,by,text,bw,bh,28 if c.landscape else 29,18,color=WHITE,kind="body",gap=7)
    if kind!="text":
        c.box(visual,fill="#111e32")
        render_visual(c,visual,state)
    # Footer: a clearly secondary explanatory line synchronized to the scene.
    footer=h-(74 if c.landscape else 160)
    caption=state.get("label") or scene.get("caption")
    if caption:
        c.box((30,footer,w-30,h-40),fill="#1c3446",outline=None,r=10)
        c.block(46,footer+8,caption,w-92,h-40-footer-13,19 if c.landscape else 23,14,color=WHITE)
    c.box((30,h-25,w-30,h-16),fill=BORDER,outline=None,r=4)
    c.box((30,h-25,30+max(5,(w-60)*(index+1)/total),h-16),fill=TEAL,outline=None,r=4)
    return c.image

def render_visual(c:Canvas,rect:tuple,v:dict):
    x0,y0,x1,y1=rect
    x=x0+20;y=y0+18;w=x1-x0-40;h=y1-y0-38
    label=v.get("title","")
    if label:
        c.block(x,y,label,w,44,23,17,TEAL,"bold")
        y+=48;h-=48
    kind=v["kind"]
    if kind=="array":
        values=v["values"];prefix=v.get("prefix",0);pointers=v.get("pointers",{})
        # Dense arrays wrap to a second row on portrait or for large arrays.
        cols=min(len(values),10 if w>=700 else 5)
        rows=math.ceil(len(values)/cols)
        cellw=(w-(cols-1)*7)/cols
        cellh=min(76, max(44,(h-85)/rows-45))
        rowh=cellh+52
        start=y+min(42,max(0,(h-rows*rowh-64)/2))
        for i,value in enumerate(values):
            row,col=divmod(i,cols);cx=x+col*(cellw+7);cy=start+row*rowh
            names=[p for p,j in pointers.items() if j==i]
            accent=ORANGE if names else GREEN if i<prefix else BORDER
            fill="#21483d" if i<prefix else "#30435c" if names else PANEL
            c.box((cx,cy,cx+cellw,cy+cellh),fill=fill,outline=accent,r=7,stroke=2)
            s=30
            while c.width(str(value),s,"bold")>cellw-8 and s>14:s-=1
            if c.width(str(value),s,"bold")>cellw-8:raise ValueError("Array value does not fit cell")
            c.text(cx+cellw/2,cy+cellh/2,value,s,WHITE,"bold","mm")
            c.text(cx+cellw/2,cy+cellh+11,str(i),15,MUTED,"body","ma")
            if names:c.text(cx+cellw/2,cy+cellh+33," / ".join(names),17,ORANGE,"bold","ma")
        detail=v.get("detail",f"Valid prefix: {prefix} elements")
        c.block(x,start+rows*rowh+8,detail,w,max(44,y+h-(start+rows*rowh+8)),21,15,TEAL,"bold")
    elif kind=="code":
        lines=v["lines"]; highlighted=v.get("highlight",[])
        size=min(24,int((h-10)/len(lines))-5)
        while size>13 and max(c.width(l,size,"mono") for l in lines)>w-18:size-=1
        if size<13 or max(c.width(l,size,"mono") for l in lines)>w-18:
            raise ValueError("Code exceeds readable area; break long lines or split scenes")
        for i,line in enumerate(lines):
            yy=y+i*(size+5)
            if i in highlighted:c.box((x-4,yy-2,x+w,yy+size+3),fill="#28495b",outline=None,r=5)
            col=GREEN if "return" in line else ORANGE if "if (" in line or "for (" in line else WHITE
            c.text(x+5,yy,line,size,col,"mono")
    elif kind=="compare":
        columns=v["columns"];rows=v["rows"];cw=w/len(columns);rh=min(64,h/(1+len(rows)))
        for rownum,row in enumerate([columns]+rows):
            yy=y+rownum*rh
            c.box((x,yy,x+w,yy+rh-4),fill="#254459" if rownum==0 else PANEL,outline=None,r=6)
            for i,val in enumerate(row):
                c.block(x+i*cw+8,yy+9,val,cw-16,rh-14,20,14,TEAL if rownum==0 else WHITE,"bold" if rownum==0 else "body",gap=2)
    elif kind=="flow":
        nodes=v["nodes"]; gap=21; nh=min(78,(h-(len(nodes)-1)*gap)/len(nodes))
        start=y+(h-(len(nodes)*nh+(len(nodes)-1)*gap))/2
        for i,node in enumerate(nodes):
            yy=start+i*(nh+gap)
            active=v.get("active")==i
            c.box((x+12,yy,x+w-12,yy+nh),fill="#244b45" if active else PANEL,outline=GREEN if active else BORDER,r=10,stroke=2)
            c.block(x+28,yy+12,node,w-56,nh-18,21,14,WHITE,"bold")
            if i<len(nodes)-1:
                cx=x+w/2;c.line([(cx,yy+nh),(cx,yy+nh+gap-3)],TEAL,3)
    else:raise ValueError("Unsupported visual")

def ffconcat_quote(path:Path)->str:
    return "'"+str(path.resolve()).replace("'","'\\''")+"'"

def concat_file(path:Path,files:list[Path],durations:list[float]|None=None)->None:
    lines=["ffconcat version 1.0"]
    for index,item in enumerate(files):
        lines.append("file "+ffconcat_quote(item))
        if durations:lines.append(f"duration {durations[index]:.6f}")
    if durations:lines.append("file "+ffconcat_quote(files[-1]))
    path.write_text("\n".join(lines)+"\n",encoding="utf-8")

def make_scene_clip(topic,scene,index,total,audio:Path,work:Path,quality=1080,fps=24)->Path:
    duration=audio_seconds(audio)
    if not math.isfinite(duration) or duration<=0:raise ValueError("Invalid audio duration")
    visual=scene["visual"]
    steps=visual.get("steps") or [{}]
    weights=[s.get("weight",1) for s in steps]
    images=[];times=[duration*w/sum(weights) for w in weights]
    for step_i,step in enumerate(steps):
        state={**visual,**step}
        path=work/f"s{index:03d}_{step_i:02d}.png"
        render_scene(topic,scene,index,total,state,quality).save(path)
        images.append(path)
    listing=work/f"s{index:03d}.ffconcat"
    concat_file(listing,images,times)
    clip=work/f"s{index:03d}.mp4"
    run("ffmpeg","-nostdin","-v","error","-y","-f","concat","-safe","0","-i",str(listing),"-i",str(audio),
        "-map","0:v:0","-map","1:a:0","-vf",f"fps={fps},format=yuv420p","-t",f"{duration:.6f}",
        "-c:v","libx264","-preset","veryfast","-crf","20","-c:a","aac","-b:a","160k","-ar","48000","-ac","1","-threads","2",str(clip))
    return clip

def srt_time(seconds:float)->str:
    ms=max(0,round(seconds*1000));h,ms=divmod(ms,3600000);m,ms=divmod(ms,60000);s,ms=divmod(ms,1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

def write_captions(scenes,durations,path:Path)->None:
    # This is estimated phrase timing, not ASR or word-level alignment.
    cues=[];offset=0.
    for scene,duration in zip(scenes,durations):
        chunks=split_text(scene["narration"],max_chars=90)
        weights=[max(1,len(s)) for s in chunks];total=sum(weights)
        elapsed=0.
        for text,weight in zip(chunks,weights):
            start=offset+elapsed;elapsed+=duration*weight/total
            cues.append(f"{len(cues)+1}\n{srt_time(start)} --> {srt_time(offset+elapsed)}\n{text}\n")
        offset+=duration
    path.write_text("\n".join(cues),encoding="utf-8")
