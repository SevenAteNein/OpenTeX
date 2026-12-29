package io.github.sevenatenein.opentex

import android.content.ClipData
import android.content.Intent
import android.net.Uri
import android.provider.DocumentsContract
import android.provider.DocumentsContract.Document
import android.provider.OpenableColumns
import android.util.Base64
import android.view.WindowManager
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

/** What the pages may ask of the tablet (mobile/web/src/host.js): files in this app's folder, the file picker, and the share sheet. */
class Bridge(private val activity: ComponentActivity) {
    var view: WebView? = null
    private val folder = File(activity.filesDir, "projects").apply { mkdirs() }.canonicalFile
    private val queue = Executors.newSingleThreadExecutor() // one after another, so that a file read after it was written is the new one
    private var picking: Int? = null
    private val picker = activity.registerForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        val id = picking ?: return@registerForActivityResult
        picking = null
        answer(id) { uri?.let { picked(it, "project.zip") } }
    }
    private val folderPicker = activity.registerForActivityResult(ActivityResultContracts.OpenDocumentTree()) { uri ->
        val id = picking ?: return@registerForActivityResult
        picking = null
        answer(id) { uri?.let(::adopt) }
    }
    var shown: (() -> Unit)? = null // the pages' own start is on the screen
    @Volatile var incoming: Uri? = null // a file that this app was opened with

    @JavascriptInterface
    fun call(id: Int, text: String) {
        val what = JSONObject(text)
        when (what.getString("op")) {
            "shown" -> activity.runOnUiThread { shown?.invoke() }
            "tint" -> { // the accent's colours, for the first picture of the next start
                activity.getSharedPreferences("start", 0).edit().putString("tint", what.getString("path")).apply()
                answer(id) { null }
            }
            "pick" -> activity.runOnUiThread {
                picking = id
                picker.launch(arrayOf("application/zip", "application/x-zip-compressed"))
            }
            "picture" -> activity.runOnUiThread {
                picking = id
                picker.launch(arrayOf("image/*", "application/pdf"))
            }
            "folder" -> activity.runOnUiThread {
                picking = id
                folderPicker.launch(null)
            }
            "incoming" -> answer(id) { incoming?.let { incoming = null; picked(it, "document.tex") } }
            "awake" -> { // while co-working: a tablet that sleeps drops out
                val on = what.getString("path").isNotEmpty()
                activity.runOnUiThread {
                    if (on) activity.window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
                    else activity.window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
                }
                answer(id) { null }
            }
            "visit" -> {
                val url = Uri.parse(what.getString("path"))
                if (url.scheme == "https" && url.host in setOf("github.com", "www.github.com", "hosted.weblate.org")) activity.runOnUiThread { runCatching { activity.startActivity(Intent(Intent.ACTION_VIEW, url)) } }
                answer(id) { null }
            }
            else -> answer(id) { files(what) }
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

    /** Copies a folder among the projects and returns its name there. */
    private fun adopt(tree: Uri): String {
        val top = DocumentsContract.getTreeDocumentId(tree)
        val found = mutableListOf<Pair<String, Uri>>()
        var size = 0L
        fun look(id: String, path: String) {
            val columns = arrayOf(Document.COLUMN_DOCUMENT_ID, Document.COLUMN_DISPLAY_NAME, Document.COLUMN_MIME_TYPE, Document.COLUMN_SIZE)
            activity.contentResolver.query(DocumentsContract.buildChildDocumentsUriUsingTree(tree, id), columns, null, null, null)?.use {
                while (it.moveToNext()) {
                    val name = it.getString(1).replace('/', '_')
                    if (name == ".git" || name == ".." || name == ".") continue
                    if (it.getString(2) == Document.MIME_TYPE_DIR) {
                        look(it.getString(0), "$path$name/")
                    } else {
                        size += it.getLong(3)
                        check(size <= 500_000_000) { "This folder is larger than 500 MB. Choose the folder of a single project." }
                        found += "$path$name" to DocumentsContract.buildDocumentUriUsingTree(tree, it.getString(0))
                    }
                }
            }
        }
        look(top, "")
        check(found.any { it.first.substringAfterLast('.').lowercase() in setOf("tex", "typ") }) { "There is no .tex or .typ file in this folder." }
        val title = name(DocumentsContract.buildDocumentUriUsingTree(tree, top))?.replace('/', '_')?.trim('.', ' ')?.ifEmpty { null } ?: "Project"
        val names = generateSequence(1) { it + 1 }.map { if (it == 1) title else "$title $it" }
        val root = names.map { place(it) }.first { !it.exists() }
        for ((path, uri) in found) {
            val to = place("${root.name}/$path")
            to.parentFile!!.mkdirs()
            activity.contentResolver.openInputStream(uri)!!.use { from -> to.outputStream().use { from.copyTo(it) } }
        }
        return root.name
    }

    private fun name(uri: Uri): String? =
        activity.contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { if (it.moveToFirst()) it.getString(0) else null }

    private fun picked(uri: Uri, otherwise: String): JSONObject {
        val data = activity.contentResolver.openInputStream(uri)!!.use { it.readBytes() }
        return JSONObject().put("name", name(uri) ?: otherwise).put("data", Base64.encodeToString(data, Base64.NO_WRAP))
    }
}
