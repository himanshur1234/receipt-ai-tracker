"""
processor.py — OCR & LLM Extraction
"""

import easyocr
import json
import re
from datetime import datetime
from ollama import Client
from dateutil import parser as date_parser  # Install via: pip install python-dateutil

# Initialize EasyOCR reader
reader = easyocr.Reader(["en"], gpu=False)

def extract_text_from_image(image_path: str) -> str:
    try:
        results = reader.readtext(image_path, detail=0)
        return " ".join(results) if results else ""
    except Exception as e:
        print(f"[processor] OCR error: {e}")
        return ""

def sanitize_total(value) -> float:
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    text = re.sub(r"[^\d,.\-]", "", text)
    if not text:
        return 0.0
    if "," in text and "." in text:
        if text.rfind(",") > text.rfind("."):
            text = text.replace(".", "").replace(",", ".")
        else:
            text = text.replace(",", "")
    elif "," in text:
        parts = text.split(",")
        if len(parts[-1]) == 3 and len(parts) > 1:
            text = text.replace(",", "")
        else:
            text = text.replace(",", ".")
    try:
        return float(text)
    except ValueError:
        return 0.0

def sanitize_date(date_str: str) -> str:
    """
    Robustly parse dates into YYYY-MM-DD.
    Handles DD/MM/YYYY, MM/DD/YYYY, and weird OCR years.
    """
    if not date_str or len(date_str.strip()) < 5:
        return datetime.now().strftime("%Y-%m-%d")
    
    try:
        # Use fuzzy parsing to handle random OCR noise
        # dayfirst=True is safer for Indian/EU style receipts
        dt = date_parser.parse(date_str, fuzzy=True, dayfirst=True)
        
        current_year = datetime.now().year
        corrected_year = dt.year

        # Fix common OCR year typos (e.g., 2048 -> 2018)
        if dt.year > current_year:
            str_year = str(dt.year)
            if len(str_year) == 4:
                # If it's a future year like 2048, try to fix the 3rd digit
                if str_year[2] in ['4', '8', '9']:
                    str_year = str_year[:2] + '1' + str_year[3:]
                    corrected_year = int(str_year)
            
            # If still in future, just use current year
            if corrected_year > current_year:
                corrected_year = current_year
                
        return f"{corrected_year:04d}-{dt.month:02d}-{dt.day:02d}"
    except (ValueError, OverflowError):
        # Fallback to current date if parsing is impossible
        return datetime.now().strftime("%Y-%m-%d")

def parse_with_ollama(raw_text: str) -> dict | None:
    if not raw_text.strip():
        return None

    client = Client(host="http://localhost:11434")

    prompt = f"""
    Convert this OCR text into JSON.
    TEXT: {raw_text}
    
    FIELDS:
    - "merchant": Store name
    - "date": Date (extract exactly as seen)
    - "total": Final total amount as float
    - "currency": Symbol or code (e.g. ₹, INR, $)
    - "category": [Food, Transport, Shopping, Utilities, Other]
    
    Return ONLY JSON.
    """

    try:
        response = client.chat(
            model="llama3.2",
            messages=[{"role": "user", "content": prompt}],
        )
        content = response["message"]["content"]
        json_match = re.search(r"\{.*\}", content, re.DOTALL)
        if json_match:
            data = json.loads(json_match.group())
            # APPLY SANITIZATION
            data["total"] = sanitize_total(data.get("total", 0))
            data["date"] = sanitize_date(str(data.get("date", "")))
            return data
        return None
    except Exception as e:
        print(f"[processor] Ollama error: {e}")
        return None