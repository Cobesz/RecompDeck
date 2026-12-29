import io
import os
import stat
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path

from recompdeck.archives import extract_release_archive, find_squashfs_offset, staged_files
from recompdeck.errors import ArchiveError


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.root = Path(self.td.name)

    def tearDown(self):
        self.td.cleanup()

    def make_zip(self, entries):
        path = self.root / "release.zip"
        with zipfile.ZipFile(path, "w") as zf:
            for name, data in entries.items():
                info = zipfile.ZipInfo(name)
                if name.endswith(".sh"):
                    info.external_attr = (stat.S_IFREG | 0o755) << 16
                zf.writestr(info, data)
        return path

    def test_zip_single_top_folder_is_stripped_and_shebang_executable(self):
        archive = self.make_zip(
            {
                "MyGame-v1/recomplauncher.json": "{}",
                "MyGame-v1/run.sh": "#!/bin/sh\necho hi\n",
                "MyGame-v1/sub/data.bin": "abc",
            }
        )
        staging = self.root / "staging"
        root, files = extract_release_archive(archive, staging)
        self.assertEqual(root.name, "MyGame-v1")
        self.assertEqual(files, ["recomplauncher.json", "run.sh", "sub/data.bin"])
        self.assertTrue(os.access(root / "run.sh", os.X_OK))

    def test_zip_path_traversal_rejected(self):
        archive = self.make_zip({"../evil.txt": "x"})
        with self.assertRaises(ArchiveError):
            extract_release_archive(archive, self.root / "staging")
        self.assertFalse((self.root / "evil.txt").exists())

    def test_zip_absolute_path_rejected(self):
        archive = self.make_zip({"/tmp/evil.txt": "x"})
        with self.assertRaises(ArchiveError):
            extract_release_archive(archive, self.root / "staging")

    def test_zip_symlink_outside_rejected(self):
        archive = self.root / "link.zip"
        with zipfile.ZipFile(archive, "w") as zf:
            info = zipfile.ZipInfo("link")
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            zf.writestr(info, "../../etc/passwd")
        with self.assertRaises(ArchiveError):
            extract_release_archive(archive, self.root / "staging")

    def test_zip_safe_symlink_kept(self):
        archive = self.root / "link.zip"
        with zipfile.ZipFile(archive, "w") as zf:
            zf.writestr("recomplauncher.json", "{}")
            zf.writestr("bin/game", b"\x7fELFxxxx")
            info = zipfile.ZipInfo("bin/alias")
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            zf.writestr(info, "game")
        root, files = extract_release_archive(archive, self.root / "staging")
        self.assertIn("bin/alias", files)
        self.assertTrue((root / "bin/alias").is_symlink())

    def test_tar_gz_extracts_and_validates(self):
        archive = self.root / "release.tar.gz"
        with tarfile.open(archive, "w:gz") as tf:
            data = b"hello"
            info = tarfile.TarInfo("Game-v1/AppRun")
            info.size = len(data)
            info.mode = 0o755
            tf.addfile(info, io.BytesIO(data))
        root, files = extract_release_archive(archive, self.root / "staging")
        self.assertEqual(files, ["AppRun"])

    def test_tar_symlink_outside_rejected(self):
        archive = self.root / "badlink.tar.gz"
        with tarfile.open(archive, "w:gz") as tf:
            info = tarfile.TarInfo("link")
            info.type = tarfile.SYMTYPE
            info.linkname = "../../etc/passwd"
            tf.addfile(info)
        with self.assertRaises(ArchiveError):
            extract_release_archive(archive, self.root / "staging")

    def test_nested_tar_gz_inside_zip_unwrapped(self):
        inner = self.root / "inner.tar.gz"
        with tarfile.open(inner, "w:gz") as tf:
            data = b"binary"
            info = tarfile.TarInfo("Game/AppRun")
            info.size = len(data)
            info.mode = 0o755
            tf.addfile(info, io.BytesIO(data))
        archive = self.root / "outer.zip"
        with zipfile.ZipFile(archive, "w") as zf:
            zf.write(inner, "Game-linux.tar.gz")
        root, files = extract_release_archive(archive, self.root / "staging")
        self.assertIn("AppRun", files)

    def test_empty_archive_rejected(self):
        archive = self.root / "empty.zip"
        with zipfile.ZipFile(archive, "w"):
            pass
        with self.assertRaises(ArchiveError):
            extract_release_archive(archive, self.root / "staging")

    def test_find_squashfs_offset_synthetic(self):
        data = bytearray(8192)
        data[4096:4100] = b"hsqs"
        import struct

        struct.pack_into("<II", data, 4096 + 12, 131072, 0)
        struct.pack_into("<HHHHHH", data, 4096 + 20, 1, 17, 0, 0, 4, 0)
        struct.pack_into("<Q", data, 4096 + 40, 4096)
        path = self.root / "fake.bin"
        path.write_bytes(bytes(data))
        self.assertEqual(find_squashfs_offset(path), 4096)


if __name__ == "__main__":
    unittest.main()
