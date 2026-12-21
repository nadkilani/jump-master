"""Offline, known-region OCR test. All words rendered from synthetic literals."""
import ctypes as C
from ctypes.util import find_library
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import sys
import time
from zipfile import ZipFile

os.environ["OMP_THREAD_LIMIT"] = "1"
import numpy as np
import onnxruntime as ort
from PIL import Image, ImageOps
from playwright.sync_api import sync_playwright

MESSAGES = [
    "Export complete", "Export not complete", "Exporting report...",
    "Export failed - temporary lock", "Error 0x80070020", "Error 0x8007002D",
    "Replace existing file?", "Waiting for confirmation", "File already exists",
    "Message sent", "Message not sent", "Draft saved", "Draft not saved",
    "Upload paused", "Upload complete", "Sync failed", "Offline",
    "Meeting canceled", "Meeting not canceled", "Calendar updated",
    "Protected View", "Read-only", "Slide 11 of 18", "Cell B8: #REF!",
]
STYLES = [
    ("Arial", 11, "#222", "#fff"), ("Arial", 14, "#222", "#fff"),
    ("Arial", 14, "#eee", "#252525"), ("Arial", 18, "#222", "#fff"),
    ("Open Sans", 12, "#555", "#f0f0f0"), ("Open Sans", 16, "#fff", "#8a1111"),
]
WEIGHT = "48fc40f24f6d2a207a2b1091d3437eb3cc3eb6b676dc3ef9c37384005483683b"


def render():
    rows = []
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=shutil.which("chromium"))
        page = browser.new_page(viewport={"width":480,"height":900})
        page.context.set_offline(True)
        for i,(font,size,fg,bg) in enumerate(STYLES):
            page.set_content(f"""<style>body{{margin:0;background:{bg}}}
            span{{display:inline-block;color:{fg};padding:2px 5px;
            font:400 {size}px/{size+6}px "{font}"}}</style>""" +
            "".join(f"<div><span>{text}</span></div>" for text in MESSAGES))
            boxes = page.locator("span").evaluate_all(
                "els=>els.map(e=>[e.offsetLeft,e.offsetTop,e.offsetWidth,e.offsetHeight])")
            sheet = Image.open(io.BytesIO(page.screenshot())).convert("RGB")
            for text,(x,y,w,h) in zip(MESSAGES,boxes,strict=True):
                assert y+h<=900 and x+w<=480
                rows.append((i,text,sheet.crop((x,y,x+w,y+h))))
        print("Chromium",browser.version)
        browser.close()
    return rows


def paddle(wheel):
    with ZipFile(wheel) as z:
        weights=z.read("rapidocr_onnxruntime/models/ch_PP-OCRv4_rec_infer.onnx")
    if hashlib.sha256(weights).hexdigest()!=WEIGHT:
        raise ValueError("Unexpected OCR weights")
    cfg=ort.SessionOptions()
    cfg.intra_op_num_threads=cfg.inter_op_num_threads=1
    session=ort.InferenceSession(weights,cfg,providers=["CPUExecutionProvider"])
    vocab=[""]+session.get_modelmeta().custom_metadata_map["character"].splitlines()+[" "]
    assert len(vocab)==session.get_outputs()[0].shape[-1]
    key=session.get_inputs()[0].name

    def recognize(im):
        arr=np.asarray(im,dtype=np.float32)[:,:,::-1].transpose(2,0,1)
        batch=np.zeros((1,3,48,max(320,im.width)),np.float32)
        batch[0,:,:,:im.width]=arr/127.5-1
        ids=session.run(None,{key:batch})[0][0].argmax(axis=1)
        return "".join(vocab[n] for j,n in enumerate(ids) if j==0 or n!=ids[j-1])
    return recognize


class Tess:
    def __init__(self):
        lib=C.CDLL(find_library("tesseract"))
        ptr=C.c_void_p
        def fn(name,result,*args):
            call=getattr(lib,"Tess"+name)
            call.restype=result
            call.argtypes=args
            return call
        self.handle=fn("BaseAPICreate",ptr)()
        init=fn("BaseAPIInit3",C.c_int,ptr,C.c_char_p,C.c_char_p)
        if init(self.handle,None,b"eng"):
            raise RuntimeError("English tessdata unavailable")
        fn("BaseAPISetPageSegMode",None,ptr,C.c_int)(self.handle,7)
        self.set_image=fn("BaseAPISetImage",None,ptr,C.c_char_p,*[C.c_int]*4)
        self.get=fn("BaseAPIGetUTF8Text",ptr,ptr)
        self.free=fn("DeleteText",None,ptr)
        self.close=fn("BaseAPIDelete",None,ptr)

    def __call__(self,im):
        data=im.tobytes()
        self.set_image(self.handle,data,im.width,im.height,3,im.width*3)
        text=self.get(self.handle)
        if not text:
            return ""
        try:
            return C.string_at(text).decode().strip()
        finally:
            self.free(text)


def read(model,im):
    if sum(im.getpixel((0,0)))<384:
        im=ImageOps.invert(im)
    resized=im.resize((round(im.width*48/im.height),48),Image.Resampling.BILINEAR)
    return model(resized)


def normalize(s):
    return re.sub(r"\s+"," ",s.strip().casefold())


def main():
    rows=render()
    tess=Tess()
    results=[]
    models=[("PP-OCRv4",paddle(sys.argv[1])),("Tesseract",tess)]
    if "--reverse" in sys.argv:
        models.reverse()
    for name,model in models:
        for _,_,im in rows[:5]:
            read(model,im)
        times=[]
        for style,text,im in rows:
            t=time.perf_counter_ns()
            output=read(model,im)
            times.append((time.perf_counter_ns()-t)/1e6)
            results.append([name,style,text,output,normalize(output)==normalize(text)])
        scores=[r for r in results if r[0]==name]
        print(name,"exact",sum(r[-1] for r in scores),"/",len(scores),
              "by style",[sum(r[-1] for r in scores if r[1]==i) for i in range(len(STYLES))],
              "warm p50/p95 ms",np.round(np.percentile(times,[50,95]),2).tolist())
        for group in ("not ","0x"):
            sample=[r for r in scores if group in r[2]]
            print(group,"exact",sum(r[-1] for r in sample),"/",len(sample))
    tess.close(tess.handle)
    Path("ocr_reverse.json" if "--reverse" in sys.argv else "ocr_results.json").write_text(json.dumps(results,ensure_ascii=False,indent=1)+"\n")


if __name__=="__main__":
    main()
