# Raw source archive

仅存放未经修改的来源原始文件。不得将转换后的数据覆盖原始文件。

建议结构：
- beijing_open_data/rail_stations/
- beijing_open_data/rail_lines/
- beijing_open_data/accessibility_rail/
- bjsubway_official/station_distances/
- bjsubway_official/station_pages/
- github/Beijing-Subway-Tools/<commit-sha>/
- osm/china-transit-open-data/<release-version>/

每个来源目录至少保留：
- 原始文件（CSV/XLSX/JSON/JSON5/GeoJSON 等）
- source.json：来源 URL、提供方、获取日期、版本/commit、许可说明
- 若来源有数据字典/许可文本，连同原文件一起归档

在项目根目录生成所有原始文件的哈希和来源清单：

```powershell
python tools/data_pipeline/source_manifest.py --raw-root data/raw --output data/raw/source-manifest.json
```

source.json 的必填字段：source_id、source_url、provider、collected_at、license_status。嵌套目录可放置自己的 source.json 覆盖上级来源元数据。

重要：
- 不保存个人 userKey、Cookie、访问令牌或账号信息。
- 北京公共数据开放平台的部分文件/API要求注册用户；由项目所有者自行下载后放入对应目录。
- 不要将 ODbL 数据未经许可审查直接合并进项目主数据。
- 原始来源文件不可编辑；清洗结果只能写入 data/normalized/。
