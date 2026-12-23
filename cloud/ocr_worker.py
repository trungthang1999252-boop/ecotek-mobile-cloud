"""Subprocess-isolated CCCD OCR worker so ONNX memory is freed immediately after scanning."""

from __future__ import annotations

import asyncio
import base64
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

_PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _safe_filename(name: str, idx: int) -> str:
    stem = Path(str(name or f"image_{idx}.jpg")).name
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", stem).strip("._")
    if not cleaned:
        cleaned = f"image_{idx}.jpg"
    if "." not in cleaned:
        cleaned += ".jpg"
    return f"{idx:02d}_{cleaned}"


def scan_paths_to_dict(paths: list[str | Path]) -> dict[str, Any]:
    """Run dual/single-engine CCCD OCR synchronously on local image paths."""
    from src.cccd_scanner import scan_cccd_images

    res = scan_cccd_images([Path(p) for p in paths])
    entries_out: list[dict[str, Any]] = []
    for item in res.entries:
        crop_b64 = (
            base64.b64encode(item.crop_png).decode("ascii")
            if item.crop_png
            else ""
        )
        entries_out.append(
            {
                "cccd": item.cccd,
                "name": item.name,
                "status": item.status,
                "confidence": round(float(item.confidence), 4),
                "rapid_read": item.rapid_read,
                "winrt_read": item.winrt_read,
                "valid_vn": bool(item.valid_vn),
                "crop_b64": crop_b64,
                "source_file": item.source_file,
                "row_y": round(float(item.row_y), 2),
            }
        )
    return {
        "ok": True,
        "entries": entries_out,
        "duplicates_removed": int(res.duplicates_removed),
        "warnings": list(res.warnings),
        "engines_used": list(res.engines_used),
    }


async def scan_image_bytes_subprocess(
    images: list[tuple[str, bytes]],
    timeout: float = 90.0,
) -> dict[str, Any]:
    """Scan uploaded image bytes inside a short-lived subprocess and free OCR RAM on exit."""
    if not images:
        return {
            "ok": True,
            "entries": [],
            "duplicates_removed": 0,
            "warnings": [],
            "engines_used": [],
        }

    tmp_dir = Path(tempfile.mkdtemp(prefix="ecotek_ocr_"))
    file_paths: list[str] = []
    try:
        for idx, (raw_name, raw_bytes) in enumerate(images, start=1):
            if not raw_bytes:
                continue
            target = tmp_dir / _safe_filename(raw_name, idx)
            target.write_bytes(raw_bytes)
            file_paths.append(str(target))

        if not file_paths:
            return {
                "ok": False,
                "error": "Không có dữ liệu ảnh hợp lệ để quét.",
                "entries": [],
                "duplicates_removed": 0,
                "warnings": [],
                "engines_used": [],
            }

        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"
        existing_pp = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = (
            f"{_PROJECT_ROOT}{os.pathsep}{existing_pp}"
            if existing_pp
            else str(_PROJECT_ROOT)
        )

        proc = await asyncio.create_subprocess_exec(
            sys.executable,
            "-m",
            "cloud.ocr_worker",
            *file_paths,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=str(_PROJECT_ROOT),
            env=env,
        )
        try:
            stdout_b, stderr_b = await asyncio.wait_for(
                proc.communicate(), timeout=timeout
            )
        except asyncio.TimeoutError:
            try:
                proc.kill()
                await proc.communicate()
            except Exception:
                pass
            return {
                "ok": False,
                "error": "Quá thời gian quét OCR ảnh CCCD.",
                "entries": [],
                "duplicates_removed": 0,
                "warnings": [],
                "engines_used": [],
            }

        stdout_text = stdout_b.decode("utf-8", errors="replace").strip()
        stderr_text = stderr_b.decode("utf-8", errors="replace").strip()
        if proc.returncode != 0 or not stdout_text:
            return {
                "ok": False,
                "error": stderr_text or f"OCR worker exited with code {proc.returncode}",
                "entries": [],
                "duplicates_removed": 0,
                "warnings": [],
                "engines_used": [],
            }

        try:
            parsed = json.loads(stdout_text)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError as exc:
            return {
                "ok": False,
                "error": f"Invalid OCR JSON output: {exc}",
                "entries": [],
                "duplicates_removed": 0,
                "warnings": [],
                "engines_used": [],
            }

        return {
            "ok": False,
            "error": "Unexpected OCR output format.",
            "entries": [],
            "duplicates_removed": 0,
            "warnings": [],
            "engines_used": [],
        }
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass
    args = list(sys.argv[1:] if argv is None else argv)
    if not args:
        print(
            json.dumps(
                {
                    "ok": False,
                    "error": "Missing image paths",
                    "entries": [],
                    "duplicates_removed": 0,
                    "warnings": [],
                    "engines_used": [],
                },
                ensure_ascii=False,
            )
        )
        return 1

    try:
        payload = scan_paths_to_dict(args)
        print(json.dumps(payload, ensure_ascii=False))
        return 0
    except Exception as exc:
        print(
            json.dumps(
                {
                    "ok": False,
                    "error": str(exc),
                    "entries": [],
                    "duplicates_removed": 0,
                    "warnings": [],
                    "engines_used": [],
                },
                ensure_ascii=False,
            )
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
