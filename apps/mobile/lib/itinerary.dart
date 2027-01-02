part of 'main.dart';

class _RouteSummary extends StatelessWidget {
  const _RouteSummary({
    required this.route,
    required this.assets,
    required this.onDetail,
  });
  final CandidateRoute route;
  final _NetworkAssets assets;
  final VoidCallback onDetail;

  @override
  Widget build(BuildContext context) {
    final lines = <String>[];
    for (final step in route.steps.where((s) => s.isRide)) {
      final id = assets.network.stationById[step.fromId]!.lineId;
      if (lines.isEmpty || lines.last != id) lines.add(id);
    }
    final seconds = route.operatorPlannedRideSec;
    return Container(
      padding: const EdgeInsets.fromLTRB(16, 6, 16, 15),
      decoration: BoxDecoration(
        gradient: mistNight,
        borderRadius: BorderRadius.circular(20),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              Expanded(
                child: FittedBox(
                  fit: BoxFit.scaleDown,
                  alignment: Alignment.centerLeft,
                  child: DefaultTextStyle(
                    style: const TextStyle(
                      color: Colors.white,
                      fontWeight: FontWeight.w700,
                      fontSize: 18,
                    ),
                    child: Row(
                      children: [
                        Text('经过 ${route.rideStops} 站'),
                        const Text('  ·  '),
                        Text('${route.transferCount} 次换乘'),
                      ],
                    ),
                  ),
                ),
              ),
              TextButton(
                onPressed: onDetail,
                style: TextButton.styleFrom(
                  foregroundColor: mistIce,
                  padding: EdgeInsets.zero,
                ),
                child: const Row(
                  children: [
                    Text('路线详情', style: TextStyle(fontSize: 13)),
                    Icon(Icons.chevron_right_rounded, size: 16),
                  ],
                ),
              ),
            ],
          ),
          LineStrip([
            for (final id in lines)
              (name: assets.lineName(id), color: assets.lineColor(id)),
          ]),
          const SizedBox(height: 11),
          Wrap(
            children: [
              const Text(
                '乘车计划用时',
                style: TextStyle(color: mistIce, fontSize: 12),
              ),
              Text(
                seconds == null
                    ? '暂无完整数据'
                    : '约 ${(seconds / 60).ceil()} 分钟，不含候车及换乘步行。',
                style: const TextStyle(color: mistIce, fontSize: 12),
              ),
            ],
          ),
        ],
      ),
    );
  }
}

/// Render the candidate's directed edges, grouping only consecutive rides on
/// the same line. Pass-through nodes are still shown in the expanded list.
class _RouteItinerary extends StatelessWidget {
  const _RouteItinerary({required this.route, required this.assets});
  final CandidateRoute route;
  final _NetworkAssets assets;
  @override
  Widget build(BuildContext context) {
    final nodes = assets.network.stationById;
    final legs = <Widget>[];
    int i = 0;
    while (i < route.steps.length) {
      final index = i;
      final step = route.steps[i++];
      final start = nodes[step.fromId]!;
      var end = nodes[step.toId]!;
      if (!step.isRide) {
        legs.add(
          _TransferRow(from: start.name, to: end.name, kind: step.transferType),
        );
        continue;
      }
      final stations = [end];
      while (i < route.steps.length &&
          route.steps[i].isRide &&
          nodes[route.steps[i].fromId]!.lineId == start.lineId) {
        end = nodes[route.steps[i++].toId]!;
        stations.add(end);
      }
      legs.add(
        _RideRow(
          index: index,
          assets: assets,
          from: start.name,
          to: end.name,
          line: start.lineId,
          stops: stations.where((s) => s.canBoard).length,
          via: stations.take(stations.length - 1).toList(),
          continuing: i < route.steps.length,
        ),
      );
    }
    return Column(children: legs);
  }
}

class _JourneyDetail extends StatelessWidget {
  const _JourneyDetail({
    required this.option,
    required this.staticRoute,
    required this.assets,
    required this.origin,
    required this.destination,
    required this.onInfo,
  });
  final TimetableOption? option;
  final CandidateRoute? staticRoute;
  final _NetworkAssets assets;
  final String origin, destination;
  final VoidCallback onInfo;

  Widget _ticket(TimetableOption? trip) {
    final seconds = trip?.elapsedSeconds ?? staticRoute?.operatorPlannedRideSec;
    Widget end(String label, String value, bool left) => Expanded(
      child: Column(
        crossAxisAlignment: left
            ? CrossAxisAlignment.start
            : CrossAxisAlignment.end,
        children: [
          Text(label, style: const TextStyle(color: mistIce, fontSize: 12)),
          const SizedBox(height: 4),
          FittedBox(
            fit: BoxFit.scaleDown,
            child: Text(
              value,
              style: TextStyle(
                color: Colors.white,
                fontWeight: FontWeight.w700,
                fontSize: trip == null ? 18 : 32,
                height: 1.15,
                letterSpacing: -.9,
              ),
            ),
          ),
        ],
      ),
    );
    const dot = DecoratedBox(
      decoration: BoxDecoration(color: mistIce, shape: BoxShape.circle),
      child: SizedBox.square(dimension: 8),
    );
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.fromLTRB(24, 10, 24, 18),
      decoration: const BoxDecoration(
        gradient: LinearGradient(
          begin: Alignment.topCenter,
          end: Alignment.bottomCenter,
          colors: [mistDeep, Color(0xff344e70)],
        ),
        borderRadius: BorderRadius.vertical(bottom: Radius.circular(28)),
      ),
      child: Column(
        children: [
          Row(
            children: [
              end(
                trip == null ? '出发站' : '到达起点站台',
                trip == null ? origin : serviceClock(trip.querySeconds ~/ 60),
                true,
              ),
              Expanded(
                child: Column(
                  children: [
                    FittedBox(
                      child: Text(
                        seconds == null
                            ? '暂无完整数据'
                            : '${trip == null ? '约 ' : ''}${(seconds / 60).ceil()} 分钟',
                        style: const TextStyle(
                          color: mistIce,
                          fontWeight: FontWeight.w700,
                          fontSize: 14,
                        ),
                      ),
                    ),
                    const SizedBox(height: 7),
                    const Row(
                      children: [
                        dot,
                        Expanded(
                          child: Divider(
                            color: mistIce,
                            thickness: 2,
                            height: 2,
                          ),
                        ),
                        dot,
                      ],
                    ),
                  ],
                ),
              ),
              end(
                trip == null ? '到达站' : '试算到达',
                trip == null
                    ? destination
                    : serviceClock(trip.endSeconds ~/ 60),
                false,
              ),
            ],
          ),
          const SizedBox(height: 13),
          const Divider(color: Colors.white24, height: 1),
          const SizedBox(height: 11),
          FittedBox(
            fit: BoxFit.scaleDown,
            child: Text(
              '${trip?.rideStops ?? staticRoute!.rideStops} 站   ·   换乘 ${trip?.transfers ?? staticRoute!.transferCount} 次   ·   '
              '${trip == null
                  ? '仅计乘车时间'
                  : trip.walkSeconds > 0
                  ? '步行约 ${_duration(trip.walkSeconds)}'
                  : '无换乘步行'}',
              style: const TextStyle(
                color: Colors.white,
                fontSize: 13,
                fontWeight: FontWeight.w500,
              ),
            ),
          ),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final trip = option;
    final short = MediaQuery.sizeOf(context).height < 650;
    final ticket = _ticket(trip);
    return Scaffold(
      backgroundColor: mistPaper,
      appBar: AppBar(
        title: const Text(
          '乘车详情',
          style: TextStyle(
            color: Colors.white,
            fontSize: 18,
            fontWeight: FontWeight.w800,
          ),
        ),
        backgroundColor: mistDeep,
        foregroundColor: Colors.white,
        actions: [
          IconButton(
            onPressed: onInfo,
            tooltip: '数据说明',
            icon: const Icon(Icons.info_outline_rounded),
          ),
        ],
      ),
      body: SafeArea(
        top: false,
        child: Column(
          children: [
            if (!short) ticket,
            Expanded(
              child: SingleChildScrollView(
                child: Column(
                  children: [
                    if (short) ticket,
                    Padding(
                      padding: const EdgeInsets.fromLTRB(20, 19, 20, 12),
                      child: Column(
                        children: [
                          if (trip != null &&
                              assets.preview?.minutesReviewedOn != null)
                            Padding(
                              padding: const EdgeInsets.only(bottom: 10),
                              child: Text(
                                '上车与接续复核 ${assets.preview!.minutesReviewedOn} · 离线候选',
                                style: const TextStyle(
                                  fontSize: 12,
                                  color: transitMuted,
                                ),
                              ),
                            ),
                          if (trip?.usesPostedMinutes == true)
                            Padding(
                              padding: const EdgeInsets.only(bottom: 12),
                              child: MistNote(
                                '${trip!.postedMinuteScope}按${trip.posterPeriod}发车分钟试算，终点到达时间为估算。'
                                '${trip.noSlackAt.isEmpty ? "" : "\n${trip.noSlackAt.join('、')}换乘无余量，建议提前出发。"}',
                              ),
                            ),
                          if (trip?.usesInferredLoop == true)
                            const Padding(
                              padding: EdgeInsets.only(bottom: 12),
                              child: MistNote('环线首尾按站图班序推定接续，请核对列车终点。'),
                            ),
                          if (trip != null)
                            for (final warning in trip.boardingWarnings)
                              Padding(
                                padding: const EdgeInsets.only(bottom: 12),
                                child: MistNote(warning),
                              ),
                          if (trip != null)
                            for (final (i, s) in trip.steps.indexed)
                              if (s.isWalk)
                                _TransferRow(
                                  from: s.from,
                                  to: s.to,
                                  kind: s.transferType,
                                  step: s,
                                  budget: trip.transferBudget(s),
                                )
                              else
                                _RideRow(
                                  index: i,
                                  assets: assets,
                                  line: s.lineId,
                                  from: s.from,
                                  to: s.to,
                                  stops: s.rideStops,
                                  step: s,
                                  via: [
                                    for (final id
                                        in s.nodeIds
                                            .skip(1)
                                            .take(s.nodeIds.length - 2))
                                      assets.network.stationById[id]!,
                                  ],
                                  continuing: i < trip.steps.length - 1,
                                  throughNext:
                                      i + 1 < trip.steps.length &&
                                      trip.steps[i + 1].through,
                                )
                          else
                            _RouteItinerary(
                              route: staticRoute!,
                              assets: assets,
                            ),
                          const SizedBox(height: 14),
                          MistNote(
                            trip == null
                                ? '计划乘车时间不含候车及换乘步行。'
                                : '离线试算，非实时到站。步行估值不含进出站。',
                          ),
                        ],
                      ),
                    ),
                  ],
                ),
              ),
            ),
            Padding(
              padding: const EdgeInsets.fromLTRB(19, 8, 19, 12),
              child: MistAction(
                '查看这条线路',
                icon: Icons.map_outlined,
                onPressed: () => Navigator.pop(context, true),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _TransferRow extends StatelessWidget {
  const _TransferRow({
    required this.from,
    required this.to,
    required this.kind,
    this.step,
    this.budget,
  });
  final ({int availableSeconds, int slackSeconds})? budget;
  final String from, to;
  final String? kind;
  final TimetableStep? step;
  @override
  Widget build(BuildContext context) {
    final s = step;
    final verified =
        (s?.walkBasis == 'unknown' || s?.walkBasis == 'directional_trial') &&
        s?.topologyStatus == 'official_confirmed';
    final hint = verified
        ? switch ((from, to, kind)) {
            ('阎村东', '阎村东', 'in_station') => '阎村东站内同台换乘',
            ('荣昌东街', '荣昌东街', 'out_of_station') => '荣昌东街出站后经天桥换乘',
            _ => null,
          }
        : null;
    final basis = s?.walkBasis == 'directional_trial'
        ? '开源方向估值'
        : s?.walkBasis == 'unknown'
        ? '步行用时待核实，暂按'
        : s?.walkBasis == 'time_limited_estimate'
        ? '分时步行估值'
        : s?.walkBasis == 'updated_estimate'
        ? '开源步行估值'
        : s?.walkBasis == 'github_spec_reverse' ||
              s?.walkBasis == 'updated_reverse_estimate'
        ? '反向估算'
        : '步行约';
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 7),
      child: Row(
        children: [
          const Icon(
            Icons.directions_walk_rounded,
            color: transitMuted,
            size: 19,
          ),
          const SizedBox(width: 9),
          Expanded(
            child: Container(
              padding: const EdgeInsets.symmetric(horizontal: 11, vertical: 8),
              decoration: BoxDecoration(
                color: const Color(0xffdfe8f4),
                borderRadius: BorderRadius.circular(11),
              ),
              child: DefaultTextStyle(
                style: const TextStyle(
                  color: Color(0xff3e506b),
                  fontSize: 12,
                  fontWeight: FontWeight.w600,
                ),
                child: Wrap(
                  alignment: WrapAlignment.spaceBetween,
                  runSpacing: 4,
                  spacing: 6,
                  children: [
                    Text(
                      hint ??
                          '${kind == "in_station" ? "站内换乘" : "出站换乘"}${from == to ? "" : " · $from → $to"}',
                    ),
                    if (s != null)
                      Text(
                        '${s.waitSeconds > 0 ? '等通道开放 ${_duration(s.waitSeconds)} · ' : ''}'
                        '$basis ${_duration(s.durationSeconds)}${s.walkBasis == 'unknown' ? '估算' : ''}${s.bufferSeconds > 0 ? ' · 预留 ${_duration(s.bufferSeconds)}' : ''}',
                      ),
                    if (verified && budget != null)
                      Text(
                        '本次换乘可用 ${_duration(budget!.availableSeconds)} · ${budget!.slackSeconds == 0 ? "无余量，建议提前一班" : "按假设余 ${_duration(budget!.slackSeconds)}"}',
                      ),
                    if (s?.walkBasis == 'directional_trial')
                      const Text('非实测用时，请另留进出站和安检时间。'),
                  ],
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class _RideRow extends StatefulWidget {
  const _RideRow({
    required this.index,
    required this.from,
    required this.to,
    required this.stops,
    required this.line,
    required this.assets,
    required this.via,
    required this.continuing,
    this.throughNext = false,
    this.step,
  });
  final int index, stops;
  final String from, to, line;
  final _NetworkAssets assets;
  final TimetableStep? step;
  final List<CandidateStation> via;
  final bool continuing, throughNext;
  @override
  State<_RideRow> createState() => _RideRowState();
}

class _RideRowState extends State<_RideRow> {
  bool open = false;
  @override
  Widget build(BuildContext context) {
    final s = widget.step;
    final color = widget.assets.lineColor(widget.line);
    Widget station(String name, int? seconds, {bool transfer = false}) =>
        SizedBox(
          height: 25,
          child: Row(
            children: [
              Expanded(
                child: Text(
                  transfer ? '$name 换乘' : name,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(
                    color: transitInk,
                    fontSize: transfer ? 14 : 18,
                    fontWeight: FontWeight.w800,
                  ),
                ),
              ),
              if (seconds != null)
                Text(
                  serviceClock(seconds ~/ 60),
                  style: TextStyle(
                    color: transfer ? transitMuted : transitInk,
                    fontWeight: FontWeight.w700,
                    fontSize: transfer ? 13 : 15,
                  ),
                ),
            ],
          ),
        );
    final expandable = widget.via.isNotEmpty;
    return Stack(
      children: [
        Positioned(
          top: s?.through == true ? 0 : 12,
          bottom: widget.throughNext ? 0 : 12,
          left: 7,
          width: 5,
          child: ColoredBox(color: color),
        ),
        for (final top in [true, if (!widget.throughNext) false])
          Positioned(
            top: top ? 4 : null,
            bottom: top ? null : 4,
            left: 1,
            child: Container(
              width: 17,
              height: 17,
              decoration: BoxDecoration(
                shape: BoxShape.circle,
                color: Colors.white,
                border: Border.all(width: 4, color: color),
              ),
            ),
          ),
        Padding(
          padding: const EdgeInsets.only(left: 28),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              station(widget.from, s?.startSeconds),
              if (s != null) ...[
                const SizedBox(height: 6),
                Row(
                  children: [
                    ConstrainedBox(
                      constraints: BoxConstraints(
                        maxWidth: MediaQuery.sizeOf(context).width * .36,
                      ),
                      child: LineBadge(
                        widget.assets.lineName(widget.line),
                        color,
                      ),
                    ),
                    const SizedBox(width: 9),
                    Expanded(
                      child: Text(
                        s.limitedTo == null
                            ? s.passengerDirection
                            : '${s.passengerDirection} · 预计到${s.limitedTo}',
                        style: const TextStyle(
                          fontSize: 13,
                          fontWeight: FontWeight.w600,
                        ),
                      ),
                    ),
                    const SizedBox(width: 8),
                    Expanded(
                      child: Text(
                        s.through ? '无需下车' : '候车 ${_duration(s.waitSeconds)}',
                        textAlign: TextAlign.right,
                        style: const TextStyle(
                          color: transitMuted,
                          fontSize: 12,
                        ),
                      ),
                    ),
                  ],
                ),
              ],
              if (s?.reboard == true)
                Text('同线换车 · 预留 ${_duration(s!.bufferSeconds)}'),
              if (s?.through == true)
                const Text(
                  '跨线直通 · 请核对列车终点',
                  style: TextStyle(color: transitMuted, fontSize: 12),
                ),
              if (s?.loopContinuationId != null)
                const Text(
                  '含环线首尾推定接续',
                  style: TextStyle(color: transitMuted, fontSize: 12),
                ),
              Semantics(
                button: expandable,
                expanded: expandable ? open : null,
                child: InkWell(
                  key: Key('via-${widget.index}'),
                  onTap: expandable ? () => setState(() => open = !open) : null,
                  child: SizedBox(
                    height: s == null ? 38 : 34,
                    child: Row(
                      children: [
                        if (s == null) ...[
                          Flexible(
                            child: LineBadge(
                              widget.assets.lineName(widget.line),
                              color,
                            ),
                          ),
                          const SizedBox(width: 12),
                        ],
                        Text(
                          '${widget.stops} 站${s == null ? '' : ' · ${_duration(s.durationSeconds)}'}',
                          style: const TextStyle(
                            color: transitMuted,
                            fontWeight: FontWeight.w600,
                            fontSize: 13,
                          ),
                        ),
                        if (expandable)
                          Icon(
                            open
                                ? Icons.keyboard_arrow_up_rounded
                                : Icons.keyboard_arrow_down_rounded,
                            color: transitMuted,
                            size: 17,
                          ),
                      ],
                    ),
                  ),
                ),
              ),
              if (open)
                for (final node in widget.via)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 8),
                    child: Text(
                      !node.canBoard || s?.passing.contains(node.name) == true
                          ? '${node.name}（通过不停）'
                          : node.name,
                      style: const TextStyle(color: transitMuted, fontSize: 14),
                    ),
                  ),
              if (!widget.throughNext)
                station(widget.to, s?.endSeconds, transfer: widget.continuing),
            ],
          ),
        ),
      ],
    );
  }
}
