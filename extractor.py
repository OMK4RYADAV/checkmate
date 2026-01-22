# extractor.py
import os
import json
from io import BytesIO

from dotenv import load_dotenv
from PIL import Image
import fitz  # PyMuPDF

# image processing
import numpy as np
import cv2

# Gemini client (Google GenAI)
try:
    from google import genai
except Exception as e:
    raise RuntimeError("google-genai library missing or failed to import. Install google-genai. Error: " + str(e))

# -------------------- config --------------------
load_dotenv()
API_KEY = os.getenv("GENAI_API_KEY") or os.getenv("GEMINI_API_KEY")
if not API_KEY:
    raise RuntimeError("GENAI_API_KEY / GEMINI_API_KEY missing in .env")

client = genai.Client(api_key=API_KEY)
GENAI_MODEL = os.getenv("GENAI_MODEL", "models/gemini-2.5-flash")


# ---------------- PDF -> cheque crops ----------------
def extract_images_from_pdf_filelike(pdf_filelike, render_zoom=2.5, min_region_area_ratio=0.01, padding_ratio=0.02):
    """
    Convert a PDF file-like object into a list of PIL.Image crops.
    Crops are attempted by detecting rectangular regions on each rendered page.
    Returns a flat list of PIL.Image objects (one per detected cheque region, in reading order).
    If no subregions are detected for a page, the full-page image is returned as a single item.
    """
    images_out = []

    # read bytes and open pdf
    pdf_bytes = pdf_filelike.read()
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")

    mat = fitz.Matrix(render_zoom, render_zoom)

    for page_number in range(doc.page_count):
        page = doc.load_page(page_number)
        pix = page.get_pixmap(matrix=mat, alpha=False)

        # convert to PIL
        pil_page = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
        np_img = np.array(pil_page)  # RGB

        h, w = np_img.shape[:2]
        page_area = h * w

        # grayscale and blur
        gray = cv2.cvtColor(np_img, cv2.COLOR_RGB2GRAY)
        blur = cv2.GaussianBlur(gray, (5, 5), 0)

        # adaptive threshold / Otsu
        _, thresh = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)

        # ensure foreground is white
        white_frac = np.count_nonzero(thresh) / (w * h)
        if white_frac < 0.5:
            thresh = cv2.bitwise_not(thresh)

        # morphological close to join regions
        kernel_w = max(15, int(w * 0.01))
        kernel_h = max(7, int(h * 0.01))
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (kernel_w, kernel_h))
        closed = cv2.morphologyEx(thresh, cv2.MORPH_CLOSE, kernel, iterations=2)

        # find contours
        contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        # filter contours
        candidate_bboxes = []
        min_area = page_area * float(min_region_area_ratio)
        for cnt in contours:
            x, y, cw, ch = cv2.boundingRect(cnt)
            area = cw * ch
            if area < min_area:
                continue
            aspect = cw / (ch + 1e-8)
            candidate_bboxes.append((x, y, cw, ch, area, aspect))

        # merge overlapping boxes (simple greedy)
        candidate_bboxes.sort(key=lambda t: t[4], reverse=True)
        merged = []
        for (x, y, cw, ch, area, aspect) in candidate_bboxes:
            rect = (x, y, x + cw, y + ch)
            merged_flag = False
            for i, (mx1, my1, mx2, my2) in enumerate(merged):
                ix1 = max(mx1, rect[0]); iy1 = max(my1, rect[1])
                ix2 = min(mx2, rect[2]); iy2 = min(my2, rect[3])
                iw = max(0, ix2 - ix1); ih = max(0, iy2 - iy1)
                inter = iw * ih
                area_union = (mx2 - mx1) * (my2 - my1) + area - inter
                if area_union <= 0:
                    continue
                iou = inter / area_union
                if iou > 0.25:
                    new_x1 = min(mx1, rect[0]); new_y1 = min(my1, rect[1])
                    new_x2 = max(mx2, rect[2]); new_y2 = max(my2, rect[3])
                    merged[i] = (new_x1, new_y1, new_x2, new_y2)
                    merged_flag = True
                    break
            if not merged_flag:
                merged.append(rect)

        # create crops with padding and sort top->bottom left->right
        page_crops = []
        for (x1, y1, x2, y2) in merged:
            cw = x2 - x1; ch = y2 - y1
            pad = int(max(cw, ch) * float(padding_ratio))
            sx = max(0, x1 - pad); sy = max(0, y1 - pad)
            ex = min(w, x2 + pad); ey = min(h, y2 + pad)
            crop = np_img[sy:ey, sx:ex]
            pil_crop = Image.fromarray(crop)
            page_crops.append((sy, sx, pil_crop))

        if page_crops:
            page_crops.sort(key=lambda t: (t[0], t[1]))
            for _, __, pil_crop in page_crops:
                images_out.append(pil_crop)
        else:
            # fallback: append full page
            images_out.append(pil_page)

    doc.close()
    return images_out


# ---------------- Gemini Vision call (image -> structured JSON) ----------------
def _resp_to_text(resp):
    """Try extract model text safely."""
    if resp is None:
        return ""
    txt = getattr(resp, "text", None)
    if isinstance(txt, str):
        return txt
    try:
        return str(resp)
    except Exception:
        return ""


def extract_cheque_details_from_image(pil_image):
    """
    Public function expected by main.py.
    Sends the full cropped cheque PIL image to Gemini Vision and
    returns a dictionary with keys:
      "Bank Name", "Date", "Payee Name", "Amount in Words",
      "Amount in Numbers", "Account Number", "Cheque Number"
    On any error, returns those keys with empty string values.
    """
    # convert to bytes
    try:
        buf = BytesIO()
        pil_image.save(buf, format="PNG")
        img_bytes = buf.getvalue()
    except Exception as e:
        print("[extractor] failed to convert PIL -> bytes:", e)
        return {
            "Bank Name": "",
            "Date": "",
            "Payee Name": "",
            "Amount in Words": "",
            "Amount in Numbers": "",
            "Account Number": "",
            "Cheque Number": "",
        }

    prompt = (
        "You are an expert at reading bank cheque images.\n\n"
        "Look at the cheque image I provide and return ONLY valid JSON with EXACTLY these keys:\n\n"
        "{\n"
        '  "Bank Name": "",\n'
        '  "Date": "",\n'
        '  "Payee Name": "",\n'
        '  "Amount in Words": "",\n'
        '  "Amount in Numbers": "",\n'
        '  "Account Number": "",\n'
        '  "Cheque Number": ""\n'
        "}\n\n"
        "Rules:\n"
        "- If a field is not visible, return an empty string for it.\n"
        "- Do NOT add extra keys or commentary. Output must be only JSON.\n"
    )

    try:
        resp = client.models.generate_content(
            model=GENAI_MODEL,
            contents=[
                {"text": prompt},
                {
                    "inline_data": {
                        "mime_type": "image/png",
                        "data": img_bytes,
                    }
                },
            ],
        )
    except Exception as e:
        print("[extractor] Gemini API call failed:", e)
        return {
            "Bank Name": "",
            "Date": "",
            "Payee Name": "",
            "Amount in Words": "",
            "Amount in Numbers": "",
            "Account Number": "",
            "Cheque Number": "",
        }

    raw_text = _resp_to_text(resp).strip()
    # remove code fences
    if raw_text.startswith("```"):
        raw_text = raw_text.replace("```json", "").replace("```", "").strip()

    try:
        data = json.loads(raw_text)
    except Exception as e:
        print("[extractor] JSON parse failed:", e, "raw:", raw_text[:200])
        data = {}

    fields = [
        "Bank Name",
        "Date",
        "Payee Name",
        "Amount in Words",
        "Amount in Numbers",
        "Account Number",
        "Cheque Number",
    ]
    cleaned = {field: str(data.get(field, "") or "") for field in fields}
    return cleaned
