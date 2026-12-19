import 'dart:convert';
import 'dart:io';

import 'package:metro_data/metro_data.dart';
import 'package:crypto/crypto.dart';
import 'package:test/test.dart';

void main() {
  late Directory directory;

  setUp(() async {
    directory = await Directory.systemTemp.createTemp('metromind_release_');
  });

  tearDown(() async {
    if (await directory.exists()) await directory.delete(recursive: true);
  });

  test('parses manifest and verifies database size and SHA-256', () async {
    final database = File('${directory.path}/beijing.sqlite');
    final bytes = [1, 2, 3, 4, 5, 6];
    await database.writeAsBytes(bytes);
    final manifest = {
      'city': 'beijing',
      'version': '1.1.0-dev',
      'schemaVersion': '1.1',
      'generatedAt': '2026-12-06T10:00:00+08:00',
      'database': {
        'filename': 'beijing.sqlite',
        'sizeBytes': bytes.length,
        'sha256':
            '7192385c3c0605de55bb9476ce1d90748190ecb32a8eed7f5207b30cf6a1fe89',
      },
    };
    final manifestFile = File('${directory.path}/manifest.json');
    await manifestFile.writeAsString(jsonEncode(manifest));

    final parsed = await ReleaseManifest.read(manifestFile);
    expect(parsed.city, 'beijing');
    expect(parsed.version, '1.1.0-dev');
    final verified = await ReleaseVerifier.verify(directory);
    expect(verified.databaseFile.path, database.path);
  });

  test('rejects database tampering after manifest generation', () async {
    final database = File('${directory.path}/beijing.sqlite');
    await database.writeAsBytes([1, 2, 3, 4, 5, 6]);
    await File('${directory.path}/manifest.json').writeAsString(jsonEncode({
      'city': 'beijing',
      'version': '1.1',
      'schemaVersion': '1.1',
      'generatedAt': '2026-12-06T10:00:00+08:00',
      'database': {
        'filename': 'beijing.sqlite',
        'sizeBytes': 6,
        'sha256':
            '7192385c3c0605de55bb9476ce1d90748190ecb32a8eed7f5207b30cf6a1fe89',
      },
    }));
    await database.writeAsBytes([6, 5, 4, 3, 2, 1]);

    expect(
      () => ReleaseVerifier.verify(directory),
      throwsA(isA<ReleaseVerificationException>()),
    );
  });

  test('rejects path traversal in manifest database filename', () async {
    final manifestFile = File('${directory.path}/manifest.json');
    await manifestFile.writeAsString(jsonEncode({
      'city': 'beijing',
      'version': '1.0',
      'schemaVersion': '1',
      'generatedAt': '2026-12-06T10:00:00+08:00',
      'database': {
        'filename': '../outside.sqlite',
        'sizeBytes': 1,
        'sha256':
            '0000000000000000000000000000000000000000000000000000000000000000',
      },
    }));

    expect(
      () => ReleaseManifest.read(manifestFile),
      throwsA(isA<FormatException>()),
    );
  });

  test('installs verified release and replaces active release as a directory',
      () async {
    final incoming = Directory('${directory.path}/incoming')..createSync();
    final active = Directory('${directory.path}/active');
    final bytes = [1, 2, 3, 4, 5, 6];
    await File('${incoming.path}/beijing.sqlite').writeAsBytes(bytes);
    await File('${incoming.path}/manifest.json').writeAsString(jsonEncode({
      'city': 'beijing',
      'version': '1.1.0',
      'schemaVersion': '1.1',
      'generatedAt': '2026-12-06T10:00:00+08:00',
      'database': {
        'filename': 'beijing.sqlite',
        'sizeBytes': 6,
        'sha256':
            '7192385c3c0605de55bb9476ce1d90748190ecb32a8eed7f5207b30cf6a1fe89',
      },
    }));

    final installed = await const ReleaseInstaller().install(
      incomingDirectory: incoming,
      activeDirectory: active,
    );
    expect(installed.manifest.version, '1.1.0');
    expect(await File('${active.path}/beijing.sqlite').exists(), isTrue);
    expect(await File('${active.path}/manifest.json').exists(), isTrue);

    final incomingV2 = Directory('${directory.path}/incoming-v2')..createSync();
    final v2Bytes = [7, 8, 9];
    await File('${incomingV2.path}/beijing.sqlite').writeAsBytes(v2Bytes);
    // Use a valid digest generated from the bytes before installing.
    final v2Digest = await sha256
        .bind(File('${incomingV2.path}/beijing.sqlite').openRead())
        .first;
    await File('${incomingV2.path}/manifest.json').writeAsString(jsonEncode({
      'city': 'beijing',
      'version': '1.2.0',
      'schemaVersion': '1.1',
      'generatedAt': '2026-12-07T10:00:00+08:00',
      'database': {
        'filename': 'beijing.sqlite',
        'sizeBytes': 3,
        'sha256': v2Digest.toString(),
      },
    }));
    final installedV2 = await const ReleaseInstaller().install(
      incomingDirectory: incomingV2,
      activeDirectory: active,
    );
    expect(installedV2.manifest.version, '1.2.0');
    final rolledBack = await const ReleaseInstaller().rollback(
      activeDirectory: active,
    );
    expect(rolledBack.manifest.version, '1.1.0');

    final broken = Directory('${directory.path}/broken')..createSync();
    await File('${broken.path}/beijing.sqlite').writeAsBytes([9, 9, 9]);
    await File('${broken.path}/manifest.json').writeAsString(jsonEncode({
      'city': 'beijing',
      'version': '1.2.0',
      'schemaVersion': '1.1',
      'generatedAt': '2026-12-06T10:00:00+08:00',
      'database': {
        'filename': 'beijing.sqlite',
        'sizeBytes': 3,
        'sha256':
            '0000000000000000000000000000000000000000000000000000000000000000',
      },
    }));

    await expectLater(
      const ReleaseInstaller().install(
        incomingDirectory: broken,
        activeDirectory: active,
      ),
      throwsA(isA<ReleaseVerificationException>()),
    );
    final stillActive = await ReleaseVerifier.verify(active);
    expect(stillActive.manifest.version, '1.1.0');
  });
}
