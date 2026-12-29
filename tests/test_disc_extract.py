import shutil
import tempfile
import unittest
from pathlib import Path

from recompdeck.disc_extract import extract_disc, find_xdvdfs_base
from recompdeck.errors import ArchiveError
from tests.helpers import make_iso9660_image, make_xdvdfs_image


class DiscExtractTests(unittest.TestCase):
    def test_xdvdfs_file_is_extracted(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            image = root / "game.iso"
            make_xdvdfs_image(image, "default.xex", b"XEX2PAYLOAD")
            self.assertEqual(find_xdvdfs_base(image), 0)
            dest = root / "out"
            extract_disc(image, "xdvdfs", dest)
            self.assertEqual((dest / "default.xex").read_bytes(), b"XEX2PAYLOAD")
            self.assertTrue((dest / "default.xex").is_file())

    def test_unknown_extract_kind_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(ArchiveError):
                extract_disc(Path(td) / "x.iso", "rar", Path(td) / "out")

    @unittest.skipUnless(shutil.which("7z") or shutil.which("7zz") or shutil.which("7za"), "7z is not installed")
    def test_iso9660_image_is_extracted_with_7z(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            image = root / "disc.iso"
            make_iso9660_image(image, {"game.bin": b"ISO9660-PAYLOAD", "readme.txt": b"hello"})
            dest = root / "out"
            extract_disc(image, "iso9660", dest)
            self.assertEqual((dest / "GAME.BIN").read_bytes(), b"ISO9660-PAYLOAD")
            self.assertEqual((dest / "README.TXT").read_bytes(), b"hello")

    def test_missing_volume_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            image = Path(td) / "empty.iso"
            image.write_bytes(b"\0" * 0x20000)
            self.assertIsNone(find_xdvdfs_base(image))
            with self.assertRaises(ArchiveError):
                extract_disc(image, "xdvdfs", Path(td) / "out")


if __name__ == "__main__":
    unittest.main()
