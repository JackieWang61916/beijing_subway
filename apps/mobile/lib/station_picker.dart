part of 'main.dart';

class _StationSelector extends StatelessWidget {
  const _StationSelector({
    required this.selectorKey,
    required this.label,
    required this.station,
    required this.lineName,
    required this.onPressed,
  });

  final String selectorKey;
  final String label;
  final CandidateStationGroup? station;
  final String? lineName;
  final VoidCallback onPressed;

  @override
  Widget build(BuildContext context) {
    final origin = selectorKey == 'origin-selector';
    return Semantics(
      identifier: selectorKey,
      child: OutlinedButton(
        key: Key(selectorKey),
        onPressed: onPressed,
        style: OutlinedButton.styleFrom(
          foregroundColor: _ink,
          backgroundColor: Colors.transparent,
          side: BorderSide.none,
          padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 6),
          minimumSize: const Size.fromHeight(48),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(16),
          ),
        ),
        child: Row(
          children: [
            Icon(
              Icons.radio_button_unchecked_rounded,
              size: 16,
              color: origin ? _mint : _destinationColor,
            ),
            const SizedBox(width: 9),
            Text(
              label,
              style: const TextStyle(
                color: _muted,
                fontSize: 13,
                fontWeight: FontWeight.w600,
              ),
            ),
            const SizedBox(width: 9),
            Expanded(
              child: Text(
                station?.name ?? '选择站点',
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: const TextStyle(
                  fontSize: 16,
                  fontWeight: FontWeight.w700,
                ),
              ),
            ),
            if (lineName != null)
              Flexible(
                child: Text(
                  lineName!,
                  overflow: TextOverflow.ellipsis,
                  maxLines: 1,
                  style: const TextStyle(
                    fontSize: 11,
                    color: _muted,
                    fontWeight: FontWeight.w600,
                  ),
                ),
              ),
          ],
        ),
      ),
    );
  }
}

class _StationPicker extends StatefulWidget {
  const _StationPicker({required this.title, required this.assets});

  final String title;
  final _NetworkAssets assets;

  @override
  State<_StationPicker> createState() => _StationPickerState();
}

class _StationPickerState extends State<_StationPicker> {
  String _query = '';

  @override
  Widget build(BuildContext context) {
    final assets = widget.assets;
    final terms = _query.trim().toLowerCase().split(RegExp(r'\s+'));
    final matches = assets.network.stationGroups
        .where((station) {
          final text =
              '${station.name} ${assets.lineNamesFor(station)} ${station.lineIds.join(' ')}'
                  .toLowerCase();
          return terms.every(text.contains);
        })
        .toList(growable: false);
    final keyboard = MediaQuery.viewInsetsOf(context).bottom;
    final height = MediaQuery.sizeOf(context).height;
    return Padding(
      padding: EdgeInsets.only(bottom: keyboard),
      child: SizedBox(
        height: (height - keyboard) * 0.77,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(22, 0, 22, 12),
              child: Text(
                widget.title,
                style: Theme.of(context).textTheme.titleLarge,
              ),
            ),
            Padding(
              padding: const EdgeInsets.fromLTRB(22, 0, 22, 12),
              child: TextField(
                key: const Key('station-search'),
                onChanged: (text) => setState(() => _query = text),
                decoration: InputDecoration(
                  prefixIcon: const Icon(Icons.search_rounded, color: _muted),
                  hintText: '输入站名或线路',
                  hintStyle: const TextStyle(color: _muted, fontSize: 14),
                  contentPadding: const EdgeInsets.symmetric(vertical: 16),
                ),
              ),
            ),
            Expanded(
              child: matches.isEmpty
                  ? const Center(child: Text('未找到可上下客的站点'))
                  : ListView.builder(
                      keyboardDismissBehavior:
                          ScrollViewKeyboardDismissBehavior.onDrag,
                      itemCount: matches.length,
                      itemBuilder: (context, index) {
                        final station = matches[index];
                        final stationKey = station.stationIds.first;
                        return Semantics(
                          identifier: 'station-$stationKey',
                          child: ListTile(
                            key: Key('station:$stationKey'),
                            leading: Container(
                              width: 40,
                              height: 40,
                              decoration: BoxDecoration(
                                color: transitMint,
                                borderRadius: BorderRadius.circular(13),
                              ),
                              child: const Icon(
                                Icons.train_rounded,
                                color: _accent,
                                size: 20,
                              ),
                            ),
                            title: Text(
                              station.name,
                              style: const TextStyle(
                                color: _ink,
                                fontWeight: FontWeight.w700,
                              ),
                            ),
                            subtitle: Text(
                              assets.lineNamesFor(station),
                              style: const TextStyle(
                                color: _muted,
                                fontSize: 12,
                              ),
                            ),
                            trailing: const Icon(
                              Icons.arrow_forward_ios_rounded,
                              size: 14,
                              color: _muted,
                            ),
                            onTap: () => Navigator.pop(context, station),
                          ),
                        );
                      },
                    ),
            ),
          ],
        ),
      ),
    );
  }
}
