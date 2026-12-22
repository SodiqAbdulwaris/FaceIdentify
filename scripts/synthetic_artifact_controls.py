"""Exercise an in-memory ZIP inventory with generated data, not release artifacts."""

from io import BytesIO
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile


class InspectionLimit(Exception):
    """An explicit synthetic inspection limit prevents a complete inventory."""


def archive(entries: dict[str, bytes]) -> bytes:
    output = BytesIO()
    with ZipFile(output, "w", ZIP_DEFLATED) as container:
        for name, content in entries.items():
            container.writestr(name, content)
    return output.getvalue()


def inventory(
    data: bytes, *, max_depth: int, max_bytes: int, max_entries: int = 100
) -> tuple[list[str], str]:
    paths: list[str] = []
    remaining = max_bytes

    def visit(blob: bytes, prefix: str, depth: int) -> None:
        nonlocal remaining
        with ZipFile(BytesIO(blob)) as container:
            for entry in container.infolist():
                if len(paths) >= max_entries:
                    raise InspectionLimit("entry limit")
                name = prefix + entry.filename
                paths.append(name)
                if entry.is_dir():
                    continue
                if entry.flag_bits & 1 or entry.file_size > remaining:
                    raise InspectionLimit("encrypted flag or declared byte budget")
                remaining -= entry.file_size
                content = container.read(entry)
                if entry.filename.lower().endswith(".zip"):
                    if depth >= max_depth:
                        raise InspectionLimit("nesting limit")
                    visit(content, name + "!", depth + 1)

    try:
        visit(data, "", 0)
    except (BadZipFile, EOFError, InspectionLimit, NotImplementedError):
        return paths, "inconclusive"
    return paths, "complete"


def main() -> None:
    if not __debug__:
        raise RuntimeError("synthetic controls require Python without optimization")
    canary = "prohibited-path/SYNTHETIC-CANARY.txt"
    nested = archive({canary: b"synthetic nested canary"})
    positive = archive({canary: b"synthetic canary", "nested.zip": nested})
    negative = archive({"app/readme.txt": b"synthetic benign"})
    paths, status = inventory(positive, max_depth=2, max_bytes=100_000)
    assert status == "complete"
    assert canary in paths
    assert "nested.zip!" + canary in paths
    print("positive: root and nested canaries found")
    paths, status = inventory(negative, max_depth=2, max_bytes=100_000)
    assert status == "complete"
    assert not any(canary in path for path in paths)
    print("negative: canary absent")
    assert inventory(positive, max_depth=0, max_bytes=100_000)[1] == "inconclusive"
    assert inventory(positive, max_depth=2, max_bytes=1)[1] == "inconclusive"
    assert inventory(positive, max_depth=2, max_bytes=100_000, max_entries=1)[1] == "inconclusive"
    assert inventory(b"not a zip", max_depth=2, max_bytes=100_000)[1] == "inconclusive"
    assert (
        inventory(archive({"nested.zip": b"broken"}), max_depth=2, max_bytes=100_000)[1]
        == "inconclusive"
    )
    encrypted = bytearray(negative)
    central = encrypted.index(b"PK\x01\x02")
    encrypted[central + 8] |= 1
    assert inventory(bytes(encrypted), max_depth=2, max_bytes=100_000)[1] == "inconclusive"
    print("failures: depth, bytes, entries, encryption and malformed ZIPs are inconclusive")


if __name__ == "__main__":
    main()
