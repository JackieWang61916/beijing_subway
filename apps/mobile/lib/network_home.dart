part of 'main.dart';

class _NetworkHome extends StatefulWidget {
  const _NetworkHome({
    required this.assets,
    required this.onPackageChanged,
    this.realtimeEnabled = true,
  });

  final _NetworkAssets assets;
  final VoidCallback onPackageChanged;
  final bool realtimeEnabled;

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
  _LocalUserData? _userData;

  @override
  void initState() {
    super.initState();
    _loadUserData();
  }

  Future<void> _loadUserData() async {
    final data = await _LocalUserData.load();
    if (mounted) setState(() => _userData = data);
  }

  Future<void> _chooseStation({required bool origin}) async {
    final station = await Navigator.push<CandidateStationGroup>(
      context,
      MaterialPageRoute(
        builder: (_) => _StationPicker(
          title: origin ? '选择起点' : '选择终点',
          assets: widget.assets,
          other: origin ? _destination : _origin,
          origin: origin,
          onMap: () => setState(() => _expanded = true),
        ),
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
      showDragHandle: false,
      backgroundColor: Colors.transparent,
      builder: (_) => _StationDetails(
        assets: widget.assets,
        pick: pick,
        initialDay: day,
        isFavorite: (group) => _userData?.isFavorite(group) ?? false,
        onToggleFavorite: (group) async {
          final data = _userData;
          if (data == null) return;
          await data.toggleFavorite(group);
          if (mounted) setState(() {});
        },
      ),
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
    if (_ready) _recordRecentRoute();
  }

  Future<void> _recordRecentRoute() async {
    final data = _userData;
    final origin = _origin;
    final destination = _destination;
    if (data == null || origin == null || destination == null) return;
    await data.addRecentRoute(origin, destination);
    if (mounted) setState(() {});
  }

  CandidateStationGroup? _resolveStation(List<String> ids) {
    final wanted = ids.toSet();
    for (final groups in widget.assets.stationGroups.values) {
      for (final group in groups) {
        if (group.stationIds.toSet().containsAll(wanted) &&
            wanted.containsAll(group.stationIds)) {
          return group;
        }
      }
    }
    return null;
  }

  Future<void> _showProfile() async {
    final data = _userData;
    if (data == null) return;
    await showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      useSafeArea: true,
      showDragHandle: false,
      backgroundColor: Colors.transparent,
      builder: (_) => _ProfileSheet(
        assets: widget.assets,
        data: data,
        onUseStation: (group, origin) {
          Navigator.of(context).pop();
          _setStation(group, origin);
        },
        onUseRoute: (route) {
          final origin = _resolveStation(route.originIds);
          final destination = _resolveStation(route.destinationIds);
          if (origin == null || destination == null) return;
          Navigator.of(context).pop();
          setState(() {
            _origin = origin;
            _destination = destination;
            _updateSelection();
          });
        },
        onClearHistory: () async {
          await data.clearHistory();
          if (mounted) setState(() {});
        },
      ),
    );
    if (mounted) setState(() {});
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
        scrollable: true,
        content: Text(
          '线网和候选时刻表随应用保存在本机。'
          '${asOf == null ? "" : "\n数据基准日期 $asOf。"}'
          '\n\n按时间比较包含候车和换乘步行估值，非实时到站。少换乘优先比较换乘次数。节假日和短交路请核对车站公告。票价和无障碍信息待核验。'
          '\n\n资料来自北京地铁、京港地铁、北京市交通委员会及 Beijing-Subway-Tools。',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(context).push<void>(
              MaterialPageRoute(builder: (_) => const _DataCredits()),
            ),
            child: const Text('数据来源与许可'),
          ),
          TextButton(
            onPressed: () => Navigator.of(context).push<void>(
              MaterialPageRoute(
                builder: (_) => _DataPackageScreen(
                  assets: widget.assets,
                  onPackageChanged: widget.onPackageChanged,
                  realtimeEnabled: widget.realtimeEnabled,
                ),
              ),
            ),
            child: const Text('数据包管理'),
          ),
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
          onInfo: _showDataInfo,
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
      backgroundColor: mistPaper,
      body: SafeArea(
        bottom: false,
        child: LayoutBuilder(
          builder: (context, box) {
            final wide = box.maxWidth > box.maxHeight && box.maxWidth > 560;
            final bottom = math.max(26.0, MediaQuery.paddingOf(context).bottom);
            final brand = SizedBox(
              height: 61,
              child: Padding(
                padding: const EdgeInsets.fromLTRB(18, 2, 8, 10),
                child: Row(
                  children: [
                    const MetroMark(),
                    const SizedBox(width: 9),
                    Expanded(
                      child: FittedBox(
                        fit: BoxFit.scaleDown,
                        alignment: Alignment.centerLeft,
                        child: Row(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            const Text(
                              'MetroMind',
                              style: TextStyle(
                                fontSize: 21,
                                color: transitInk,
                                fontWeight: FontWeight.w800,
                                letterSpacing: -.8,
                              ),
                            ),
                            const SizedBox(width: 9),
                            Container(color: mistBorder, width: 1, height: 17),
                            const SizedBox(width: 9),
                            const Text(
                              '北京地铁',
                              style: TextStyle(
                                fontSize: 13,
                                color: transitMuted,
                                fontWeight: FontWeight.w600,
                              ),
                            ),
                          ],
                        ),
                      ),
                    ),
                    Tooltip(
                      message: '数据说明',
                      child: TextButton(
                        onPressed: _showDataInfo,
                        style: TextButton.styleFrom(
                          foregroundColor: transitMuted,
                          padding: const EdgeInsets.symmetric(horizontal: 9),
                          minimumSize: const Size(0, 44),
                        ),
                        child: const Row(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            Icon(Icons.circle, size: 7, color: originColor),
                            SizedBox(width: 4),
                            Text('离线', style: TextStyle(fontSize: 12)),
                            SizedBox(width: 4),
                            Icon(Icons.info_outline_rounded, size: 17),
                          ],
                        ),
                      ),
                    ),
                    Tooltip(
                      message: '收藏与历史',
                      child: IconButton(
                        onPressed: _showProfile,
                        icon: Icon(
                          Icons.bookmark_outline_rounded,
                          color: transitMuted,
                          size: 19,
                        ),
                        padding: const EdgeInsets.symmetric(horizontal: 7),
                        constraints: const BoxConstraints(minWidth: 38),
                      ),
                    ),
                  ],
                ),
              ),
            );
            final planner = DecoratedBox(
              key: const Key('home-planner'),
              decoration: mistPanel,
              child: Padding(
                padding: EdgeInsets.fromLTRB(18, 0, 18, bottom),
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    GestureDetector(
                      behavior: HitTestBehavior.opaque,
                      onVerticalDragEnd: (e) {
                        if ((e.primaryVelocity ?? 0) > 50) {
                          setState(() => _expanded = true);
                        }
                      },
                      child: SizedBox(
                        height: 53,
                        child: Stack(
                          children: [
                            Align(
                              alignment: Alignment.topCenter,
                              child: Container(
                                width: 39,
                                height: 4.5,
                                margin: const EdgeInsets.only(top: 7),
                                decoration: BoxDecoration(
                                  color: const Color(0xff9dacc1),
                                  borderRadius: BorderRadius.circular(8),
                                ),
                              ),
                            ),
                            const Positioned(
                              left: 0,
                              top: 16,
                              right: 68,
                              bottom: 4,
                              child: Align(
                                alignment: Alignment.centerLeft,
                                child: FittedBox(
                                  fit: BoxFit.scaleDown,
                                  child: Text(
                                    '去哪一站？',
                                    style: TextStyle(
                                      fontSize: 22,
                                      color: transitInk,
                                      height: 1.25,
                                      fontWeight: FontWeight.w800,
                                      letterSpacing: -.6,
                                    ),
                                  ),
                                ),
                              ),
                            ),
                            Positioned(
                              right: 0,
                              bottom: 0,
                              child: Tooltip(
                                message: '重置路线选择',
                                child: TextButton.icon(
                                  style: TextButton.styleFrom(
                                    minimumSize: const Size(52, 44),
                                    padding: EdgeInsets.zero,
                                    tapTargetSize:
                                        MaterialTapTargetSize.shrinkWrap,
                                  ),
                                  onPressed: () => setState(() {
                                    _origin = null;
                                    _destination = null;
                                    _showResults = false;
                                    _status = null;
                                  }),
                                  icon: const Icon(
                                    Icons.refresh_rounded,
                                    size: 17,
                                  ),
                                  label: const Text(
                                    '重置',
                                    style: TextStyle(fontSize: 13),
                                  ),
                                ),
                              ),
                            ),
                          ],
                        ),
                      ),
                    ),
                    Container(
                      height: 60,
                      decoration: BoxDecoration(
                        color: Colors.white.withValues(alpha: .92),
                        borderRadius: BorderRadius.circular(18),
                        boxShadow: const [
                          BoxShadow(
                            color: Color(0x0a263e65),
                            offset: Offset(0, 4),
                            blurRadius: 9,
                          ),
                        ],
                      ),
                      child: Row(
                        children: [
                          Expanded(
                            child: _StationSelector(
                              origin: true,
                              station: _origin,
                              onPressed: () => _chooseStation(origin: true),
                            ),
                          ),
                          SizedBox.square(
                            dimension: 44,
                            child: IconButton(
                              tooltip: '交换起终点',
                              icon: const Icon(
                                Icons.swap_horiz_rounded,
                                size: 22,
                              ),
                              style: IconButton.styleFrom(
                                backgroundColor: mistSoft,
                                foregroundColor: mistBlue,
                                disabledBackgroundColor: mistSoft,
                                disabledForegroundColor: mistBlue,
                              ),
                              onPressed: _origin == null && _destination == null
                                  ? null
                                  : _swapStations,
                            ),
                          ),
                          Expanded(
                            child: _StationSelector(
                              origin: false,
                              station: _destination,
                              onPressed: () => _chooseStation(origin: false),
                            ),
                          ),
                        ],
                      ),
                    ),
                    if (_status != null)
                      Padding(
                        padding: const EdgeInsets.only(top: 6),
                        child: Text(
                          _status!,
                          style: const TextStyle(
                            color: Color(0xffa33428),
                            fontSize: 13,
                          ),
                        ),
                      ),
                    const SizedBox(height: 9),
                    MistAction(
                      _ready
                          ? '查看路线'
                          : _origin == null
                          ? '选择出发站'
                          : '选择到达站',
                      key: const Key('plan-route'),
                      height: 50,
                      onPressed: _ready
                          ? () => setState(() => _showResults = true)
                          : () => _chooseStation(origin: _origin == null),
                    ),
                  ],
                ),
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
                  initialZoom: _expanded ? 3.3 : 5.1,
                ),
                Positioned(
                  left: 14,
                  bottom: 14,
                  child: Material(
                    color: Colors.white,
                    shape: const CircleBorder(),
                    elevation: 3,
                    shadowColor: const Color(0x55193650),
                    child: IconButton(
                      tooltip: _expanded ? '显示路线面板' : '全屏看图',
                      onPressed: () => setState(() => _expanded = !_expanded),
                      icon: Icon(
                        _expanded
                            ? Icons.fullscreen_exit
                            : Icons.fullscreen_rounded,
                        color: _ink,
                        size: 22,
                      ),
                    ),
                  ),
                ),
              ],
            );
            if (_expanded) return SafeArea(top: false, child: map);
            if (wide) {
              return Row(
                children: [
                  SizedBox(
                    width: math.min(340, box.maxWidth * .49),
                    child: SingleChildScrollView(
                      child: Column(children: [brand, planner]),
                    ),
                  ),
                  Expanded(child: SafeArea(top: false, child: map)),
                ],
              );
            }
            return Column(
              children: [
                brand,
                Expanded(child: map),
                ConstrainedBox(
                  constraints: BoxConstraints(
                    maxHeight: math.max(0, box.maxHeight - 136),
                  ),
                  child: SingleChildScrollView(child: planner),
                ),
              ],
            );
          },
        ),
      ),
    );
  }
}

class _DataCredits extends StatelessWidget {
  const _DataCredits();
  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('数据来源与许可')),
    body: SafeArea(
      child: FutureBuilder<String>(
        future: rootBundle.loadString('assets/credits.txt'),
        builder: (context, snapshot) {
          if (snapshot.hasError) return const Center(child: Text('暂时无法读取说明文件'));
          if (!snapshot.hasData) return const SizedBox.shrink();
          return SingleChildScrollView(
            padding: const EdgeInsets.all(20),
            child: SelectableText(
              snapshot.data!,
              style: const TextStyle(
                fontSize: 14,
                height: 1.6,
                color: transitInk,
              ),
            ),
          );
        },
      ),
    ),
  );
}

class _DataPackageScreen extends StatefulWidget {
  const _DataPackageScreen({
    required this.assets,
    required this.onPackageChanged,
    required this.realtimeEnabled,
  });
  final _NetworkAssets assets;
  final VoidCallback onPackageChanged;
  final bool realtimeEnabled;

  @override
  State<_DataPackageScreen> createState() => _DataPackageScreenState();
}

class _DataPackageScreenState extends State<_DataPackageScreen> {
  String? _verification;
  String? _externalStatus;
  String? _realtimeError;
  ReleaseManifest? _externalManifest;
  RealtimeSnapshot? _realtimeSnapshot;
  bool _refreshingRealtime = false;
  bool _checking = false;

  @override
  void initState() {
    super.initState();
    if (widget.realtimeEnabled) _refreshRealtime();
  }

  Map<String, dynamic> get manifest => widget.assets.packageManifest;

  Future<void> _refreshRealtime() async {
    if (!widget.realtimeEnabled) return;
    setState(() {
      _refreshingRealtime = true;
      _realtimeError = null;
    });
    try {
      final documents = await getApplicationDocumentsDirectory();
      final repository = OfficialRealtimeRepository(
        cacheFile: File('${documents.path}/metromind_realtime_snapshot.json'),
      );
      final snapshot = await repository.getSnapshot(now: DateTime.now());
      if (mounted) setState(() => _realtimeSnapshot = snapshot);
    } catch (error) {
      if (mounted) setState(() => _realtimeError = '实时数据刷新失败：$error');
    } finally {
      if (mounted) setState(() => _refreshingRealtime = false);
    }
  }

  Future<Directory> _activePackageDirectory() async {
    final documents = await getApplicationDocumentsDirectory();
    return Directory('${documents.path}/metromind_active_package');
  }

  Future<void> _importExternalPackage() async {
    setState(() => _externalStatus = '正在校验并安装…');
    try {
      final selected = await const MethodChannel('metromind/package_import')
          .invokeMethod<String>('pickPackageDirectory');
      if (selected == null || selected.isEmpty) {
        if (mounted) setState(() => _externalStatus = null);
        return;
      }
      final installed = await const ReleaseInstaller().install(
        incomingDirectory: Directory(selected),
        activeDirectory: await _activePackageDirectory(),
      );
      if (mounted) {
        setState(() {
          _externalManifest = installed.manifest;
          _externalStatus = '外部数据包已安装并校验通过';
        });
        widget.onPackageChanged();
      }
    } catch (error) {
      if (mounted) setState(() => _externalStatus = '导入失败：$error');
    }
  }

  Future<void> _rollbackExternalPackage() async {
    setState(() => _externalStatus = '正在回滚…');
    try {
      final restored = await const ReleaseInstaller().rollback(
        activeDirectory: await _activePackageDirectory(),
      );
      if (mounted) {
        setState(() {
          _externalManifest = restored.manifest;
          _externalStatus = '已回滚到 ${restored.manifest.version}';
        });
        widget.onPackageChanged();
      }
    } catch (error) {
      if (mounted) setState(() => _externalStatus = '回滚失败：$error');
    }
  }

  Future<void> _verifyBuiltInPackage() async {
    setState(() {
      _checking = true;
      _verification = null;
    });
    try {
      final files = manifest['files'];
      if (files is! Map) throw const FormatException('清单缺少 files');
      for (final entry in files.entries) {
        final name = entry.key;
        final metadata = entry.value;
        if (name is! String || metadata is! Map) {
          throw const FormatException('清单文件项无效');
        }
        final data = await rootBundle.load('assets/$name');
        final bytes = data.buffer.asUint8List(
          data.offsetInBytes,
          data.lengthInBytes,
        );
        final digest = sha256.convert(bytes).toString();
        if (digest != metadata['sha256']) {
          throw FormatException('文件校验失败: $name');
        }
        if (bytes.length != metadata['sizeBytes']) {
          throw FormatException('文件大小不匹配: $name');
        }
      }
      if (mounted) setState(() => _verification = '内置数据包校验通过');
    } catch (error) {
      if (mounted) setState(() => _verification = '校验失败：$error');
    } finally {
      if (mounted) setState(() => _checking = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final files = (manifest['files'] as Map?)?.cast<String, dynamic>() ?? {};
    return Scaffold(
      appBar: AppBar(title: const Text('数据包管理')),
      body: ListView(
        padding: const EdgeInsets.all(18),
        children: [
          Card(
            child: Padding(
              padding: const EdgeInsets.all(17),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Text(
                    '当前内置数据包',
                    style: TextStyle(fontSize: 18, fontWeight: FontWeight.w800),
                  ),
                  const SizedBox(height: 12),
                  _DataPackageRow(
                    '版本',
                    '${manifest['packageVersion'] ?? '未知'}',
                  ),
                  _DataPackageRow(
                    'Schema',
                    '${manifest['schemaVersion'] ?? '未知'}',
                  ),
                  _DataPackageRow('审计状态', '${manifest['auditStatus'] ?? '未知'}'),
                  _DataPackageRow(
                    '生产资格',
                    manifest['productionPromotionAllowed'] == true
                        ? '允许'
                        : '暂不允许',
                  ),
                ],
              ),
            ),
          ),
          const SizedBox(height: 12),
          RealtimeStatusCard(
            snapshot: _realtimeSnapshot,
            refreshing: _refreshingRealtime,
            onRefresh: widget.realtimeEnabled ? _refreshRealtime : null,
          ),
          if (_realtimeError != null) ...[
            const SizedBox(height: 8),
            Text(
              _realtimeError!,
              style: const TextStyle(color: Color(0xffa33428), fontSize: 12),
            ),
          ],
          const SizedBox(height: 12),
          Card(
            child: Padding(
              padding: const EdgeInsets.all(17),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Text(
                    '文件校验',
                    style: TextStyle(fontSize: 18, fontWeight: FontWeight.w800),
                  ),
                  const SizedBox(height: 8),
                  for (final entry in files.entries)
                    _DataPackageRow(
                      entry.key,
                      '${entry.value['sizeBytes']} bytes',
                    ),
                  const SizedBox(height: 12),
                  MistAction(
                    _checking ? '正在校验…' : '校验内置数据包',
                    icon: Icons.verified_outlined,
                    onPressed: () {
                      if (!_checking) _verifyBuiltInPackage();
                    },
                  ),
                  if (_verification != null) ...[
                    const SizedBox(height: 10),
                    Text(
                      _verification!,
                      style: TextStyle(
                        color: _verification == '内置数据包校验通过'
                            ? const Color(0xff008c74)
                            : const Color(0xffa33428),
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                  ],
                ],
              ),
            ),
          ),
          const SizedBox(height: 12),
          Card(
            child: Padding(
              padding: const EdgeInsets.all(17),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Text(
                    '版本回滚',
                    style: TextStyle(fontSize: 18, fontWeight: FontWeight.w800),
                  ),
                  const SizedBox(height: 8),
                  const Text(
                    '外部数据包会先校验 manifest、文件大小和 SHA-256，再安装到应用文档目录。当前内置 JSON 路由仍使用构建时资产。',
                  ),
                  const SizedBox(height: 12),
                  Wrap(
                    spacing: 8,
                    runSpacing: 8,
                    children: [
                      FilledButton.icon(
                        onPressed: _importExternalPackage,
                        icon: const Icon(Icons.folder_open_rounded),
                        label: const Text('从目录导入'),
                      ),
                      OutlinedButton.icon(
                        onPressed: _rollbackExternalPackage,
                        icon: const Icon(Icons.restore_rounded),
                        label: const Text('回滚上一版本'),
                      ),
                    ],
                  ),
                  if (_externalManifest != null) ...[
                    const SizedBox(height: 10),
                    _DataPackageRow('外部活动版本', _externalManifest!.version),
                  ],
                  if (_externalStatus != null) ...[
                    const SizedBox(height: 10),
                    Text(
                      _externalStatus!,
                      style: const TextStyle(
                        color: transitInk,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                  ],
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class _DataPackageRow extends StatelessWidget {
  const _DataPackageRow(this.label, this.value);
  final String label, value;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.symmetric(vertical: 4),
    child: Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        SizedBox(
          width: 90,
          child: Text(label, style: const TextStyle(color: transitMuted)),
        ),
        Expanded(
          child: Text(
            value,
            style: const TextStyle(
              color: transitInk,
              fontWeight: FontWeight.w600,
            ),
          ),
        ),
      ],
    ),
  );
}

class _ProfileSheet extends StatelessWidget {
  const _ProfileSheet({
    required this.assets,
    required this.data,
    required this.onUseStation,
    required this.onUseRoute,
    required this.onClearHistory,
  });

  final _NetworkAssets assets;
  final _LocalUserData data;
  final void Function(CandidateStationGroup group, bool origin) onUseStation;
  final void Function(_LocalRouteHistory route) onUseRoute;
  final Future<void> Function() onClearHistory;

  CandidateStationGroup? _group(String key) {
    final ids = key.split('|').toSet();
    for (final groups in assets.stationGroups.values) {
      for (final group in groups) {
        if (group.stationIds.toSet().length == ids.length &&
            group.stationIds.toSet().containsAll(ids)) {
          return group;
        }
      }
    }
    return null;
  }

  @override
  Widget build(BuildContext context) {
    final inset = math.max(24.0, MediaQuery.paddingOf(context).bottom);
    return Material(
      color: mistPaper,
      borderRadius: const BorderRadius.vertical(top: Radius.circular(28)),
      clipBehavior: Clip.antiAlias,
      child: Padding(
        padding: EdgeInsets.fromLTRB(18, 0, 18, inset),
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxHeight: 620),
          child: SingleChildScrollView(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                const SheetGrip(),
                Row(
                  children: [
                    const Expanded(
                      child: Text(
                        '收藏与历史',
                        style: TextStyle(
                          color: transitInk,
                          fontSize: 23,
                          fontWeight: FontWeight.w800,
                        ),
                      ),
                    ),
                    Text(
                      '仅保存在本机',
                      style: const TextStyle(color: transitMuted, fontSize: 12),
                    ),
                  ],
                ),
                const SizedBox(height: 16),
                const Text(
                  '收藏站点',
                  style: TextStyle(
                    color: transitInk,
                    fontWeight: FontWeight.w800,
                    fontSize: 16,
                  ),
                ),
                const SizedBox(height: 8),
                if (data.favoriteStationKeys.isEmpty)
                  const _ProfileEmpty(text: '在站点详情里点书签，可快速保存常用站点。')
                else
                  for (final key in data.favoriteStationKeys)
                    if (_group(key) != null)
                      Card(
                        margin: const EdgeInsets.only(bottom: 8),
                        child: ListTile(
                          leading: const Icon(
                            Icons.bookmark_rounded,
                            color: mistBlue,
                          ),
                          title: Text(_group(key)!.name),
                          subtitle: Text(assets.lineNamesFor(_group(key)!)),
                          trailing: Wrap(
                            spacing: 2,
                            children: [
                              IconButton(
                                tooltip: '设为起点',
                                onPressed: () =>
                                    onUseStation(_group(key)!, true),
                                icon: const Icon(
                                  Icons.radio_button_checked_rounded,
                                ),
                              ),
                              IconButton(
                                tooltip: '设为终点',
                                onPressed: () =>
                                    onUseStation(_group(key)!, false),
                                icon: const Icon(Icons.location_on_outlined),
                              ),
                            ],
                          ),
                        ),
                      ),
                const SizedBox(height: 10),
                Row(
                  children: [
                    const Expanded(
                      child: Text(
                        '最近路线',
                        style: TextStyle(
                          color: transitInk,
                          fontWeight: FontWeight.w800,
                          fontSize: 16,
                        ),
                      ),
                    ),
                    if (data.recentRoutes.isNotEmpty)
                      TextButton(
                        onPressed: onClearHistory,
                        child: const Text('清空'),
                      ),
                  ],
                ),
                const SizedBox(height: 8),
                if (data.recentRoutes.isEmpty)
                  const _ProfileEmpty(text: '完成一次路线查询后，会自动出现在这里。')
                else
                  for (final route in data.recentRoutes)
                    Card(
                      margin: const EdgeInsets.only(bottom: 8),
                      child: ListTile(
                        onTap: () => onUseRoute(route),
                        leading: const Icon(
                          Icons.history_rounded,
                          color: transitMuted,
                        ),
                        title: Text(
                          '${route.originName} → ${route.destinationName}',
                        ),
                        subtitle: const Text('点击恢复起点和终点'),
                        trailing: const Icon(Icons.chevron_right_rounded),
                      ),
                    ),
                const SizedBox(height: 4),
                const MistNote('收藏和历史使用稳定站点 ID 保存，清除应用数据后会一并移除。'),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

class _ProfileEmpty extends StatelessWidget {
  const _ProfileEmpty({required this.text});
  final String text;

  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.all(14),
    decoration: BoxDecoration(
      color: mistSoft,
      borderRadius: BorderRadius.circular(16),
    ),
    child: Text(
      text,
      style: const TextStyle(color: transitMuted, fontSize: 13),
    ),
  );
}
