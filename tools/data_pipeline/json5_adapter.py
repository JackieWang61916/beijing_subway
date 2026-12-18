"""Parse Beijing-Subway-Tools JSON5 line snapshots into provenance-aware candidates.

This adapter deliberately stops at a candidate representation. It does not infer a
routing direction, deduplicate physical stations, create transfer edges, or write
``network.json``. The parsed source object is retained under ``sourceData`` so that
train-route, timetable, loop, and other JSON5 semantics remain reviewable.
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import re
import tempfile
from collections.abc import Iterable, Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import json5


_SCHEMA = "metromind.github_json5_line_candidates.v1"
_MANIFEST_NAME = "github_snapshot_manifest.json"


def _read_json5(path: Path) -> Any:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as error:
        raise ValueError(f"无法读取 JSON5 文件: {path}: {error}") from error
    try:
        return json5.loads(text)
    except (TypeError, ValueError) as error:
        raise ValueError(f"JSON5 文件无法解析: {path}: {error}") from error


def parse_line_json5(path: str | Path) -> dict[str, Any]:
    """Parse and minimally validate one ``line*.json5`` file.

    ``json5`` handles comments, unquoted keys, single-quoted strings, and
    trailing commas. The returned mapping is the source structure itself, with
    no direction or route inference.
    """

    source = Path(path)
    value = _read_json5(source)
    if not isinstance(value, dict):
        raise ValueError(f"JSON5 线路文件顶层必须是对象: {source}")
    name = value.get("name")
    if not isinstance(name, str) or not name.strip():
        raise ValueError(f"JSON5 线路文件缺少非空 name: {source}")
    stations = value.get("stations")
    if stations is not None and not isinstance(stations, list):
        raise ValueError(f"JSON5 线路文件 stations 必须是数组: {source}")
    if stations is None:
        station_names = value.get("station_names")
        if station_names is not None and not isinstance(station_names, list):
            raise ValueError(f"JSON5 线路文件 station_names 必须是数组: {source}")
    return value


# Descriptive aliases keep the adapter easy to discover for callers that use
# the source format's terminology.
parse_json5 = _read_json5
parse_json5_line = parse_line_json5
parse_line_file = parse_line_json5


def _load_manifest(path: str | Path) -> dict[str, Any]:
    source = Path(path)
    try:
        value = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, TypeError, ValueError) as error:
        raise ValueError(f"snapshot manifest 无法解析: {source}: {error}") from error
    if not isinstance(value, dict):
        raise ValueError(f"snapshot manifest 顶层必须是对象: {source}")
    files = value.get("files")
    if not isinstance(files, list):
        raise ValueError(f"snapshot manifest 缺少 files 数组: {source}")
    return value


load_snapshot_manifest = _load_manifest


def _manifest_file_entry(
    line_path: Path,
    manifest_path: Path,
    manifest: Mapping[str, Any],
) -> Mapping[str, Any]:
    root = manifest_path.parent.resolve()
    resolved_line = line_path.resolve()
    try:
        relative = resolved_line.relative_to(root).as_posix()
    except ValueError:
        relative = line_path.name

    entries = [entry for entry in manifest["files"] if isinstance(entry, dict)]
    exact = next((entry for entry in entries if entry.get("path") == relative), None)
    if exact is None:
        # A caller may pass a line file extracted to a temporary directory while
        # retaining the snapshot manifest. Match the canonical snapshot suffix
        # only when it identifies a single entry.
        suffix = f"data/beijing/{line_path.name}"
        matches = [entry for entry in entries if entry.get("path") == suffix]
        if len(matches) == 1:
            exact = matches[0]
    if exact is None:
        raise ValueError(
            f"line 文件未在 snapshot manifest 绑定: {line_path} "
            f"（相对路径 {relative}）"
        )
    blob_sha = exact.get("blob_sha") or exact.get("sourceBlobSha")
    if not isinstance(blob_sha, str) or not blob_sha:
        raise ValueError(f"snapshot manifest 条目缺少 blob_sha: {exact.get('path')}")
    return exact


def _source_provenance(
    line_path: Path,
    manifest_path: Path,
    manifest: Mapping[str, Any],
    entry: Mapping[str, Any],
) -> dict[str, Any]:
    commit_sha = manifest.get("commit_sha") or manifest.get("commitSha")
    if not isinstance(commit_sha, str) or not commit_sha:
        raise ValueError("snapshot manifest 缺少 commit_sha")
    license_name = manifest.get("repository_license") or manifest.get("license")
    if not isinstance(license_name, str) or not license_name:
        raise ValueError("snapshot manifest 缺少 repository_license")

    try:
        relative = line_path.resolve().relative_to(manifest_path.parent.resolve()).as_posix()
    except ValueError:
        relative = str(entry.get("path", line_path.name))
    license_entry = next(
        (
            item
            for item in manifest.get("files", [])
            if isinstance(item, dict)
            and str(item.get("path", "")).upper().endswith("LICENSE")
        ),
        {},
    )
    return {
        "sourcePath": relative,
        "sourceBlobSha": entry.get("blob_sha") or entry.get("sourceBlobSha"),
        "repository": manifest.get("repository"),
        "repositoryUrl": manifest.get("repository_url"),
        "commitSha": commit_sha,
        "commit": commit_sha,
        "commitUrl": manifest.get("commit_url"),
        "license": license_name,
        "licenseSource": _MANIFEST_NAME,
        "licenseBlobSha": manifest.get("license_blob_sha") or license_entry.get("blob_sha"),
        "licenseFile": license_entry.get("path"),
        "manifestPath": manifest_path.as_posix(),
    }


def _leading_comments(path: Path) -> list[str]:
    """Capture leading line comments for data-cutoff/provenance review."""

    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return []
    comments: list[str] = []
    in_block = False
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if in_block:
            comments.append(line)
            if "*/" in line:
                in_block = False
            continue
        if line.startswith("//"):
            comments.append(line[2:].strip())
            continue
        if line.startswith("/*"):
            content = line[2:]
            if "*/" in content:
                comments.append(content.split("*/", 1)[0].strip())
            else:
                comments.append(content.strip())
                in_block = True
            continue
        if line:
            break
    return [comment for comment in comments if comment]


def _station_records(data: Mapping[str, Any]) -> list[dict[str, Any]]:
    stations = data.get("stations")
    if stations is not None:
        records: list[dict[str, Any]] = []
        for index, station in enumerate(stations, start=1):
            if not isinstance(station, dict):
                raise ValueError(f"stations[{index - 1}] 必须是对象")
            name = station.get("name")
            if not isinstance(name, str) or not name:
                raise ValueError(f"stations[{index - 1}] 缺少非空 name")
            aliases = station.get("aliases", [])
            if not isinstance(aliases, list):
                raise ValueError(f"stations[{index - 1}].aliases 必须是数组")
            records.append(
                {
                    "sequenceIndex": index,
                    "name": name,
                    "distanceFromPreviousMeters": station.get("dist"),
                    "aliases": copy.deepcopy(aliases),
                }
            )
        return records

    # Legacy line files use four parallel arrays. Preserve their given order
    # and distances without trying to establish a travel direction.
    names = data.get("station_names", [])
    if not isinstance(names, list):
        raise ValueError("station_names 必须是数组")
    dists = data.get("station_dists", [])
    if not isinstance(dists, list):
        raise ValueError("station_dists 必须是数组")
    aliases_by_name = data.get("station_aliases", {})
    if not isinstance(aliases_by_name, dict):
        raise ValueError("station_aliases 必须是对象")
    records = []
    for index, name in enumerate(names, start=1):
        if not isinstance(name, str) or not name:
            raise ValueError(f"station_names[{index - 1}] 必须是非空字符串")
        distance = dists[index - 1] if index - 1 < len(dists) else None
        aliases = aliases_by_name.get(name, [])
        if not isinstance(aliases, list):
            raise ValueError(f"station_aliases[{name}] 必须是数组")
        records.append(
            {
                "sequenceIndex": index,
                "name": name,
                "distanceFromPreviousMeters": distance,
                "aliases": copy.deepcopy(aliases),
            }
        )
    return records


def build_line_candidate(
    line_path: str | Path,
    manifest_path: str | Path,
) -> dict[str, Any]:
    """Build one candidate while retaining all parsed JSON5 semantics."""

    source_path = Path(line_path)
    manifest_file = Path(manifest_path)
    data = parse_line_json5(source_path)
    manifest = _load_manifest(manifest_file)
    entry = _manifest_file_entry(source_path, manifest_file, manifest)
    provenance = _source_provenance(source_path, manifest_file, manifest, entry)
    comments = _leading_comments(source_path)

    candidate: dict[str, Any] = {
        "lineFile": source_path.name,
        "lineName": data["name"],
        "color": data.get("color"),
        "aliases": copy.deepcopy(data.get("aliases", [])),
        "stations": _station_records(data),
        "sourceBlobSha": provenance["sourceBlobSha"],
        "commitSha": provenance["commitSha"],
        "source": provenance,
        "sourceData": copy.deepcopy(data),
    }
    if comments:
        candidate["sourceComments"] = comments
        cutoff = next((item for item in comments if item.startswith("数据截止")), None)
        if cutoff is not None:
            candidate["dataCutoff"] = cutoff.removeprefix("数据截止").strip()

    # Keep semantic keys addressable without requiring callers to understand
    # the adapter's sourceData wrapper. Values are copied exactly as parsed.
    for key in (
        "train_routes",
        "date_groups",
        "timetable",
        "loop",
        "loop_last_segment",
        "clockwise_direction",
        "must_include",
        "force_start",
        "station_names",
        "station_dists",
        "station_aliases",
        "station_indexes",
    ):
        if key in data:
            candidate[key] = copy.deepcopy(data[key])
    return candidate


# Alternate spelling used by a few pipeline callers.
build_line = build_line_candidate


def _manifest_source_summary(manifest_path: Path) -> dict[str, Any]:
    manifest = _load_manifest(manifest_path)
    commit_sha = manifest.get("commit_sha") or manifest.get("commitSha")
    license_name = manifest.get("repository_license") or manifest.get("license")
    if not isinstance(commit_sha, str) or not commit_sha:
        raise ValueError("snapshot manifest 缺少 commit_sha")
    if not isinstance(license_name, str) or not license_name:
        raise ValueError("snapshot manifest 缺少 repository_license")
    license_entry = next(
        (
            item
            for item in manifest.get("files", [])
            if isinstance(item, dict)
            and str(item.get("path", "")).upper().endswith("LICENSE")
        ),
        {},
    )
    return {
        "repository": manifest.get("repository"),
        "repositoryUrl": manifest.get("repository_url"),
        "commitSha": commit_sha,
        "commit": commit_sha,
        "commitUrl": manifest.get("commit_url"),
        "license": license_name,
        "licenseSource": _MANIFEST_NAME,
        "licenseBlobSha": manifest.get("license_blob_sha") or license_entry.get("blob_sha"),
        "licenseFile": license_entry.get("path"),
        "manifestPath": manifest_path.as_posix(),
    }


def build_candidate(
    line_files: Iterable[str | Path] | str | Path,
    manifest_path: str | Path | None = None,
    *,
    generated_at: str | None = None,
) -> dict[str, Any]:
    """Build a candidate artifact from ordered line files and one snapshot manifest."""

    if isinstance(line_files, (str, Path)):
        paths = [Path(line_files)]
    else:
        paths = [Path(path) for path in line_files]
    if not paths:
        raise ValueError("未找到 line*.json5 文件")
    manifest_file = (
        Path(manifest_path)
        if manifest_path is not None
        else _find_manifest(paths[0], None)
    )
    lines = [build_line_candidate(path, manifest_file) for path in paths]
    source = _manifest_source_summary(manifest_file)
    return {
        "schema": _SCHEMA,
        "generatedAt": generated_at
        or datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "source": source,
        "summary": {
            "lineFileCount": len(lines),
            "stationInstanceCount": sum(len(line["stations"]) for line in lines),
            "physicalStationCount": None,
            "segmentTravelDurationCount": 0,
        },
        "lines": lines,
        "limitations": [
            "Line station entries remain ordered line-station candidates and are not deduplicated physical stations.",
            "Source station order and distance-from-previous values are preserved; direction is not inferred.",
            "No travel duration is inferred from design speed or station distance.",
            "train_routes, date_groups, timetable, loop and other source semantics remain under each line's sourceData and semantic keys.",
            "Do not import this candidate layer as production network data until source freshness, identity, licensing and operating direction are reviewed.",
        ],
    }


build_candidates = build_candidate
build_json5_candidates = build_candidate


def discover_line_files(input_dir: str | Path) -> list[Path]:
    """Find line JSON5 files in a snapshot's ``data/beijing`` directory."""

    root = Path(input_dir)
    if root.is_file():
        if root.name.startswith("line") and root.suffix == ".json5":
            return [root]
        raise ValueError(f"输入文件不是 line*.json5: {root}")
    if not root.is_dir():
        raise ValueError(f"输入目录不存在: {root}")

    if root.name == "beijing":
        paths = list(root.glob("*.json5"))
    else:
        paths = list(root.rglob("data/beijing/*.json5"))
        paths.extend(root.glob("*.json5"))

    # The upstream snapshot names some line files ``*-line.json5`` and the
    # airport lines without a ``line`` prefix. Parse the small root-level set
    # and keep only files with a line name plus station definitions. This also
    # excludes metadata, fare rules, carriage types, and map files without
    # relying on an inferred operating direction.
    unique = {path.resolve(): path for path in paths if path.is_file()}
    line_files: list[Path] = []
    for path in sorted(unique.values(), key=lambda item: item.as_posix()):
        try:
            data = parse_line_json5(path)
        except ValueError:
            continue
        if isinstance(data.get("stations"), list) or isinstance(
            data.get("station_names"), list
        ):
            line_files.append(path)
    return line_files


def _find_manifest(line_path: Path, explicit: Path | None) -> Path:
    if explicit is not None:
        return explicit
    for parent in (line_path.parent, *line_path.parents):
        candidate = parent / _MANIFEST_NAME
        if candidate.is_file():
            return candidate
    raise ValueError(f"line 文件未找到 {_MANIFEST_NAME}: {line_path}")


def _atomic_json_write(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            prefix=f".{path.name}.",
            suffix=".tmp",
            dir=path.parent,
            delete=False,
        ) as temporary:
            json.dump(value, temporary, ensure_ascii=False, indent=2)
            temporary.write("\n")
            temporary_path = Path(temporary.name)
        os.replace(temporary_path, path)
    except BaseException:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input-dir",
        "--root",
        dest="input_dir",
        type=Path,
        default=Path("data/raw/github"),
        help="包含 data/beijing/line*.json5 的快照目录",
    )
    parser.add_argument("--manifest", type=Path, default=None)
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("data/normalized/github_json5_line_candidates.json"),
    )
    args = parser.parse_args(argv)

    try:
        line_files = discover_line_files(args.input_dir)
        if not line_files:
            raise ValueError(f"未找到 line*.json5 文件: {args.input_dir}")
        manifests = {_find_manifest(path, args.manifest) for path in line_files}
        if len(manifests) != 1:
            raise ValueError(
                "输入目录包含多个 snapshot manifest，请一次处理一个快照，或使用 --manifest 指定"
            )
        manifest = next(iter(manifests))
        candidate = build_candidate(line_files, manifest)
        _atomic_json_write(args.output, candidate)
    except (OSError, ValueError) as error:
        parser.error(str(error))

    print(
        f"JSON5 线路候选已生成：{args.output} "
        f"（{candidate['summary']['lineFileCount']} 个文件，"
        f"{candidate['summary']['stationInstanceCount']} 条线路站点实例）"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
