part of 'main.dart';

class _RouteResults extends StatefulWidget {
  const _RouteResults({
    super.key,
    required this.assets,
    required this.origin,
    required this.destination,
    required this.settings,
    required this.onSettings,
    required this.onBack,
    required this.onSwap,
    required this.onStationTap,
  });
  final _NetworkAssets assets;
  final CandidateStationGroup origin, destination;
  final _TravelSettings settings;
  final ValueChanged<_TravelSettings> onSettings;
  final VoidCallback onBack, onSwap;
  final ValueChanged<MetroMapSelection> onStationTap;

  @override
  State<_RouteResults> createState() => _RouteResultsState();
}

String _duration(int seconds) => [
  if (seconds >= 60) '${seconds ~/ 60} 分',
  if (seconds % 60 != 0 || seconds == 0) '${seconds % 60} 秒',
].join(' ');

class _RouteResultsState extends State<_RouteResults> {
  late bool _byTime = widget.assets.preview != null;
  int _selected = 0;
  late final CandidateRoute? _fewest = widget.assets.network
      .findRouteBetweenGroups(widget.origin, widget.destination);
  late List<TimetableOption> _options = _compare();

  List<TimetableOption> _compare() {
    final prefs = widget.settings;
    return widget.assets.preview?.compare(
          widget.origin,
          widget.destination,
          prefs.day,
          prefs.minute,
          bufferSeconds: prefs.margin,
          unknownWalkSeconds: prefs.unknownMinutes * 60,
        ) ??
        const [];
  }

  @override
  void didUpdateWidget(_RouteResults oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.settings != widget.settings) {
      _selected = 0;
      _options = _compare();
    }
  }

  Future<void> _configure(VoidCallback resetScroll) async {
    final value = await showModalBottomSheet<_TravelSettings>(
      context: context,
      isScrollControlled: true,
      useSafeArea: true,
      showDragHandle: true,
      builder: (_) => _TravelSettingsPanel(
        initial: widget.settings,
        showAssumption:
            _options.isEmpty ||
            _options.any((o) => o.hasAssumption) ||
            widget.settings.unknownMinutes != 5,
      ),
    );
    if (mounted && value != null) {
      resetScroll();
      widget.onSettings(value);
    }
  }

  String _title(TimetableOption o) => o.via.isEmpty
      ? '${widget.assets.lineName(o.steps.first.lineId)}直达'
      : '经${o.via}';

  Widget _map(TimetableOption? chosen) {
    final assets = widget.assets;
    final nodes = assets.network.stationById;
    final ids = <String>{};
    final legs = <MetroMapLeg>[];
    void addRide(String a, String b) {
      final from = nodes[a]!, to = nodes[b]!;
      legs.add(
        MetroMapLeg(
          lineId: from.lineId,
          fromStation: from.name,
          toStation: to.name,
        ),
      );
    }

    if (chosen != null) {
      for (final step in chosen.steps) {
        ids.addAll(step.nodeIds);
        if (step.isWalk) continue;
        for (var i = 1; i < step.nodeIds.length; i++) {
          addRide(step.nodeIds[i - 1], step.nodeIds[i]);
        }
      }
    } else if (!_byTime && _fewest != null) {
      // Join adjacent track edges across points where trains don't stop.
      String? start;
      for (final step in _fewest.steps) {
        ids.addAll([step.fromId, step.toId]);
        if (!step.isRide) continue;
        start ??= step.fromId;
        if (!nodes[step.toId]!.canBoard) continue;
        addRide(start, step.toId);
        start = null;
      }
    } else {
      ids.addAll(widget.origin.stationIds);
      ids.addAll(widget.destination.stationIds);
    }
    return MetroSchematicMap(
      key: const Key('preview-map'),
      mapJson: assets.mapJson,
      onStationTap: widget.onStationTap,
      highlighted: [
        for (final id in ids)
          if (nodes[id]!.canBoard)
            MetroMapSelection(
              lineId: nodes[id]!.lineId,
              stationName: nodes[id]!.name,
            ),
      ],
      highlightedLegs: legs,
      lineIdsByMapName: assets.mapLineIds,
      boardableStationsByLineId: assets.boardableNames,
      startName: widget.origin.name,
      endName: widget.destination.name,
    );
  }

  Widget _modes(VoidCallback resetScroll) {
    Widget tab(bool timed, String text) {
      final selected = _byTime == timed;
      return Semantics(
        selected: selected,
        button: true,
        child: InkWell(
          onTap: () {
            if (_byTime == timed) return;
            resetScroll();
            setState(() => _byTime = timed);
          },
          borderRadius: BorderRadius.circular(10),
          child: SizedBox(
            height: 48,
            child: Column(
              mainAxisAlignment: MainAxisAlignment.end,
              children: [
                Text(
                  text,
                  style: TextStyle(
                    color: selected ? transitInk : transitMuted,
                    fontSize: 16,
                    fontWeight: selected ? FontWeight.w900 : FontWeight.w500,
                  ),
                ),
                const SizedBox(height: 8),
                AnimatedContainer(
                  duration: const Duration(milliseconds: 160),
                  height: 3,
                  width: selected ? 28 : 0,
                  decoration: BoxDecoration(
                    color: transitGreen,
                    borderRadius: BorderRadius.circular(4),
                  ),
                ),
                const SizedBox(height: 4),
              ],
            ),
          ),
        ),
      );
    }

    return Row(
      children: [
        tab(true, '按时间比较'),
        const SizedBox(width: 22),
        tab(false, '少换乘'),
        const Spacer(),
        if (_byTime && widget.assets.preview != null)
          Flexible(
            fit: FlexFit.loose,
            flex: 4,
            child: Align(
              alignment: Alignment.centerRight,
              child: TextButton(
                key: const Key('travel-settings'),
                style: TextButton.styleFrom(
                  padding: const EdgeInsets.symmetric(horizontal: 6),
                  minimumSize: const Size(0, 44),
                ),
                onPressed: () => _configure(resetScroll),
                child: FittedBox(
                  fit: BoxFit.scaleDown,
                  child: Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      const Icon(Icons.tune_rounded, size: 18),
                      const SizedBox(width: 5),
                      Text(
                        serviceClock(widget.settings.minute),
                        style: const TextStyle(
                          fontSize: 15,
                          fontWeight: FontWeight.w800,
                        ),
                      ),
                    ],
                  ),
                ),
              ),
            ),
          ),
      ],
    );
  }

  String _tabHint(int index) {
    final item = _options[index];
    final similar = _options.where(
      (o) =>
          o != item &&
          o.transfers == item.transfers &&
          (o.elapsedSeconds / 60).ceil() == (item.elapsedSeconds / 60).ceil(),
    );
    if (similar.isEmpty) {
      return item.transfers == 0 ? '直达' : '${item.transfers}次换乘';
    }
    final shared = {
      for (final option in similar)
        for (final step in option.steps)
          if (step.isWalk || step.reboard) step.from,
    };
    for (final step in item.steps) {
      if ((step.isWalk || step.reboard) && !shared.contains(step.from)) {
        return '经${step.from}';
      }
    }
    return '方案 ${index + 1}';
  }

  Widget _summary(VoidCallback resetScroll) {
    if (!_byTime || _options.isEmpty) {
      final route = _fewest;
      return SizedBox(
        height: 40,
        child: Align(
          alignment: Alignment.centerLeft,
          child: _byTime || route == null
              ? Text(_byTime ? '暂无可接续的时刻方案' : '暂无可用路线')
              : FittedBox(
                  fit: BoxFit.scaleDown,
                  child: Row(
                    children: [
                      const Icon(
                        Icons.swap_horiz_rounded,
                        color: transitGreen,
                        size: 19,
                      ),
                      const SizedBox(width: 6),
                      Text(
                        '${route.transferCount} 次换乘',
                        style: const TextStyle(
                          fontWeight: FontWeight.w700,
                          color: transitInk,
                          fontSize: 15,
                        ),
                      ),
                      const SizedBox(width: 14),
                      Text(
                        '经过 ${route.rideStops} 站',
                        style: const TextStyle(
                          fontWeight: FontWeight.w600,
                          fontSize: 14,
                        ),
                      ),
                      const SizedBox(width: 14),
                      const Text('·  静态线网'),
                    ],
                  ),
                ),
        ),
      );
    }
    return Row(
      key: const Key('map-trip-summary'),
      children: [
        for (final (i, o) in _options.indexed) ...[
          if (i > 0) const SizedBox(width: 8),
          Expanded(
            child: _OptionTab(
              key: Key('route-tab-$i'),
              option: o,
              hint: _tabHint(i),
              selected: i == _selected,
              onTap: () {
                resetScroll();
                setState(() => _selected = i);
              },
            ),
          ),
        ],
      ],
    );
  }

  Widget _staticContent(VoidCallback showMap) {
    final route = _fewest;
    if (route == null) {
      return const Padding(
        padding: EdgeInsets.all(18),
        child: Text('当前线网没有可用的少换乘路线。'),
      );
    }
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (widget.assets.preview == null)
          const Padding(
            padding: EdgeInsets.all(8),
            child: Text('时刻数据不可用，已显示少换乘路线。'),
          ),
        _RouteSummary(route: route, assets: widget.assets),
        const SizedBox(height: 14),
        _Panel(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text('乘车与换乘步骤', style: Theme.of(context).textTheme.titleMedium),
              const SizedBox(height: 8),
              _RouteItinerary(route: route, assets: widget.assets),
            ],
          ),
        ),
        const SizedBox(height: 12),
        _MapButton(onPressed: showMap),
      ],
    );
  }

  @override
  Widget build(BuildContext context) {
    final options = _options;
    final chosen = !_byTime || options.isEmpty ? null : options[_selected];
    final cards = [
      if (chosen != null) (_selected, chosen),
      ...options.indexed.where((e) => e.$1 != _selected),
    ];
    return Scaffold(
      appBar: AppBar(
        backgroundColor: Colors.white,
        leading: BackButton(onPressed: widget.onBack),
        title: Text(
          '${widget.origin.name} → ${widget.destination.name}',
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
        ),
        actions: [
          IconButton(
            tooltip: '交换起终点',
            icon: const Icon(Icons.swap_horiz_rounded),
            onPressed: widget.onSwap,
          ),
          const SizedBox(width: 4),
        ],
      ),
      body: SafeArea(
        child: ResultsSheet(
          map: _map(chosen),
          tabs: _modes,
          summary: _summary,
          content: (showMap, showDetails) => !_byTime
              ? _staticContent(showMap)
              : Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    if (widget.assets.preview != null)
                      Padding(
                        padding: const EdgeInsets.fromLTRB(4, 2, 4, 10),
                        child: Wrap(
                          crossAxisAlignment: WrapCrossAlignment.center,
                          spacing: 6,
                          runSpacing: 4,
                          children: [
                            const Icon(
                              Icons.schedule_rounded,
                              size: 15,
                              color: transitMuted,
                            ),
                            Text(
                              '${transitDays[widget.settings.day]} · ${widget.settings.bufferLabel}',
                              style: const TextStyle(
                                fontSize: 12,
                                fontWeight: FontWeight.w600,
                              ),
                            ),
                            const Text(
                              '· 离线试算',
                              style: TextStyle(fontSize: 12),
                            ),
                          ],
                        ),
                      ),
                    if (options.isEmpty)
                      _Panel(
                        child: Text(
                          widget.assets.preview == null
                              ? '时刻数据暂不可用，请切换到少换乘。'
                              : '当前时刻没有可接续的候选班次。请调整时间或切换到少换乘。',
                        ),
                      ),
                    for (final (index, o) in cards)
                      Card(
                        key: Key('option-$index'),
                        shape: RoundedRectangleBorder(
                          borderRadius: BorderRadius.circular(18),
                          side: BorderSide(
                            color: index == _selected
                                ? transitGreen
                                : const Color(0xFFE5E9EF),
                            width: index == _selected ? 1.5 : 1,
                          ),
                        ),
                        margin: const EdgeInsets.only(bottom: 10),
                        clipBehavior: Clip.antiAlias,
                        child: ExpansionTile(
                          key: ValueKey(o),
                          onExpansionChanged: (open) {
                            if (open) {
                              setState(() => _selected = index);
                              showDetails();
                            }
                          },
                          maintainState: false,
                          shape: const Border(),
                          collapsedShape: const Border(),
                          showTrailingIcon: false,
                          tilePadding: const EdgeInsets.symmetric(
                            horizontal: 16,
                            vertical: 9,
                          ),
                          title: _TripSummary(
                            o,
                            widget.assets,
                            _title(o),
                            badge: index == 0
                                ? '最快'
                                : o.endSeconds == options.first.endSeconds
                                ? '并列最快'
                                : null,
                          ),
                          childrenPadding: const EdgeInsets.fromLTRB(
                            16,
                            0,
                            16,
                            16,
                          ),
                          children: [
                            const Divider(height: 16),
                            for (final (i, s) in o.steps.indexed)
                              _LegDetail(s, widget.assets, i),
                            const SizedBox(height: 12),

                            _MapButton(
                              onPressed: () {
                                setState(() => _selected = index);
                                showMap();
                              },
                            ),
                          ],
                        ),
                      ),
                    const SizedBox(height: 6),
                    if (widget.assets.preview != null)
                      Text(
                        '线网基准 ${widget.assets.network.asOf ?? "待核"} · 按站点表列发车时刻比较，非实时到站。换乘步行使用社区资料或反向估算，不含进出站。',
                      ),
                    const SizedBox(height: 8),
                    const Text('节假日请核对运营公告。备选路线只展示部分不同换乘方案。'),
                  ],
                ),
        ),
      ),
    );
  }
}

class _MapButton extends StatelessWidget {
  const _MapButton({required this.onPressed});
  final VoidCallback onPressed;
  @override
  Widget build(BuildContext context) => SizedBox(
    width: double.infinity,
    child: FilledButton.icon(
      icon: const Icon(Icons.map_outlined),
      label: const Text('查看这条线路'),
      style: FilledButton.styleFrom(minimumSize: const Size(0, 48)),
      onPressed: onPressed,
    ),
  );
}

class _OptionTab extends StatelessWidget {
  const _OptionTab({
    super.key,
    required this.option,
    required this.hint,
    required this.selected,
    required this.onTap,
  });
  final TimetableOption option;
  final String hint;
  final bool selected;
  final VoidCallback onTap;
  @override
  Widget build(BuildContext context) {
    final color = selected ? Colors.white : transitInk;
    return Semantics(
      selected: selected,
      button: true,
      child: Material(
        color: selected ? transitGreen : const Color(0xFFF1F4F6),
        borderRadius: BorderRadius.circular(12),
        child: InkWell(
          onTap: onTap,
          borderRadius: BorderRadius.circular(12),
          child: Container(
            height: 40,
            padding: const EdgeInsets.symmetric(horizontal: 7),
            alignment: Alignment.center,
            child: FittedBox(
              fit: BoxFit.scaleDown,
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Text(
                    '${(option.elapsedSeconds / 60).ceil()}分',
                    style: TextStyle(
                      color: color,
                      fontSize: 16,
                      fontWeight: FontWeight.w800,
                    ),
                  ),
                  const SizedBox(width: 6),
                  Text(
                    hint,
                    style: TextStyle(
                      color: selected ? Colors.white : transitMuted,
                      fontSize: 12,
                      fontWeight: FontWeight.w500,
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class _TripSummary extends StatelessWidget {
  const _TripSummary(this.option, this.assets, this.title, {this.badge});
  final TimetableOption option;
  final _NetworkAssets assets;
  final String title;
  final String? badge;

  @override
  Widget build(BuildContext context) {
    final mins = (option.elapsedSeconds / 60).ceil();
    final duration = mins >= 60
        ? '${mins ~/ 60}小时${mins % 60 == 0 ? "" : "${mins % 60}分"}'
        : '$mins分钟';
    final rides = option.steps.where((s) => !s.isWalk).toList();
    final clock = serviceClock((option.endSeconds / 60).ceil());
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Row(
          children: [
            Expanded(
              child: Text(
                '约 $duration',
                style: const TextStyle(
                  fontSize: 23,
                  height: 1.3,
                  fontWeight: FontWeight.w900,
                  color: transitInk,
                ),
              ),
            ),
            if (badge != null)
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 5),
                decoration: BoxDecoration(
                  color: transitMint,
                  borderRadius: BorderRadius.circular(7),
                ),
                child: Text(
                  badge!,
                  style: const TextStyle(
                    color: transitGreen,
                    fontWeight: FontWeight.w700,
                    fontSize: 12,
                  ),
                ),
              ),
            const Icon(Icons.expand_more_rounded, color: transitMuted),
          ],
        ),
        const SizedBox(height: 12),
        LineStrip([
          for (final r in rides)
            (
              name: assets.lineNames[r.lineId] ?? r.lineId,
              color: assets.lineColors[r.lineId] ?? transitGreen,
              weight: r.durationSeconds,
            ),
        ]),
        const SizedBox(height: 10),
        Text(
          '${option.rideStops} 站  ·  ${option.transfers} 次换乘  ·  ${option.steps.last.isWalk ? "估计" : "表列"} $clock',
          style: const TextStyle(
            fontSize: 14,
            color: transitMuted,
            fontWeight: FontWeight.w600,
          ),
        ),
        if (option.walkSeconds > 0)
          Padding(
            padding: const EdgeInsets.only(top: 4),
            child: Text(
              '换乘步行约 ${_duration(option.walkSeconds)}${option.hasAssumption ? '（含假设）' : ''}',
              style: const TextStyle(fontSize: 13, color: transitMuted),
            ),
          ),
        ...[
          const SizedBox(height: 12),
          Container(
            padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 10),
            decoration: BoxDecoration(
              color: const Color(0xFFF0FAF7),
              borderRadius: BorderRadius.circular(10),
            ),
            child: Row(
              children: [
                const Icon(
                  Icons.directions_subway_rounded,
                  color: transitGreen,
                  size: 18,
                ),
                const SizedBox(width: 6),
                Expanded(
                  child: Text(
                    title,
                    style: const TextStyle(
                      fontSize: 13,
                      fontWeight: FontWeight.w700,
                      color: transitInk,
                    ),
                  ),
                ),
                if (rides.isNotEmpty)
                  Text(
                    '${serviceClock(rides.first.startSeconds ~/ 60)} 上车',
                    style: const TextStyle(
                      color: transitGreen,
                      fontWeight: FontWeight.w800,
                      fontSize: 13,
                    ),
                  ),
              ],
            ),
          ),
        ],
      ],
    );
  }
}

class _LegDetail extends StatelessWidget {
  const _LegDetail(this.step, this.assets, this.index);
  final TimetableStep step;
  final _NetworkAssets assets;
  final int index;

  @override
  Widget build(BuildContext context) {
    final s = step;
    final color = assets.lineColors[s.lineId] ?? transitGreen;
    if (s.isWalk) {
      final basis = s.walkBasis == 'unknown'
          ? '步行假设'
          : s.walkBasis == 'github_spec_reverse'
          ? '反向估算'
          : '步行估算';
      final place = s.from == s.to ? '' : '  ${s.from} → ${s.to}';
      return Padding(
        padding: const EdgeInsets.symmetric(vertical: 10),
        child: Row(
          children: [
            const Icon(Icons.directions_walk_rounded, color: transitGreen),
            const SizedBox(width: 12),
            Expanded(
              child: Text(
                '${s.transferType == "in_station" ? "站内换乘" : "出站换乘"}$place · $basis ${_duration(s.durationSeconds)}${s.bufferSeconds > 0 ? " · 预留 ${_duration(s.bufferSeconds)}" : ""}',
                style: const TextStyle(
                  color: transitMuted,
                  fontSize: 13,
                  fontWeight: FontWeight.w600,
                ),
              ),
            ),
          ],
        ),
      );
    }
    Widget station(String name, int seconds) => Row(
      children: [
        Expanded(
          child: Text(
            name,
            style: const TextStyle(
              fontSize: 18,
              color: transitInk,
              fontWeight: FontWeight.w800,
            ),
          ),
        ),
        Text(
          serviceClock(seconds ~/ 60),
          style: const TextStyle(
            fontWeight: FontWeight.w700,
            color: transitMuted,
            fontSize: 15,
          ),
        ),
      ],
    );
    final via = [
      for (final id in s.nodeIds.skip(1).take(s.nodeIds.length - 2))
        assets.network.stationById[id]!.name,
    ];
    return Stack(
      children: [
        Positioned(
          left: 9,
          top: 14,
          bottom: 13,
          width: 6,
          child: ColoredBox(color: color),
        ),
        for (final top in [true, false])
          Positioned(
            left: 2,
            top: top ? 4 : null,
            bottom: top ? null : 3,
            child: Container(
              width: 20,
              height: 20,
              decoration: BoxDecoration(
                shape: BoxShape.circle,
                color: Colors.white,
                border: Border.all(width: 4, color: color),
              ),
            ),
          ),
        Padding(
          padding: const EdgeInsets.only(left: 36),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              station(s.from, s.startSeconds),
              const SizedBox(height: 9),
              Wrap(
                spacing: 8,
                runSpacing: 5,
                crossAxisAlignment: WrapCrossAlignment.center,
                children: [
                  LineBadge(assets.lineNames[s.lineId] ?? s.lineId, color),
                  Text(
                    s.direction,
                    style: const TextStyle(
                      color: transitMuted,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 10),
              Container(
                padding: const EdgeInsets.symmetric(
                  horizontal: 12,
                  vertical: 9,
                ),
                decoration: BoxDecoration(
                  color: transitMint,
                  borderRadius: BorderRadius.circular(10),
                ),
                child: Text(
                  '${s.reboard ? "同线换车 · 预留 ${_duration(s.bufferSeconds)} · " : ""}候车 ${_duration(s.waitSeconds)}',
                  style: const TextStyle(
                    fontWeight: FontWeight.w700,
                    color: transitGreen,
                    fontSize: 14,
                  ),
                ),
              ),
              if (s.loopContinuationId != null) const Text('含环线首尾推定接续'),
              if (via.isNotEmpty)
                ExpansionTile(
                  key: Key('via-$index'),
                  tilePadding: EdgeInsets.zero,
                  shape: const Border(),
                  collapsedShape: const Border(),
                  dense: true,
                  title: Text(
                    '${s.rideStops} 站  ·  ${_duration(s.durationSeconds)}',
                    style: const TextStyle(
                      color: transitMuted,
                      fontSize: 14,
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                  children: [
                    for (final n in via)
                      Align(
                        alignment: Alignment.centerLeft,
                        child: Padding(
                          padding: const EdgeInsets.only(bottom: 8),
                          child: Text(s.passing.contains(n) ? '$n（通过不停）' : n),
                        ),
                      ),
                  ],
                )
              else
                Padding(
                  padding: const EdgeInsets.symmetric(vertical: 10),
                  child: Text('1 站  ·  ${_duration(s.durationSeconds)}'),
                ),
              station(s.to, s.endSeconds),
            ],
          ),
        ),
      ],
    );
  }
}
