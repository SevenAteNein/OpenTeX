package io.github.sevenatenein.opentex

import android.annotation.SuppressLint
import android.net.Uri
import android.os.Bundle
import android.webkit.RenderProcessGoneDetail
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.activity.ComponentActivity
import androidx.activity.OnBackPressedCallback
import androidx.activity.enableEdgeToEdge
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import androidx.webkit.WebViewAssetLoader

/** The pages of mobile/web in a web view that knows nothing but this app: no other address opens in it. */
class MainActivity : ComponentActivity() {
    private lateinit var view: WebView
    private lateinit var bridge: Bridge

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        enableEdgeToEdge()
        bridge = Bridge(this)
        start()
        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() {
                // From a project to all projects, and from there out of the app
                view.evaluateJavascript("document.getElementById('home').hidden ? (document.getElementById('back').click(), true) : false") {
                    if (it != "true") moveTaskToBack(true)
                }
            }
        })
    }

    @SuppressLint("SetJavaScriptEnabled")
    private fun start() {
        val assets = WebViewAssetLoader.Builder().addPathHandler("/", WebViewAssetLoader.AssetsPathHandler(this)).build()
        view = WebView(this)
        view.setBackgroundColor(getColor(R.color.window))
        view.settings.javaScriptEnabled = true
        view.settings.allowFileAccess = false
        view.settings.allowContentAccess = false
        view.webViewClient = object : WebViewClient() {
            override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse? =
                if (request.url.host == HOST) assets.shouldInterceptRequest(request.url) else WebResourceResponse(null, null, null)

            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest) = request.url.host != HOST

            /** Android ends the pages when memory is short. The files are saved; start over. */
            override fun onRenderProcessGone(old: WebView, detail: RenderProcessGoneDetail): Boolean {
                old.destroy()
                start()
                return true
            }
        }
        bridge.view = view
        view.addJavascriptInterface(bridge, "opentexAndroid")
        ViewCompat.setOnApplyWindowInsetsListener(view) { v, insets ->
            val bars = insets.getInsets(WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout() or WindowInsetsCompat.Type.ime())
            v.setPadding(bars.left, bars.top, bars.right, bars.bottom)
            WindowInsetsCompat.CONSUMED
        }
        setContentView(view)
        view.loadUrl(Uri.Builder().scheme("https").authority(HOST).path("index.html").toString())
    }

    override fun onDestroy() {
        view.destroy()
        super.onDestroy()
    }

    companion object {
        const val HOST = "appassets.androidplatform.net" // Google's name for an app's own files; nothing is fetched there
    }
}
