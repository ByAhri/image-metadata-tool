from __future__ import annotations

import argparse
import io
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

import piexif
from PIL import Image, ImageFilter, ImageOps, UnidentifiedImageError


SUPPORTED_FORMATS = {"JPEG", "PNG", "WEBP"}
CAMERA_PRESETS = {
    "front": {
        "lens": "iPhone 16 Pro Max front camera 2.69mm f/1.9",
        "aperture": (19, 10),
        "focal_length": (269, 100),
        "equivalent_focal_length": 23,
        "exposure": (1, 100),
    },
    "rear": {
        "lens": "iPhone 16 Pro Max back triple camera 6.86mm f/1.78",
        "aperture": (178, 100),
        "focal_length": (686, 100),
        "equivalent_focal_length": 24,
        "exposure": (1, 120),
    },
}
TREATMENT_PRESETS = {
    "standard": {"scale": 0.985, "blur": 0.08, "quality": 92},
    "strong": {"scale": 0.95, "blur": 0.22, "quality": 84},
}


def build_exif(camera: str, captured_at: datetime) -> bytes:
    preset = CAMERA_PRESETS[camera]
    timestamp = captured_at.strftime("%Y:%m:%d %H:%M:%S")
    exif_dict = {
        "0th": {
            piexif.ImageIFD.Make: "Apple",
            piexif.ImageIFD.Model: "iPhone 16 Pro Max",
            piexif.ImageIFD.Software: "Image Metadata Tool",
            piexif.ImageIFD.DateTime: timestamp,
        },
        "Exif": {
            piexif.ExifIFD.DateTimeOriginal: timestamp,
            piexif.ExifIFD.DateTimeDigitized: timestamp,
            piexif.ExifIFD.LensMake: "Apple",
            piexif.ExifIFD.LensModel: preset["lens"],
            piexif.ExifIFD.FNumber: preset["aperture"],
            piexif.ExifIFD.ExposureTime: preset["exposure"],
            piexif.ExifIFD.ISOSpeedRatings: 100,
            piexif.ExifIFD.FocalLength: preset["focal_length"],
            piexif.ExifIFD.FocalLengthIn35mmFilm: preset["equivalent_focal_length"],
        },
        "GPS": {},
        "1st": {},
        "thumbnail": None,
    }
    return piexif.dump(exif_dict)


def apply_pixel_treatment(image: Image.Image, treatment: str) -> Image.Image:
    if treatment == "off":
        return image

    preset = TREATMENT_PRESETS[treatment]
    width, height = image.size
    reduced_size = (max(1, round(width * preset["scale"])), max(1, round(height * preset["scale"])))
    image = image.resize(reduced_size, Image.Resampling.LANCZOS)
    image = image.resize((width, height), Image.Resampling.LANCZOS)
    if preset["blur"]:
        image = image.filter(ImageFilter.GaussianBlur(radius=preset["blur"]))
    return image


def _normalize_mode(image: Image.Image, image_format: str) -> Image.Image:
    if image_format == "JPEG":
        return image.convert("RGB")
    if image_format == "PNG":
        if image.mode in ("1", "P", "LA"):
            return image.convert("RGBA" if "transparency" in image.info or image.mode == "LA" else "RGB")
        if image.mode not in ("RGB", "RGBA", "L", "I", "F"):
            return image.convert("RGB")
        return image
    if image_format == "WEBP":
        if image.mode not in ("RGB", "RGBA"):
            return image.convert("RGBA" if "transparency" in image.info else "RGB")
        return image
    raise ValueError(f"Unsupported image format: {image_format}")


def _save_image(image: Image.Image, image_format: str, path: Path, camera: str, treatment: str) -> None:
    options: dict[str, object] = {}
    if treatment != "off" and image_format in ("JPEG", "WEBP"):
        options["quality"] = TREATMENT_PRESETS[treatment]["quality"]
    if camera != "none":
        options["exif"] = build_exif(camera, datetime.now().astimezone())
    image.save(path, format=image_format, **options)


def process_image(
    source: Path,
    output_dir: Path,
    camera: str = "none",
    treatment: str = "off",
) -> Path:
    source = source.expanduser().resolve(strict=True)
    output_dir = output_dir.expanduser().resolve()
    if not source.is_file():
        raise ValueError(f"Input is not a file: {source}")
    output_dir.mkdir(parents=True, exist_ok=True)

    with Image.open(source) as opened:
        image_format = opened.format
        if image_format not in SUPPORTED_FORMATS:
            raise ValueError(f"Unsupported image format {image_format!r}; use JPEG, PNG, or WebP")
        if getattr(opened, "n_frames", 1) != 1:
            raise ValueError("Animated and multi-frame images are not supported")
        image = ImageOps.exif_transpose(opened)
        image.load()

    image = _normalize_mode(image, image_format)
    image = apply_pixel_treatment(image, treatment)
    target = output_dir / source.name
    if target.resolve() == source:
        raise ValueError("Output path must not be the input file")

    with tempfile.NamedTemporaryFile(
        dir=output_dir,
        prefix=f".{source.stem}.",
        suffix=source.suffix,
        delete=False,
    ) as temporary:
        temporary_path = Path(temporary.name)

    created_output = False
    try:
        _save_image(image, image_format, temporary_path, camera, treatment)
        exiftool = shutil.which("exiftool")
        if exiftool:
            result = subprocess.run(
                [exiftool, "-all=", "-overwrite_original", str(temporary_path)],
                capture_output=True,
                text=True,
                check=False,
            )
            if result.returncode:
                details = result.stderr.strip() or result.stdout.strip()
                raise RuntimeError(f"ExifTool metadata cleanup failed: {details}")

            if camera != "none":
                _save_camera_metadata(temporary_path, image_format, camera)

        with target.open("xb") as destination:
            created_output = True
            with temporary_path.open("rb") as processed:
                shutil.copyfileobj(processed, destination)
    except Exception:
        if created_output:
            target.unlink(missing_ok=True)
        raise
    finally:
        temporary_path.unlink(missing_ok=True)

    return target


def _save_camera_metadata(path: Path, image_format: str, camera: str) -> None:
    with Image.open(path) as image:
        image.load()
        _save_image(image, image_format, path, camera, "off")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Remove embedded image metadata and optionally add camera-style EXIF fields."
    )
    parser.add_argument("images", nargs="+", type=Path, help="Input JPEG, PNG, or WebP image(s)")
    parser.add_argument("--output-dir", type=Path, default=Path("processed"))
    parser.add_argument("--camera", choices=("none", "front", "rear"), default="none")
    parser.add_argument(
        "--pixel-treatment",
        choices=("off", "standard", "strong"),
        default="off",
        help="Apply resampling and, for JPEG/WebP, lossy encoding; no watermark-removal guarantee",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    failed = False
    for source in args.images:
        try:
            output = process_image(source, args.output_dir, args.camera, args.pixel_treatment)
            print(f"Processed: {source} -> {output}")
        except (OSError, RuntimeError, UnidentifiedImageError, ValueError) as error:
            print(f"Failed: {source}: {error}", file=sys.stderr)
            failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
