"""Recount the published predictions without fetching or loading the models."""
from collections import Counter
import json
from pathlib import Path
import re


def normalize(text):
    return re.sub(r"\s+", " ",text.strip().casefold())


def load(filename):
    rows=json.loads(Path(__file__).with_name(filename).read_text())
    result={}
    for model,style,text,out,ok in rows:
        assert (normalize(out)==normalize(text))==ok
        key=(model,style,text)
        assert key not in result
        result[key]=out
    return result


if __name__=="__main__":
    results=load("ocr_results.json")
    assert results==load("ocr_reverse.json")
    counts=Counter()
    tasks={(style,text) for _,style,text in results}
    assert len(tasks)==144 and len(results)==288
    for style,text in tasks:
        predictions=[]
        for model in ("Tesseract","PP-OCRv4"):
            pred=normalize(results[model,style,text])
            predictions.append(pred)
            counts[model]+=int(pred==normalize(text))
        if predictions[0]==predictions[1]:
            counts["agree"]+=1
            counts["agree_correct"]+=int(predictions[0]==normalize(text))
    print(dict(counts))
