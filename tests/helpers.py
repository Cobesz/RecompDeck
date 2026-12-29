import struct
from pathlib import Path


def make_iso9660_image(path: Path, files: dict[str, bytes]) -> None:
    """Build a tiny valid ISO9660 image with the given root files (for 7z tests)."""
    sector = 2048

    def both16(value: int) -> bytes:
        return struct.pack("<H", value) + struct.pack(">H", value)

    def both32(value: int) -> bytes:
        return struct.pack("<I", value) + struct.pack(">I", value)

    def dir_record(name: bytes, lba: int, size: int, is_dir: bool = False) -> bytes:
        raw_len = 33 + len(name)
        pad = raw_len & 1
        rec = bytearray(raw_len + pad)
        rec[0] = len(rec)
        rec[2:10] = both32(lba)
        rec[10:18] = both32(size)
        rec[18:25] = bytes([126, 12, 29, 0, 0, 0, 0])
        rec[25] = 2 if is_dir else 0
        rec[28:32] = both16(1)
        rec[32] = len(name)
        rec[33 : 33 + len(name)] = name
        return bytes(rec)

    pvd_sector = 16
    term_sector = 17
    path_table_sector = 18
    root_sector = 20
    data_sector = 21
    entries: list[bytes] = []
    data_blobs: list[tuple[int, bytes]] = []
    next_sector = data_sector
    for name, content in sorted(files.items()):
        iso_name = name.upper().replace(".", ".") + ";1"
        encoded = iso_name.encode("ascii")
        sectors = max(1, (len(content) + sector - 1) // sector)
        entries.append(dir_record(encoded, next_sector, len(content)))
        data_blobs.append((next_sector, content))
        next_sector += sectors
    total_sectors = next_sector
    root_entries = (
        dir_record(b"\x00", root_sector, sector, is_dir=True)
        + dir_record(b"\x01", root_sector, sector, is_dir=True)
        + b"".join(entries)
    )
    if len(root_entries) > sector:
        raise ValueError("test ISO root directory does not fit in one sector")

    buf = bytearray(total_sectors * sector)
    pvd = memoryview(buf)[pvd_sector * sector : (pvd_sector + 1) * sector]
    pvd[0] = 1
    pvd[1:6] = b"CD001"
    pvd[6] = 1
    pvd[8:40] = b" " * 32
    volume_id = b"RECOMPDECK_TEST"
    pvd[40 : 40 + len(volume_id)] = volume_id
    pvd[40 + len(volume_id) : 72] = b" " * (32 - len(volume_id))
    pvd[80:88] = both32(total_sectors)
    pvd[120:124] = both16(1)
    pvd[124:128] = both16(1)
    pvd[128:132] = both16(sector)
    pvd[132:140] = both32(10)
    pvd[140:144] = struct.pack("<I", path_table_sector)
    pvd[148:152] = struct.pack(">I", path_table_sector)
    root_rec = dir_record(b"\x00", root_sector, sector, is_dir=True)
    pvd[156 : 156 + len(root_rec)] = root_rec
    for start, end in ((190, 318), (318, 446), (446, 574), (574, 702), (702, 739), (739, 776), (776, 813)):
        pvd[start:end] = b" " * (end - start)
    app_id = b"RECOMPDECK TEST"
    pvd[574 : 574 + len(app_id)] = app_id
    stamp = b"2026122900000000\x00"
    for off in (813, 830, 847, 864):
        pvd[off : off + 17] = stamp
    pvd[881] = 1

    term = memoryview(buf)[term_sector * sector : (term_sector + 1) * sector]
    term[0] = 255
    term[1:6] = b"CD001"
    term[6] = 1

    path_table = memoryview(buf)[path_table_sector * sector : (path_table_sector + 1) * sector]
    path_table[0:10] = bytes([1, 0]) + struct.pack("<I", root_sector) + struct.pack("<H", 1) + b"\x00\x00"

    buf[root_sector * sector : root_sector * sector + len(root_entries)] = root_entries
    for lba, content in data_blobs:
        buf[lba * sector : lba * sector + len(content)] = content
    Path(path).write_bytes(bytes(buf))


def make_xdvdfs_image(path: Path, filename: str = "default.xex", content: bytes = b"XEX2TESTDATA1234") -> None:
    """Build a tiny valid XDVDFS image with one root file."""
    sector = 2048
    volume_base = 0
    root_sector = 33
    file_sector = 34
    size = (file_sector + 2) * sector
    buf = bytearray(size)
    magic_at = volume_base + 0x10000
    buf[magic_at : magic_at + 20] = b"MICROSOFT*XBOX*MEDIA"
    struct.pack_into("<II", buf, magic_at + 20, root_sector, 512)
    name = filename.encode("utf-8")
    entry = bytearray(14 + len(name))
    struct.pack_into("<HHIIBB", entry, 0, 0, 0, file_sector, len(content), 0x80, len(name))
    entry[14:] = name
    padded = (len(entry) + 3) & ~3
    entry.extend(b"\0" * (padded - len(entry)))
    root_at = root_sector * sector
    buf[root_at : root_at + len(entry)] = entry
    data_at = file_sector * sector
    buf[data_at : data_at + len(content)] = content
    Path(path).write_bytes(bytes(buf))
