package com.jdene.godwatch

import android.annotation.SuppressLint
import android.app.Activity
import android.graphics.Color
import android.os.Build
import android.os.Bundle
import android.view.View
import android.view.WindowInsets
import android.view.WindowInsetsController
import android.view.WindowManager
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.webkit.WebViewAssetLoader

/**
 * 신 관전 (God Watch) — 전체 화면 WebView 한 장.
 *
 * 체험의 본체는 `assets/www/index.html` (Three.js 신 관전 3D 샌드박스) 이고,
 * 이 액티비티는 그것을 화면 가득 띄우고 뒤로가기·몰입형 전체화면·저장 호출만 맡습니다.
 */
class MainActivity : Activity() {

    private lateinit var webView: WebView
    private var pageReady = false

    /** assets/ 를 https 출처로 제공합니다. file:// 보다 localStorage 저장이 확실합니다. */
    private val assetLoader: WebViewAssetLoader by lazy {
        WebViewAssetLoader.Builder()
            .setDomain(DOMAIN)
            .addPathHandler("/assets/", WebViewAssetLoader.AssetsPathHandler(this))
            .build()
    }

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        hideSystemBars()

        webView = WebView(this).apply {
            setBackgroundColor(Color.parseColor("#070B14"))
            overScrollMode = View.OVER_SCROLL_NEVER
            isVerticalScrollBarEnabled = false
            isHorizontalScrollBarEnabled = false

            settings.apply {
                javaScriptEnabled = true
                // 문명 자동 저장(localStorage)을 위해 반드시 필요합니다.
                domStorageEnabled = true
                databaseEnabled = true
                allowFileAccess = false
                allowContentAccess = false
                cacheMode = WebSettings.LOAD_DEFAULT
                mediaPlaybackRequiresUserGesture = false
                useWideViewPort = true
                loadWithOverviewMode = false
                textZoom = 100
                builtInZoomControls = false
                displayZoomControls = false
                setSupportZoom(false)
            }

            // 웹 쪽 console.log 를 logcat 으로 넘겨 디버깅을 돕습니다.
            webChromeClient = object : WebChromeClient() {
                override fun onConsoleMessage(
                    consoleMessage: android.webkit.ConsoleMessage
                ): Boolean {
                    android.util.Log.d(
                        "GodWatch",
                        "${consoleMessage.message()} (${consoleMessage.sourceId()}:${consoleMessage.lineNumber()})"
                    )
                    return true
                }
            }

            webViewClient = object : WebViewClient() {
                override fun shouldInterceptRequest(
                    view: WebView,
                    request: WebResourceRequest
                ): WebResourceResponse? = assetLoader.shouldInterceptRequest(request.url)

                override fun onPageFinished(view: WebView?, url: String?) {
                    pageReady = true
                }
            }

            loadUrl(PAGE_URL)
        }

        if (BuildConfig.DEBUG) {
            @Suppress("DEPRECATION")
            WebView.setWebContentsDebuggingEnabled(true)
        }

        setContentView(webView)
    }

    /** 상태 표시줄·내비게이션 바를 숨겨 게임 화면을 가득 채웁니다. */
    private fun hideSystemBars() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            window.setDecorFitsSystemWindows(false)
            window.insetsController?.let { controller ->
                controller.hide(WindowInsets.Type.systemBars())
                controller.systemBarsBehavior =
                    WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
            }
        } else {
            @Suppress("DEPRECATION")
            window.decorView.systemUiVisibility = (
                View.SYSTEM_UI_FLAG_LAYOUT_STABLE
                    or View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION
                    or View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN
                    or View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
                    or View.SYSTEM_UI_FLAG_FULLSCREEN
                    or View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY
                )
        }
    }

    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        if (hasFocus) hideSystemBars()
    }

    /**
     * 뒤로가기: 웹 쪽이 먼저 처리할 수 있으면(팝업 닫기 등) 그대로 두고,
     * 처리하지 못했을 때만 앱을 나갑니다.
     */
    @Deprecated("Deprecated in Java")
    override fun onBackPressed() {
        if (!pageReady) {
            finish()
            return
        }
        webView.evaluateJavascript(
            "(window.godwatchBack && window.godwatchBack()) ? 'handled' : 'pass'"
        ) { result ->
            if (result?.contains("handled") != true) finish()
        }
    }

    override fun onPause() {
        // 백그라운드로 갈 때 문명 상태를 한 번 저장합니다.
        if (pageReady) {
            webView.evaluateJavascript(
                "window.godwatchSave && window.godwatchSave()", null
            )
        }
        webView.onPause()
        super.onPause()
    }

    override fun onResume() {
        super.onResume()
        webView.onResume()
        hideSystemBars()
    }

    override fun onDestroy() {
        webView.destroy()
        super.onDestroy()
    }

    private companion object {
        const val DOMAIN = "appassets.androidplatform.net"
        const val PAGE_URL = "https://$DOMAIN/assets/www/index.html"
    }
}
