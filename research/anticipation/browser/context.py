"""Follow-up. Inspect one enclosing element for split-button descriptions."""
import json
from pathlib import Path
import shutil
import sys

from playwright.sync_api import sync_playwright
import collect

SUN = (["suneditor/dist/css/suneditor.min.css","suneditor/dist/suneditor.min.js"],
       """SUNEDITOR.create('doc',{height:'320px',width:'100%',buttonList:[
       ['undo','redo','font','fontSize','formatBlock','paragraphStyle','blockquote'],
       ['bold','underline','italic','strike','subscript','superscript','removeFormat'],
       ['fontColor','hiliteColor','textStyle','outdent','indent','align','horizontalRule','list','lineHeight'],
       ['table','link','image','video','audio'],
       ['fullScreen','showBlocks','codeView','preview','print']]})""",
       ".se-toolbar button")
EXTRA = """const p=e.parentElement
 const parent=p.getAttribute('aria-label')||p.getAttribute('title')||''
 const expandable=p.getAttribute('aria-haspopup')||p.hasAttribute('aria-expanded')
 return [{parent,expandable:!!expandable,x,y,w,h,"""


if __name__ == "__main__":
    collect.APPS["sun"] = SUN
    collect.FEATURES = collect.FEATURES.replace("return [{x,y,w,h,", EXTRA)
    collect.OUT = Path("runs/context")
    collect.OUT.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=shutil.which("chromium"))
        for name in sys.argv[1:] or [*collect.APPS]:
            collect.collect(browser,name)
        browser.close()
