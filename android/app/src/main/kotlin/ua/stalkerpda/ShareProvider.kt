package ua.stalkerpda

import android.content.ClipData
import android.content.ContentProvider
import android.content.ContentValues
import android.content.Context
import android.content.Intent
import android.database.Cursor
import android.database.MatrixCursor
import android.net.Uri
import android.os.ParcelFileDescriptor
import android.provider.OpenableColumns
import java.io.File
import java.io.FileNotFoundException

/**
 * Віддає іншим програмам один-єдиний файл: APK самої апки, яким його встановлено.
 * Збережених ігор, ключа й налаштувань у ньому немає, і дістати їх звідси не можна.
 */
class ShareProvider : ContentProvider() {
    override fun onCreate() = true

    override fun getType(uri: Uri): String? = if (known(uri)) TYPE else null

    override fun openFile(uri: Uri, mode: String): ParcelFileDescriptor {
        if (!known(uri) || mode != "r") throw FileNotFoundException()
        return ParcelFileDescriptor.open(apk(), ParcelFileDescriptor.MODE_READ_ONLY)
    }

    override fun query(uri: Uri, columns: Array<out String>?, where: String?, values: Array<out String>?, order: String?): Cursor? {
        if (!known(uri)) return null
        val asked = (columns ?: arrayOf(OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE))
            .filter { it == OpenableColumns.DISPLAY_NAME || it == OpenableColumns.SIZE }
        return MatrixCursor(asked.toTypedArray(), 1).apply {
            addRow(asked.map { if (it == OpenableColumns.SIZE) apk().length() else uri.lastPathSegment })
        }
    }

    override fun insert(uri: Uri, values: ContentValues?): Uri? = null
    override fun update(uri: Uri, values: ContentValues?, where: String?, args: Array<out String>?) = 0
    override fun delete(uri: Uri, where: String?, args: Array<out String>?) = 0

    private fun known(uri: Uri) = context?.let { uri == address(it) } == true
    private fun apk() = File(context!!.applicationInfo.sourceDir)

    companion object {
        private const val TYPE = "application/vnd.android.package-archive"

        private fun address(context: Context): Uri {
            val version = context.packageManager.getPackageInfo(context.packageName, 0).versionName
            return Uri.parse("content://${context.packageName}.share/STALKER-PDA-$version.apk")
        }

        /** Системне меню «Поділитися» з файлом апки. */
        fun intent(context: Context): Intent {
            val file = address(context)
            val send = Intent(Intent.ACTION_SEND).setType(TYPE).putExtra(Intent.EXTRA_STREAM, file)
                .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
            send.clipData = ClipData.newRawUri(null, file)
            return Intent.createChooser(send, context.say("app.share_app"))
        }
    }
}
