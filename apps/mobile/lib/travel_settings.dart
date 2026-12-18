part of 'main.dart';

class _TravelSettings {
  const _TravelSettings({
    this.day = 1,
    this.minute = 465,
    this.margin = 0,
    this.unknownMinutes = 5,
  });

  final int day, minute, margin, unknownMinutes;
  String get bufferLabel => margin == 0 ? '换乘不预留' : '换乘 +${margin ~/ 60} 分钟';
}

class _TravelSettingsPanel extends StatefulWidget {
  const _TravelSettingsPanel({
    required this.initial,
    required this.showAssumption,
  });
  final _TravelSettings initial;
  final bool showAssumption;
  @override
  State<_TravelSettingsPanel> createState() => _TravelSettingsPanelState();
}

class _TravelSettingsPanelState extends State<_TravelSettingsPanel> {
  late int day = widget.initial.day;
  late int minute = widget.initial.minute;
  late int margin = widget.initial.margin;
  late int unknownMinutes = widget.initial.unknownMinutes;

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
      setState(() => minute = time.hour * 60 + time.minute);
    }
  }

  @override
  Widget build(BuildContext context) {
    final title = Theme.of(context).textTheme.titleMedium;
    return SafeArea(
      top: false,
      child: SingleChildScrollView(
        padding: const EdgeInsets.fromLTRB(20, 0, 20, 20),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Row(
              children: [
                Expanded(
                  child: Text(
                    '出行设置',
                    style: Theme.of(context).textTheme.titleLarge,
                  ),
                ),
                IconButton(
                  tooltip: '取消设置',
                  onPressed: () => Navigator.pop(context),
                  icon: const Icon(Icons.close_rounded),
                ),
              ],
            ),
            const SizedBox(height: 14),
            ListTile(
              tileColor: transitMint,
              shape: RoundedRectangleBorder(
                borderRadius: BorderRadius.circular(14),
              ),
              title: Text('到达起点站台', style: title),
              trailing: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Text(
                    serviceClock(minute),
                    style: const TextStyle(
                      color: transitGreen,
                      fontSize: 20,
                      fontWeight: FontWeight.w800,
                    ),
                  ),
                  const Icon(Icons.expand_more_rounded, color: transitGreen),
                ],
              ),
              onTap: _pickTime,
            ),
            const SizedBox(height: 20),
            Text('出行日期', style: title),
            const SizedBox(height: 10),
            TransitChoices(
              transitDays,
              day,
              (value) => setState(() => day = value),
            ),
            const SizedBox(height: 20),
            Text('每次换乘额外预留', style: title),
            const SizedBox(height: 10),
            TransitChoices(
              const {0: '不预留', 60: '+1 分钟', 120: '+2 分钟', 300: '+5 分钟'},
              margin,
              (value) => setState(() => margin = value),
            ),
            if (widget.showAssumption) ...[
              const SizedBox(height: 12),
              Row(
                children: [
                  const Expanded(child: Text('缺少步行数据时，假设每次用时')),
                  DropdownButton<int>(
                    value: unknownMinutes,
                    items: [
                      for (final m in [1, 2, 3, 5, 8, 10, 15])
                        DropdownMenuItem(value: m, child: Text('$m 分钟')),
                    ],
                    onChanged: (m) {
                      if (m != null) setState(() => unknownMinutes = m);
                    },
                  ),
                ],
              ),
            ],
            const SizedBox(height: 18),
            const Text('按离线时刻表试算。节假日请核对运营公告。'),
            const SizedBox(height: 18),
            FilledButton(
              onPressed: () => Navigator.pop(
                context,
                _TravelSettings(
                  day: day,
                  minute: minute,
                  margin: margin,
                  unknownMinutes: unknownMinutes,
                ),
              ),
              style: FilledButton.styleFrom(minimumSize: const Size(0, 50)),
              child: const Text(
                '应用设置',
                style: TextStyle(fontWeight: FontWeight.w700, fontSize: 16),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
