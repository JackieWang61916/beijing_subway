import 'dart:convert';
import 'dart:io';

import 'package:metro_routing/metro_routing.dart';
import 'package:test/test.dart';

dynamic read(String path) => jsonDecode(File('../../$path').readAsStringSync());

void main() {
  final network = CandidateMetroNetwork.fromJson(
    read('apps/mobile/assets/beijing_route_candidate.json'),
  );
  final planner = NetworkTimetable.fromJson(
    network,
    read('apps/mobile/assets/network_timetable.json'),
  );
  final matrix =
      read('contracts/golden_tests/last_train_reachability_matrix.json')
          as Map<String, dynamic>;

  test('four date groups match the checked-in last-train matrix', () {
    expect(matrix['schema'], 'metromind.last_train_matrix.v1');
    for (final raw in (matrix['cases'] as List).cast<Map<String, dynamic>>()) {
      final from = network.stationGroups.firstWhere(
        (group) => group.name == raw['from'],
      );
      final to = network.stationGroups.firstWhere(
        (group) => group.name == raw['to'],
      );
      final options = planner.compare(
        from,
        to,
        raw['day'] as int,
        raw['minute'] as int,
      );
      expect(options.isNotEmpty, raw['reachable'],
          reason:
              '${raw['from']} -> ${raw['to']} day ${raw['day']} minute ${raw['minute']}');
      expect(options.length, raw['optionCount']);
      expect(options.isEmpty ? null : options.first.endSeconds,
          raw['firstEndSeconds']);
    }
  });
}
