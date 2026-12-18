part of 'main.dart';

class _StationSelector extends StatelessWidget {
  const _StationSelector({
    required this.origin,
    required this.station,
    required this.onPressed,
  });
  final bool origin;
  final CandidateStationGroup? station;
  final VoidCallback onPressed;

  @override
  Widget build(BuildContext context) {
    final id = origin ? 'origin-selector' : 'destination-selector';
    return Semantics(
      identifier: id,
      button: true,
      child: InkWell(
        key: Key(id),
        borderRadius: BorderRadius.circular(18),
        onTap: onPressed,
        child: Padding(
          padding: const EdgeInsets.only(left: 14, right: 4),
          child: Column(
            mainAxisAlignment: MainAxisAlignment.center,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  EndpointDot(origin: origin),
                  const SizedBox(width: 6),
                  Flexible(
                    child: Text(
                      origin ? '出发站' : '到达站',
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: const TextStyle(
                        color: _muted,
                        fontSize: 12,
                        height: 1.25,
                      ),
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 3),
              FittedBox(
                fit: BoxFit.scaleDown,
                alignment: Alignment.centerLeft,
                child: Text(
                  station?.name ?? (origin ? '选择起点' : '选择终点'),
                  maxLines: 1,
                  style: const TextStyle(
                    fontSize: 17,
                    height: 1.3,
                    color: _ink,
                    fontWeight: FontWeight.w800,
                  ),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _StationPicker extends StatefulWidget {
  const _StationPicker({
    required this.title,
    required this.assets,
    required this.origin,
    required this.other,
    required this.onMap,
  });
  final String title;
  final _NetworkAssets assets;
  final bool origin;
  final CandidateStationGroup? other;
  final VoidCallback onMap;

  @override
  State<_StationPicker> createState() => _StationPickerState();
}

class _StationPickerState extends State<_StationPicker> {
  final _query = TextEditingController();
  String? _line;
  late final _assets = widget.assets;
  late final _index = {
    for (final g in _assets.network.stationGroups)
      g: '${g.name} ${_assets.lineNamesFor(g)} ${g.lineIds.join(' ')}'
          .toLowerCase(),
  };

  @override
  void dispose() {
    _query.dispose();
    super.dispose();
  }

  List<CandidateStationGroup> _matches(String q) {
    if (q.isEmpty) {
      return _assets.stationsByLine[_line] ?? _assets.network.stationGroups;
    }
    final terms = q.toLowerCase().split(RegExp(r'\s+'));
    final matches = _index.entries
        .where((entry) => terms.every(entry.value.contains))
        .map((e) => e.key)
        .toList();
    int score(String name) => name == q
        ? 0
        : name.startsWith(q)
        ? 1
        : 2;
    // Preserve the original order of distinct station groups with the same name.
    return [
      for (var rank = 0; rank < 3; rank++)
        for (final group in matches)
          if (score(group.name) == rank) group,
    ];
  }

  Widget _filter(String? id) {
    void select() => setState(() => _line = id);
    final active = id == _line;
    final color = id == null ? mistBlue : _assets.lineColor(id);
    final label = id == null ? '全部' : _assets.lineName(id);
    return Semantics(
      selected: active,
      button: true,
      label: label,
      onTap: select,
      excludeSemantics: true,
      child: Material(
        color: active ? Colors.white : Colors.transparent,
        child: InkWell(
          key: Key('filter-${id ?? 'all'}'),
          onTap: select,
          child: ConstrainedBox(
            constraints: const BoxConstraints(minHeight: 48),
            child: Center(
              child: Container(
                width: 70,
                margin: const EdgeInsets.symmetric(vertical: 5),
                padding: const EdgeInsets.all(2.5),
                decoration: BoxDecoration(
                  borderRadius: BorderRadius.circular(11),
                  border: Border.all(
                    color: active ? transitInk : Colors.transparent,
                    width: 1.5,
                  ),
                ),
                child: Container(
                  padding: const EdgeInsets.symmetric(
                    vertical: 5,
                    horizontal: 3,
                  ),
                  decoration: BoxDecoration(
                    color: color,
                    borderRadius: BorderRadius.circular(7),
                  ),
                  child: Text(
                    label.replaceAll('/', '\n'),
                    textAlign: TextAlign.center,
                    style: TextStyle(
                      fontSize: 13,
                      height: 1.2,
                      color: Colors.white,
                      fontWeight: FontWeight.w800,
                      shadows: lineTextShadows(color),
                    ),
                  ),
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }

  Widget _station(
    CandidateStationGroup group,
    String? line,
    int index,
    int length,
  ) {
    void choose() => Navigator.pop(context, group);
    final id = group.stationIds.first;
    final others = group.lineIds.where((l) => l != line);
    final inter = group.lineIds.length > 1;
    final row = Row(
      children: [
        Expanded(
          child: Text(
            group.name,
            maxLines: 2,
            overflow: TextOverflow.ellipsis,
            style: const TextStyle(
              fontSize: 16,
              fontWeight: FontWeight.w700,
              color: transitInk,
            ),
          ),
        ),
        const SizedBox(width: 5),
        if (others.isNotEmpty)
          ConstrainedBox(
            constraints: BoxConstraints(
              maxWidth: math.min(
                142,
                MediaQuery.sizeOf(context).width * (line == null ? .41 : .29),
              ),
            ),
            child: Wrap(
              alignment: WrapAlignment.end,
              spacing: 4,
              runSpacing: 3,
              children: [
                for (final l in others)
                  LineBadge(
                    shortLineName(_assets.lineName(l)),
                    _assets.lineColor(l),
                    compact: true,
                  ),
              ],
            ),
          ),
        const SizedBox(width: 4),
        const Icon(
          Icons.chevron_right_rounded,
          color: Color(0xff7889a1),
          size: 19,
        ),
      ],
    );
    return Semantics(
      identifier: 'station-$id',
      onTap: choose,
      button: true,
      label: '${group.name}，${_assets.lineNamesFor(group)}',
      excludeSemantics: true,
      child: InkWell(
        key: Key('station:$id'),
        onTap: choose,
        child: Stack(
          alignment: Alignment.centerLeft,
          children: [
            if (line != null) ...[
              Positioned(
                left: 20,
                width: 4,
                top: 0,
                bottom: 0,
                child: Column(
                  children: [
                    for (final visible in [index > 0, index < length - 1])
                      Expanded(
                        child: ColoredBox(
                          color: visible
                              ? _assets.lineColor(line)
                              : Colors.transparent,
                          child: const SizedBox.expand(),
                        ),
                      ),
                  ],
                ),
              ),
              Positioned(
                left: inter ? 14 : 16,
                child: Container(
                  width: inter ? 16 : 12,
                  height: inter ? 16 : 12,
                  decoration: BoxDecoration(
                    color: Colors.white,
                    shape: BoxShape.circle,
                    border: Border.all(
                      width: 3,
                      color: inter ? transitInk : _assets.lineColor(line),
                    ),
                  ),
                ),
              ),
            ] else
              const Positioned(
                left: 11,
                child: Icon(
                  Icons.directions_subway_rounded,
                  color: mistBlue,
                  size: 21,
                ),
              ),
            Container(
              constraints: const BoxConstraints(minHeight: 58),
              alignment: Alignment.centerLeft,
              margin: const EdgeInsets.only(left: 40, right: 10),
              padding: const EdgeInsets.symmetric(vertical: 8),
              decoration: const BoxDecoration(
                border: Border(bottom: BorderSide(color: Color(0xffe8edf4))),
              ),
              child: row,
            ),
          ],
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final query = _query.text.trim();
    final results = _matches(query);
    final selecting = query.isEmpty;
    final other = widget.other;
    final lines = _assets.stationsByLine.keys.toList(growable: false);
    return Scaffold(
      backgroundColor: mistPaper,
      appBar: AppBar(
        backgroundColor: mistPaper,
        title: Text(widget.title),
        actions: [
          TextButton(
            onPressed: () {
              widget.onMap();
              Navigator.pop(context);
            },
            child: const Text('地图'),
          ),
        ],
      ),
      body: SafeArea(
        top: false,
        child: Column(
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(18, 4, 18, 0),
              child: TextField(
                key: const Key('station-search'),
                controller: _query,
                onChanged: (_) => setState(() {}),
                onSubmitted: (_) {
                  if (results.length == 1) {
                    Navigator.pop(context, results.first);
                  }
                },
                decoration: InputDecoration(
                  filled: true,
                  fillColor: Colors.white,
                  prefixIcon: const Icon(
                    Icons.search_rounded,
                    color: transitInk,
                  ),
                  hintText: '输入站名或线路',
                  contentPadding: const EdgeInsets.symmetric(vertical: 15),
                  suffixIcon: _query.text.isEmpty
                      ? null
                      : IconButton(
                          tooltip: '清空搜索',
                          icon: const Icon(Icons.close_rounded),
                          onPressed: () => setState(_query.clear),
                        ),
                ),
              ),
            ),
            if (MediaQuery.viewInsetsOf(context).bottom == 0 ||
                MediaQuery.sizeOf(context).height > 620)
              Padding(
                padding: const EdgeInsets.fromLTRB(20, 18, 20, 12),
                child: Row(
                  children: [
                    Text(
                      selecting ? '按线路选站' : '找到 ${results.length} 个站点',
                      style: const TextStyle(
                        fontSize: 18,
                        fontWeight: FontWeight.w800,
                      ),
                    ),
                    const SizedBox(width: 12),
                    Expanded(
                      child: Text(
                        other == null
                            ? '${lines.length} 条线路'
                            : widget.origin
                            ? '前往 ${other.name}'
                            : '从 ${other.name} 出发',
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        textAlign: TextAlign.right,
                        style: const TextStyle(
                          color: transitMuted,
                          fontSize: 13,
                        ),
                      ),
                    ),
                  ],
                ),
              ),
            Expanded(
              child: Material(
                color: Colors.white,
                child: Row(
                  children: [
                    if (selecting)
                      Container(
                        width: MediaQuery.sizeOf(context).width < 365 ? 86 : 98,
                        color: const Color(0xffe3eaf4),
                        child: ListView.builder(
                          itemCount: lines.length + 1,
                          itemBuilder: (_, i) =>
                              _filter(i == 0 ? null : lines[i - 1]),
                        ),
                      ),
                    Expanded(
                      child: results.isEmpty
                          ? const Center(child: Text('未找到可上下客的站点'))
                          : ListView.builder(
                              key: ValueKey((query, _line)),
                              itemCount: results.length,
                              keyboardDismissBehavior:
                                  ScrollViewKeyboardDismissBehavior.onDrag,
                              itemBuilder: (_, i) => _station(
                                results[i],
                                selecting ? _line : null,
                                i,
                                results.length,
                              ),
                            ),
                    ),
                  ],
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
