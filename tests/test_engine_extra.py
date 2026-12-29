import json
import os
import struct
import tempfile
import unittest
from pathlib import Path

from recompdeck import nup
from recompdeck.errors import ArchiveError
from recompdeck.install_engine import FileTransaction


class FileTransactionTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.root = Path(self.td.name)
        self.target = self.root / "lib" / "game"
        self.target.mkdir(parents=True)
        (self.target / "old.txt").write_text("old")
        (self.target / "keep.txt").write_text("user")
        (self.target / "nested").mkdir()
        (self.target / "nested" / "drop.txt").write_text("drop")
        self.staged = self.root / "staged"
        self.staged.mkdir()
        (self.staged / "old.txt").write_text("new")
        (self.staged / "fresh.txt").write_text("fresh")
        self.rollback = self.root / "lib" / ".recompdeck" / "rollback" / "job"

    def tearDown(self):
        self.td.cleanup()

    def test_apply_replaces_and_drops_but_keeps_user_files(self):
        tx = FileTransaction(
            self.target,
            self.staged,
            ["old.txt", "fresh.txt"],
            ["nested/drop.txt"],
            self.rollback,
            target_existed=True,
        )
        tx.apply()
        tx.commit()
        self.assertEqual((self.target / "old.txt").read_text(), "new")
        self.assertEqual((self.target / "fresh.txt").read_text(), "fresh")
        self.assertFalse((self.target / "nested" / "drop.txt").exists())
        self.assertEqual((self.target / "keep.txt").read_text(), "user")
        self.assertFalse(self.rollback.exists())

    def test_conflict_with_non_empty_directory_rolls_back(self):
        (self.target / "fresh.txt").mkdir()
        (self.target / "fresh.txt" / "user-file").write_text("mine")
        tx = FileTransaction(
            self.target,
            self.staged,
            ["old.txt", "fresh.txt"],
            ["nested/drop.txt"],
            self.rollback,
            target_existed=True,
        )
        with self.assertRaises(ArchiveError):
            tx.apply()
        self.assertEqual((self.target / "old.txt").read_text(), "old")
        self.assertTrue((self.target / "nested" / "drop.txt").exists())
        self.assertEqual((self.target / "fresh.txt" / "user-file").read_text(), "mine")
        self.assertEqual((self.target / "keep.txt").read_text(), "user")
        self.assertFalse((self.target / "fresh.txt").is_file())

    def test_new_target_removed_on_failure(self):
        target = self.root / "lib" / "newgame"
        staged = self.root / "staged2"
        staged.mkdir()
        (staged / "ok.txt").write_text("ok")
        tx = FileTransaction(target, staged, ["ok.txt", "missing.txt"], [], self.root / "rb", target_existed=False)
        with self.assertRaises(ArchiveError):
            tx.apply()
        self.assertFalse(target.exists())


class NupTests(unittest.TestCase):
    def test_raw_nup_build_id(self):
        build_id = bytes(range(0x40, 0x60))
        nso = bytearray(0x60)
        nso[:4] = b"NSO0"
        nso[0x40:0x60] = build_id
        data_off = 0x200
        strings = b"main"
        strings_off = 0x15C
        total = data_off + len(nso)
        buf = bytearray(total)
        buf[0:4] = b"NUP\x01"
        struct.pack_into("<Q", buf, 0x40, total)
        toc = 0x80
        buf[toc : toc + 4] = b"TOC\x01"
        struct.pack_into("<I", buf, toc + 4, 1)
        struct.pack_into("<Q", buf, toc + 8, 1)
        struct.pack_into("<Q", buf, toc + 16, 1)
        struct.pack_into("<Q", buf, toc + 24, strings_off - 0x80)
        struct.pack_into("<Q", buf, toc + 32, len(strings))
        title = 0xB0
        struct.pack_into("<Q", buf, title, 0x0400000000000001)
        struct.pack_into("<I", buf, title + 4, 0)
        struct.pack_into("<I", buf, title + 12, 0)  # exefs dir index
        struct.pack_into("<I", buf, title + 16, 0)
        struct.pack_into("<I", buf, title + 20, 1)
        dirs_at = 0xF0
        struct.pack_into("<IIII", buf, dirs_at, 0, 0, 0, 1)
        files_at = 0x108
        struct.pack_into("<II", buf, files_at, 0, 4)
        struct.pack_into("<QQQ", buf, files_at + 8, len(nso), data_off, len(nso))
        buf[files_at + 64] = 0
        struct.pack_into("<I", buf, 0x158, 1)  # child node = nd + 0
        buf[strings_off : strings_off + 4] = strings
        buf[data_off : data_off + len(nso)] = nso
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "game.nup"
            p.write_bytes(bytes(buf))
            self.assertEqual(nup.build_id_of_package(p), build_id.hex())


if __name__ == "__main__":
    unittest.main()
