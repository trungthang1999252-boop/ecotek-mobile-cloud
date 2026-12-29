"""Dual-engine cross-verified Vietnamese CCCD scanner for batch account login."""

from __future__ import annotations

import asyncio
import gc
import io
import logging
import os
import re
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional, Union

import cv2
import numpy as np
from PIL import Image, ImageOps

logger = logging.getLogger(__name__)

# Exact 63 official Vietnamese province/city 3-digit codes for CCCD prefixes.
VN_PROVINCE_CODES: frozenset[str] = frozenset(
    {
        "001", "002", "004", "006", "008", "010", "011", "012", "014", "015",
        "017", "019", "020", "022", "024", "025", "026", "027", "030", "031",
        "033", "034", "035", "036", "037", "038", "040", "042", "044", "045",
        "046", "048", "049", "051", "052", "054", "056", "058", "060", "062",
        "064", "066", "067", "068", "070", "072", "074", "075", "077", "079",
        "080", "082", "083", "084", "086", "087", "089", "091", "092", "093",
        "094", "095", "096",
    }
)

_EXACT_12_RE = re.compile(r"(?<!\d)\d{12}(?!\d)")
_GROUPED_12_RE = re.compile(r"(?:^|[^\d])((?:\d{3,4}[\s.\-]+){2,3}\d{3,4})(?=$|[^\d])")
_CONFUSED_TOKEN_RE = re.compile(r"(?:^|[^\w])([0-9OoQDIl|SsBZz.\-]{12,18})(?=$|[^\w])")

_DATE_RE = re.compile(r"\b\d{1,2}[/\-.]\d{1,2}[/\-.]\d{2,4}\b")
_PHONE_RE = re.compile(r"(?<!\d)0\d{8,10}(?!\d)")
_ANY_DIGITS_RE = re.compile(r"\b\d+\b")
_LEAD_STT_RE = re.compile(r"^\s*\d{1,3}[.):\-\s]+")
_BAD_TOKENS_RE = re.compile(r"\b(?:Nam|Nữ|Nu|B11|B1|B2|A1|A2|FC)\b", re.IGNORECASE)

_OCR_DIGIT_MAP = str.maketrans(
    {
        "O": "0",
        "o": "0",
        "Q": "0",
        "D": "0",
        "I": "1",
        "l": "1",
        "|": "1",
        "S": "5",
        "s": "5",
        "B": "8",
        "Z": "2",
        "z": "2",
    }
)

_RAPID_LOCK = threading.Lock()
_RAPID_INSTANCE: Any = None
_RAPID_LOW_MEM_INSTANCE: Any = None


def _get_rapid_ocr(low_mem: bool = False) -> Any:
    """Lazy thread-safe RapidOCR loader so app startup stays fast."""
    global _RAPID_INSTANCE, _RAPID_LOW_MEM_INSTANCE
    if low_mem:
        if _RAPID_LOW_MEM_INSTANCE is None:
            with _RAPID_LOCK:
                if _RAPID_LOW_MEM_INSTANCE is None:
                    from rapidocr_onnxruntime import RapidOCR

                    _RAPID_LOW_MEM_INSTANCE = RapidOCR(
                        intra_op_num_threads=1,
                        inter_op_num_threads=1,
                        use_cls=False,
                        det_limit_type="max",
                        det_limit_side_len=736,
                        max_side_len=1024,
                        rec_batch_num=1,
                    )
        return _RAPID_LOW_MEM_INSTANCE

    if _RAPID_INSTANCE is None:
        with _RAPID_LOCK:
            if _RAPID_INSTANCE is None:
                from rapidocr_onnxruntime import RapidOCR

                threads = max(2, min(4, os.cpu_count() or 2))
                try:
                    _RAPID_INSTANCE = RapidOCR(
                        intra_op_num_threads=threads,
                        inter_op_num_threads=1,
                        use_cls=False,
                    )
                except TypeError:
                    _RAPID_INSTANCE = RapidOCR()
    return _RAPID_INSTANCE


def _run_winrt_ocr_lines(pil_img: Image.Image) -> list[str]:
    """Run Windows built-in WinRT OCR on a PIL image and return recognized lines."""
    try:
        from winrt.windows.graphics.imaging import BitmapDecoder
        from winrt.windows.media.ocr import OcrEngine
        from winrt.windows.storage.streams import DataWriter, InMemoryRandomAccessStream
    except Exception:
        return []

    async def _recognize() -> list[str]:
        buf = io.BytesIO()
        pil_img.save(buf, format="PNG")
        data = buf.getvalue()

        stream = InMemoryRandomAccessStream()
        writer = DataWriter(stream)
        writer.write_bytes(data)
        await writer.store_async()
        await writer.flush_async()
        writer.detach_stream()
        stream.seek(0)

        decoder = await BitmapDecoder.create_async(stream)
        bmp = await decoder.get_software_bitmap_async()
        engine = OcrEngine.try_create_from_user_profile_languages()
        if engine is None:
            return []
        res = await engine.recognize_async(bmp)
        return [str(line.text or "") for line in res.lines]

    try:
        return asyncio.run(_recognize())
    except Exception as exc:
        logger.debug("WinRT OCR skipped/failed: %s", exc)
        return []


def is_valid_vn_cccd(code: str) -> bool:
    """Validate official 12-digit Vietnamese CCCD structure."""
    if not isinstance(code, str) or len(code) != 12 or not code.isascii() or not code.isdigit():
        return False
    if code[:3] not in VN_PROVINCE_CODES:
        return False
    century_gender = code[3]
    if century_gender not in "0123":
        return False
    base_century = 1900 if century_gender in "01" else 2000
    birth_year = base_century + int(code[4:6])
    return 1930 <= birth_year <= 2012


def normalize_cccd_token(raw: str) -> list[str]:
    """Extract clean 12-digit CCCD candidates from OCR text without slicing 13+ digit strings."""
    text = str(raw or "").strip()
    if not text:
        return []

    results: list[str] = []
    seen: set[str] = set()

    def _add(cand: str) -> None:
        if cand and cand not in seen:
            seen.add(cand)
            results.append(cand)

    # 1. Exact standalone 12-digit numbers.
    for m in _EXACT_12_RE.finditer(text):
        _add(m.group(0))

    # 2. Space/dot/hyphen-grouped 12-digit tokens (e.g. 0380 9500 1234).
    for m in _GROUPED_12_RE.finditer(text):
        digits = re.sub(r"[\s.\-]+", "", m.group(1))
        if len(digits) == 12 and digits.isdigit():
            _add(digits)

    # 3. Conservative character-confusion repair ONLY if no valid VN CCCD found yet.
    if not any(is_valid_vn_cccd(c) for c in results):
        for m in _CONFUSED_TOKEN_RE.finditer(text):
            stripped = re.sub(r"[.\-]+", "", m.group(1))
            if len(stripped) != 12:
                continue
            orig_digits = sum(1 for ch in stripped if ch.isdigit())
            if orig_digits < 10:
                continue
            repaired = stripped.translate(_OCR_DIGIT_MAP)
            if len(repaired) == 12 and repaired.isdigit() and is_valid_vn_cccd(repaired):
                _add(repaired)

    return results


def clean_paired_name(parts: list[str]) -> str:
    """Clean OCR tokens on the left/right of a CCCD cell into a readable student name."""
    joined = " ".join(str(p or "").strip() for p in parts if str(p or "").strip())
    if not joined:
        return ""
    text = _LEAD_STT_RE.sub("", joined)
    text = _DATE_RE.sub(" ", text)
    text = _EXACT_12_RE.sub(" ", text)
    text = _PHONE_RE.sub(" ", text)
    text = _BAD_TOKENS_RE.sub(" ", text)
    text = _ANY_DIGITS_RE.sub(" ", text)
    text = re.sub(r"[|•·_;:=+]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip(" -.,:/\\")
    if len(text) < 2 or not any(ch.isalpha() for ch in text):
        return ""
    return text


@dataclass
class ScannedCccdEntry:
    cccd: str
    name: str
    status: str  # "verified" | "high" | "check"
    confidence: float
    rapid_read: str
    winrt_read: str
    valid_vn: bool
    crop_png: bytes = b""
    source_file: str = ""
    row_y: float = 0.0


@dataclass
class ScanResult:
    entries: list[ScannedCccdEntry] = field(default_factory=list)
    duplicates_removed: int = 0
    warnings: list[str] = field(default_factory=list)
    engines_used: list[str] = field(default_factory=list)


def _load_pil_image(source: Union[str, Path, bytes, Image.Image]) -> tuple[str, Image.Image]:
    if isinstance(source, Image.Image):
        return ("clipboard", ImageOps.exif_transpose(source).convert("RGB"))
    if isinstance(source, (bytes, bytearray)):
        img = Image.open(io.BytesIO(bytes(source)))
        return ("clipboard", ImageOps.exif_transpose(img).convert("RGB"))
    p = Path(source)
    with Image.open(p) as opened:
        rgb = ImageOps.exif_transpose(opened).convert("RGB")
    return (p.name, rgb)


def _upscale_image(pil_img: Image.Image) -> Image.Image:
    w, h = pil_img.size
    if w <= 0 or h <= 0:
        return pil_img
    max_w, max_h = 1800, 2600
    if w > max_w or h > max_h:
        scale = min(float(max_w) / float(w), float(max_h) / float(h))
        target_w = max(1, int(round(w * scale)))
        target_h = max(1, int(round(h * scale)))
        return pil_img.resize((target_w, target_h), Image.Resampling.LANCZOS)
    if w < 1400:
        target_w = min(2000, max(1400, int(round(w * 1.6))))
        scale = target_w / float(w)
        target_h = max(1, int(round(h * scale)))
        if target_h > max_h:
            scale = float(max_h) / float(h)
            target_h = max_h
            target_w = max(1, int(round(w * scale)))
        return pil_img.resize((target_w, target_h), Image.Resampling.LANCZOS)
    return pil_img


def _prepare_low_mem_image(pil_img: Image.Image) -> Image.Image:
    """Resize image into a compact resolution suitable for 512 MB Cloud containers."""
    w, h = pil_img.size
    if w <= 0 or h <= 0:
        return pil_img
    if w > 1280 or h > 2800:
        scale = min(1280.0 / float(w), 2800.0 / float(h))
        target_w = max(1, int(round(w * scale)))
        target_h = max(1, int(round(h * scale)))
        return pil_img.resize((target_w, target_h), Image.Resampling.LANCZOS)
    if w < 720:
        target_w = min(1080, int(round(w * 1.5)))
        scale = target_w / float(w)
        target_h = max(1, int(round(h * scale)))
        if target_h > 2400:
            scale = 2400.0 / float(h)
            target_h = 2400
            target_w = max(1, int(round(w * scale)))
        return pil_img.resize((target_w, target_h), Image.Resampling.LANCZOS)
    return pil_img


def _run_rapid_boxes(
    ocr: Any, img_np: np.ndarray, use_cls: Optional[bool] = None
) -> list[tuple[float, float, float, float, str, float]]:
    res, _ = ocr(img_np, use_cls=False) if use_cls is False else ocr(img_np)
    boxes: list[tuple[float, float, float, float, str, float]] = []
    if not res:
        return boxes
    for item in res:
        if not item or len(item) < 3:
            continue
        bbox, text, score = item[0], item[1], item[2]
        if not bbox:
            continue
        xs = [float(pt[0]) for pt in bbox]
        ys = [float(pt[1]) for pt in bbox]
        boxes.append((min(xs), min(ys), max(xs), max(ys), str(text or ""), float(score or 0.0)))
    return boxes


def _dedupe_tiled_boxes(
    boxes: list[tuple[float, float, float, float, str, float]],
) -> list[tuple[float, float, float, float, str, float]]:
    """Deduplicate overlapping boxes from adjacent horizontal strips."""
    deduped: list[tuple[float, float, float, float, str, float]] = []
    for box in boxes:
        x1, y1, x2, y2, text, score = box
        cy = (y1 + y2) * 0.5
        bh = max(1.0, y2 - y1)
        bw = max(1.0, x2 - x1)
        cleaned = re.sub(r"\s+", " ", text).strip()
        replaced = False
        for idx, prev in enumerate(deduped):
            px1, py1, px2, py2, ptext, pscore = prev
            pcy = (py1 + py2) * 0.5
            pbh = max(1.0, py2 - py1)
            pbw = max(1.0, px2 - px1)
            x_ov = min(x2, px2) - max(x1, px1)
            if abs(cy - pcy) <= 0.55 * max(bh, pbh) and x_ov >= 0.5 * min(bw, pbw):
                pcleaned = re.sub(r"\s+", " ", ptext).strip()
                if (score, len(cleaned)) > (pscore, len(pcleaned)):
                    deduped[idx] = box
                replaced = True
                break
        if not replaced:
            deduped.append(box)
    return deduped


def _run_rapid_boxes_tiled(
    ocr: Any,
    img_np: np.ndarray,
    strip_h: int = 480,
    overlap: int = 120,
) -> list[tuple[float, float, float, float, str, float]]:
    """Run RapidOCR in overlapping horizontal strips to cap peak ONNX activation RAM."""
    h = int(img_np.shape[0])
    if h <= strip_h + 60:
        return _run_rapid_boxes(ocr, img_np, use_cls=False)

    step = max(120, strip_h - overlap)
    raw_boxes: list[tuple[float, float, float, float, str, float]] = []
    y0 = 0
    while y0 < h:
        y1 = min(h, y0 + strip_h)
        tile = np.ascontiguousarray(img_np[y0:y1, :])
        for bx1, by1, bx2, by2, txt, sc in _run_rapid_boxes(ocr, tile, use_cls=False):
            raw_boxes.append((bx1, by1 + y0, bx2, by2 + y0, txt, sc))
        del tile
        if y1 >= h:
            break
        y0 += step
    return _dedupe_tiled_boxes(raw_boxes)


def _build_enhanced_image(rgb_np: np.ndarray) -> np.ndarray:
    gray = cv2.cvtColor(rgb_np, cv2.COLOR_RGB2GRAY)
    clahe = cv2.createCLAHE(clipLimit=2.2, tileGridSize=(8, 8))
    contrasted = clahe.apply(gray)
    blurred = cv2.GaussianBlur(contrasted, (0, 0), 1.2)
    sharpened = cv2.addWeighted(contrasted, 1.4, blurred, -0.4, 0)
    return cv2.cvtColor(sharpened, cv2.COLOR_GRAY2RGB)


def _merge_adjacent_numeric_boxes(
    boxes: list[tuple[float, float, float, float, str, float]],
) -> list[tuple[float, float, float, float, str, float]]:
    """Combine horizontally split digit chunks (e.g. '0380' + '95001234') on the same row."""
    numeric_parts: list[tuple[float, float, float, float, str, float]] = []
    for x1, y1, x2, y2, text, score in boxes:
        cleaned = re.sub(r"[\s.\-]+", "", text)
        if cleaned.isdigit() and 3 <= len(cleaned) <= 9:
            numeric_parts.append((x1, y1, x2, y2, cleaned, score))

    merged: list[tuple[float, float, float, float, str, float]] = []
    n = len(numeric_parts)
    for i in range(n):
        ax1, ay1, ax2, ay2, adig, ascore = numeric_parts[i]
        acy = (ay1 + ay2) * 0.5
        ah = max(1.0, ay2 - ay1)
        for j in range(n):
            if i == j:
                continue
            bx1, by1, bx2, by2, bdig, bscore = numeric_parts[j]
            if bx1 < ax1:
                continue
            bcy = (by1 + by2) * 0.5
            bh = max(1.0, by2 - by1)
            row_h = min(ah, bh)
            gap = bx1 - ax2
            if abs(acy - bcy) <= 0.6 * row_h and -0.2 * row_h <= gap < 2.5 * row_h:
                combined = adig + bdig
                if len(combined) == 12 and is_valid_vn_cccd(combined):
                    merged.append(
                        (
                            min(ax1, bx1),
                            min(ay1, by1),
                            max(ax2, bx2),
                            max(ay2, by2),
                            combined,
                            min(ascore, bscore),
                        )
                    )
    return merged


def _encode_png(rgb_np: np.ndarray) -> bytes:
    buf = io.BytesIO()
    Image.fromarray(rgb_np).save(buf, format="PNG")
    return buf.getvalue()


def _status_rank(status: str) -> int:
    return {"verified": 3, "high": 2, "check": 1}.get(status, 0)


def scan_cccd_images(
    sources: list[Union[str, Path, bytes, Image.Image]],
    low_mem: bool = False,
) -> ScanResult:
    """Scan 1 or more images for Vietnamese 12-digit CCCDs using dual-engine OCR."""
    result = ScanResult()
    if not sources:
        return result

    ocr = _get_rapid_ocr(low_mem=low_mem)
    engines_used: list[str] = ["RapidOCR"]
    winrt_checked = False
    winrt_available = False

    by_cccd: dict[str, ScannedCccdEntry] = {}

    for src in sources:
        try:
            src_name, pil_orig = _load_pil_image(src)
        except Exception as exc:
            result.warnings.append(f"Không đọc được ảnh ({src}): {exc}")
            continue

        pil_up = _prepare_low_mem_image(pil_orig) if low_mem else _upscale_image(pil_orig)
        rgb_np = np.array(pil_up)
        img_h, img_w = rgb_np.shape[:2]

        if low_mem:
            # Low-mem Pass 1: RapidOCR over overlapping horizontal strips.
            pass1_boxes = _run_rapid_boxes_tiled(ocr, rgb_np)
            pass1_merged = pass1_boxes + _merge_adjacent_numeric_boxes(pass1_boxes)
            pass2_merged: list[tuple[float, float, float, float, str, float]] = []
            has_pass1_cands = any(normalize_cccd_token(b[4]) for b in pass1_merged)
            if not has_pass1_cands:
                # Low-mem Pass 2 fallback: CLAHE enhanced strips only if Pass 1 found nothing.
                enh_np = _build_enhanced_image(rgb_np)
                pass2_boxes = _run_rapid_boxes_tiled(ocr, enh_np)
                pass2_merged = pass2_boxes + _merge_adjacent_numeric_boxes(pass2_boxes)
                del enh_np
            winrt_full_set: set[str] = set()
        else:
            # Pass 1: RapidOCR on prepared RGB image (orientation classifier disabled for speed).
            pass1_boxes = _run_rapid_boxes(ocr, rgb_np, use_cls=False)
            pass1_merged = pass1_boxes + _merge_adjacent_numeric_boxes(pass1_boxes)

            # Pass 3: Windows native WinRT full-image OCR (fast cross-check before optional Pass 2).
            winrt_lines = _run_winrt_ocr_lines(pil_up)
            if not winrt_checked:
                winrt_checked = True
                winrt_available = bool(winrt_lines)
                if winrt_available:
                    engines_used.append("WinRT")
            winrt_full_set = set()
            for line in winrt_lines:
                for cand in normalize_cccd_token(line):
                    winrt_full_set.add(cand)

            pass1_valid_codes = {
                cand
                for b in pass1_merged
                for cand in normalize_cccd_token(b[4])
                if is_valid_vn_cccd(cand)
            }
            winrt_valid_codes = {
                cand for cand in winrt_full_set if is_valid_vn_cccd(cand)
            }
            # Pass 2 (CLAHE full-page) only runs when Pass 1 missed codes or found none.
            if not pass1_valid_codes or bool(winrt_valid_codes - pass1_valid_codes):
                enh_np = _build_enhanced_image(rgb_np)
                pass2_boxes = _run_rapid_boxes(ocr, enh_np, use_cls=False)
                pass2_merged = pass2_boxes + _merge_adjacent_numeric_boxes(pass2_boxes)
                del enh_np
            else:
                pass2_merged = []

        # Cluster candidate CCCD boxes across Pass 1 and Pass 2.
        clusters: list[dict[str, Any]] = []
        for pass_tag, boxes in (("p1", pass1_merged), ("p2", pass2_merged)):
            for x1, y1, x2, y2, text, score in boxes:
                cands = normalize_cccd_token(text)
                if not cands:
                    continue
                cy = (y1 + y2) * 0.5
                cx = (x1 + x2) * 0.5
                bw = max(1.0, x2 - x1)
                bh = max(1.0, y2 - y1)

                matched_cluster = None
                for cl in clusters:
                    cl_cy = (cl["y1"] + cl["y2"]) * 0.5
                    cl_cx = (cl["x1"] + cl["x2"]) * 0.5
                    cl_w = max(1.0, cl["x2"] - cl["x1"])
                    cl_h = max(1.0, cl["y2"] - cl["y1"])
                    x_overlap = min(x2, cl["x2"]) - max(x1, cl["x1"])
                    if abs(cy - cl_cy) <= 0.6 * max(bh, cl_h) and (
                        x_overlap > 0 or abs(cx - cl_cx) <= 0.5 * max(bw, cl_w)
                    ):
                        matched_cluster = cl
                        break

                if matched_cluster is None:
                    matched_cluster = {
                        "x1": x1,
                        "y1": y1,
                        "x2": x2,
                        "y2": y2,
                        "votes": [],
                    }
                    clusters.append(matched_cluster)
                else:
                    matched_cluster["x1"] = min(matched_cluster["x1"], x1)
                    matched_cluster["y1"] = min(matched_cluster["y1"], y1)
                    matched_cluster["x2"] = max(matched_cluster["x2"], x2)
                    matched_cluster["y2"] = max(matched_cluster["y2"], y2)

                for cand in cands:
                    matched_cluster["votes"].append((cand, score, "rapid", pass_tag))

        # Sort clusters top-to-bottom for deterministic row order.
        clusters.sort(key=lambda c: ((c["y1"] + c["y2"]) * 0.5, c["x1"]))

        per_image_entries: list[ScannedCccdEntry] = []
        matched_codes_in_img: set[str] = set()

        for cl in clusters:
            x1, y1, x2, y2 = cl["x1"], cl["y1"], cl["x2"], cl["y2"]
            bw = max(1.0, x2 - x1)
            bh = max(1.0, y2 - y1)
            pad_x = max(16, int(round(bh * 0.6)))
            pad_y = max(12, int(round(bh * 0.5)))

            cx1 = max(0, int(round(x1)) - pad_x)
            cy1 = max(0, int(round(y1)) - pad_y)
            cx2 = min(img_w, int(round(x2)) + pad_x)
            cy2 = min(img_h, int(round(y2)) + pad_y)

            crop_rgb = rgb_np[cy1:cy2, cx1:cx2]
            crop_png = b""
            votes: list[tuple[str, float, str, str]] = list(cl["votes"])

            if crop_rgb.size > 0:
                ch, cw = crop_rgb.shape[:2]
                if low_mem:
                    zoom_scale = min(2.0, 96.0 / max(1, ch))
                    if zoom_scale > 1.05:
                        new_w = max(1, int(round(cw * zoom_scale)))
                        new_h = max(1, int(round(ch * zoom_scale)))
                        zoomed = cv2.resize(crop_rgb, (new_w, new_h), interpolation=cv2.INTER_CUBIC)
                    else:
                        zoomed = crop_rgb
                    bordered = cv2.copyMakeBorder(
                        zoomed, 12, 12, 12, 12, cv2.BORDER_CONSTANT, value=(255, 255, 255)
                    )
                    crop_png = _encode_png(bordered)

                    has_strong_valid = any(
                        is_valid_vn_cccd(cand) and sc >= 0.90 for cand, sc, _, _ in votes
                    )
                    if not has_strong_valid:
                        for _, _, _, _, txt, sc in _run_rapid_boxes(ocr, bordered, use_cls=False):
                            for cand in normalize_cccd_token(txt):
                                votes.append((cand, sc, "rapid", "p4_rapid"))
                else:
                    # Add Pass 3 full-image WinRT votes first so already-verified clusters skip Pass 4.
                    existing_cands = {v[0] for v in votes}
                    for cand in existing_cands:
                        if cand in winrt_full_set:
                            votes.append((cand, 0.92, "winrt", "p3_winrt"))

                    zoom_scale = min(max(2.0, 64.0 / max(1, ch)), 160.0 / max(1, ch))
                    if zoom_scale > 1.05:
                        new_w = max(1, int(round(cw * zoom_scale)))
                        new_h = max(1, int(round(ch * zoom_scale)))
                        zoomed = cv2.resize(crop_rgb, (new_w, new_h), interpolation=cv2.INTER_CUBIC)
                    else:
                        zoomed = crop_rgb
                    bordered = cv2.copyMakeBorder(
                        zoomed, 20, 20, 20, 20, cv2.BORDER_CONSTANT, value=(255, 255, 255)
                    )
                    crop_png = _encode_png(bordered)

                    has_rapid_valid = any(
                        is_valid_vn_cccd(cand) and sc >= 0.90
                        for cand, sc, eng, _ in votes
                        if eng == "rapid"
                    )
                    has_winrt_match = any(
                        is_valid_vn_cccd(cand)
                        for cand, _, eng, _ in votes
                        if eng == "winrt"
                    )
                    is_already_verified = (has_rapid_valid and has_winrt_match) or (
                        not winrt_available
                        and any(
                            is_valid_vn_cccd(cand) and sc >= 0.95
                            for cand, sc, eng, _ in votes
                            if eng == "rapid"
                        )
                    )
                    if not is_already_verified:
                        # Pass 4a: RapidOCR on zoomed padded crop.
                        for _, _, _, _, txt, sc in _run_rapid_boxes(ocr, bordered, use_cls=False):
                            for cand in normalize_cccd_token(txt):
                                votes.append((cand, sc, "rapid", "p4_rapid"))

                        # Pass 4b: WinRT OCR on zoomed padded crop.
                        crop_pil = Image.fromarray(bordered)
                        crop_winrt_lines = _run_winrt_ocr_lines(crop_pil)
                        if crop_winrt_lines and not winrt_available:
                            winrt_available = True
                            if "WinRT" not in engines_used:
                                engines_used.append("WinRT")
                        for line in crop_winrt_lines:
                            for cand in normalize_cccd_token(line):
                                votes.append((cand, 0.95, "winrt", "p4_winrt"))

            # Tally per candidate code.
            stats: dict[str, dict[str, Any]] = {}
            rapid_best_code = ""
            rapid_best_score = -1.0
            winrt_best_code = ""
            winrt_best_score = -1.0

            for cand, sc, eng, _ in votes:
                st = stats.setdefault(
                    cand,
                    {
                        "valid_vn": is_valid_vn_cccd(cand),
                        "engines": set(),
                        "count": 0,
                        "best_score": 0.0,
                    },
                )
                st["engines"].add(eng)
                st["count"] += 1
                if sc > st["best_score"]:
                    st["best_score"] = sc
                if eng == "rapid" and sc > rapid_best_score:
                    rapid_best_score = sc
                    rapid_best_code = cand
                if eng == "winrt" and sc > winrt_best_score:
                    winrt_best_score = sc
                    winrt_best_code = cand

            if not stats:
                continue

            winner_code, winner_st = max(
                stats.items(),
                key=lambda kv: (
                    1 if kv[1]["valid_vn"] else 0,
                    len(kv[1]["engines"]),
                    kv[1]["count"],
                    kv[1]["best_score"],
                ),
            )
            valid_vn = bool(winner_st["valid_vn"])
            agree_both = ("rapid" in winner_st["engines"]) and ("winrt" in winner_st["engines"])

            if valid_vn and agree_both:
                status = "verified"
            elif valid_vn and (
                (winner_st["count"] >= 2 and winner_st["best_score"] >= 0.92)
                or (low_mem and winner_st["best_score"] >= 0.90)
            ):
                status = "high"
            else:
                status = "check"

            # Pair student name from same-row Pass 1 boxes to the left (fallback right).
            cl_cy = (y1 + y2) * 0.5
            left_parts: list[tuple[float, str]] = []
            right_parts: list[tuple[float, str]] = []
            for bx1, by1, bx2, by2, btxt, _ in pass1_boxes:
                bcy = (by1 + by2) * 0.5
                bbh = max(1.0, by2 - by1)
                if abs(bcy - cl_cy) > 0.65 * max(bh, bbh):
                    continue
                if normalize_cccd_token(btxt):
                    continue
                bcx = (bx1 + bx2) * 0.5
                if bx2 <= x1 + 8 or bcx < x1:
                    left_parts.append((bx1, btxt))
                elif bx1 >= x2 - 8 or bcx > x2:
                    right_parts.append((bx1, btxt))

            left_parts.sort(key=lambda item: item[0])
            right_parts.sort(key=lambda item: item[0])
            paired_name = clean_paired_name([p[1] for p in left_parts])
            if not paired_name:
                paired_name = clean_paired_name([p[1] for p in right_parts])

            matched_codes_in_img.add(winner_code)
            per_image_entries.append(
                ScannedCccdEntry(
                    cccd=winner_code,
                    name=paired_name,
                    status=status,
                    confidence=float(winner_st["best_score"]),
                    rapid_read=rapid_best_code,
                    winrt_read=winrt_best_code if winrt_best_code else (winner_code if winner_code in winrt_full_set else ""),
                    valid_vn=valid_vn,
                    crop_png=crop_png,
                    source_file=src_name,
                    row_y=cl_cy,
                )
            )

        # Recover any valid VN CCCD detected by WinRT full-image pass that RapidOCR missed.
        for code in sorted(winrt_full_set):
            if code in matched_codes_in_img or not is_valid_vn_cccd(code):
                continue
            per_image_entries.append(
                ScannedCccdEntry(
                    cccd=code,
                    name="",
                    status="check",
                    confidence=0.75,
                    rapid_read="",
                    winrt_read=code,
                    valid_vn=True,
                    crop_png=b"",
                    source_file=src_name,
                    row_y=float(img_h),
                )
            )

        # Deduplicate strictly across passes and images preserving order.
        for entry in per_image_entries:
            existing = by_cccd.get(entry.cccd)
            if existing is None:
                by_cccd[entry.cccd] = entry
            else:
                result.duplicates_removed += 1
                new_key = (
                    1 if entry.valid_vn else 0,
                    _status_rank(entry.status),
                    entry.confidence,
                    1 if entry.name else 0,
                    1 if entry.crop_png else 0,
                )
                old_key = (
                    1 if existing.valid_vn else 0,
                    _status_rank(existing.status),
                    existing.confidence,
                    1 if existing.name else 0,
                    1 if existing.crop_png else 0,
                )
                if new_key > old_key:
                    if not entry.name and existing.name:
                        entry.name = existing.name
                    if not entry.crop_png and existing.crop_png:
                        entry.crop_png = existing.crop_png
                    by_cccd[entry.cccd] = entry
                else:
                    if not existing.name and entry.name:
                        existing.name = entry.name
                    if not existing.crop_png and entry.crop_png:
                        existing.crop_png = entry.crop_png

        if low_mem:
            del rgb_np, pil_up, pil_orig
            gc.collect()

    result.entries = list(by_cccd.values())
    result.engines_used = engines_used
    return result
