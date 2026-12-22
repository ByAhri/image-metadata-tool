# Image Metadata Tool

A local command-line utility for cleaning image files and optionally adding camera-style EXIF fields or applying mild image transformations. Originals are never modified; results are written to a separate output directory.

## Requirements

- Python 3.10+
- Pillow
- piexif
- Optional: ExifTool on `PATH` for an additional metadata-cleaning pass

Install the Python dependencies:

```powershell
python -m pip install -r requirements.txt
```

Install ExifTool separately from its official distribution if you want the additional cleanup pass. The tool still works without it: images are decoded and re-encoded without carrying over metadata blocks.

## Usage

```powershell
python image_metadata_tool.py .\photo.jpg --output-dir .\processed
python image_metadata_tool.py .\photo.jpg --camera front --output-dir .\processed
python image_metadata_tool.py .\photo.jpg --camera rear --pixel-treatment strong --output-dir .\processed
python image_metadata_tool.py .\*.jpg .\other.png --camera none --output-dir .\processed
```

Supported input formats are JPEG, PNG, and WebP. Animated and multi-frame images are rejected rather than silently flattened. Existing output files are never overwritten.

`--camera front` and `--camera rear` add a small set of plausible iPhone 16 Pro Max EXIF fields. These fields are generated metadata, not evidence that the image was captured by that device. The utility does not generate location data.

`--pixel-treatment standard|strong` applies a small downscale/upscale, subtle blur, and lossy encoding. It can affect image appearance, and does not reliably remove or defeat invisible watermarks such as SynthID. Use it only where you have the rights to modify the image.

Metadata removal does not alter visible image content by design, but decoding/re-encoding can change pixel values and color rendering. Keep the originals and review outputs before use.

## Options

```text
python image_metadata_tool.py --help
```
