# Bundled Tesseract model

`pan.traineddata` is the Punjabi (Gurmukhi) LSTM model for Tesseract 4/5 (`4.0.0_best_int`),
taken from the npm package `@tesseract.js-data/pan@1.0.0` (https://github.com/naptha/tessdata,
built from https://github.com/tesseract-ocr/tessdata, Apache-2.0).

It is bundled so `agents/ocr_vocabulary_agent.py` runs on a clean clone. A system install
(`apt install tesseract-ocr-pan`) takes precedence when present.
