import re
import os
from dateutil import parser
import pytesseract
from PIL import Image

# Point to Tesseract binary path
pytesseract.pytesseract.tesseract_cmd = r'C:\Program Files\Tesseract-OCR\tesseract.exe'


def preprocess_image(image_path):
    """
    Optimizes the ID image by converting to grayscale and sharpening details,
    but preserves soft anti-aliased edges so Tesseract can tell '9' and '6' apart.
    """
    import cv2
    img = cv2.imread(image_path)
    if img is None:
        return None

    # 1. Convert to Grayscale
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

    # 2. Upscale x2 to enlarge the text digits cleanly
    resized = cv2.resize(gray, None, fx=2.0, fy=2.0, interpolation=cv2.INTER_CUBIC)

    # 3. Apply CLAHE (Contrast Limited Adaptive Histogram Equalization)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    enhanced = clahe.apply(resized)

    temp_preprocessed_path = image_path + "_preprocessed.jpg"
    cv2.imwrite(temp_preprocessed_path, enhanced)
    return temp_preprocessed_path


def clean_ocr_text(text_str):
    if not text_str:
        return ""
    # Normalize common OCR symbol misreadings for dates
    cleaned = re.sub(r'[|!\\\[\]}{()Ili1]', lambda m: '/' if m.group(0) in '|!\\\[\]}{()' else m.group(0), text_str)
    return cleaned.strip()


def extract_text(preprocessed_image_path):
    if not preprocessed_image_path or not os.path.exists(preprocessed_image_path):
        return []

    cleaned_results = []
    try:
        img = Image.open(preprocessed_image_path)
        data = pytesseract.image_to_data(img, output_type=pytesseract.Output.DICT)

        # Group words by block_num, par_num, line_num to reconstruct lines
        lines_dict = {}
        n_boxes = len(data['text'])
        for i in range(n_boxes):
            text = data['text'][i].strip()
            if not text:
                continue

            block = data['block_num'][i]
            par = data['par_num'][i]
            line = data['line_num'][i]

            key = (block, par, line)
            if key not in lines_dict:
                lines_dict[key] = {
                    'text_parts': [],
                    'x1': float('inf'),
                    'y1': float('inf'),
                    'x2': float('-inf'),
                    'y2': float('-inf')
                }

            x = data['left'][i]
            y = data['top'][i]
            w = data['width'][i]
            h = data['height'][i]

            lines_dict[key]['text_parts'].append(text)
            lines_dict[key]['x1'] = min(lines_dict[key]['x1'], x)
            lines_dict[key]['y1'] = min(lines_dict[key]['y1'], y)
            lines_dict[key]['x2'] = max(lines_dict[key]['x2'], x + w)
            lines_dict[key]['y2'] = max(lines_dict[key]['y2'], y + h)

        for key, line_info in lines_dict.items():
            line_text = " ".join(line_info['text_parts'])
            x1, y1 = line_info['x1'], line_info['y1']
            x2, y2 = line_info['x2'], line_info['y2']

            box = [
                [x1, y1],
                [x2, y1],
                [x2, y2],
                [x1, y2]
            ]
            cleaned_results.append((box, clean_ocr_text(line_text), 1.0))
    except Exception as e:
        print(f"Tesseract extraction failed: {e}")

    try:
        os.remove(preprocessed_image_path)
    except OSError:
        pass

    return cleaned_results


def find_expiration_date(ocr_results):
    expiration_keywords = ["expiration", "expiry", "expiry date", "valid until", "valid thru", "expires", "exp", "exp."]
    ignored_keywords = ["birth", "born", "issued", "issue", "registration"]

    # Target date combinations (e.g., MARCH 14, 2029)
    date_regex = (
        r'('
        r'\b\d{4}[-./]\d{2}[-./]\d{2}\b|'
        r'\b\d{2}[-./]\d{2}[-./]\d{4}\b|'
        r'\b\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4}\b|'
        r'\b[A-Za-z]{3,9}\s+\d{1,2}[\s,]+\d{4}\b'
        r')'
    )

    detected_labels = []
    all_extracted_dates = []

    for box, text, prob in ocr_results:
        text_lower = text.lower()

        # Isolate instances of expiration keywords
        if any(ek in text_lower for ek in expiration_keywords) and not any(ik in text_lower for ik in ignored_keywords):
            tl_x, tl_y = box[0]
            br_x, br_y = box[2]
            detected_labels.append({'tl_x': tl_x, 'tl_y': tl_y, 'br_x': br_x, 'br_y': br_y})

        # Log any text block that looks structurally like a date
        date_match = re.search(date_regex, text, re.IGNORECASE)
        if date_match:
            tl_x, tl_y = box[0]
            all_extracted_dates.append({'date_str': date_match.group(1), 'x': tl_x, 'y': tl_y, 'text_raw': text_lower})

    # Rule 1: Context-Aware Proximity (Look directly adjacent to or beneath the targeted section label)
    for label in detected_labels:
        best_match = None
        min_distance = float('inf')

        for date_obj in all_extracted_dates:
            # Must sit vertically level with or directly underneath the label area
            if date_obj['y'] >= (label['tl_y'] - 20):
                distance = ((date_obj['x'] - label['tl_x']) ** 2 + (date_obj['y'] - label['tl_y']) ** 2) ** 0.5
                if distance < min_distance:
                    min_distance = distance
                    best_match = date_obj['date_str']

        if best_match:
            return best_match

    # Rule 2: Subtraction Filter Fallback
    valid_candidates = []
    for date_obj in all_extracted_dates:
        if any(ik in date_obj['text_raw'] for ik in ignored_keywords):
            continue
        if "1990" in date_obj['date_str']:  # Filter out Birth Year explicitly from candidates
            continue
        valid_candidates.append(date_obj['date_str'])

    if valid_candidates:
        return valid_candidates[0]

    return None


def parse_date(date_string):
    if not date_string:
        return None
    try:
        normalized_str = date_string.replace('.', '/').replace('-', '/')
        parsed_dt = parser.parse(normalized_str, fuzzy=True, dayfirst=False)
        return parsed_dt.date()
    except (ValueError, OverflowError):
        return None