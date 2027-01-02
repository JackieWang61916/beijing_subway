part of 'main.dart';

class _TravelSettings {
  const _TravelSettings({
    this.day = 1,
    this.minute = 465,
    this.margin = 0,
    this.unknownMinutes = 5,
    this.avoidDisputed = false,
    this.estimates = false,
    this.directional = false,
  });

  final int day, minute, margin, unknownMinutes;
  final bool avoidDisputed, estimates, directional;
  int get serviceMinute => NetworkTimetable.serviceMinuteOf(minute);
  String get bufferLabel => margin == 0 ? '换乘不预留' : '换乘 +${margin ~/ 60} 分钟';
}

class _TravelSettingsPanel extends StatefulWidget {
  const _TravelSettingsPanel({
    required this.initial,
    required this.transferAvailable,
    required this.directionalAvailable,
    required this.tripTitle,
    required this.compare,
  });
  final _TravelSettings initial;
  final bool transferAvailable, directionalAvailable;
  final String tripTitle;
  final List<TimetableOption> Function(_TravelSettings) compare;
  @override
  State<_TravelSettingsPanel> createState() => _TravelSettingsPanelState();
}

class _TravelSettingsPanelState extends State<_TravelSettingsPanel> {
  late int day = widget.initial.day;
  late int minute = widget.initial.minute;
  late int margin = widget.initial.margin;
  late int unknownMinutes = widget.initial.unknownMinutes;
  late bool avoidDisputed = widget.initial.avoidDisputed;
  late bool directional =
      widget.initial.directional && widget.directionalAvailable;
  late bool estimates = widget.initial.estimates && widget.transferAvailable;

  Future<void> _pickTime() async {
    final time = await showTimePicker(
      context: context,
      initialTime: TimeOfDay(hour: minute ~/ 60, minute: minute % 60),
      helpText: '到达起点站台的时间',
      cancelText: '取消',
      confirmText: '确定',
      builder: (context, child) => MediaQuery(
        data: MediaQuery.of(context).copyWith(alwaysUse24HourFormat: true),
        child: child!,
      ),
    );
    if (mounted && time != null) {
      _change(() => minute = time.hour * 60 + time.minute);
    }
  }

  int _offset = 0;
  _TravelSettings get draft => _TravelSettings(
    day: day,
    minute: minute,
    margin: margin,
    unknownMinutes: unknownMinutes,
    avoidDisputed: avoidDisputed,
    estimates: estimates,
    directional: directional,
  );
  late List<TimetableOption> _options = widget.compare(draft);
  void _change(VoidCallback update) {
    setState(() {
      update();
      _offset = 0;
      _options = widget.compare(draft);
    });
  }

  void _reset() {
    const defaults = _TravelSettings();
    _change(() {
      minute = defaults.minute;
      day = defaults.day;
      margin = defaults.margin;
      unknownMinutes = defaults.unknownMinutes;
      avoidDisputed = false;
      estimates = false;
      directional = false;
    });
  }

  Widget _timeCard() {
    Widget button(int delta) => IconButton(
      tooltip: delta < 0 ? '提前 5 分钟' : '推后 5 分钟',
      onPressed: () => _change(() => minute = (minute + delta) % 1440),
      style: IconButton.styleFrom(
        foregroundColor: Colors.white,
        backgroundColor: Colors.white.withValues(alpha: .1),
      ),
      icon: Icon(delta < 0 ? Icons.remove_rounded : Icons.add_rounded),
    );
    return Container(
      padding: const EdgeInsets.fromLTRB(18, 22, 18, 18),
      decoration: BoxDecoration(
        gradient: mistNight,
        borderRadius: BorderRadius.circular(24),
      ),
      child: Column(
        children: [
          const Text(
            '到达起点站台',
            style: TextStyle(
              color: mistIce,
              fontSize: 13,
              fontWeight: FontWeight.w600,
            ),
          ),
          const SizedBox(height: 10),
          Row(
            children: [
              button(-5),
              Expanded(
                child: TextButton(
                  onPressed: _pickTime,
                  style: TextButton.styleFrom(
                    foregroundColor: mistIce,
                    padding: EdgeInsets.zero,
                  ),
                  child: FittedBox(
                    fit: BoxFit.scaleDown,
                    child: Text(
                      serviceClock(
                        NetworkTimetable.serviceMinuteOf(
                          (minute + _offset) % 1440,
                        ),
                      ),
                      style: const TextStyle(
                        fontSize: 54,
                        fontWeight: FontWeight.w700,
                        letterSpacing: -1.8,
                        height: 1.22,
                      ),
                    ),
                  ),
                ),
              ),
              button(5),
            ],
          ),
          const SizedBox(height: 11),
          Semantics(
            label: '调整到站时间',
            child: SliderTheme(
              data: SliderTheme.of(context).copyWith(
                trackHeight: 0,
                thumbShape: SliderComponentShape.noThumb,
                overlayShape: SliderComponentShape.noOverlay,
                tickMarkShape: SliderTickMarkShape.noTickMark,
                showValueIndicator: ShowValueIndicator.never,
              ),
              child: Stack(
                alignment: Alignment.center,
                children: [
                  ExcludeSemantics(
                    child: Row(
                      mainAxisAlignment: MainAxisAlignment.spaceBetween,
                      children: [
                        for (var i = 0; i <= 40; i++)
                          Container(
                            width: 1,
                            height: i % 5 == 0 ? 19 : 10,
                            color: i % 5 == 0
                                ? const Color(0xffc4d5ee)
                                : const Color(0xff8ba1bf),
                          ),
                      ],
                    ),
                  ),
                  Align(
                    alignment: Alignment(_offset / 30, 0),
                    child: Container(width: 3, height: 34, color: mistIce),
                  ),
                  SizedBox(
                    height: 44,
                    child: Slider(
                      key: const Key('time-scrubber'),
                      min: -30,
                      max: 30,
                      divisions: 60,
                      value: _offset.toDouble(),
                      semanticFormatterCallback: (value) => serviceClock(
                        NetworkTimetable.serviceMinuteOf(
                          (minute + value.round()) % 1440,
                        ),
                      ),
                      onChanged: (x) => setState(() => _offset = x.round()),
                      onChangeEnd: (x) =>
                          _change(() => minute = (minute + x.round()) % 1440),
                    ),
                  ),
                ],
              ),
            ),
          ),
          DefaultTextStyle(
            style: const TextStyle(fontSize: 11, color: mistIce),
            child: Row(
              mainAxisAlignment: MainAxisAlignment.spaceBetween,
              children: [
                Text(
                  serviceClock(
                    NetworkTimetable.serviceMinuteOf((minute - 30) % 1440),
                  ),
                ),
                const Text('点击时间编辑'),
                Text(
                  serviceClock(
                    NetworkTimetable.serviceMinuteOf((minute + 30) % 1440),
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }

  Widget _section(IconData icon, String label, Widget choices) => Padding(
    padding: const EdgeInsets.only(top: 24),
    child: Column(
      children: [
        Row(
          children: [
            Icon(icon, color: transitInk, size: 20),
            const SizedBox(width: 9),
            Expanded(
              child: Text(
                label,
                style: const TextStyle(
                  fontWeight: FontWeight.w800,
                  fontSize: 17,
                ),
              ),
            ),
          ],
        ),
        const SizedBox(height: 12),
        choices,
      ],
    ),
  );

  Widget _preview() {
    final next = _options.firstOrNull;
    return Container(
      key: const Key('settings-preview'),
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: Colors.white,
        borderRadius: BorderRadius.circular(18),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              Expanded(
                child: Text(
                  widget.tripTitle,
                  overflow: TextOverflow.ellipsis,
                  style: const TextStyle(
                    color: transitInk,
                    fontWeight: FontWeight.w700,
                    fontSize: 15,
                  ),
                ),
              ),
              const SizedBox(width: 6),
              const Text(
                '离线试算',
                style: TextStyle(color: transitMuted, fontSize: 12),
              ),
            ],
          ),
          const SizedBox(height: 9),
          if (next == null)
            const Text('当前设置下暂无可接续的班次')
          else
            Row(
              children: [
                Text(
                  serviceClock(next.endSeconds ~/ 60),
                  style: const TextStyle(
                    color: transitInk,
                    fontWeight: FontWeight.w800,
                    fontSize: 19,
                  ),
                ),
                const SizedBox(width: 6),
                Text(
                  '试算到达',
                  style: const TextStyle(color: transitMuted, fontSize: 12),
                ),
                const SizedBox(width: 10),
                Expanded(
                  child: FittedBox(
                    fit: BoxFit.scaleDown,
                    alignment: Alignment.centerRight,
                    child: Text(
                      '${(next.elapsedSeconds / 60).ceil()} 分钟 · ${next.transfers == 0 ? '直达' : '换乘 ${next.transfers} 次'}',
                      style: const TextStyle(color: transitMuted, fontSize: 13),
                    ),
                  ),
                ),
              ],
            ),
          if (next?.usesDirectionalTrial == true)
            const Padding(
              padding: EdgeInsets.only(top: 8),
              child: MistNote('当前预览采用荣昌东街开源估值，实际出站和安检可能更久。'),
            ),
          if (next != null)
            for (final warning in next.boardingWarnings)
              Padding(
                padding: const EdgeInsets.only(top: 8),
                child: MistNote(warning),
              ),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final showAssumption =
        _options.isEmpty ||
        _options.any((o) => o.hasAssumption) ||
        unknownMinutes != 5;
    return Scaffold(
      appBar: AppBar(
        title: const Text('出行设置'),
        actions: [TextButton(onPressed: _reset, child: const Text('重置'))],
      ),
      body: DecoratedBox(
        decoration: const BoxDecoration(gradient: mistCanvas),
        child: SafeArea(
          top: false,
          child: Center(
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 620),
              child: Column(
                children: [
                  Expanded(
                    child: SingleChildScrollView(
                      padding: const EdgeInsets.fromLTRB(19, 8, 19, 16),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          _timeCard(),
                          _section(
                            Icons.calendar_today_outlined,
                            '出行日期',
                            TransitChoices(
                              transitDays,
                              day,
                              (d) => _change(() => day = d),
                              days: true,
                            ),
                          ),
                          _section(
                            Icons.directions_walk_rounded,
                            '每次换乘额外预留',
                            TransitChoices(
                              const {
                                0: '不预留',
                                60: '+1 分钟',
                                120: '+2 分钟',
                                300: '+5 分钟',
                              },
                              margin,
                              (m) => _change(() => margin = m),
                            ),
                          ),
                          if (showAssumption)
                            Padding(
                              padding: const EdgeInsets.only(top: 12),
                              child: Row(
                                children: [
                                  Expanded(
                                    child: Text(
                                      directional
                                          ? '其余缺少步行数据的换乘暂按'
                                          : '缺少步行数据时，每次暂按',
                                    ),
                                  ),
                                  DropdownButton<int>(
                                    value: unknownMinutes,
                                    items: [
                                      for (final m in [1, 2, 3, 5, 8, 10, 15])
                                        DropdownMenuItem(
                                          value: m,
                                          child: Text('$m 分钟'),
                                        ),
                                    ],
                                    onChanged: (m) {
                                      if (m != null) {
                                        _change(() => unknownMinutes = m);
                                      }
                                    },
                                  ),
                                ],
                              ),
                            ),
                          if (widget.directionalAvailable)
                            Material(
                              color: Colors.white,
                              borderRadius: BorderRadius.circular(16),
                              child: SwitchListTile.adaptive(
                                key: const Key('directional-walk'),
                                contentPadding: const EdgeInsets.symmetric(
                                  horizontal: 12,
                                  vertical: 3,
                                ),
                                title: const Text(
                                  '荣昌东街方向试算',
                                  style: TextStyle(
                                    fontSize: 15,
                                    fontWeight: FontWeight.w700,
                                  ),
                                ),
                                subtitle: const Text(
                                  '仅限亦庄线转 T1。东北行按 3 分 30 秒，西南行按 3 分。开源估值非实测，可能未含进出站和安检。反向仍按步行假设。',
                                  style: TextStyle(
                                    fontSize: 12,
                                    color: transitMuted,
                                  ),
                                ),
                                value: directional,
                                onChanged: (value) =>
                                    _change(() => directional = value),
                              ),
                            ),
                          const SizedBox(height: 23),
                          _preview(),
                          const SizedBox(height: 14),
                          Material(
                            color: Colors.white,
                            borderRadius: BorderRadius.circular(18),
                            child: Column(
                              children: [
                                SwitchListTile.adaptive(
                                  key: const Key('avoid-disputed'),
                                  contentPadding: const EdgeInsets.symmetric(
                                    horizontal: 14,
                                    vertical: 2,
                                  ),
                                  value: avoidDisputed,
                                  onChanged: (value) =>
                                      _change(() => avoidDisputed = value),
                                  title: const Text(
                                    '避开争议上车',
                                    style: TextStyle(
                                      fontSize: 15,
                                      fontWeight: FontWeight.w700,
                                    ),
                                  ),
                                  subtitle: const Text(
                                    '跳过本站发车分钟或终点标记有冲突的班次。',
                                    style: TextStyle(
                                      color: transitMuted,
                                      fontSize: 12,
                                    ),
                                  ),
                                ),
                                if (widget.transferAvailable) ...[
                                  const Divider(
                                    height: 1,
                                    indent: 14,
                                    endIndent: 14,
                                  ),
                                  SwitchListTile.adaptive(
                                    key: const Key('walk-estimates'),
                                    contentPadding: const EdgeInsets.symmetric(
                                      horizontal: 14,
                                      vertical: 2,
                                    ),
                                    value: estimates,
                                    onChanged: (value) =>
                                        _change(() => estimates = value),
                                    title: const Text(
                                      '使用分时换乘估值',
                                      style: TextStyle(
                                        fontSize: 15,
                                        fontWeight: FontWeight.w700,
                                      ),
                                    ),
                                    subtitle: const Text(
                                      '按开源资料试算分时捷径和站台方向。实际耗时以现场为准。',
                                      style: TextStyle(
                                        color: transitMuted,
                                        fontSize: 12,
                                      ),
                                    ),
                                  ),
                                ],
                              ],
                            ),
                          ),
                          if (!widget.transferAvailable)
                            const MistNote('未加载分时换乘资料，按常规步行时间试算。'),
                          const SizedBox(height: 14),
                          const MistNote('日期按运营日选择，凌晨 3 点前按次日末班查询。节假日请核对运营公告。'),
                        ],
                      ),
                    ),
                  ),
                  Padding(
                    padding: const EdgeInsets.fromLTRB(19, 8, 19, 14),
                    child: MistAction(
                      '应用设置',
                      icon: Icons.check_rounded,
                      onPressed: () => Navigator.pop(context, draft),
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
