import tempfile
import unittest
from pathlib import Path

import piexif
from PIL import Image

from image_metadata_tool import process_image


class ProcessImageTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary_directory.name)
        self.source = self.root / "source.jpg"
        image = Image.new("RGB", (24, 16), (90, 120, 150))
        image.save(
            self.source,
            exif=piexif.dump(
                {
                    "0th": {piexif.ImageIFD.Make: "Original Camera"},
                    "Exif": {},
                    "GPS": {piexif.GPSIFD.GPSLatitudeRef: "N"},
                    "1st": {},
                    "thumbnail": None,
                }
            ),
        )

    def tearDown(self) -> None:
        self.temporary_directory.cleanup()

    def test_removes_existing_exif_and_gps(self) -> None:
        output = process_image(self.source, self.root / "clean")

        with Image.open(output) as image:
            exif = image.getexif()
            self.assertNotIn(piexif.ImageIFD.Make, exif)
            self.assertFalse(exif.get(34853))
            self.assertEqual(image.size, (24, 16))

    def test_adds_selected_camera_exif_after_cleaning(self) -> None:
        output = process_image(self.source, self.root / "front", camera="front")

        exif = piexif.load(str(output))
        self.assertEqual(exif["0th"][piexif.ImageIFD.Make], b"Apple")
        self.assertEqual(exif["0th"][piexif.ImageIFD.Model], b"iPhone 16 Pro Max")
        self.assertIn(piexif.ExifIFD.LensModel, exif["Exif"])
        self.assertEqual(exif["GPS"], {})

    def test_does_not_overwrite_existing_output(self) -> None:
        output_dir = self.root / "existing"
        output_dir.mkdir()
        output = output_dir / self.source.name
        output.write_bytes(b"keep")

        with self.assertRaises(FileExistsError):
            process_image(self.source, output_dir)
        self.assertEqual(output.read_bytes(), b"keep")

    def test_rejects_animated_webp(self) -> None:
        source = self.root / "animated.webp"
        frames = [Image.new("RGB", (8, 8), color) for color in ("red", "blue")]
        frames[0].save(source, save_all=True, append_images=frames[1:], duration=100, loop=0)

        with self.assertRaisesRegex(ValueError, "multi-frame"):
            process_image(source, self.root / "animated-output")


if __name__ == "__main__":
    unittest.main()
