part of 'main.dart';

class _NetworkHome extends StatefulWidget {
  const _NetworkHome({required this.assets});

  final _NetworkAssets assets;

  @override
  State<_NetworkHome> createState() => _NetworkHomeState();
}

class _NetworkHomeState extends State<_NetworkHome> {
  CandidateStationGroup? _origin;
  CandidateStationGroup? _destination;
  bool _showResults = false;
  _TravelSettings _settings = const _TravelSettings();

  bool get _ready =>
      _origin != null && _destination != null && _origin != _destination;
  String? _status;
  bool _expanded = false;

  Future<void> _chooseStation({required bool origin}) async {
    final station = await showModalBottomSheet<CandidateStationGroup>(
      context: context,
      isScrollControlled: true,
      useSafeArea: true,
      showDragHandle: true,
      backgroundColor: _surface,
      builder: (context) => _StationPicker(
        title: origin ? '选择起点' : '选择终点',
        assets: widget.assets,
      ),
    );
    if (!mounted || station == null) return;
    _setStation(station, origin);
  }

  Future<void> _inspect(MetroMapSelection pick, {int day = 1}) async {
    final result = await showModalBottomSheet<_StationChoice>(
      context: context,
      isScrollControlled: true,
      useSafeArea: true,
      showDragHandle: true,
      builder: (_) =>
          _StationDetails(assets: widget.assets, pick: pick, initialDay: day),
    );
    if (!mounted || result == null) return;
    _setStation(result.station, result.origin);
  }

  void _setStation(CandidateStationGroup station, bool origin) {
    setState(() {
      _expanded = false;
      if (origin) {
        _origin = station;
      } else {
        _destination = station;
      }
      _updateSelection();
    });
  }

  void _swapStations() {
    setState(() {
      final origin = _origin;
      _origin = _destination;
      _destination = origin;
      _updateSelection();
    });
  }

  void _updateSelection() {
    _showResults = _ready;
    _status = _origin != null && _origin == _destination
        ? '起点和终点相同，请重新选择'
        : null;
  }

  void _backToMap() => setState(() => _showResults = false);

  void _showDataInfo() {
    final asOf = widget.assets.network.asOf;
    showDialog<void>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('离线内测数据'),
        content: Text(
          '线路与路线数据随应用存储在本机。'
          '${asOf == null ? '' : '\n数据基准日期 $asOf。'}'
          '\n默认按表列时间比较，含候车与换乘估值，非实时到站。少换乘按换乘次数优先排序。票价和无障碍信息仍待核验。',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context),
            child: const Text('知道了'),
          ),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final assets = widget.assets;
    if (_showResults && _ready) {
      return PopScope(
        canPop: false,
        onPopInvokedWithResult: (popped, _) {
          if (!popped) _backToMap();
        },
        child: _RouteResults(
          key: ValueKey((_origin!, _destination!)),
          assets: assets,
          origin: _origin!,
          destination: _destination!,
          settings: _settings,
          onSettings: (value) => setState(() => _settings = value),
          onBack: _backToMap,
          onSwap: _swapStations,
          onStationTap: (hit) => _inspect(hit, day: _settings.day),
        ),
      );
    }
    final highlights = [
      for (final g in [_origin, _destination])
        if (g != null)
          for (final station in g.stations)
            MetroMapSelection(
              lineId: station.lineId,
              stationName: station.name,
            ),
    ];

    return Scaffold(
      backgroundColor: _surface,
      body: SafeArea(
        child: LayoutBuilder(
          builder: (context, box) {
            final wide = box.maxWidth > box.maxHeight && box.maxWidth > 560;
            final planner = Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                Row(
                  children: [
                    const SizedBox(width: 8),
                    const Icon(
                      Icons.directions_subway_filled_rounded,
                      color: _accent,
                      size: 22,
                    ),
                    const SizedBox(width: 6),
                    const Text(
                      'MetroMind',
                      style: TextStyle(
                        color: _ink,
                        fontSize: 18,
                        fontWeight: FontWeight.w800,
                      ),
                    ),
                    const SizedBox(width: 10),
                    const Expanded(
                      child: Text(
                        '北京地铁  ·  离线',
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                      ),
                    ),
                    IconButton(
                      tooltip: '数据说明',
                      onPressed: _showDataInfo,
                      icon: const Icon(
                        Icons.info_outline_rounded,
                        color: _muted,
                        size: 21,
                      ),
                    ),
                  ],
                ),
                Container(
                  padding: const EdgeInsets.symmetric(
                    horizontal: 6,
                    vertical: 2,
                  ),
                  decoration: BoxDecoration(
                    color: const Color(0xFFF4F6F9),
                    borderRadius: BorderRadius.circular(17),
                  ),
                  child: Row(
                    children: [
                      Expanded(
                        child: Column(
                          children: [
                            _StationSelector(
                              selectorKey: 'origin-selector',
                              label: '出发',
                              station: _origin,
                              lineName: _origin == null
                                  ? null
                                  : assets.lineNamesFor(_origin!),
                              onPressed: () => _chooseStation(origin: true),
                            ),
                            const Divider(
                              height: 1,
                              indent: 35,
                              color: _border,
                            ),
                            _StationSelector(
                              selectorKey: 'destination-selector',
                              label: '到达',
                              station: _destination,
                              lineName: _destination == null
                                  ? null
                                  : assets.lineNamesFor(_destination!),
                              onPressed: () => _chooseStation(origin: false),
                            ),
                          ],
                        ),
                      ),
                      IconButton.filledTonal(
                        tooltip: '交换起终点',
                        onPressed: _origin == null && _destination == null
                            ? null
                            : _swapStations,
                        style: IconButton.styleFrom(
                          backgroundColor: _surface,
                          foregroundColor: _ink,
                        ),
                        icon: const Icon(Icons.swap_vert_rounded),
                      ),
                    ],
                  ),
                ),
                if (_status != null)
                  Text(_status!, style: const TextStyle(color: _accent)),
                const SizedBox(height: 12),
              ],
            );
            final actions = Padding(
              padding: const EdgeInsets.symmetric(vertical: 10),
              child: Row(
                children: [
                  IconButton(
                    tooltip: '重置路线选择',
                    icon: const Icon(Icons.refresh_rounded),
                    onPressed: () {
                      setState(() {
                        _origin = null;
                        _destination = null;
                        _showResults = false;
                        _status = null;
                      });
                    },
                  ),
                  const SizedBox(width: 6),
                  Expanded(
                    child: FilledButton.icon(
                      key: const Key('plan-route'),
                      onPressed: _ready
                          ? () => setState(() => _showResults = true)
                          : () => _chooseStation(origin: _origin == null),
                      icon: Icon(
                        _ready ? Icons.route_rounded : Icons.search_rounded,
                      ),
                      label: Text(
                        _ready
                            ? '查看路线'
                            : _origin == null
                            ? '选择出发站'
                            : '选择到达站',
                        style: const TextStyle(
                          fontWeight: FontWeight.w700,
                          fontSize: 16,
                        ),
                      ),
                      style: FilledButton.styleFrom(
                        minimumSize: const Size(0, 50),
                      ),
                    ),
                  ),
                ],
              ),
            );
            final map = Stack(
              fit: StackFit.expand,
              children: [
                MetroSchematicMap(
                  key: const Key('metro-fullscreen-map'),
                  onStationTap: (hit) => _inspect(hit, day: _settings.day),
                  mapJson: assets.mapJson,
                  highlighted: highlights,
                  lineIdsByMapName: assets.mapLineIds,
                  boardableStationsByLineId: assets.boardableNames,
                  startName: _origin?.name,
                  endName: _destination?.name,
                ),
                Positioned(
                  left: 12,
                  bottom: 12,
                  child: Material(
                    elevation: 2,
                    color: _surface,
                    shadowColor: const Color(0x33172437),
                    borderRadius: BorderRadius.circular(14),
                    child: IconButton(
                      tooltip: _expanded ? '显示路线面板' : '全屏看图',
                      onPressed: () => setState(() => _expanded = !_expanded),
                      icon: Icon(
                        _expanded ? Icons.fullscreen_exit : Icons.fullscreen,
                      ),
                    ),
                  ),
                ),
              ],
            );
            const inset = EdgeInsets.symmetric(horizontal: 16);
            if (wide) {
              return Row(
                children: [
                  if (!_expanded)
                    SizedBox(
                      width: 320,
                      child: SingleChildScrollView(
                        padding: inset,
                        child: Column(children: [planner, actions]),
                      ),
                    ),
                  Expanded(child: map),
                ],
              );
            }
            return Column(
              children: [
                if (!_expanded)
                  ConstrainedBox(
                    constraints: BoxConstraints(
                      maxHeight: box.maxHeight * 0.42,
                    ),
                    child: SingleChildScrollView(
                      padding: inset,
                      child: planner,
                    ),
                  ),
                Expanded(child: map),
                if (!_expanded) Padding(padding: inset, child: actions),
              ],
            );
          },
        ),
      ),
    );
  }
}

class _Panel extends StatelessWidget {
  const _Panel({required this.child});

  final Widget child;

  @override
  Widget build(BuildContext context) {
    return DecoratedBox(
      decoration: BoxDecoration(
        color: _surface,
        border: Border.all(color: _border),
        borderRadius: BorderRadius.circular(22),
        boxShadow: const [
          BoxShadow(
            color: Color(0x0A172437),
            blurRadius: 24,
            offset: Offset(0, 8),
          ),
        ],
      ),
      child: Padding(padding: const EdgeInsets.all(14), child: child),
    );
  }
}
