import 'package:material_ui/material_ui.dart';

const transitGreen = Color(0xFF00866C);
const transitMint = Color(0xFFE7F8F3);
const transitInk = Color(0xFF102F29);
const transitMuted = Color(0xFF5C6B76);
const transitDays = {1: '周一至周四', 5: '周五', 6: '周六', 7: '周日'};

String serviceClock(int minute) {
  final hour = ((minute ~/ 60) % 24).toString().padLeft(2, '0');
  return "${minute >= 1440 ? '次日 ' : ''}$hour:${(minute % 60).toString().padLeft(2, '0')}";
}

class LineBadge extends StatelessWidget {
  const LineBadge(this.name, this.color, {super.key});
  final String name;
  final Color color;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(vertical: 5, horizontal: 9),
      decoration: BoxDecoration(
        color: color,
        borderRadius: BorderRadius.circular(7),
      ),
      child: Text(
        name,
        style: const TextStyle(
          color: Colors.white,
          fontWeight: FontWeight.w800,
          fontSize: 14,
          height: 1.18,
        ),
      ),
    );
  }
}

class LineStrip extends StatelessWidget {
  const LineStrip(this.lines, {super.key});
  final List<({String name, Color color, int weight})> lines;
  @override
  Widget build(BuildContext context) {
    if (lines.isEmpty) return const SizedBox.shrink();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Wrap(
          spacing: 6,
          runSpacing: 6,
          children: [
            for (final line in lines) LineBadge(line.name, line.color),
          ],
        ),
        const SizedBox(height: 11),
        ClipRRect(
          borderRadius: BorderRadius.circular(3),
          child: Row(
            children: [
              for (final line in lines)
                Expanded(
                  flex: line.weight,
                  child: ColoredBox(
                    color: line.color,
                    child: const SizedBox(height: 3),
                  ),
                ),
            ],
          ),
        ),
      ],
    );
  }
}

class TransitChoices<T> extends StatelessWidget {
  const TransitChoices(this.values, this.selected, this.onChanged, {super.key});
  final Map<T, String> values;
  final T selected;
  final ValueChanged<T> onChanged;

  @override
  Widget build(BuildContext context) => Wrap(
    spacing: 6,
    runSpacing: 6,
    children: [
      for (final e in values.entries)
        Semantics(
          selected: e.key == selected,
          button: true,
          child: Material(
            color: e.key == selected ? transitMint : const Color(0xFFF3F5F8),
            borderRadius: BorderRadius.circular(10),
            child: InkWell(
              borderRadius: BorderRadius.circular(10),
              onTap: () => onChanged(e.key),
              child: Padding(
                padding: const EdgeInsets.symmetric(
                  vertical: 10,
                  horizontal: 13,
                ),
                child: Text(
                  e.value,
                  style: TextStyle(
                    fontSize: 13,
                    fontWeight: e.key == selected
                        ? FontWeight.w800
                        : FontWeight.w500,
                    color: e.key == selected ? transitGreen : transitMuted,
                  ),
                ),
              ),
            ),
          ),
        ),
    ],
  );
}
