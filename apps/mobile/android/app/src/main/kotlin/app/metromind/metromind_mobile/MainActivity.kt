package app.metromind.metromind_mobile

import android.content.Intent
import android.net.Uri
import androidx.documentfile.provider.DocumentFile
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel
import java.io.File

private const val PACKAGE_CHANNEL = "metromind/package_import"
private const val REQUEST_PACKAGE_DIRECTORY = 7412

class MainActivity : FlutterActivity() {
    private var pendingResult: MethodChannel.Result? = null

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, PACKAGE_CHANNEL)
            .setMethodCallHandler { call, result ->
                if (call.method != "pickPackageDirectory") {
                    result.notImplemented()
                    return@setMethodCallHandler
                }
                if (pendingResult != null) {
                    result.error("BUSY", "已有一个数据包选择操作正在进行", null)
                    return@setMethodCallHandler
                }
                pendingResult = result
                startActivityForResult(
                    Intent(Intent.ACTION_OPEN_DOCUMENT_TREE).apply {
                        addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                        addFlags(Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION)
                    },
                    REQUEST_PACKAGE_DIRECTORY,
                )
            }
    }

    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        if (requestCode != REQUEST_PACKAGE_DIRECTORY) return
        val result = pendingResult ?: return
        pendingResult = null
        if (resultCode != RESULT_OK || data?.data == null) {
            result.success(null)
            return
        }
        try {
            val treeUri = data.data!!
            contentResolver.takePersistableUriPermission(
                treeUri,
                Intent.FLAG_GRANT_READ_URI_PERMISSION,
            )
            val directory = DocumentFile.fromTreeUri(this, treeUri)
                ?: throw IllegalStateException("无法读取数据包目录")
            val manifest = directory.findFile("manifest.json")
                ?: throw IllegalStateException("目录缺少 manifest.json")
            val database = directory.listFiles().firstOrNull {
                it.name?.endsWith(".sqlite") == true || it.name?.endsWith(".db") == true
            } ?: throw IllegalStateException("目录缺少 SQLite 数据库文件")
            val incoming = File(filesDir, "metromind_incoming_${System.currentTimeMillis()}")
            incoming.mkdirs()
            copyDocument(manifest, File(incoming, "manifest.json"))
            copyDocument(database, File(incoming, database.name!!))
            result.success(incoming.absolutePath)
        } catch (error: Exception) {
            result.error("IMPORT_FAILED", error.message, null)
        }
    }

    private fun copyDocument(source: DocumentFile, target: File) {
        contentResolver.openInputStream(source.uri).use { input ->
            requireNotNull(input) { "无法读取 ${source.name}" }
            target.outputStream().use { output -> input.copyTo(output) }
        }
    }
}
