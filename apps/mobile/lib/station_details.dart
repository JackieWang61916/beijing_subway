part of 'main.dart';

typedef _StationChoice = ({CandidateStationGroup station, bool origin});

class _StationDetails extends StatefulWidget {
  const _StationDetails({
    required this.assets,
    required this.pick,
    required this.initialDay,
  });
  final _NetworkAssets assets;
  final MetroMapSelection pick;
  final int initialDay;
  @override
  State<_StationDetails> createState() => _StationDetailsState();
}

class _StationDetailsState extends State<_StationDetails> {
  late int day = widget.initialDay;
  late final groups =
      widget.assets.stationGroups[widget.pick.stationName] ??
      const <CandidateStationGroup>[];
  late CandidateStationGroup? selected = groups
      .where((g) => g.lineIds.contains(widget.pick.lineId))
      .firstOrNull;

  @override
  Widget build(BuildContext context) {
    final assets = widget.assets;
    final active = selected;
    final lines = groups.expand((g) => g.stations).toList();
    final name = widget.pick.stationName;
    return SafeArea(
      top: false,
      child: Padding(
        padding: const EdgeInsets.fromLTRB(20, 0, 20, 16),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Row(
              children: [
                Container(
                  decoration: BoxDecoration(
                    color: transitMint,
                    borderRadius: BorderRadius.circular(14),
                  ),
                  padding: const EdgeInsets.all(10),
                  child: const Icon(
                    Icons.directions_subway_rounded,
                    color: transitGreen,
                  ),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        name,
                        style: const TextStyle(
                          fontWeight: FontWeight.w900,
                          color: _ink,
                          fontSize: 23,
                        ),
                        maxLines: 2,
                        overflow: TextOverflow.ellipsis,
                      ),
                      Text(
                        lines.isEmpty ? '线路示意站点' : '途经 ${lines.length} 条线路',
                        style: const TextStyle(color: _muted, fontSize: 13),
                      ),
                    ],
                  ),
                ),
                IconButton(
                  tooltip: '关闭站点详情',
                  onPressed: () => Navigator.pop(context),
                  icon: const Icon(Icons.close_rounded),
                ),
              ],
            ),
            const SizedBox(height: 14),
            Flexible(
              child: SingleChildScrollView(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    if (active == null) ...[
                      Align(
                        alignment: Alignment.centerLeft,
                        child: LineBadge(
                          assets.lineName(widget.pick.lineId),
                          assets.lineColor(widget.pick.lineId),
                        ),
                      ),
                      const SizedBox(height: 14),
                      const Text('当前离线资料中不可上下车，不能设为起点或终点。'),
                    ] else ...[
                      if (groups.length > 1) ...[
                        const Text('部分换乘关系待核验，请选择乘车线路。'),
                        const SizedBox(height: 8),
                        TransitChoices(
                          {for (final g in groups) g: assets.lineNamesFor(g)},
                          active,
                          (g) => setState(() => selected = g),
                        ),
                        const SizedBox(height: 12),
                      ],
                      if (assets.preview != null)
                        TransitChoices(
                          transitDays,
                          day,
                          (d) => setState(() => day = d),
                        ),
                      for (final station in lines) ...[
                        const SizedBox(height: 14),
                        _LineServices(
                          station: station,
                          assets: assets,
                          day: day,
                        ),
                      ],
                      const SizedBox(height: 12),
                      const Text(
                        '首末班为候选时刻表中的发车范围，含短交路。实际运行请以车站公告为准。',
                        style: TextStyle(
                          color: _muted,
                          fontSize: 12,
                          height: 1.5,
                        ),
                      ),
                    ],
                  ],
                ),
              ),
            ),
            if (active != null) ...[
              const SizedBox(height: 16),
              Row(
                children: [
                  Expanded(
                    child: OutlinedButton.icon(
                      key: const Key('map-set-origin'),
                      style: OutlinedButton.styleFrom(
                        side: const BorderSide(color: _mint),
                        minimumSize: const Size(0, 50),
                        padding: EdgeInsets.zero,
                      ),
                      onPressed: () => Navigator.pop(context, (
                        station: active,
                        origin: true,
                      )),
                      icon: const Icon(Icons.trip_origin, size: 18),
                      label: const Text(
                        '设为起点',
                        style: TextStyle(
                          fontWeight: FontWeight.w700,
                          fontSize: 16,
                        ),
                      ),
                    ),
                  ),
                  const SizedBox(width: 12),
                  Expanded(
                    child: FilledButton.icon(
                      key: const Key('map-set-destination'),
                      style: FilledButton.styleFrom(
                        minimumSize: const Size(0, 50),
                        padding: EdgeInsets.zero,
                      ),
                      onPressed: () => Navigator.pop(context, (
                        station: active,
                        origin: false,
                      )),
                      icon: const Icon(Icons.location_on_outlined, size: 20),
                      label: const Text(
                        '设为终点',
                        style: TextStyle(
                          fontWeight: FontWeight.w700,
                          fontSize: 16,
                        ),
                      ),
                    ),
                  ),
                ],
              ),
            ],
          ],
        ),
      ),
    );
  }
}

class _LineServices extends StatelessWidget {
  const _LineServices({
    required this.station,
    required this.assets,
    required this.day,
  });
  final CandidateStation station;
  final _NetworkAssets assets;
  final int day;
  @override
  Widget build(BuildContext context) {
    final rows =
        assets.preview?.stationServices(station.id, day) ??
        const <StationService>[];
    return DecoratedBox(
      decoration: BoxDecoration(
        color: const Color(0xFFF7F9FB),
        borderRadius: BorderRadius.circular(15),
      ),
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(
          children: [
            Row(
              mainAxisAlignment: MainAxisAlignment.spaceBetween,
              children: [
                Flexible(
                  child: LineBadge(
                    assets.lineName(station.lineId),
                    assets.lineColor(station.lineId),
                  ),
                ),
                const SizedBox(width: 8),
                if (rows.isNotEmpty)
                  const Text(
                    '首班  —  末班',
                    style: TextStyle(fontSize: 12, color: _muted),
                  ),
              ],
            ),
            if (rows.isEmpty)
              const Padding(
                padding: EdgeInsets.only(top: 8),
                child: Text('暂无可核对的发车时刻'),
              ),
            for (final row in rows) ...[
              const SizedBox(height: 12),
              Row(
                children: [
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          '往 ${row.nextStop}',
                          style: const TextStyle(
                            color: _ink,
                            fontSize: 15,
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                        Text(
                          '${row.direction} · 下一停靠站',
                          style: const TextStyle(color: _muted, fontSize: 11),
                        ),
                      ],
                    ),
                  ),
                  const SizedBox(width: 8),
                  Text(
                    '${serviceClock(row.firstMinute)}  —  ${serviceClock(row.lastMinute)}',
                    style: const TextStyle(
                      color: transitInk,
                      fontSize: 14,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                ],
              ),
            ],
          ],
        ),
      ),
    );
  }
}
