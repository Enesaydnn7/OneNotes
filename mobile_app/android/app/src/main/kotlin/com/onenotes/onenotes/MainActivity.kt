package com.onenotes.onenotes

import android.content.Intent
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel

/**
 * Kurum girişi (Microsoft) bitince sayfa onenotes://giris-tamam?code=... açar.
 * Etkinlik singleTask olduğu için bağlantı onNewIntent ile gelir; tek kullanımlık
 * kod Flutter'a "onenotes/giris" kanalından iletilir. Kod yalnız bu telefona
 * gelir; uygulama onu kendi doğrulayıcısıyla oturuma çevirir.
 */
class MainActivity : FlutterActivity() {
    private var channel: MethodChannel? = null
    private var pending: String? = null

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        channel = MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "onenotes/giris")
        channel?.setMethodCallHandler { call, result ->
            if (call.method == "bekleyenBaglanti") {
                result.success(pending)
                pending = null
            } else {
                result.notImplemented()
            }
        }
        pending = loginLink(intent)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        val link = loginLink(intent) ?: return
        val target = channel
        if (target == null) pending = link else target.invokeMethod("baglanti", link)
    }

    private fun loginLink(intent: Intent?): String? {
        val data = intent?.data ?: return null
        return if (data.scheme == "onenotes" && data.host == "giris-tamam") data.toString() else null
    }
}
