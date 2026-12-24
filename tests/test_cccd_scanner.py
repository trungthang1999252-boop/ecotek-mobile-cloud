"""Unit and integration tests for dual-engine Vietnamese CCCD scanning."""

from __future__ import annotations

import io
import unittest

from PIL import Image, ImageDraw, ImageFont

from src.cccd_scanner import (
    VN_PROVINCE_CODES,
    clean_paired_name,
    is_valid_vn_cccd,
    normalize_cccd_token,
    scan_cccd_images,
)


class TestCccdScanner(unittest.TestCase):
    def test_province_count_and_is_valid_vn_cccd(self) -> None:
        self.assertEqual(len(VN_PROVINCE_CODES), 63)

        # Valid 19xx and 20xx CCCDs across provinces
        self.assertTrue(is_valid_vn_cccd("038095001234"))   # Thanh Hoa, 1995, male
        self.assertTrue(is_valid_vn_cccd("001198004567"))   # Ha Noi, 1998, female
        self.assertTrue(is_valid_vn_cccd("079201008912"))   # TP HCM, 2001, male
        self.assertTrue(is_valid_vn_cccd("096304000123"))   # Ca Mau, 2004, female

        # Invalid codes: wrong length, invalid province, wrong century/gender, invalid year
        self.assertFalse(is_valid_vn_cccd("0912345678"))     # 10-digit phone
        self.assertFalse(is_valid_vn_cccd("0380950012345"))  # 13 digits
        self.assertFalse(is_valid_vn_cccd("000095001234"))   # province 000 invalid
        self.assertFalse(is_valid_vn_cccd("099095001234"))   # province 099 invalid
        self.assertFalse(is_valid_vn_cccd("038495001234"))   # century digit 4 invalid (21xx)
        self.assertFalse(is_valid_vn_cccd("038295001234"))   # 2095 > 2012
        self.assertFalse(is_valid_vn_cccd("038015001234"))   # 1915 < 1930
        self.assertFalse(is_valid_vn_cccd("03809500123A"))   # non-digit

    def test_normalize_cccd_token_and_clean_name(self) -> None:
        # Standalone and grouped 12-digit numbers
        self.assertEqual(normalize_cccd_token("038095001234"), ["038095001234"])
        self.assertEqual(normalize_cccd_token("0380 9500 1234"), ["038095001234"])
        self.assertEqual(normalize_cccd_token("038-095-001-234"), ["038095001234"])

        # Never slices 12 digits out of 13+ consecutive digits
        self.assertEqual(normalize_cccd_token("1234567890123"), [])
        self.assertEqual(normalize_cccd_token("0912345678"), [])

        # Conservative OCR character-confusion repair (>= 10 original digits)
        self.assertEqual(normalize_cccd_token("O38095001234"), ["038095001234"])
        self.assertEqual(normalize_cccd_token("03809500l23B"), ["038095001238"])
        self.assertEqual(normalize_cccd_token("OOO950012345"), [])  # too few original digits

        # Clean name pairing
        self.assertEqual(
            clean_paired_name(["1.", "Nguyễn Văn An", "B2", "0912345678"]),
            "Nguyễn Văn An",
        )
        self.assertEqual(clean_paired_name(["01", "12/05/1995"]), "")

    def test_scan_cccd_images_dual_ocr_and_dedup(self) -> None:
        img = Image.new("RGB", (980, 300), "white")
        draw = ImageDraw.Draw(img)
        try:
            font = ImageFont.truetype("arial.ttf", 24)
        except OSError:
            font = ImageFont.load_default()

        draw.text((24, 24), "STT   Ho va ten             So CCCD            Ghi chu", fill="black", font=font)
        draw.text((24, 78), "1     Nguyen Van An         038095001234       0912345678", fill="black", font=font)
        draw.text((24, 132), "2     Tran Thi Binh         001198004567       0987654321", fill="black", font=font)
        draw.text((24, 186), "3     Le Van Cuong          079201008912       1234567890123", fill="black", font=font)
        # Intentional duplicate row to verify strict deduplication
        draw.text((24, 240), "4     Nguyen Van An         038095001234       0912345678", fill="black", font=font)

        buf = io.BytesIO()
        img.save(buf, format="PNG")
        res = scan_cccd_images([buf.getvalue()])

        self.assertEqual(
            [e.cccd for e in res.entries],
            ["038095001234", "001198004567", "079201008912"],
        )
        self.assertGreaterEqual(res.duplicates_removed, 1)
        self.assertIn("nguyen van an", res.entries[0].name.lower())
        self.assertIn("tran thi binh", res.entries[1].name.lower())
        self.assertIn("le van cuong", res.entries[2].name.lower())

        for entry in res.entries:
            self.assertTrue(entry.valid_vn)
            self.assertGreater(len(entry.crop_png), 0)
            if "WinRT" in res.engines_used:
                self.assertEqual(entry.status, "verified")
            else:
                self.assertIn(entry.status, ("verified", "high"))

    def test_scan_cccd_images_low_mem_tiled_and_dedup(self) -> None:
        img = Image.new("RGB", (1400, 1800), "white")
        draw = ImageDraw.Draw(img)
        try:
            font = ImageFont.truetype("arial.ttf", 24)
        except OSError:
            font = ImageFont.load_default()

        rows = [
            ("1", "Nguyen Van An", "038095001234"),
            ("2", "Tran Thi Binh", "001198004567"),
            ("3", "Le Van Cuong", "079201008912"),
            ("4", "Pham Thi Dung", "034196002345"),
            ("5", "Hoang Van Em", "040092003456"),
            ("6", "Vu Thi Phuong", "031199004567"),
            ("7", "Do Van Giang", "027094005678"),
            ("8", "Bui Thi Hoa", "036197006789"),
            ("9", "Dang Van Khanh", "048093007890"),
            ("10", "Ngo Thi Lan", "092195008901"),
            # Intentional duplicate inside lower strips
            ("11", "Nguyen Van An", "038095001234"),
        ]
        draw.text((36, 30), "STT   Ho va ten             So CCCD            Ghi chu", fill="black", font=font)
        for idx, (stt, name, cccd) in enumerate(rows):
            y = 110 + idx * 145
            draw.text((36, y), f"{stt:<4}  {name:<20}  {cccd}       0912345678", fill="black", font=font)

        buf = io.BytesIO()
        img.save(buf, format="PNG")
        res = scan_cccd_images([buf.getvalue()], low_mem=True)

        expected_codes = [r[2] for r in rows[:-1]]
        self.assertEqual([e.cccd for e in res.entries], expected_codes)
        self.assertGreaterEqual(res.duplicates_removed, 1)
        self.assertEqual(res.engines_used, ["RapidOCR"])

        for entry, (_, expected_name, _) in zip(res.entries, rows[:-1]):
            self.assertTrue(entry.valid_vn)
            self.assertIn(entry.status, ("verified", "high"))
            self.assertGreater(len(entry.crop_png), 0)
            self.assertIn(expected_name.lower(), entry.name.lower())
            # Ensure overlap deduplication did not duplicate the student's name
            self.assertEqual(entry.name.lower().count(expected_name.lower()), 1)


if __name__ == "__main__":
    unittest.main()
