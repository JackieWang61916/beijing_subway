import 'package:material_ui/material_ui.dart';
import 'package:metro_domain/metro_domain.dart';

/// Presentation tokens shared by the map, bottom sheets and route views.
/// Line colors and the two endpoint colors have separate meanings.
const mistBackground = Color(0xffedf1f7);
const mistPaper = Color(0xfff3f6fa);
const mistBlue = Color(0xff4d679b);
const mistDeep = Color(0xff2b3e5a);
const mistIce = Color(0xffd8e7ff);
const mistSoft = Color(0xffe7eef8);
const mistBorder = Color(0xffd9e2ef);
const transitInk = Color(0xff202b3b);
const transitMuted = Color(0xff4b586c);
const originColor = Color(0xff00886d);
const destinationColor = Color(0xffe34d52);
const mistCanvas = LinearGradient(
  begin: Alignment.topCenter,
  end: Alignment.bottomCenter,
  colors: [mistPaper, mistBackground, Color(0xffe8eef6)],
);
const mistFrost = LinearGradient(
  begin: Alignment.topLeft,
  end: Alignment.bottomRight,
  colors: [Color(0xfff4f8fd), Color(0xffe5edf7)],
);
const mistNight = LinearGradient(
  begin: Alignment.topLeft,
  end: Alignment.bottomRight,
  colors: [Color(0xff354e73), mistDeep],
);
const mistPanel = BoxDecoration(
  gradient: mistFrost,
  borderRadius: BorderRadius.vertical(top: Radius.circular(30)),
  boxShadow: [
    BoxShadow(color: Color(0x192b4772), blurRadius: 20, offset: Offset(0, -4)),
  ],
);
const transitDays = {1: '周一至周四', 5: '周五', 6: '周六', 7: '周日'};

String serviceClock(int minute) {
  final hour = ((minute ~/ 60) % 24).toString().padLeft(2, '0');
  return "${minute >= 1440 ? '次日 ' : ''}$hour:${(minute % 60).toString().padLeft(2, '0')}";
}

class MetroMark extends StatelessWidget {
  const MetroMark({super.key});

  @override
  Widget build(BuildContext context) => Container(
    width: 36,
    height: 36,
    decoration: BoxDecoration(
      gradient: const LinearGradient(
        begin: Alignment.topLeft,
        end: Alignment.bottomRight,
        colors: [Color(0xff6b87bb), Color(0xff425e93)],
      ),
      borderRadius: BorderRadius.circular(12),
    ),
    child: CustomPaint(painter: const _MarkPainter()),
  );
}

class _MarkPainter extends CustomPainter {
  const _MarkPainter();
  @override
  void paint(Canvas canvas, Size size) {
    final paint = Paint()
      ..color = Colors.white
      ..style = PaintingStyle.stroke
      ..strokeWidth = 3.7
      ..strokeCap = StrokeCap.round
      ..strokeJoin = StrokeJoin.round;
    canvas.drawPath(
      Path()
        ..moveTo(7, 24)
        ..lineTo(12.7, 11)
        ..quadraticBezierTo(13.5, 9, 14.5, 11)
        ..lineTo(18, 19.7)
        ..lineTo(21.5, 11)
        ..quadraticBezierTo(22.5, 9, 23.3, 11)
        ..lineTo(29, 24),
      paint,
    );
    canvas.drawCircle(
      const Offset(18, 25),
      2.1,
      paint..style = PaintingStyle.fill,
    );
  }

  @override
  bool shouldRepaint(_MarkPainter oldDelegate) => false;
}

class MistAction extends StatelessWidget {
  const MistAction(
    this.label, {
    required this.onPressed,
    this.icon = Icons.arrow_forward_rounded,
    this.height = 54,
    super.key,
  });
  final String label;
  final VoidCallback onPressed;
  final IconData icon;
  final double height;

  @override
  Widget build(BuildContext context) => SizedBox(
    width: double.infinity,
    height: height,
    child: FilledButton(
      onPressed: onPressed,
      style: FilledButton.styleFrom(
        padding: const EdgeInsets.only(left: 20, right: 5),
        foregroundColor: Colors.white,
        backgroundColor: mistBlue,
        shape: const StadiumBorder(),
        elevation: 2,
        shadowColor: const Color(0x55324e87),
      ),
      child: Row(
        children: [
          Expanded(
            child: Text(
              label,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 16),
            ),
          ),
          Container(
            width: height - 10,
            height: height - 10,
            decoration: const BoxDecoration(
              shape: BoxShape.circle,
              color: mistPaper,
            ),
            child: Icon(icon, size: 22, color: mistBlue),
          ),
        ],
      ),
    ),
  );
}

class MistNote extends StatelessWidget {
  const MistNote(this.text, {super.key});
  final String text;
  @override
  Widget build(BuildContext context) => Row(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      const Padding(
        padding: EdgeInsets.only(top: 2, right: 6),
        child: Icon(Icons.info_outline_rounded, size: 15, color: transitMuted),
      ),
      Expanded(
        child: Text(
          text,
          style: const TextStyle(
            fontSize: 12,
            height: 1.5,
            color: transitMuted,
          ),
        ),
      ),
    ],
  );
}

/// Shows the availability of optional live data without fabricating a feed.
/// The offline route engine remains usable in every state.
class RealtimeStatusCard extends StatelessWidget {
  const RealtimeStatusCard({
    super.key,
    this.snapshot,
    this.now,
    this.refreshing = false,
    this.onRefresh,
  });

  final RealtimeSnapshot? snapshot;
  final DateTime? now;
  final bool refreshing;
  final VoidCallback? onRefresh;

  @override
  Widget build(BuildContext context) {
    final current = now ?? DateTime.now();
    final status = snapshot == null
        ? RealtimeDataStatus.unavailable
        : snapshot!.status(current);
    final statusText = switch (status) {
      RealtimeDataStatus.fresh => '已连接 · ${snapshot!.sourceId}',
      RealtimeDataStatus.stale => '数据已过期 · ${snapshot!.sourceId}',
      RealtimeDataStatus.unavailable => '暂未连接数据源',
    };
    final arrivalText = status == RealtimeDataStatus.unavailable
        ? statusText
        : status == RealtimeDataStatus.stale
        ? statusText
        : snapshot!.arrivals.isEmpty
        ? '官方源未提供到站数据'
        : '$statusText · ${snapshot!.arrivals.length} 条';
    final alertText = status == RealtimeDataStatus.unavailable
        ? statusText
        : status == RealtimeDataStatus.stale
        ? statusText
        : snapshot!.alerts.isEmpty
        ? '已连接 · 当前无公告'
        : '$statusText · ${snapshot!.alerts.length} 条';
    final statusColor = switch (status) {
      RealtimeDataStatus.fresh => originColor,
      RealtimeDataStatus.stale => const Color(0xffb16a00),
      RealtimeDataStatus.unavailable => transitMuted,
    };
    return Card(
      key: const Key('realtime-status-card'),
      child: Padding(
        padding: const EdgeInsets.all(17),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                const Expanded(
                  child: Text(
                    '实时运营',
                    style: TextStyle(fontSize: 18, fontWeight: FontWeight.w800),
                  ),
                ),
                if (onRefresh != null)
                  IconButton(
                    tooltip: '刷新实时运营数据',
                    onPressed: refreshing ? null : onRefresh,
                    icon: refreshing
                        ? const SizedBox(
                            width: 18,
                            height: 18,
                            child: CircularProgressIndicator(strokeWidth: 2),
                          )
                        : const Icon(Icons.refresh_rounded),
                  ),
              ],
            ),
            const SizedBox(height: 12),
            _RealtimeStatusRow(
              icon: Icons.train_outlined,
              title: '实时到站',
              detail: arrivalText,
              color: statusColor,
            ),
            const SizedBox(height: 10),
            _RealtimeStatusRow(
              icon: Icons.campaign_outlined,
              title: '实时运营公告',
              detail: alertText,
              color: statusColor,
            ),
            if (snapshot != null && snapshot!.alerts.isNotEmpty) ...[
              const SizedBox(height: 8),
              for (final alert in snapshot!.alerts.take(3))
                Padding(
                  padding: const EdgeInsets.only(left: 34, bottom: 4),
                  child: Text(
                    '• ${alert.title} · ${alert.description}',
                    style: const TextStyle(
                      color: transitMuted,
                      fontSize: 12,
                      height: 1.35,
                    ),
                  ),
                ),
            ],
            const SizedBox(height: 12),
            MistNote(
              status == RealtimeDataStatus.stale
                  ? '在线请求失败，当前显示缓存快照。路线仍使用已校验的本地离线数据。'
                  : '实时信息只用于运营提示，不改变离线路线结果。没有到站数据时不会用静态时刻表冒充实时到站。',
            ),
          ],
        ),
      ),
    );
  }
}

class _RealtimeStatusRow extends StatelessWidget {
  const _RealtimeStatusRow({
    required this.icon,
    required this.title,
    required this.detail,
    required this.color,
  });

  final IconData icon;
  final String title;
  final String detail;
  final Color color;

  @override
  Widget build(BuildContext context) => Row(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      Icon(icon, color: color),
      const SizedBox(width: 10),
      Expanded(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              title,
              style: const TextStyle(
                color: transitInk,
                fontWeight: FontWeight.w700,
              ),
            ),
            const SizedBox(height: 2),
            Text(detail, style: TextStyle(color: color, fontSize: 13)),
          ],
        ),
      ),
    ],
  );
}

class EndpointDot extends StatelessWidget {
  const EndpointDot({required this.origin, super.key});
  final bool origin;
  @override
  Widget build(BuildContext context) => Container(
    width: 11,
    height: 11,
    decoration: BoxDecoration(
      shape: BoxShape.circle,
      border: Border.all(
        width: 3,
        color: origin ? originColor : destinationColor,
      ),
    ),
  );
}

String shortLineName(String name) => name.split('/').first;
List<Shadow> lineTextShadows(Color color) => [
  Shadow(
    color: Color.fromRGBO(
      13,
      23,
      36,
      color.computeLuminance() > .35 ? .75 : .35,
    ),
    blurRadius: 2,
    offset: const Offset(0, .7),
  ),
];

class LineBadge extends StatelessWidget {
  const LineBadge(this.name, this.color, {this.compact = false, super.key});
  final String name;
  final Color color;
  final bool compact;

  @override
  Widget build(BuildContext context) => Container(
    padding: EdgeInsets.symmetric(
      vertical: compact ? 2 : 4,
      horizontal: compact ? 5 : 7,
    ),
    decoration: BoxDecoration(
      color: color,
      borderRadius: BorderRadius.circular(6),
    ),
    child: Text(
      name,
      maxLines: 1,
      overflow: TextOverflow.ellipsis,
      style: TextStyle(
        color: Colors.white,
        fontWeight: FontWeight.w800,
        fontSize: compact ? 11 : 12,
        height: 1.3,
        shadows: lineTextShadows(color),
      ),
    ),
  );
}

/// A connected sequence in travel order. The station line colors never change.
class LineStrip extends StatelessWidget {
  const LineStrip(this.lines, {super.key});
  final List<({String name, Color color})> lines;
  @override
  Widget build(BuildContext context) {
    if (lines.isEmpty) return const SizedBox.shrink();
    if (lines.length > 4) {
      return Wrap(
        spacing: 4,
        runSpacing: 4,
        children: [
          for (final line in lines)
            LineBadge(shortLineName(line.name), line.color),
        ],
      );
    }
    return ClipRRect(
      borderRadius: BorderRadius.circular(8),
      child: Row(
        children: [
          for (final (i, l) in lines.indexed)
            Expanded(
              child: ClipPath(
                clipper: _RibbonClipper(i > 0, i < lines.length - 1),
                child: ColoredBox(
                  color: l.color,
                  child: SizedBox(
                    height: 28,
                    child: Padding(
                      padding: const EdgeInsets.symmetric(horizontal: 7),
                      child: Center(
                        child: FittedBox(
                          fit: BoxFit.scaleDown,
                          child: Text(
                            shortLineName(l.name),
                            style: TextStyle(
                              fontSize: 13,
                              fontWeight: FontWeight.w800,
                              color: Colors.white,
                              shadows: lineTextShadows(l.color),
                            ),
                          ),
                        ),
                      ),
                    ),
                  ),
                ),
              ),
            ),
        ],
      ),
    );
  }
}

class _RibbonClipper extends CustomClipper<Path> {
  const _RibbonClipper(this.left, this.right);
  final bool left, right;
  @override
  Path getClip(Size size) {
    final w = size.width, h = size.height;
    final p = Path()
      ..moveTo(0, 0)
      ..lineTo(w - (right ? 6 : 0), 0);
    if (right) p.lineTo(w, h / 2);
    p
      ..lineTo(w - (right ? 6 : 0), h)
      ..lineTo(0, h);
    if (left) p.lineTo(6, h / 2);
    return p..close();
  }

  @override
  bool shouldReclip(_RibbonClipper oldClipper) =>
      oldClipper.left != left || oldClipper.right != right;
}

class TransitChoices<T> extends StatelessWidget {
  const TransitChoices(
    this.values,
    this.selected,
    this.onChanged, {
    this.days = false,
    super.key,
  });
  final Map<T, String> values;
  final T selected;
  final ValueChanged<T> onChanged;
  final bool days;

  @override
  Widget build(BuildContext context) => Row(
    children: [
      for (final (index, entry) in values.entries.indexed) ...[
        if (index > 0) const SizedBox(width: 6),
        Expanded(
          flex: days && index == 0 ? 16 : 10,
          child: Semantics(
            selected: entry.key == selected,
            button: true,
            child: Material(
              color: entry.key == selected ? mistBlue : Colors.white,
              shape: RoundedRectangleBorder(
                side: BorderSide(
                  color: entry.key == selected ? mistBlue : mistBorder,
                ),
                borderRadius: BorderRadius.circular(14),
              ),
              child: InkWell(
                onTap: () => onChanged(entry.key),
                borderRadius: BorderRadius.circular(14),
                child: SizedBox(
                  height: 46,
                  child: Padding(
                    padding: const EdgeInsets.symmetric(horizontal: 5),
                    child: Center(
                      child: FittedBox(
                        fit: BoxFit.scaleDown,
                        child: Text(
                          entry.value,
                          style: TextStyle(
                            fontSize: 14,
                            fontWeight: FontWeight.w700,
                            color: entry.key == selected
                                ? Colors.white
                                : transitMuted,
                          ),
                        ),
                      ),
                    ),
                  ),
                ),
              ),
            ),
          ),
        ),
      ],
    ],
  );
}

class SheetGrip extends StatelessWidget {
  const SheetGrip({super.key});
  @override
  Widget build(BuildContext context) => SizedBox(
    height: 22,
    child: Center(
      child: Container(
        width: 39,
        height: 4.5,
        decoration: BoxDecoration(
          color: const Color(0xff9dacc1),
          borderRadius: BorderRadius.circular(8),
        ),
      ),
    ),
  );
}
