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
    required this.onInfo,
    required this.onStationTap,
  });
  final _NetworkAssets assets;
  final CandidateStationGroup origin, destination;
  final _TravelSettings settings;
  final ValueChanged<_TravelSettings> onSettings;
  final VoidCallback onBack, onSwap, onInfo;
  final ValueChanged<MetroMapSelection> onStationTap;

  @override
  State<_RouteResults> createState() => _RouteResultsState();
}

String _duration(int seconds) => [
  if (seconds >= 60) '${seconds ~/ 60} 分',
  if (seconds % 60 != 0 || seconds == 0) '${seconds % 60} 秒',
].join(' ');

String _walkTrialMessage(TimetableOption option) {
  const label = '荣昌东街方向试算 · 非实测';
  for (final step in option.steps) {
    if (step.walkBasis != 'directional_trial') continue;
    final slack = option.transferBudget(step)?.slackSeconds;
    if (slack == 0) return '$label\n换乘无余量，建议提前一班';
    if (slack != null && slack <= 60) {
      return '$label\n按估值仅余 ${_duration(slack)}，建议提前一班';
    }
  }
  return '$label，末班请多留时间';
}

class _RouteResultsState extends State<_RouteResults> {
  late bool _byTime = widget.assets.preview != null;
  int _selected = 0;
  late final CandidateRoute? _fewest = widget.assets.network
      .findRouteBetweenGroups(widget.origin, widget.destination);
  late List<TimetableOption> _options = _compare(widget.settings);

  List<TimetableOption> _compare(_TravelSettings prefs) {
    return widget.assets.preview?.compare(
          widget.origin,
          widget.destination,
          prefs.day,
          prefs.serviceMinute,
          bufferSeconds: prefs.margin,
          unknownWalkSeconds: prefs.unknownMinutes * 60,
          useDirectionalTrial:
              prefs.directional && widget.assets.preview!.hasPlatformEvidence,
          avoidDisputedBoardings: prefs.avoidDisputed,
          useTransferEstimates:
              prefs.estimates && widget.assets.preview!.hasTransferReference,
        ) ??
        const [];
  }

  @override
  void didUpdateWidget(_RouteResults oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.settings != widget.settings) {
      _selected = 0;
      _options = _compare(widget.settings);
    }
  }

  String get _journeyTitle =>
      '${widget.origin.name} → ${widget.destination.name}';

  Future<void> _configure(VoidCallback resetScroll) async {
    final value = await Navigator.push<_TravelSettings>(
      context,
      MaterialPageRoute(
        builder: (_) => _TravelSettingsPanel(
          initial: widget.settings,
          transferAvailable:
              widget.assets.preview?.hasTransferReference == true,
          directionalAvailable:
              widget.assets.preview?.hasPlatformEvidence == true &&
              (_options.any((o) => o.canTryDirectionalWalk) ||
                  (_options.isEmpty &&
                      widget.destination.stations.any(
                        (s) => s.lineId == 'YZ-T1',
                      ))),
          tripTitle: _journeyTitle,
          compare: _compare,
        ),
      ),
    );
    if (!mounted || value == null) return;
    resetScroll();
    widget.onSettings(value);
  }

  String _title(TimetableOption o) {
    if (o.via.isNotEmpty) return '经${o.via}';
    final lines = o.steps.map((s) => widget.assets.lineName(s.lineId));
    return o.steps.any((s) => s.through)
        ? '${lines.join('接')} · 跨线直通'
        : '${lines.first}直达';
  }

  Widget _evidenceNote({required bool timed}) {
    final evidenceTime = timed
        ? widget.assets.preview?.asOf
        : widget.assets.network.asOf;
    final query = timed && _options.isNotEmpty ? _options[_selected] : null;
    final service = widget.assets.preview;
    final ring = query?.steps.any((s) => s.lineId == 'L10' && !s.isWalk) == true
        ? service?.loopReviewedOn
        : null;
    final departureLines =
        query?.steps
            .where((s) => !s.isWalk && (s.lineId == 'L13' || s.lineId == 'CAE'))
            .map((s) => widget.assets.lineName(s.lineId))
            .toSet()
            .join('、') ??
        '';
    final extra = departureLines.isEmpty ? null : service?.departuresReviewedOn;
    final minuteReview = timed ? service?.minutesReviewedOn : null;
    final walking = query?.usesTransferEstimate == true
        ? service?.transfersReviewedOn
        : null;
    return MistNote(
      '数据可信度 · 候选时刻，逐车到发时间待核实\n'
      '线网核验 ${evidenceTime ?? '未知'}'
      '${ring == null ? "" : "\n10号线站图核验 $ring"}'
      '${extra == null ? "" : "\n$departureLines站图核验 $extra"}'
      '${minuteReview == null ? "" : "\n上车与接续复核 $minuteReview"}'
      '${walking == null ? "" : "\n换乘估值核验 $walking"}'
      ' · 请以站台信息为准',
    );
  }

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
    Widget tab(bool timed, String label) {
      final active = _byTime == timed;
      return Semantics(
        selected: active,
        button: true,
        child: InkWell(
          borderRadius: BorderRadius.circular(10),
          onTap: () {
            if (active) return;
            resetScroll();
            setState(() => _byTime = timed);
          },
          child: SizedBox(
            height: 44,
            child: Center(
              child: Stack(
                children: [
                  if (active)
                    Positioned(
                      bottom: 1,
                      left: 0,
                      right: 0,
                      child: Container(
                        height: 7,
                        decoration: BoxDecoration(
                          color: const Color(0xffbac8e4),
                          borderRadius: BorderRadius.circular(5),
                        ),
                      ),
                    ),
                  Text(
                    label,
                    style: TextStyle(
                      fontSize: active ? 17 : 15,
                      height: 1.3,
                      fontWeight: active ? FontWeight.w800 : FontWeight.w600,
                      color: active ? transitInk : transitMuted,
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      );
    }

    return Row(
      children: [
        Expanded(
          child: Align(
            alignment: Alignment.centerLeft,
            child: FittedBox(
              fit: BoxFit.scaleDown,
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  if (widget.assets.preview != null) ...[
                    tab(true, '按时间比较'),
                    const SizedBox(width: 17),
                  ],
                  tab(false, '少换乘'),
                ],
              ),
            ),
          ),
        ),
        const SizedBox(width: 6),
        if (_byTime && widget.assets.preview != null)
          Tooltip(
            message: '出行设置',
            child: TextButton(
              key: const Key('travel-settings'),
              onPressed: () => _configure(resetScroll),
              style: TextButton.styleFrom(
                foregroundColor: transitInk,
                backgroundColor: Colors.white,
                side: const BorderSide(color: mistBorder),
                padding: const EdgeInsets.symmetric(horizontal: 10),
                minimumSize: const Size(0, 36),
                tapTargetSize: MaterialTapTargetSize.shrinkWrap,
              ),
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  const Icon(Icons.schedule_rounded, size: 16),
                  const SizedBox(width: 5),
                  Text(
                    serviceClock(widget.settings.serviceMinute),
                    style: const TextStyle(
                      fontWeight: FontWeight.w700,
                      fontSize: 14,
                    ),
                  ),
                  const Icon(Icons.keyboard_arrow_down_rounded, size: 16),
                ],
              ),
            ),
          )
        else
          const Text(
            '静态线网',
            style: TextStyle(fontSize: 12, color: transitMuted),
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
                        color: mistBlue,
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

  Future<void> _openDetail(
    int index,
    VoidCallback showMap, {
    bool fromTimedSuggestion = false,
  }) async {
    if (_byTime && _selected != index) setState(() => _selected = index);
    final useTime = _byTime || fromTimedSuggestion;
    final map = await Navigator.of(context).push<bool>(
      MaterialPageRoute(
        builder: (_) => _JourneyDetail(
          option: useTime ? _options[index] : null,
          staticRoute: useTime ? null : _fewest,
          assets: widget.assets,
          origin: widget.origin.name,
          destination: widget.destination.name,
          onInfo: widget.onInfo,
        ),
      ),
    );
    if (mounted && map == true) {
      if (fromTimedSuggestion) {
        setState(() {
          _byTime = true;
          _selected = index;
        });
      }
      showMap();
    }
  }

  Widget _staticContent(VoidCallback showMap) {
    final route = _fewest;
    final scheduled = TimetableOption.fewestChanges(_options);
    if (route == null) {
      return const Padding(
        padding: EdgeInsets.all(20),
        child: Text('当前线网没有可用的少换乘路线。'),
      );
    }
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (widget.assets.preview == null) const MistNote('时刻数据不可用，已显示少换乘路线。'),
        if (scheduled != null &&
            (scheduled.transfers != route.transferCount ||
                scheduled.steps.any((s) => s.through))) ...[
          Material(
            color: mistIce,
            borderRadius: BorderRadius.circular(15),
            child: ListTile(
              key: const Key('timed-fewest'),
              onTap: () => _openDetail(
                _options.indexOf(scheduled),
                showMap,
                fromTimedSuggestion: true,
              ),
              leading: const Icon(Icons.schedule_rounded, color: mistBlue),
              title: Text(
                '当前时刻 · ${scheduled.transfers == 0 ? (scheduled.steps.any((s) => s.through) ? '跨线直达' : '直达') : '最少换乘 ${scheduled.transfers} 次'}',
                style: const TextStyle(
                  fontWeight: FontWeight.w700,
                  color: transitInk,
                  fontSize: 15,
                ),
              ),
              subtitle: Text(
                '试算 ${serviceClock(scheduled.endSeconds ~/ 60)} 到达 · 查看乘车详情',
              ),
              trailing: const Icon(
                Icons.chevron_right_rounded,
                color: mistBlue,
              ),
            ),
          ),
          const SizedBox(height: 12),
          const Text(
            '静态线网参考',
            style: TextStyle(color: transitMuted, fontSize: 13),
          ),
        ],
        const SizedBox(height: 9),
        _RouteSummary(
          route: route,
          assets: widget.assets,
          onDetail: () => _openDetail(0, showMap),
        ),
        const SizedBox(height: 10),
        const Text(
          '乘车与换乘步骤',
          style: TextStyle(fontSize: 15, fontWeight: FontWeight.w700),
        ),
        const SizedBox(height: 6),
        _RouteItinerary(route: route, assets: widget.assets),
        const SizedBox(height: 14),
        _MapButton(onPressed: showMap),
      ],
    );
  }

  Widget _timedContent(VoidCallback showMap) {
    final prefs = widget.settings;
    final first = _options.first.endSeconds;
    final least = TimetableOption.fewestChanges(_options);

    final order = [
      _selected,
      for (final i in Iterable<int>.generate(_options.length))
        if (i != _selected) i,
    ];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Row(
          children: [
            Expanded(
              child: Text(
                '${transitDays[prefs.day]} · ${prefs.bufferLabel}',
                style: const TextStyle(fontSize: 12, color: transitMuted),
              ),
            ),
            TextButton(
              onPressed: widget.onInfo,
              style: TextButton.styleFrom(
                foregroundColor: transitMuted,
                minimumSize: const Size(0, 35),
                padding: EdgeInsets.zero,
                tapTargetSize: MaterialTapTargetSize.shrinkWrap,
              ),
              child: const Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Text('离线试算', style: TextStyle(fontSize: 12)),
                  SizedBox(width: 4),
                  Icon(Icons.info_outline_rounded, size: 15),
                ],
              ),
            ),
          ],
        ),
        if (prefs.avoidDisputed || prefs.estimates)
          Padding(
            padding: const EdgeInsets.only(bottom: 8),
            child: Text(
              [
                if (prefs.avoidDisputed) '已避开争议上车',
                if (prefs.estimates) '分时换乘试算',
              ].join(' · '),
              style: const TextStyle(
                color: mistBlue,
                fontSize: 12,
                fontWeight: FontWeight.w600,
              ),
            ),
          ),
        for (final i in order) ...[
          _TripCard(
            key: Key('option-$i'),
            option: _options[i],
            assets: widget.assets,
            title: _title(_options[i]),
            selected: i == _selected,
            badge: _options[i].endSeconds == first
                ? (i == 0 ? '最快' : '并列最快')
                : identical(least, _options[i]) &&
                      least!.transfers < _options.first.transfers
                ? (least.transfers == 0 ? '直达' : '换乘最少')
                : null,
            onSelect: () {
              if (i == _selected) {
                _openDetail(i, showMap);
              } else {
                setState(() => _selected = i);
              }
            },
            onDetail: () => _openDetail(i, showMap),
          ),
          const SizedBox(height: 10),
        ],
        _evidenceNote(timed: true),
        const SizedBox(height: 4),
        const MistNote('离线试算，非实时到站。步行估值不含进出站。'),
      ],
    );
  }

  Widget _unavailable() {
    final reason = widget.assets.preview?.disputedBoundary(
      widget.origin,
      widget.settings.day,
      widget.settings.serviceMinute,
    );
    return Column(
      children: [
        Expanded(
          child: Stack(
            fit: StackFit.expand,
            children: [
              Opacity(
                opacity: .19,
                child: IgnorePointer(
                  child: ColorFiltered(
                    colorFilter: const ColorFilter.mode(
                      mistDeep,
                      BlendMode.modulate,
                    ),
                    child: MetroSchematicMap(
                      mapJson: widget.assets.mapJson,
                      highlighted: const [],
                      showControls: false,
                      lineIdsByMapName: widget.assets.mapLineIds,
                      boardableStationsByLineId: widget.assets.boardableNames,
                    ),
                  ),
                ),
              ),
              Container(
                decoration: const BoxDecoration(
                  gradient: RadialGradient(
                    radius: .82,
                    colors: [mistDeep, Color(0x902b3e5a), Colors.transparent],
                  ),
                ),
              ),
              FittedBox(
                fit: BoxFit.scaleDown,
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    const Icon(
                      Icons.nightlight_outlined,
                      size: 40,
                      color: mistIce,
                    ),
                    const SizedBox(height: 10),
                    Text(
                      serviceClock(widget.settings.serviceMinute),
                      style: const TextStyle(
                        color: mistIce,
                        fontSize: 58,
                        fontWeight: FontWeight.w700,
                        height: 1.2,
                        letterSpacing: -2,
                      ),
                    ),
                    const SizedBox(height: 8),
                    Text(
                      '${transitDays[widget.settings.day]} · 起点站台时间',
                      style: const TextStyle(color: Colors.white, fontSize: 14),
                    ),
                  ],
                ),
              ),
            ],
          ),
        ),
        ConstrainedBox(
          constraints: BoxConstraints(
            maxHeight: MediaQuery.sizeOf(context).height * .61,
          ),
          child: DecoratedBox(
            decoration: mistPanel,
            child: SingleChildScrollView(
              padding: const EdgeInsets.fromLTRB(22, 0, 22, 24),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  const SheetGrip(),
                  const Text(
                    '暂无可接续的班次',
                    style: TextStyle(
                      color: transitInk,
                      fontSize: 23,
                      fontWeight: FontWeight.w800,
                    ),
                  ),
                  const SizedBox(height: 10),
                  Text(
                    reason ?? '当前离线时刻表没有可接续的方案。可以提前出发，或查看少换乘路线。',
                    style: TextStyle(
                      color: reason == null
                          ? transitMuted
                          : const Color(0xff82500f),
                      height: 1.55,
                    ),
                  ),
                  const SizedBox(height: 18),
                  MistAction(
                    '调整出发时间',
                    key: const Key('travel-settings'),
                    icon: Icons.schedule_rounded,
                    onPressed: () => _configure(() {}),
                  ),
                  TextButton(
                    onPressed: () => setState(() => _byTime = false),
                    child: const Text('查看少换乘路线'),
                  ),
                  const MistNote('少换乘仅按静态线网规划，不代表此时有车。'),
                ],
              ),
            ),
          ),
        ),
      ],
    );
  }

  @override
  Widget build(BuildContext context) {
    final empty = _byTime && _options.isEmpty;
    final chosen = _byTime && !empty ? _options[_selected] : null;
    return Scaffold(
      backgroundColor: empty ? mistDeep : mistBackground,
      appBar: AppBar(
        backgroundColor: empty ? mistDeep : mistPaper,
        foregroundColor: empty ? Colors.white : transitInk,
        leading: BackButton(onPressed: widget.onBack),
        title: Text(
          _journeyTitle,
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
          style: TextStyle(
            fontWeight: FontWeight.w800,
            fontSize: 18,
            color: empty ? Colors.white : transitInk,
          ),
        ),
        actions: [
          IconButton(
            tooltip: '交换起终点',
            onPressed: widget.onSwap,
            style: IconButton.styleFrom(
              backgroundColor: empty ? Colors.white12 : const Color(0xffdfe8f6),
              foregroundColor: empty ? Colors.white : mistBlue,
            ),
            icon: const Icon(Icons.swap_horiz_rounded, size: 21),
          ),
          const SizedBox(width: 10),
        ],
      ),
      body: SafeArea(
        top: false,
        child: empty
            ? _unavailable()
            : ResultsSheet(
                map: _map(chosen),
                tabs: _modes,
                summary: _summary,
                keepSummary: _byTime && _options.length >= 3,
                staticRoute: !_byTime,
                content: _byTime ? _timedContent : _staticContent,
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
        color: selected ? mistBlue : const Color(0xFFFFFFFF),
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

class _TripCard extends StatelessWidget {
  const _TripCard({
    super.key,
    required this.option,
    required this.assets,
    required this.title,
    required this.selected,
    required this.onSelect,
    required this.onDetail,
    required this.badge,
  });
  final TimetableOption option;
  final _NetworkAssets assets;
  final String title;
  final bool selected;
  final String? badge;
  final VoidCallback onSelect, onDetail;

  @override
  Widget build(BuildContext context) {
    final rides = option.steps.where((s) => !s.isWalk).toList();
    final color = selected ? Colors.white : transitInk;
    final muted = selected ? const Color(0xffe1ebfa) : transitMuted;
    final minor = TextStyle(color: muted, fontSize: 12, height: 1.3);
    final changes = option.transfers == 0 ? '直达' : '换乘 ${option.transfers} 次';
    return Semantics(
      selected: selected,
      child: Material(
        color: Colors.white,
        clipBehavior: Clip.antiAlias,
        borderRadius: BorderRadius.circular(21),
        child: Ink(
          decoration: BoxDecoration(gradient: selected ? mistNight : null),
          child: InkWell(
            onTap: onSelect,
            child: Padding(
              padding: const EdgeInsets.fromLTRB(16, 10, 11, 4),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Row(
                    children: [
                      Text(
                        '${(option.elapsedSeconds / 60).ceil()}',
                        style: TextStyle(
                          color: color,
                          fontSize: 32,
                          letterSpacing: -1.4,
                          fontWeight: FontWeight.w800,
                          height: 1.15,
                        ),
                      ),
                      const SizedBox(width: 4),
                      Text(
                        '分钟',
                        style: TextStyle(
                          color: color,
                          fontSize: 14,
                          fontWeight: FontWeight.w600,
                        ),
                      ),
                      if (badge != null)
                        Container(
                          margin: const EdgeInsets.only(left: 8),
                          padding: const EdgeInsets.symmetric(
                            horizontal: 7,
                            vertical: 3,
                          ),
                          decoration: BoxDecoration(
                            color: mistIce,
                            borderRadius: BorderRadius.circular(7),
                          ),
                          child: Text(
                            badge!,
                            style: const TextStyle(
                              color: mistDeep,
                              fontSize: 11,
                              fontWeight: FontWeight.w800,
                            ),
                          ),
                        ),
                      const SizedBox(width: 5),
                      Expanded(
                        child: FittedBox(
                          fit: BoxFit.scaleDown,
                          alignment: Alignment.centerRight,
                          child: Text(
                            '${option.rideStops} 站  ·  $changes',
                            style: TextStyle(
                              color: color,
                              fontSize: 13,
                              fontWeight: FontWeight.w600,
                            ),
                          ),
                        ),
                      ),
                      const SizedBox(width: 4),
                    ],
                  ),
                  const SizedBox(height: 6),
                  LineStrip([
                    for (final s in rides)
                      (
                        name: assets.lineName(s.lineId),
                        color: assets.lineColor(s.lineId),
                      ),
                  ]),
                  const SizedBox(height: 7),
                  Row(
                    children: [
                      Expanded(
                        child: FittedBox(
                          fit: BoxFit.scaleDown,
                          alignment: Alignment.centerLeft,
                          child: Row(
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              if (rides.isNotEmpty) ...[
                                Text(
                                  '${serviceClock(rides.first.startSeconds ~/ 60)} 上车',
                                  style: minor,
                                ),
                                const SizedBox(width: 3),
                                Icon(
                                  Icons.arrow_forward_rounded,
                                  color: muted,
                                  size: 14,
                                ),
                                const SizedBox(width: 3),
                              ],
                              Text(
                                '试算 ${serviceClock(option.endSeconds ~/ 60)} 到达',
                                style: minor,
                              ),
                            ],
                          ),
                        ),
                      ),
                      if (option.walkSeconds > 0) ...[
                        const SizedBox(width: 4),
                        Icon(
                          Icons.directions_walk_rounded,
                          color: muted,
                          size: 16,
                        ),
                        Text(
                          '${option.hasAssumption ? '含假设' : '约'} ${_duration(option.walkSeconds)}',
                          style: minor,
                        ),
                      ],
                    ],
                  ),
                  if (option.usesPostedMinutes)
                    Padding(
                      padding: const EdgeInsets.only(top: 8),
                      child: Text(
                        option.noSlackAt.isEmpty
                            ? '${option.postedMinuteScope}按${option.posterPeriod}分钟试算'
                            : '${option.postedMinuteScope}按${option.posterPeriod}试算 · ${option.noSlackAt.join('、')}换乘无余量，建议提前出发',
                        style: minor,
                      ),
                    ),
                  if (option.usesDirectionalTrial)
                    Padding(
                      padding: const EdgeInsets.only(top: 8),
                      child: Text(_walkTrialMessage(option), style: minor),
                    ),
                  if (option.usesTransferEstimate)
                    Padding(
                      padding: const EdgeInsets.only(top: 8),
                      child: Text('含开源换乘估值，请结合站内通行情况预留时间', style: minor),
                    ),
                  if (option.usesInferredLoop)
                    Padding(
                      padding: const EdgeInsets.only(top: 8),
                      child: Text('环线接续为推定，请核对终点', style: minor),
                    ),
                  for (final warning in option.boardingWarnings)
                    Padding(
                      padding: const EdgeInsets.only(top: 8),
                      child: Text(
                        warning,
                        style: TextStyle(
                          color: selected
                              ? const Color(0xffffe5ae)
                              : const Color(0xff805000),
                          fontWeight: FontWeight.w600,
                          height: 1.4,
                        ),
                      ),
                    ),
                  Row(
                    children: [
                      Expanded(
                        child: Text(
                          title,
                          style: TextStyle(
                            color: color,
                            fontWeight: FontWeight.w700,
                            fontSize: 13,
                          ),
                          maxLines: 2,
                          overflow: TextOverflow.ellipsis,
                        ),
                      ),
                      TextButton(
                        style: TextButton.styleFrom(
                          padding: EdgeInsets.zero,
                          minimumSize: const Size(70, 40),
                          tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                          foregroundColor: selected ? mistIce : mistBlue,
                        ),
                        onPressed: onDetail,
                        child: const Row(
                          children: [
                            Text(
                              '路线详情',
                              style: TextStyle(
                                fontSize: 13,
                                fontWeight: FontWeight.w700,
                              ),
                            ),
                            Icon(Icons.chevron_right_rounded, size: 16),
                          ],
                        ),
                      ),
                    ],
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
