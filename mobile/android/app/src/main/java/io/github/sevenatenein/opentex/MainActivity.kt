package io.github.sevenatenein.opentex

import android.annotation.SuppressLint
import android.content.Intent
import android.graphics.ColorMatrixColorFilter
import android.net.Uri
import android.os.Bundle
import android.view.Gravity
import android.view.View
import android.webkit.RenderProcessGoneDetail
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.FrameLayout
import android.widget.ImageView
import androidx.activity.ComponentActivity
import androidx.activity.OnBackPressedCallback
import androidx.activity.enableEdgeToEdge
import androidx.core.graphics.Insets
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
        if (state == null) opened(intent)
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

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        opened(intent)
        view.evaluateJavascript("globalThis.opentexIncoming?.()", null)
    }

    /** The pages ask for it when they are ready. */
    private fun opened(intent: Intent?) {
        if (intent?.action == Intent.ACTION_VIEW || intent?.action == Intent.ACTION_EDIT) bridge.incoming = intent.data
    }

    @SuppressLint("SetJavaScriptEnabled")
    private fun start() {
        val assets = WebViewAssetLoader.Builder().addPathHandler("/", WebViewAssetLoader.AssetsPathHandler(this)).build()
        view = WebView(this)
        view.setBackgroundColor(getColor(R.color.window))
        view.settings.javaScriptEnabled = true
        view.settings.domStorageEnabled = true // for what is chosen in the settings
        view.settings.allowFileAccess = false
        view.settings.allowContentAccess = false
        view.webViewClient = object : WebViewClient() {
            override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse? =
                when {
                    request.url.host == HOST -> assets.shouldInterceptRequest(request.url)
                    // These go online: the look for a new version, and co-working's relays, which can be anybody's own.
                    request.url.host == GITHUB || request.url.scheme == "https" && RELAY.matches(request.url.path.orEmpty()) -> null
                    else -> WebResourceResponse(null, null, null)
                }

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
        val cover = cover()
        setContentView(FrameLayout(this).apply {
            addView(view)
            addView(cover)
        })
        bridge.shown = { cover.animate().alpha(0f).setDuration(250).withEndAction { cover.visibility = View.GONE } }
        cover.postDelayed({ bridge.shown?.invoke() }, 15_000) // whatever the pages say
        view.loadUrl(Uri.Builder().scheme("https").authority(HOST).path("index.html").toString())
    }

    /** The first moment of the pages' own start (splash.js), until they show it: a sheet, and the logo in the corner of a page of 768 by 1056. */
    private fun cover(): View = FrameLayout(this).apply {
        background = getDrawable(R.drawable.sheet)?.mutate()?.apply {
            // The colours that go with another accent (mobile/web/src/oklch.js): nine factors, row by row
            val m = getSharedPreferences("start", 0).getString("tint", "").orEmpty().split(",").mapNotNull { it.toFloatOrNull() }
            if (m.size == 9) colorFilter = ColorMatrixColorFilter(floatArrayOf(m[0], m[1], m[2], 0f, 0f, m[3], m[4], m[5], 0f, 0f, m[6], m[7], m[8], 0f, 0f, 0f, 0f, 0f, 1f, 0f))
        }
        val logo = ImageView(context).apply { setImageResource(R.drawable.logo) }
        addView(logo, FrameLayout.LayoutParams(0, 0, Gravity.BOTTOM or Gravity.RIGHT))
        fun fit(bars: Insets) {
            val scale = minOf((width - bars.left - bars.right) / 768f, (height - bars.top - bars.bottom) / 1056f)
            logo.layoutParams = FrameLayout.LayoutParams((540 * scale).toInt(), (384 * scale).toInt(), Gravity.BOTTOM or Gravity.RIGHT).apply { setMargins(0, 0, bars.right, bars.bottom) }
        }
        addOnLayoutChangeListener { _, left, top, right, bottom, oldLeft, oldTop, oldRight, oldBottom ->
            if (right - left != oldRight - oldLeft || bottom - top != oldBottom - oldTop) {
                val bars = ViewCompat.getRootWindowInsets(this)?.getInsets(WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout())
                post { fit(bars ?: Insets.NONE) }
            }
        }
    }

    override fun onDestroy() {
        view.destroy()
        super.onDestroy()
    }

    companion object {
        const val HOST = "appassets.androidplatform.net" // Google's name for an app's own files; nothing is fetched there
        const val GITHUB = "api.github.com"
        val RELAY = Regex("/(ping|relay|generate_204|pkarr/.*)")
    }
}
