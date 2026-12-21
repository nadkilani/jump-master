"""Fresh synthetic page per intervention. No app or remote browser connection."""
import io
import json
import os
from pathlib import Path
import shutil
import sys
from urllib.parse import urlparse

from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright

ROOT = Path("node_modules").resolve()
OUT = Path("runs")
JQ = "jquery/dist/jquery.min.js"
APPS = {
    "tiny": (["tinymce/tinymce.min.js"],
             """await tinymce.init({selector:'#doc',license_key:'gpl',height:450,
             onboarding:false,promotion:false,branding:false,toolbar_mode:'wrap',
             plugins:'link image lists table code charmap searchreplace fullscreen preview wordcount',
             toolbar:'undo redo | blocks fontfamily fontsize | bold italic underline strikethrough | forecolor backcolor | alignleft aligncenter alignright alignjustify | bullist numlist | outdent indent | link image table charmap searchreplace code preview fullscreen removeformat'})""",
             ".tox-editor-header button"),
    "summer": ([JQ,"summernote/dist/summernote-lite.css","summernote/dist/summernote-lite.js"],
               "$('#doc').summernote({height:300,dialogsFade:false})",
               ".note-toolbar button"),
    "quill": (["quill/dist/quill.snow.css","quill/dist/quill.js"],
              """new Quill('#doc',{theme:'snow',modules:{toolbar:[
              [{font:[]},{size:[]},{header:[1,2,3,false]}],
              ['bold','italic','underline','strike','blockquote','code-block'],
              [{list:'ordered'},{list:'bullet'},{script:'sub'},{script:'super'},
              {indent:'-1'},{indent:'+1'}],[{color:[]},{background:[]},{align:[]}],
              ['link','image','video','formula','clean']]}})""",
              ".ql-toolbar button,.ql-picker-label"),
    "trum": ([JQ,"trumbowyg/dist/ui/trumbowyg.css","trumbowyg/dist/trumbowyg.js"],
             "$('#doc').trumbowyg()",".trumbowyg-button-pane button"),
    "ck": (["ckeditor4/ckeditor.js"],
           """await new Promise(resolve=>CKEDITOR.replace('doc',{versionCheck:false,
           height:300,removePlugins:'scayt,wsc',on:{instanceReady:resolve}}))""",
           ".cke_top a.cke_button,.cke_top a.cke_combo_button"),
    "jodit": (["jodit/es2021/jodit.min.css","jodit/es2021/jodit.min.js"],
              """Jodit.make('#doc',{height:420,toolbarAdaptive:false,
              showXPathInStatusbar:false,showTooltip:false})""",
              ".jodit-toolbar__box button"),
    "sheet": (["x-data-spreadsheet/dist/xspreadsheet.css","x-data-spreadsheet/dist/xspreadsheet.js"],
              """document.querySelector('#doc').innerHTML='';
              x_spreadsheet('#doc',{view:{width:()=>1170,height:()=>520}})""",
              ".x-spreadsheet-toolbar-btn"),
}


def route(req):
    url = urlparse(req.request.url)
    path = (ROOT / url.path.lstrip("/")).resolve()
    if url.netloc != "offline.invalid":
        req.abort()
    elif url.path == "/":
        req.fulfill(content_type="text/html", body="""<!doctype html>
        <meta charset=utf-8><style>body{margin:16px;font:14px Arial}</style>
        <div id=doc>Quarterly summary for sample team</div>""")
    elif path.is_relative_to(ROOT) and path.is_file():
        req.fulfill(path=path)
    else:
        req.abort()


FEATURES = """selector=>Array.from(document.querySelectorAll(selector)).flatMap(e=>{
 const {x,y,width:w,height:h}=e.getBoundingClientRect()
 if(!w || !h || e.matches(':disabled,[aria-disabled=true],.disabled') ||
    !e.contains(document.elementFromPoint(x+w/2,y+h/2))) return []
 const a=k=>e.getAttribute(k)
 return [{x,y,w,h, name:a('aria-label')||a('title')||e.innerText.trim()||'',
    popup:!!((a('aria-haspopup')&&a('aria-haspopup')!='false')||e.hasAttribute('aria-expanded')),
    toggle:e.hasAttribute('aria-pressed')}]
})"""


def capture(page):
    return Image.open(io.BytesIO(page.screenshot())).convert("RGB")


def collect(browser, app):
    assets, init, selector = APPS[app]
    rows = []
    index = 0
    page = browser.new_page(viewport={"width": 1200, "height": 640},
                            service_workers="block", accept_downloads=False)
    page.context.route("**/*", route)
    page.set_default_timeout(15000)
    while True:
        page.goto("https://offline.invalid/")
        for asset in assets:
            if asset.endswith(".css"):
                page.add_style_tag(url="/"+asset)
            else:
                page.add_script_tag(url="/"+asset)
        page.evaluate("async()=>{" + init + ";await document.fonts.ready}")
        page.wait_for_timeout(150)
        controls = page.evaluate(FEATURES, selector)
        if not index:
            assert controls, app
            print(app, len(controls), [r["name"] for r in controls], flush=True)
            first = controls
            before = capture(page)
            before.save(OUT / f"{app}.png")
            (OUT / f"{app}-pre.json").write_text(json.dumps(controls))
            if os.getenv("SCAN"):
                page.close()
                return
        assert controls == first, (app, index, controls)
        r = controls[index]
        x, y, w, h = (r[k] for k in ("x","y","w","h"))
        page.mouse.click(x+w/2, y+h/2)
        page.mouse.move(1198, 630)
        page.wait_for_timeout(400)
        after = capture(page)
        after.save(OUT / f"{app}-{index}.png")
        rows.append(dict(r, app=app, index=index))
        index += 1
        if index == len(controls):
            break
    page.close()
    for start in range(0, len(rows), 16):
        sheet = Image.new("RGB", (1440, 848), "white")
        for i, row in enumerate(rows[start:start+16]):
            im = Image.open(OUT / f"{app}-{row['index']}.png").resize((360,192))
            pos = (i%4*360, i//4*212)
            sheet.paste(im,(pos[0],pos[1]+20))
            ImageDraw.Draw(sheet).text(pos,f"{start+i} {row['name']}", fill="red")
        sheet.save(OUT / f"{app}_{start}.jpg",quality=90)
    (OUT / f"{app}.json").write_text(json.dumps(rows))


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=shutil.which("chromium"))
        for name in sys.argv[1:] or APPS:
            collect(browser, name)
        browser.close()
