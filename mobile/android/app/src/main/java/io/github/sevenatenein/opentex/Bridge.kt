package io.github.sevenatenein.opentex

import android.content.ClipData
import android.content.Intent
import android.net.Uri
import android.provider.OpenableColumns
import android.util.Base64
import android.webkit.JavascriptInterface
import android.webkit.MimeTypeMap
import android.webkit.WebView
import androidx.activity.ComponentActivity
import androidx.activity.result.contract.ActivityResultContracts
import androidx.core.content.FileProvider
import java.io.File
import java.util.concurrent.Executors
import org.json.JSONArray
import org.json.JSONObject

/** What the pages may ask of the tablet (mobile/web/src/host.js): files in this app's folder, the file picker and the share sheet. */
class Bridge(private val activity: ComponentActivity) {
    var view: WebView? = null
    private val folder = File(activity.filesDir, "projects").apply { mkdirs() }.canonicalFile
    private val queue = Executors.newSingleThreadExecutor() // one after another, so that a file read after it was written is the new one
    private var picking: Int? = null
    private val picker = activity.registerForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        val id = picking ?: return@registerForActivityResult
        picking = null
        answer(id) { uri?.let(::picked) }
    }

    @JavascriptInterface
    fun call(id: Int, text: String) {
        val what = JSONObject(text)
        if (what.getString("op") == "pick") {
            activity.runOnUiThread {
                picking = id
                picker.launch(arrayOf("application/zip", "application/x-zip-compressed"))
            }
        } else {
            answer(id) { files(what) }
        }
    }

    private fun answer(id: Int, work: () -> Any?) = queue.execute {
        val said = JSONObject()
        try {
            said.put("value", work() ?: JSONObject.NULL)
        } catch (e: Exception) {
            said.put("error", e.message ?: e.toString())
        }
        activity.runOnUiThread { view?.evaluateJavascript("opentexAnswer($id, $said)", null) }
    }

    /** Nothing outside the app's folder, nor the folder itself */
    private fun place(path: String): File {
        val f = File(folder, path).canonicalFile
        require(f.path.startsWith(folder.path + "/")) { "Not a place for a file: $path" }
        return f
    }

    private fun files(what: JSONObject): Any? {
        val path = what.optString("path")
        when (what.getString("op")) {
            "list" -> return JSONArray(folder.walkTopDown().filter { it.isFile }.map {
                JSONObject().put("path", it.relativeTo(folder).path).put("size", it.length()).put("time", it.lastModified() / 1000.0)
            }.toList())
            "read" -> return Base64.encodeToString(place(path).readBytes(), Base64.NO_WRAP)
            "write" -> {
                val to = place(path)
                to.parentFile!!.mkdirs()
                val part = File.createTempFile("write", null, activity.cacheDir)
                part.writeBytes(Base64.decode(what.getString("data"), Base64.DEFAULT))
                check(part.renameTo(to)) { "$path could not be written." }
            }
            "move" -> {
                val to = place(what.getString("to"))
                check(!to.exists()) { "There is a file called ${to.name} already." }
                to.parentFile!!.mkdirs()
                check(place(path).renameTo(to)) { "$path could not be moved." }
            }
            "remove" -> check(place(path).deleteRecursively()) { "$path could not be deleted." }
            "share" -> share(File(path).name, Base64.decode(what.getString("data"), Base64.DEFAULT))
            else -> error("Not understood")
        }
        return null
    }

    private fun share(name: String, data: ByteArray) {
        val dir = File(activity.cacheDir, "share").apply { deleteRecursively(); mkdirs() }
        val file = File(dir, name).apply { writeBytes(data) }
        val uri = FileProvider.getUriForFile(activity, "${activity.packageName}.share", file)
        val send = Intent(Intent.ACTION_SEND).apply {
            type = MimeTypeMap.getSingleton().getMimeTypeFromExtension(file.extension) ?: "application/octet-stream"
            putExtra(Intent.EXTRA_STREAM, uri)
            clipData = ClipData.newRawUri(name, uri)
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        }
        activity.runOnUiThread { activity.startActivity(Intent.createChooser(send, null)) }
    }

    private fun picked(uri: Uri): JSONObject {
        val name = activity.contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { if (it.moveToFirst()) it.getString(0) else null }
        val data = activity.contentResolver.openInputStream(uri)!!.use { it.readBytes() }
        return JSONObject().put("name", name ?: "project.zip").put("data", Base64.encodeToString(data, Base64.NO_WRAP))
    }
}
