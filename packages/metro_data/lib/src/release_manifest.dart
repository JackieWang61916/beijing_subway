import 'dart:convert';
import 'dart:io';

import 'package:crypto/crypto.dart';

class ReleaseVerificationException implements Exception {
  const ReleaseVerificationException(this.message);

  final String message;

  @override
  String toString() => 'ReleaseVerificationException: $message';
}

class ReleaseManifest {
  const ReleaseManifest({
    required this.city,
    required this.version,
    required this.schemaVersion,
    required this.generatedAt,
    required this.databaseFilename,
    required this.databaseSizeBytes,
    required this.databaseSha256,
  });

  final String city;
  final String version;
  final String schemaVersion;
  final DateTime generatedAt;
  final String databaseFilename;
  final int databaseSizeBytes;
  final String databaseSha256;

  static Future<ReleaseManifest> read(File file) async {
    final decoded = jsonDecode(await file.readAsString());
    if (decoded is! Map<String, dynamic>) {
      throw const FormatException('Manifest 根节点必须是 JSON 对象');
    }
    final database = decoded['database'];
    if (database is! Map<String, dynamic>) {
      throw const FormatException('Manifest 缺少 database 对象');
    }

    final filename = database['filename'];
    final size = database['sizeBytes'];
    final digest = database['sha256'];
    final city = decoded['city'];
    final version = decoded['version'];
    final schemaVersion = decoded['schemaVersion'];
    final generatedAt = decoded['generatedAt'];

    if (filename is! String ||
        !RegExp(r'^[A-Za-z0-9._-]+$').hasMatch(filename) ||
        filename == '.' ||
        filename == '..') {
      throw const FormatException('Manifest database.filename 不安全');
    }
    if (size is! int || size < 0) {
      throw const FormatException('Manifest database.sizeBytes 无效');
    }
    if (digest is! String || !RegExp(r'^[a-fA-F0-9]{64}$').hasMatch(digest)) {
      throw const FormatException('Manifest database.sha256 无效');
    }
    if (city is! String ||
        city.isEmpty ||
        version is! String ||
        version.isEmpty ||
        schemaVersion is! String ||
        schemaVersion.isEmpty ||
        generatedAt is! String) {
      throw const FormatException('Manifest 元数据字段无效');
    }

    return ReleaseManifest(
      city: city,
      version: version,
      schemaVersion: schemaVersion,
      generatedAt: DateTime.parse(generatedAt),
      databaseFilename: filename,
      databaseSizeBytes: size,
      databaseSha256: digest.toLowerCase(),
    );
  }
}

class VerifiedRelease {
  const VerifiedRelease({
    required this.directory,
    required this.manifest,
    required this.databaseFile,
  });

  final Directory directory;
  final ReleaseManifest manifest;
  final File databaseFile;
}

class ReleaseVerifier {
  const ReleaseVerifier._();

  static Future<VerifiedRelease> verify(Directory directory) async {
    final manifestFile =
        File('${directory.path}${Platform.pathSeparator}manifest.json');
    if (!await manifestFile.exists()) {
      throw const ReleaseVerificationException('缺少 manifest.json');
    }

    final ReleaseManifest manifest;
    try {
      manifest = await ReleaseManifest.read(manifestFile);
    } on FormatException catch (error) {
      throw ReleaseVerificationException(error.message);
    } on FileSystemException catch (error) {
      throw ReleaseVerificationException(error.message);
    }

    final databaseFile = File(
      '${directory.path}/${manifest.databaseFilename}',
    );
    if (!await databaseFile.exists()) {
      throw ReleaseVerificationException(
        '缺少数据库文件: ${manifest.databaseFilename}',
      );
    }

    final actualSize = await databaseFile.length();
    if (actualSize != manifest.databaseSizeBytes) {
      throw ReleaseVerificationException(
        '数据库大小不匹配: expected=${manifest.databaseSizeBytes}, actual=$actualSize',
      );
    }

    final digest = await sha256.bind(databaseFile.openRead()).first;
    if (digest.toString() != manifest.databaseSha256) {
      throw const ReleaseVerificationException('数据库 SHA-256 校验失败');
    }

    return VerifiedRelease(
      directory: directory,
      manifest: manifest,
      databaseFile: databaseFile,
    );
  }
}

/// Installs a verified release by swapping complete directories on one volume.
/// The previous active directory is retained until the new directory is in place.
class ReleaseInstaller {
  const ReleaseInstaller();

  Future<VerifiedRelease> install({
    required Directory incomingDirectory,
    required Directory activeDirectory,
  }) async {
    final verified = await ReleaseVerifier.verify(incomingDirectory);
    final parent = activeDirectory.parent;
    await parent.create(recursive: true);

    final nonce = '${DateTime.now().microsecondsSinceEpoch}';
    final staging = Directory('${activeDirectory.path}.staging-$nonce');
    final backup = Directory('${activeDirectory.path}.backup');

    try {
      await staging.create(recursive: true);
      await verified.databaseFile.copy(
        '${staging.path}${Platform.pathSeparator}${verified.manifest.databaseFilename}',
      );
      await File(
              '${incomingDirectory.path}${Platform.pathSeparator}manifest.json')
          .copy('${staging.path}${Platform.pathSeparator}manifest.json');

      await ReleaseVerifier.verify(staging);

      final hadActive = await activeDirectory.exists();
      if (hadActive) {
        await activeDirectory.rename(backup.path);
      }

      final VerifiedRelease activeRelease;
      try {
        await staging.rename(activeDirectory.path);
        activeRelease = await ReleaseVerifier.verify(activeDirectory);
      } catch (_) {
        if (await activeDirectory.exists()) {
          await activeDirectory.delete(recursive: true);
        }
        if (hadActive && await backup.exists()) {
          await backup.rename(activeDirectory.path);
        }
        rethrow;
      }

      return activeRelease;
    } catch (_) {
      if (await staging.exists()) {
        await staging.delete(recursive: true);
      }
      rethrow;
    }
  }

  /// Restores the last verified active release retained beside [activeDirectory].
  /// The current release is retained as a backup so the operation can be
  /// audited and reversed by a later install.
  Future<VerifiedRelease> rollback({required Directory activeDirectory}) async {
    final backup = Directory('${activeDirectory.path}.backup');
    if (!await backup.exists()) {
      throw const ReleaseVerificationException('没有可回滚的数据包');
    }
    await ReleaseVerifier.verify(backup);
    final nonce = '${DateTime.now().microsecondsSinceEpoch}';
    final failed = Directory('${activeDirectory.path}.rollback-$nonce');
    final hadActive = await activeDirectory.exists();
    if (hadActive) await activeDirectory.rename(failed.path);
    try {
      await backup.rename(activeDirectory.path);
      final activeRelease = await ReleaseVerifier.verify(activeDirectory);
      if (await failed.exists()) await failed.rename(backup.path);
      return activeRelease;
    } catch (_) {
      if (await activeDirectory.exists())
        await activeDirectory.delete(recursive: true);
      if (hadActive && await failed.exists())
        await failed.rename(activeDirectory.path);
      rethrow;
    }
  }
}
