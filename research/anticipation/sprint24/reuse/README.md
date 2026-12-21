# Which components should Jump Master reuse?

Research cutoff 21 December 2026 UTC. [Thirteen GUI candidates](../open_gui_models.md) and [recent work on proactive perception](../recent_research.md) cover the model and evaluation choices. This note ranks them for our current Windows anticipation experiments. Only the two OCR backends below ran here.

## Decision

**Start with an event subscription, one known status region and local text recognition.** Keep timing prediction separate. Use an additional visual model only for a measured miss, such as an icon-only transition or a message that crosses regions. The desktop agent must still invalidate observations on stop, hold or scope change and verify actual state independently. A forecast, a generated screen, OCR and agreement between models grant no authority.

| Priority | Reuse | What would justify it |
|---|---|---|
| 1 | [NightWatch](https://github.com/SuJQ0722/NightWatch/tree/60e47da9f00d6e4186fd9d6fb8348cd449d3c2dc) question bank, synthetic page builder and interrupt/void/wake rules | Isolate stale reasoning, stale targeting and wait time. Compare its observation policy with a notification plus fixed fallback at matched reads before testing the 0.8B watcher. Do not run the hosted agent setup. A watcher detects what already happened. It is a control for measuring the added value of forecasting. |
| 2 | [EdgeDive](https://github.com/boyi-liu/EdgeDive/tree/16bc3721630001e89d91bfa9130a56f813fdf6d9) marker benchmark and [EarlyKnow](https://github.com/junfeng0288/EarlyKnow-Bench/tree/428ef442fa2658f75976c0f9efebab35dbfa7f19) stability metric | Measure frame age, lost 50–300 ms transients and time to two consecutive correct estimates. Keep the answer key outside of the observer. Reimplement the scoring idea if no code license is provided. |
| 3 | [MiniCPM-V 4.7 1B](https://github.com/OpenBMB/MiniCPM-V/blob/c338612890/docs/minicpm_v4dot7_en.md) as the first small multimodal candidate | Test paired before/after crops on unseen styles and icon-only changes where the text reader abstains. Check actual cost including image encoding. [Publisher states Apache-2.0 for weights and code](https://github.com/OpenBMB/MiniCPM-V/blob/c338612890/docs/project_en.md#model-license). Check the exact files before redistribution. |
| 4 | [Amazon Chronos-3 Tiny](https://github.com/amazon-science/chronos-forecasting/tree/80265202572a65d7e397e1ad80ea9cacec8da3f8) or Chronos-Bolt Tiny | The 6 December release lists 25M parameters and 49.5 MB for Chronos-3 Tiny. Bolt Tiny is 9M. Use longer observed progress series, then compare the probability of completing in each future window against the current forest. Six observations alone give little history. Use trajectory samples for sums of future durations, never sums of marginal quantiles. The package is Apache-2.0. Weight terms still need checking. |
| 5 | [GUI-Owl 1.5](https://github.com/X-PLUG/MobileAgent/tree/89f32f3674/Mobile-Agent-v3.5) or [GUI-Actor](https://github.com/microsoft/GUI-Actor/tree/23f27214d5) for missing target coordinates | Only introduce a grounder if target discovery remains a bottleneck on disposable Office-like and web layouts. Measure coverage, ambiguity, occlusion and stale targets under DPI changes. Keep point proposals inert. |

A billion parameters at 16 bits require about 2 GB for weights alone. Four-bit packing has a theoretical floor of about 0.5 GB per billion. Decoding caches, image features, quantization metadata and runtime allocations add to these figures. No Windows throughput follows from parameter counts.

**Two packaging traps.** [Google's notice](https://github.com/google-research/timesfm/tree/ea457bd17a31c7df4d392ceef30bcb170ae1272a#license-notice-for-pretrained-weights) covers TimesFM weights through 2.5 under Apache-2.0 and restricts downloaded 3.0 weights to noncommercial, nonproduction use. [OmniParser's July update](https://github.com/microsoft/OmniParser/tree/a25511420c0785b4d1b92c0809aabf29cbb01285#model-weights-license) identifies the newer MIT detector separately from the earlier AGPL detectors. Its repository LICENSE and badge disagree. Keep it out of the installer pending review.

## Test completed here · reading status text

We rendered 24 synthetic strings in six Chromium styles, covering English export, mail, file, calendar, spreadsheet and slide messages. Each known line was cropped using renderer geometry, inverted on dark backgrounds and scaled to 48 pixels high before recognition. Tesseract used English single-line mode. The RapidOCR recognizer used BGR, zero padding to at least 320 pixels, greedy CTC decoding and its embedded alphabet. No detector, network inference, vocabulary correction, model training or real desktop recording. Exact match ignores case and repeated whitespace. All punctuation and remaining spaces count.

| Method | Exact / 144 | Negations / 24 | Codes / 12 | First warm p50 / p95 | Reversed order p50 / p95 |
|---|---:|---:|---:|---:|---:|
| Tesseract 5.5.0 English | 143 | 24 | 12 | 38.43 / 74.05 ms | 39.35 / 82.25 ms |
| PP-OCRv4 Chinese/English, 10.86 MB ONNX | 131 | 24 | 12 | 88.87 / 168.23 ms | 119.51 / 171.53 ms |

The second run reproduced every string. Tesseract read `Cell B8: #REF!` as `Cell BB: #REF!` at 11 px. PP-OCRv4 preserved B8 but dropped a space. The engines agreed on 131/144 outputs, all correct here. Requiring agreement would have abstained on 13 cases including 12 correct Tesseract reads. This post hoc diagnostic cannot establish independence or a safe decision threshold.

This tests reading already located lines. It omits capture, region discovery, queueing, model load, verification and response. Times include resizing, conversion and decoding after five warm-ups. One model at a time on a shared Linux CPU, with other sprint work running. Results are descriptive. A product decision needs Windows measurements on unseen fonts, locales, clipped lines, tiny digits and changing targets. The 144 cases reuse 24 phrases and do not establish general desktop accuracy. This older PP-OCRv4 conversion does not represent [PP-OCRv6](https://github.com/PaddlePaddle/PaddleOCR/tree/5cf92330404ea5860077b488557bdce2268e980e), whose upstream project lists a 1.5M tiny tier. Prefer testing that newer tier before training a text recognizer.

## Reproduction

Run `python verify_ocr.py` here for a standard-library recount, including equality across both runs. For regeneration use a separate Python 3.12 environment with the parent research dependencies, system Chromium 156.0.8078.79, Liberation and Open Sans fonts, libtesseract.so.5 and English tessdata. From this folder run

```sh
python -m pip install -r ../../requirements.txt onnxruntime==1.23.2
python -m pip download --no-deps --dest runs rapidocr_onnxruntime==1.4.4
python ocr_probe.py runs/rapidocr_onnxruntime-1.4.4-py3-none-any.whl
python ocr_probe.py runs/rapidocr_onnxruntime-1.4.4-py3-none-any.whl --reverse
python verify_ocr.py
```

The probe reads only the ONNX file from the wheel and checks its hash. It uses [ONNX Runtime](https://github.com/microsoft/onnxruntime) and the [Tesseract C API](https://github.com/tesseract-ocr/tesseract). RapidOCR lists this model hash in its [registry](https://github.com/RapidAI/RapidOCR/blob/c447ab83ddb75dea5efcc14576d0b2c5357f18b5/python/rapidocr/default_models.yaml) and specifies [Apache-2.0 for registered model conversions](https://github.com/RapidAI/RapidOCR/blob/c447ab83ddb75dea5efcc14576d0b2c5357f18b5/python/MODEL_LICENSES.md). [Tesseract fast data](https://github.com/tesseract-ocr/tessdata_fast) is Apache-2.0. No third-party binaries or weights are included.

| File | SHA-256 |
|---|---|
| rapidocr_onnxruntime 1.4.4 wheel | 971d7d5f223a7a808662229df1ef69893809d8457d834e6373d3854bc1782cbf |
| ch_PP-OCRv4_rec_infer.onnx | 48fc40f24f6d2a207a2b1091d3437eb3cc3eb6b676dc3ef9c37384005483683b |
| eng.traineddata | 7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2 |
