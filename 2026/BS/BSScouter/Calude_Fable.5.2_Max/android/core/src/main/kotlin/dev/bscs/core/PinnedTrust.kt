// 🤖 AI 作成 (Claude Fable 5.2): 自己署名証明書の検証 (QR で受け取った公開鍵ピンと一致する証明書だけを信頼する)
package dev.bscs.core

import java.security.MessageDigest
import java.security.SecureRandom
import java.security.cert.CertificateException
import java.security.cert.X509Certificate
import java.util.Base64
import javax.net.ssl.SSLContext
import javax.net.ssl.SSLSocketFactory
import javax.net.ssl.X509TrustManager
import okhttp3.OkHttpClient

object PinnedTrust {
    /** 証明書の公開鍵 (SubjectPublicKeyInfo) の SHA-256 を base64url (= なし) で返す。サーバの表示と同じ形式。 */
    fun spkiPin(cert: X509Certificate): String {
        val digest = MessageDigest.getInstance("SHA-256").digest(cert.publicKey.encoded)
        return Base64.getUrlEncoder().withoutPadding().encodeToString(digest)
    }

    fun matches(cert: X509Certificate, pin: String): Boolean =
        MessageDigest.isEqual(spkiPin(cert).toByteArray(Charsets.US_ASCII), pin.trim().trimEnd('=').toByteArray(Charsets.US_ASCII))

    /** ピンと一致する証明書だけを通す。認証局による検証は行わない (自己署名のため)。 */
    class Manager(private val pin: String) : X509TrustManager {
        override fun checkClientTrusted(chain: Array<out X509Certificate>?, authType: String?) {
            throw CertificateException("クライアント証明書は使いません")
        }

        override fun checkServerTrusted(chain: Array<out X509Certificate>?, authType: String?) {
            val leaf = chain?.firstOrNull() ?: throw CertificateException("証明書がありません")
            leaf.checkValidity()
            if (!matches(leaf, pin)) throw CertificateException("証明書が QR コードの情報と一致しません (別のサーバの可能性)")
        }

        override fun getAcceptedIssuers(): Array<X509Certificate> = emptyArray()
    }

    fun socketFactory(manager: X509TrustManager): SSLSocketFactory {
        val ctx = SSLContext.getInstance("TLS")
        ctx.init(null, arrayOf(manager), SecureRandom())
        return ctx.socketFactory
    }

    /**
     * 接続先に合わせた HTTP クライアントの設定。
     * ピンがあればその証明書だけを信頼し、なければ端末が信頼する認証局での通常の検証に任せる。
     */
    fun configure(builder: OkHttpClient.Builder, pin: String?): OkHttpClient.Builder {
        if (pin.isNullOrEmpty()) return builder
        val manager = Manager(pin)
        builder.sslSocketFactory(socketFactory(manager), manager)
        // 証明書そのものをピンで確かめているので、ホスト名の代わりに同じ確認を行う (IP が変わっても使える)
        builder.hostnameVerifier { _, session ->
            val cert = session.peerCertificates.firstOrNull() as? X509Certificate
            cert != null && matches(cert, pin)
        }
        return builder
    }
}
