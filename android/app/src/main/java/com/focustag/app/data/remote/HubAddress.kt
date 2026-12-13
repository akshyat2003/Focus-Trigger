package com.focustag.app.data.remote

import java.io.InterruptedIOException
import java.net.ConnectException
import java.net.NoRouteToHostException
import java.net.SocketTimeoutException
import java.net.URI
import java.net.UnknownHostException
import java.security.MessageDigest
import java.security.cert.CertPathValidatorException
import java.security.cert.CertificateException
import java.security.cert.X509Certificate
import javax.net.ssl.SSLException
import javax.net.ssl.SSLHandshakeException
import javax.net.ssl.SSLPeerUnverifiedException

/**
 * The hub address and the reasons a connection to it fails. Pure JVM code, so it can be
 * unit tested without a device.
 */
object HubAddress {
    const val DEFAULT_PORT = 8443

    /**
     * Normalizes what the student typed or the QR code carried. A plain IP or hostname
     * typed by hand gets https:// and the hub's default port; a full URL is kept as given.
     */
    fun normalize(raw: String): String {
        var s = raw.trim().trimEnd('/')
        require(s.isNotEmpty()) { "Server address is required" }
        if (s.startsWith("http://", ignoreCase = true)) {
            throw IllegalArgumentException("Plain HTTP is not allowed. Use the https:// address of the FocusTag hub.")
        }
        if (!s.startsWith("https://", ignoreCase = true)) {
            s = "https://$s"
            val uri = runCatching { URI(s) }.getOrNull()
            if (uri != null && uri.host != null && uri.port == -1 && uri.path.isNullOrEmpty()) {
                s = "$s:$DEFAULT_PORT"
            }
        }
        val uri = runCatching { URI(s) }.getOrNull()
        require(uri?.host != null) { "\"${raw.trim()}\" is not a valid hub address. Example: https://192.168.1.20:8443" }
        return s
    }

    /** SHA-256 of the certificate, as AA:BB:CC… (the hub's `pairing-check` prints the same). */
    fun fingerprint(cert: X509Certificate): String =
        MessageDigest.getInstance("SHA-256").digest(cert.encoded).joinToString(":") { "%02X".format(it) }

    fun shortFingerprint(full: String?): String? = full?.split(":")?.take(6)?.joinToString(":")

    /**
     * Turns a connection failure into something a student or administrator can act on.
     * [caFingerprint] is the CA this app was built with.
     */
    fun describe(e: Throwable, serverUrl: String, caFingerprint: String?): String {
        val uri = runCatching { URI(serverUrl) }.getOrNull()
        val host = uri?.host ?: serverUrl
        val port = uri?.port?.takeIf { it > 0 } ?: 443
        val ca = shortFingerprint(caFingerprint)?.let { " (app CA $it…)" } ?: ""
        val chain = generateSequence(e) { it.cause }.take(8).toList()
        fun <T : Throwable> find(type: Class<T>): T? = chain.firstNotNullOfOrNull { if (type.isInstance(it)) type.cast(it) else null }

        if (e is ApiException) {
            return when {
                e.httpCode == 404 && e.code == null ->
                    "Reached $host:$port, but it did not answer like a FocusTag hub (HTTP 404). Check the port."
                else -> e.message ?: "HTTP ${e.httpCode}"
            }
        }
        find(SSLPeerUnverifiedException::class.java)?.let {
            return "The hub's certificate is not valid for \"$host\". On the Pi, reissue it so it names this address " +
                "(tools/gen_site_ca.py --out data/tls --${if (looksLikeIp(host)) "ip" else "dns"} $host) and restart the hub."
        }
        if (find(CertPathValidatorException::class.java) != null ||
            (find(SSLHandshakeException::class.java) != null && find(CertificateException::class.java) != null) ||
            chain.any { it.message?.contains("trust anchor", ignoreCase = true) == true }
        ) {
            return "The hub's certificate was not issued by the CA built into this app$ca. " +
                "The Pi must use the same ca.pem/ca.key the app was built with (or rebuild the app with the Pi's ca.pem)."
        }
        find(UnknownHostException::class.java)?.let {
            return if (host.endsWith(".local", ignoreCase = true)) {
                "This phone cannot look up \"$host\" (.local names often do not work on Android). " +
                    "Use the Pi's IP address instead, e.g. https://192.168.1.20:$DEFAULT_PORT. The hub's certificate must list that IP."
            } else {
                "This phone cannot look up \"$host\". Check the address, or use the Pi's IP address."
            }
        }
        if (find(ConnectException::class.java) != null && find(NoRouteToHostException::class.java) == null &&
            chain.any { it.message?.contains("refused", ignoreCase = true) == true }
        ) {
            return "Nothing is accepting connections at $host:$port. Check the hub is running, listens on 0.0.0.0 " +
                "(not 127.0.0.1) and uses port $port."
        }
        if (find(SocketTimeoutException::class.java) != null || find(NoRouteToHostException::class.java) != null ||
            find(ConnectException::class.java) != null || find(InterruptedIOException::class.java) != null
        ) {
            return "No answer from $host:$port. Put the phone on the same Wi-Fi as the Pi (not mobile data, and not a " +
                "guest network that keeps devices apart) and allow port $port through the Pi's firewall."
        }
        find(SSLException::class.java)?.let {
            return "Secure connection to $host:$port failed (${it.message}). Make sure the hub is started with HTTPS " +
                "(uvicorn --ssl-keyfile data/tls/server.key --ssl-certfile data/tls/server.pem)."
        }
        return e.message ?: e.javaClass.simpleName
    }

    private fun looksLikeIp(host: String): Boolean =
        host.matches(Regex("""\d{1,3}(\.\d{1,3}){3}""")) || host.contains(':')
}
