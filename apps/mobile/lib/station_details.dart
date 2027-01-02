part of 'main.dart';

typedef _StationChoice = ({CandidateStationGroup station, bool origin});

class _StationDetails extends StatefulWidget {
  const _StationDetails({
    required this.assets,
    required this.pick,
    required this.initialDay,
    this.isFavorite,
    this.onToggleFavorite,
  });
  final _NetworkAssets assets;
  final MetroMapSelection pick;
  final int initialDay;
  final bool Function(CandidateStationGroup group)? isFavorite;
  final Future<void> Function(CandidateStationGroup group)? onToggleFavorite;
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
  late bool favorite =
      selected != null && (widget.isFavorite?.call(selected!) ?? false);

  @override
  Widget build(BuildContext context) {
    final assets = widget.assets;
    final active = selected;
    final lines = groups.expand((g) => g.stations).toList();
    final name = widget.pick.stationName;
    final inset = math.max(26.0, MediaQuery.paddingOf(context).bottom);
    final height = MediaQuery.sizeOf(context).height;
    final compact = height < 510;
    final sheet = DecoratedBox(
      decoration: mistPanel,
      child: Padding(
        padding: EdgeInsets.fromLTRB(18, 0, 18, inset),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            const SheetGrip(),
            Row(
              children: [
                Expanded(
                  child: Text(
                    name,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(
                      fontWeight: FontWeight.w800,
                      color: transitInk,
                      fontSize: 24,
                    ),
                  ),
                ),
                const SizedBox(width: 10),
                if (active != null)
                  IconButton(
                    tooltip: favorite ? '取消收藏' : '收藏站点',
                    onPressed: widget.onToggleFavorite == null
                        ? null
                        : () async {
                            setState(() => favorite = !favorite);
                            await widget.onToggleFavorite!(active);
                          },
                    icon: Icon(
                      favorite
                          ? Icons.bookmark_rounded
                          : Icons.bookmark_outline_rounded,
                      color: favorite ? mistBlue : transitMuted,
                    ),
                  ),
                const SizedBox(width: 2),
                Text(
                  lines.isEmpty ? '线路示意站点' : '途经 ${lines.length} 条线路',
                  style: const TextStyle(color: transitMuted, fontSize: 13),
                ),
                const SizedBox(width: 10),
                IconButton(
                  tooltip: '关闭站点详情',
                  icon: const Icon(Icons.close_rounded, size: 20),
                  onPressed: () => Navigator.pop(context),
                  style: IconButton.styleFrom(
                    backgroundColor: const Color(0xffdfe8f6),
                  ),
                ),
              ],
            ),
            Flexible(
              child: SingleChildScrollView(
                padding: const EdgeInsets.only(top: 10),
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
                      const SizedBox(height: 16),
                      MistAction(
                        '返回线网图',
                        icon: Icons.map_outlined,
                        onPressed: () => Navigator.pop(context),
                      ),
                    ] else ...[
                      if (groups.length > 1) ...[
                        const Text('部分换乘关系待核验，请选择乘车线路。'),
                        const SizedBox(height: 6),
                        Wrap(
                          spacing: 8,
                          runSpacing: 6,
                          children: [
                            for (final g in groups)
                              ChoiceChip(
                                selected: g == active,
                                onSelected: (_) => setState(() {
                                  selected = g;
                                  favorite =
                                      widget.isFavorite?.call(g) ?? false;
                                }),
                                label: Wrap(
                                  spacing: 4,
                                  children: [
                                    for (final id in g.lineIds)
                                      LineBadge(
                                        assets.lineName(id),
                                        assets.lineColor(id),
                                      ),
                                  ],
                                ),
                              ),
                          ],
                        ),
                        const SizedBox(height: 12),
                      ],
                      if (assets.preview != null)
                        TransitChoices(
                          transitDays,
                          day,
                          (d) => setState(() => day = d),
                          days: true,
                        ),
                      for (final station in lines) ...[
                        const SizedBox(height: 10),
                        _LineServices(
                          station: station,
                          assets: assets,
                          day: day,
                        ),
                      ],
                      const SizedBox(height: 12),
                      const MistNote('按下一停靠站分方向。离线首末班含短交路，以车站公告为准。'),
                    ],
                  ],
                ),
              ),
            ),
            if (active != null) ...[
              const SizedBox(height: 14),
              Row(
                children: [
                  for (final isOrigin in [true, false]) ...[
                    if (!isOrigin) const SizedBox(width: 12),
                    Expanded(
                      child: FilledButton.icon(
                        key: Key(
                          isOrigin ? 'map-set-origin' : 'map-set-destination',
                        ),
                        style: FilledButton.styleFrom(
                          backgroundColor: isOrigin ? Colors.white : mistBlue,
                          foregroundColor: isOrigin ? mistBlue : Colors.white,
                          side: isOrigin
                              ? const BorderSide(color: Color(0xffb5c5df))
                              : null,
                          padding: const EdgeInsets.symmetric(horizontal: 8),
                          minimumSize: const Size(0, 52),
                        ),
                        onPressed: () => Navigator.pop(context, (
                          station: active,
                          origin: isOrigin,
                        )),
                        icon: isOrigin
                            ? const EndpointDot(origin: true)
                            : const Icon(Icons.location_on_outlined, size: 20),
                        label: Text(
                          isOrigin ? '设为起点' : '设为终点',
                          style: const TextStyle(
                            fontSize: 16,
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                      ),
                    ),
                  ],
                ],
              ),
            ],
          ],
        ),
      ),
    );
    return Material(
      color: mistPaper,
      child: LayoutBuilder(
        builder: (context, box) {
          final map = IgnorePointer(
            child: MetroSchematicMap(
              mapJson: assets.mapJson,
              lineIdsByMapName: assets.mapLineIds,
              boardableStationsByLineId: assets.boardableNames,
              highlighted: const [],
              focus: widget.pick,
              initialZoom: 8,
              showControls: false,
            ),
          );
          if (compact && box.maxWidth > 630) {
            return Row(
              children: [
                Expanded(child: map),
                SizedBox(
                  width: math.min(460, box.maxWidth * .67),
                  child: sheet,
                ),
              ],
            );
          }
          return Column(
            children: [
              Expanded(child: map),
              ConstrainedBox(
                constraints: BoxConstraints(
                  maxHeight: box.maxHeight * (compact ? .92 : .75),
                ),
                child: sheet,
              ),
            ],
          );
        },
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
    final refs =
        assets.preview?.stationBoundaries(station.id, day) ??
        const <StationBoundary>[];
    final warnings =
        assets.preview?.stationWarnings(station.id, day) ?? const <String>[];
    final differences =
        assets.preview?.boundaryDifferences(station.id, day) ??
        const <BoundaryDifference>[];
    final lead = assets.preview?.entryLeadMinutes(station.lineId);
    Widget row(Widget name, String first, String last, {bool header = false}) {
      final style = TextStyle(
        fontSize: header ? 12 : 14,
        color: header ? transitMuted : transitInk,
        fontWeight: header ? FontWeight.w500 : FontWeight.w700,
      );
      Widget time(String text, double width) => SizedBox(
        width: width,
        child: FittedBox(
          fit: BoxFit.scaleDown,
          alignment: Alignment.centerRight,
          child: Text(text, style: style),
        ),
      );
      return Row(
        children: [
          Expanded(child: name),
          time(first, 56),
          time(last, 85),
        ],
      );
    }

    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 13),
      decoration: BoxDecoration(
        color: Colors.white,
        borderRadius: BorderRadius.circular(19),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          row(
            Align(
              alignment: Alignment.centerLeft,
              child: LineBadge(
                assets.lineName(station.lineId),
                assets.lineColor(station.lineId),
              ),
            ),
            rows.isEmpty ? '' : '首班',
            rows.isEmpty ? '' : '末班',
            header: true,
          ),
          if (rows.isEmpty)
            const Padding(
              padding: EdgeInsets.only(top: 8),
              child: Text('暂无可核对的发车时刻'),
            ),
          for (final entry in rows)
            Padding(
              padding: const EdgeInsets.only(top: 11),
              child: row(
                Wrap(
                  spacing: 5,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: [
                    Text(
                      entry.direction,
                      style: const TextStyle(
                        fontSize: 13,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                    Text(
                      '往 ${entry.nextStop}',
                      style: const TextStyle(fontSize: 12, color: transitMuted),
                    ),
                  ],
                ),
                serviceClock(entry.firstMinute),
                serviceClock(entry.lastMinute),
              ),
            ),
          if (differences.isNotEmpty) _BoundaryReview(differences),
          for (final ref in refs)
            if (!differences.any((q) => q.direction == ref.direction))
              Padding(
                padding: const EdgeInsets.only(top: 9),
                child: MistNote(
                  [
                    '官网${ref.direction}首班 ${serviceClock(ref.first)}',
                    '末班至${ref.fullTo} ${serviceClock(ref.fullLast)}',
                    for (final (stop, time) in ref.short)
                      '区间至$stop ${serviceClock(time)}',
                    if (ref.differs) '与候选表有出入，请以车站公告为准',
                  ].join(' · '),
                ),
              ),
          for (final warning in warnings.where(
            (w) => !differences.any((q) => q.warning == w),
          ))
            Padding(
              padding: const EdgeInsets.only(top: 9),
              child: MistNote(warning),
            ),
          if (assets.preview != null &&
              !assets.preview!.hasMinuteReference &&
              const {
                'L1-BT',
                'L2',
                'L4-DX',
                'L6',
                'L9',
                'L15',
                'L16',
                'CP',
                'YZ',
              }.contains(station.lineId))
            const Padding(
              padding: EdgeInsets.only(top: 9),
              child: MistNote('全网发车分钟补充表未加载，暂按可用时刻试算。'),
            ),
          if (station.lineId == 'L15' &&
              assets.preview != null &&
              !assets.preview!.hasPlatformEvidence &&
              (station.name == '望京西' || station.name == '奥林匹克公园'))
            const Padding(
              padding: EdgeInsets.only(top: 9),
              child: MistNote('15号线专项证据未加载，请核对站台显示。'),
            ),
          if ((station.lineId == 'L13' || station.lineId == 'CAE') &&
              assets.preview != null &&
              !assets.preview!.hasDepartureReference)
            const Padding(
              padding: EdgeInsets.only(top: 9),
              child: MistNote('发车补充表未通过校验，暂按原底表试算。'),
            ),
          if (station.lineId == 'L10' &&
              assets.preview != null &&
              !assets.preview!.hasLoopReference)
            const Padding(
              padding: EdgeInsets.only(top: 9),
              child: MistNote('10号线站图未通过校验，暂按原底表试算。'),
            ),
          if (station.lineId == 'L9' && day >= 6 && assets.preview != null)
            Padding(
              padding: const EdgeInsets.only(top: 9),
              child: MistNote(
                assets.preview!.hasWeekendReference
                    ? '双休日站图 · 12 月核验，仅含发车分钟。'
                    : '双休日站图未通过校验，暂按原底表试算。',
              ),
            ),
          if (lead != null)
            Padding(
              padding: const EdgeInsets.only(top: 9),
              child: MistNote('运营方提示，请在末班车离站前 $lead 分钟入闸。'),
            ),
        ],
      ),
    );
  }
}

class _BoundaryReview extends StatelessWidget {
  const _BoundaryReview(this.rows);
  final List<BoundaryDifference> rows;

  @override
  Widget build(BuildContext context) {
    const ink = Color(0xff77440c);
    Widget line(String label, String time, {bool title = false}) => Padding(
      padding: const EdgeInsets.symmetric(vertical: 2),
      child: Row(
        children: [
          Expanded(
            child: Text(
              label,
              style: TextStyle(
                color: ink,
                fontSize: 12,
                fontWeight: title ? FontWeight.w700 : FontWeight.w500,
              ),
            ),
          ),
          const SizedBox(width: 6),
          Flexible(
            child: FittedBox(
              fit: BoxFit.scaleDown,
              child: Text(
                time,
                style: TextStyle(
                  color: ink,
                  fontSize: title ? 12 : 14,
                  fontWeight: FontWeight.w700,
                ),
              ),
            ),
          ),
        ],
      ),
    );
    return Container(
      key: const Key('station-boundary-review'),
      margin: const EdgeInsets.only(top: 10),
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
      decoration: BoxDecoration(
        color: const Color(0xfffff4df),
        borderRadius: BorderRadius.circular(12),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          line('${rows.first.direction}时间有出入', '官网汇总 / 站图', title: true),
          const Divider(height: 12, color: Color(0xffeedab8)),
          for (final q in rows)
            line(
              q.label,
              '${serviceClock(q.summary)} / ${serviceClock(q.posted)}',
            ),
          const SizedBox(height: 5),
          Text(
            rows.first.advice,
            style: const TextStyle(color: ink, fontSize: 12),
          ),
        ],
      ),
    );
  }
}
