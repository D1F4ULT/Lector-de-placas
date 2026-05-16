from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
import sys
from typing import Any

from .config import PLATE_PATTERNS

try:
    import cv2  # type: ignore
except ImportError:  # pragma: no cover
    cv2 = None

try:
    import numpy as np  # type: ignore
except ImportError:  # pragma: no cover
    np = None

try:
    import easyocr  # type: ignore
except ImportError:  # pragma: no cover
    easyocr = None

try:
    import pytesseract  # type: ignore
except ImportError:  # pragma: no cover
    pytesseract = None


ALNUM_PATTERN = re.compile(r"[^A-Z0-9]")


@dataclass
class DetectionResult:
    plate: str = ""
    normalized_plate: str = ""
    vehicle_kind: str = "Desconocido"
    service_type: str = "Desconocido"
    confidence: float = 0.0
    raw_text: str = ""
    source: str = "Manual"
    roi: Any = None
    engine: str = ""


class PlateRecognizer:
    def __init__(self) -> None:
        self._easyocr_reader = None

    def dependencies_status(self) -> str:
        camera = "OpenCV" if cv2 is not None else "Sin OpenCV"
        engines = []
        if easyocr is not None:
            engines.append("EasyOCR")
        if pytesseract is not None:
            engines.append("Tesseract")
        if not engines:
            engines.append("OCR manual")
        return f"{camera} | {' / '.join(engines)}"

    def process_image(self, frame: Any) -> DetectionResult:
        if cv2 is None or np is None:
            raise RuntimeError("OpenCV y NumPy son necesarios para la lectura automática.")

        roi = self._detect_plate_region(frame)
        service_type = self._classify_service_type(roi)
        variants = self._build_variants(roi)
        best_candidate = self._run_ocr(variants)

        if best_candidate["plate"]:
            return DetectionResult(
                plate=best_candidate["plate"],
                normalized_plate=best_candidate["plate"],
                vehicle_kind=best_candidate["vehicle_kind"],
                service_type=service_type,
                confidence=best_candidate["confidence"],
                raw_text=best_candidate["raw_text"],
                source=best_candidate["engine"],
                roi=roi,
                engine=best_candidate["engine"],
            )

        return DetectionResult(
            plate="",
            normalized_plate="",
            vehicle_kind="Desconocido",
            service_type=service_type,
            confidence=0.0,
            raw_text=best_candidate["raw_text"],
            source=best_candidate["engine"] or "Manual",
            roi=roi,
            engine=best_candidate["engine"],
        )

    def normalize_plate(self, value: str) -> tuple[str, str]:
        cleaned = ALNUM_PATTERN.sub("", value.upper())
        for vehicle_kind, pattern in PLATE_PATTERNS.items():
            match = pattern.search(cleaned)
            if match:
                return match.group(0), vehicle_kind
        return "", "Desconocido"

    def _detect_plate_region(self, frame: Any) -> Any:
        if cv2 is None or np is None or frame is None:
            return frame

        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        filtered = cv2.bilateralFilter(gray, 11, 17, 17)
        edges = cv2.Canny(filtered, 30, 200)

        contours, _ = cv2.findContours(edges, cv2.RETR_TREE, cv2.CHAIN_APPROX_SIMPLE)
        contours = sorted(contours, key=cv2.contourArea, reverse=True)[:20]

        for contour in contours:
            perimeter = cv2.arcLength(contour, True)
            approx = cv2.approxPolyDP(contour, 0.018 * perimeter, True)
            x, y, w, h = cv2.boundingRect(contour)
            aspect_ratio = w / max(h, 1)
            area = w * h

            if len(approx) == 4 and 2.2 <= aspect_ratio <= 6.5 and area >= 3000:
                pad_x = int(w * 0.06)
                pad_y = int(h * 0.18)
                y0 = max(y - pad_y, 0)
                y1 = min(y + h + pad_y, frame.shape[0])
                x0 = max(x - pad_x, 0)
                x1 = min(x + w + pad_x, frame.shape[1])
                return frame[y0:y1, x0:x1]

        return frame

    def _classify_service_type(self, roi: Any) -> str:
        if cv2 is None or np is None or roi is None or getattr(roi, "size", 0) == 0:
            return "Desconocido"

        hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
        yellow_mask = cv2.inRange(hsv, np.array([16, 70, 70]), np.array([40, 255, 255]))
        white_mask = cv2.inRange(hsv, np.array([0, 0, 170]), np.array([180, 70, 255]))
        total_pixels = roi.shape[0] * roi.shape[1]

        yellow_ratio = float(cv2.countNonZero(yellow_mask)) / max(total_pixels, 1)
        white_ratio = float(cv2.countNonZero(white_mask)) / max(total_pixels, 1)

        if yellow_ratio >= 0.18:
            return "Público"
        if white_ratio >= 0.20:
            return "Particular"
        return "Desconocido"

    def _build_variants(self, roi: Any) -> list[Any]:
        if cv2 is None or np is None or roi is None or getattr(roi, "size", 0) == 0:
            return []

        gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
        resized = cv2.resize(gray, None, fx=2.2, fy=2.2, interpolation=cv2.INTER_CUBIC)
        blur = cv2.GaussianBlur(resized, (5, 5), 0)
        adaptive = cv2.adaptiveThreshold(
            blur,
            255,
            cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
            cv2.THRESH_BINARY,
            31,
            9,
        )
        otsu = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1]
        inverted = cv2.bitwise_not(otsu)
        return [resized, adaptive, otsu, inverted]

    def _run_ocr(self, variants: list[Any]) -> dict[str, Any]:
        best = {
            "plate": "",
            "vehicle_kind": "Desconocido",
            "confidence": 0.0,
            "raw_text": "",
            "engine": "",
        }

        for image in variants:
            candidates = []
            candidates.extend(self._read_with_easyocr(image))
            candidates.extend(self._read_with_tesseract(image))

            for text, confidence, engine in candidates:
                normalized_plate, vehicle_kind = self.normalize_plate(text)
                if not normalized_plate:
                    if not best["raw_text"] and text.strip():
                        best["raw_text"] = text.strip()
                    continue

                if confidence >= best["confidence"]:
                    best = {
                        "plate": normalized_plate,
                        "vehicle_kind": vehicle_kind,
                        "confidence": round(float(confidence), 2),
                        "raw_text": text.strip(),
                        "engine": engine,
                    }

        return best

    def _read_with_easyocr(self, image: Any) -> list[tuple[str, float, str]]:
        if easyocr is None:
            return []

        if self._easyocr_reader is None:
            reader_kwargs = {"gpu": False}
            bundled_model_dir = self._easyocr_model_dir()
            if bundled_model_dir is not None:
                reader_kwargs["model_storage_directory"] = str(bundled_model_dir)
                reader_kwargs["download_enabled"] = False
            self._easyocr_reader = easyocr.Reader(["en"], **reader_kwargs)

        try:
            results = self._easyocr_reader.readtext(
                image,
                allowlist="ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789",
                paragraph=False,
                detail=1,
            )
        except Exception:
            return []

        parsed = []
        for _, text, confidence in results:
            parsed.append((text, float(confidence), "EasyOCR"))
        return parsed

    def _read_with_tesseract(self, image: Any) -> list[tuple[str, float, str]]:
        if pytesseract is None:
            return []

        try:
            text = pytesseract.image_to_string(
                image,
                config="--psm 7 -c tessedit_char_whitelist=ABCDEFGHIJKLMNÑOPQRSTUVWXYZ0123456789",
            )
        except Exception:
            return []

        text = text.strip()
        if not text:
            return []
        return [(text, 0.55, "Tesseract")]

    def _easyocr_model_dir(self) -> Path | None:
        if not getattr(sys, "frozen", False):
            return None

        bundled_root = Path(getattr(sys, "_MEIPASS", ""))
        if not bundled_root:
            return None

        model_dir = bundled_root / "easyocr_models"
        if model_dir.exists():
            return model_dir
        return None
