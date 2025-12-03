import os
from typing import Optional
from PIL import Image
import numpy as np
import cv2

# Try PaddleOCR, EasyOCR, then Tesseract (fallback)
_PADDLE_OK = False
_EASY_OK = False
_TESS_OK = False
_PADDLE = None
_EASY = None

try:
    from paddleocr import PaddleOCR
    _PADDLE = PaddleOCR(use_angle_cls=True, lang="en", show_log=False)
    _PADDLE_OK = True
except Exception:
    _PADDLE = None
    _PADDLE_OK = False

try:
    import easyocr # type: ignore
    # Initialize EasyOCR reader lazily to avoid long startup in some cases
    _EASY = easyocr.Reader(["tr", "en"], gpu=False)
    _EASY_OK = True
except Exception:
    _EASY = None
    _EASY_OK = False

try:
    import pytesseract
    _TESS_OK = True
except Exception:
    _TESS_OK = False

def _pillow_to_cv(img: Image.Image):
    arr = np.array(img)
    if arr.ndim == 2:
        return cv2.cvtColor(arr, cv2.COLOR_GRAY2BGR)
    return cv2.cvtColor(arr, cv2.COLOR_RGB2BGR)

def _cv_to_pillow(img_cv):
    return Image.fromarray(cv2.cvtColor(img_cv, cv2.COLOR_BGR2RGB))

def _preprocess_for_ocr(pil_img: Image.Image):
    img = _pillow_to_cv(pil_img)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    # CLAHE + bilateral (balanced contrast + denoise)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8,8))
    gray = clahe.apply(gray)
    gray = cv2.bilateralFilter(gray, 9, 75, 75)
    # Slight unsharp
    g = cv2.GaussianBlur(gray, (0,0), sigmaX=1.0)
    gray = cv2.addWeighted(gray, 1.05, g, -0.05, 0)
    # Adaptive threshold to get clear text for tesseract fallback (Paddle/Easy handle grayscale too)
    thresh = cv2.adaptiveThreshold(gray, 255,
                                   cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                   cv2.THRESH_BINARY, 31, 11)
    return thresh

def _normalize_text(s: str) -> str:
    if not s:
        return ""
    return " ".join(s.replace("\r", "").split())

class OcrEngine:
    def __init__(self):
        self._paddle = _PADDLE if _PADDLE_OK else None
        self._easy = _EASY if _EASY_OK else None
        self._tess = _TESS_OK

    def process(self, pil_image: Image.Image) -> str:
        if not isinstance(pil_image, Image.Image):
            try:
                pil_image = Image.open(pil_image).convert("RGB")
            except Exception:
                return ""

        # Preprocess once
        processed = _preprocess_for_ocr(pil_image)

        # Try Paddle (preferable)
        if self._paddle:
            try:
                # Paddle accepts numpy RGB; convert from processed (which is single-channel)
                rgb = cv2.cvtColor(processed, cv2.COLOR_GRAY2RGB)
                result = self._paddle.ocr(rgb) 
                texts = []
                for block in result:
                    if not block:
                        continue
                    # block may be list of detections
                    for det in block:
                        # det = [box, (text, score)]
                        try:
                            txt = det[1][0] if isinstance(det[1], (list, tuple)) else det[1]
                            if txt:
                                texts.append(str(txt))
                        except Exception:
                            continue
                joined = _normalize_text("\n".join(texts))
                if len(joined) > 5:
                    return joined
            except Exception:
                pass

        # Try EasyOCR
        if self._easy:
            try:
                arr = np.array(pil_image)
                # easyocr works on RGB or BGR numpy
                res = self._easy.readtext(arr, detail=0, paragraph=True)
                if res:
                    joined = _normalize_text("\n".join(res))
                    if len(joined) > 5:
                        return joined
            except Exception:
                pass

        # Tesseract fallback
        if self._tess:
            try:
                # use processed image (binary) which is clearer for tesseract
                pil_for_tess = _cv_to_pillow(processed)
                import pytesseract
                text = pytesseract.image_to_string(pil_for_tess, lang="tur+eng", config="--oem 3 --psm 6")
                joined = _normalize_text(text)
                return joined
            except Exception:
                pass

        return ""
