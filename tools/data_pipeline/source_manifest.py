"""Build a provenance and SHA-256 manifest for archived raw source files."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


_METADATA_FILENAME = "source.json"
_IGNORED_FILENAMES = {
    _METADATA_FILENAME,
    "README.md",
    "sha256.txt",
    "source-manifest.json",
}


def _load_source_metadata(directory: Path, cache: dict[Path, dict[str, Any]]) -> dict[str, Any]:
    metadata_path = directory / _METADATA_FILENAME
    if metadata_path in cache:
        return cache[metadata_path]
    if not metadata_path.is_file():
        raise ValueError(f"原始文件缺少来源元数据 source.json: {directory}")

    try:
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"来源元数据无法读取: {metadata_path}: {error}") from error

    if not isinstance(metadata, dict):
        raise ValueError(f"来源元数据必须是 JSON 对象: {metadata_path}")

    required = ("source_id", "source_url", "provider", "collected_at", "license_status")
    missing = [
        key for key in required
        if not isinstance(metadata.get(key), str) or not metadata[key].strip()
    ]
    if missing:
        raise ValueError(
            f"来源元数据缺少有效字段 {', '.join(missing)}: {metadata_path}"
        )

    cache[metadata_path] = metadata
    return metadata


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_source_manifest(
    raw_root: str | Path,
    output_path: str | Path,
) -> dict[str, Any]:
    """Hash raw artifacts and attach the nearest ancestor source.json metadata.

    source.json files describe the source directory and apply to files beneath it
    unless a nested directory provides its own source.json.
    """

    root = Path(raw_root).resolve()
    output = Path(output_path).resolve()
    if not root.is_dir():
        raise FileNotFoundError(f"原始数据目录不存在: {root}")

    metadata_cache: dict[Path, dict[str, Any]] = {}
    artifacts: list[dict[str, Any]] = []

    for path in sorted(root.rglob("*")):
        if path.is_symlink() or not path.is_file():
            continue
        if path.name in _IGNORED_FILENAMES or path.resolve() == output:
            continue

        metadata_directory = path.parent
        while metadata_directory != root and not (
            metadata_directory / _METADATA_FILENAME
        ).is_file():
            metadata_directory = metadata_directory.parent

        metadata = _load_source_metadata(metadata_directory, metadata_cache)
        relative_path = path.relative_to(root).as_posix()
        artifacts.append(
            {
                "path": relative_path,
                "sizeBytes": path.stat().st_size,
                "sha256": _sha256(path),
                "sourceId": metadata["source_id"],
                "sourceUrl": metadata["source_url"],
                "provider": metadata["provider"],
                "collectedAt": metadata["collected_at"],
                "licenseStatus": metadata["license_status"],
                "version": metadata.get("version"),
                "commitSha": metadata.get("commit_sha"),
            }
        )

    manifest = {
        "manifestVersion": 1,
        "generatedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "root": root.name,
        "artifactCount": len(artifacts),
        "artifacts": artifacts,
    }

    output.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            prefix=f".{output.name}.",
            suffix=".tmp",
            dir=output.parent,
            delete=False,
        ) as temporary:
            json.dump(manifest, temporary, ensure_ascii=False, indent=2)
            temporary.write("\n")
            temporary_path = Path(temporary.name)
        os.replace(temporary_path, output)
    except BaseException:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
        raise

    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-root", type=Path, default=Path("data/raw"))
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("data/raw/source-manifest.json"),
    )
    args = parser.parse_args(argv)
    try:
        manifest = build_source_manifest(args.raw_root, args.output)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(
        f"已生成来源清单：{args.output} "
        f"（{manifest['artifactCount']} 个原始文件）"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
