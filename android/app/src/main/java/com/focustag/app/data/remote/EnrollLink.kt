package com.focustag.app.data.remote

import java.net.URI
import java.net.URLDecoder

/**
 * What an enrollment QR code holds: the dashboard encodes
 * focustag://enroll?server=https%3A%2F%2F192.168.1.20%3A8443&code=ABCD-EFGH-JKLM
 * (its JSON form {"v":1,"server":"…","code":"…"} is accepted too). Pure JVM code.
 */
object EnrollLink {
    data class Parsed(val server: String, val code: String?)

    fun parse(text: String?): Parsed? {
        val raw = text?.trim().orEmpty()
        if (raw.isEmpty()) return null
        if (raw.startsWith("{")) return parseJson(raw)
        val uri = runCatching { URI(raw) }.getOrNull() ?: return null
        if (!uri.scheme.equals("focustag", ignoreCase = true) || !uri.host.equals("enroll", ignoreCase = true)) return null
        val params = (uri.rawQuery ?: "").split('&').mapNotNull { part ->
            val i = part.indexOf('=')
            if (i <= 0) null else part.substring(0, i) to URLDecoder.decode(part.substring(i + 1), "UTF-8")
        }.toMap()
        val server = params["server"]?.trim()?.takeIf { it.isNotEmpty() } ?: return null
        return Parsed(server, params["code"]?.trim()?.uppercase()?.takeIf { it.isNotEmpty() })
    }

    private fun parseJson(raw: String): Parsed? {
        fun field(name: String): String? =
            Regex("\"$name\"\\s*:\\s*\"([^\"]*)\"").find(raw)?.groupValues?.get(1)?.trim()?.takeIf { it.isNotEmpty() }
        val server = field("server") ?: return null
        return Parsed(server, field("code")?.uppercase())
    }
}
