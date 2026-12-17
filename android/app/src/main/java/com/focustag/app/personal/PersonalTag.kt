package com.focustag.app.personal

import java.net.URI
import java.security.MessageDigest
import java.security.SecureRandom
import java.util.Base64

/**
 * Recognising the user's own tag (pure logic, no Android types).
 *
 * At registration FocusTag writes `focustag://tag?k=<random token>` onto the
 * tag when it can (empty or already-FocusTag tags only). A later tap matches if
 * either the tag's UID or that token matches what was registered, so read-only
 * tags (UID only) and tags with randomised UIDs (token only) both work.
 */
object PersonalTag {
    const val SCHEME = "focustag"
    const val HOST = "tag"
    private val TOKEN = Regex("^[A-Za-z0-9_-]{16,128}$")

    fun uriFor(token: String): String = "$SCHEME://$HOST?k=$token"

    /** The token from a `focustag://tag?k=...` URI, or null for anything else. */
    fun tokenFrom(uri: String?): String? {
        if (uri.isNullOrBlank()) return null
        val u = runCatching { URI(uri.trim()) }.getOrNull() ?: return null
        if (!SCHEME.equals(u.scheme, ignoreCase = true) || !HOST.equals(u.host, ignoreCase = true)) return null
        val k = u.rawQuery?.split('&')
            ?.firstOrNull { it.startsWith("k=") }
            ?.removePrefix("k=")
            ?: return null
        return k.takeIf { TOKEN.matches(it) }
    }

    fun newToken(random: SecureRandom = SecureRandom()): String = randomB64(random, 24)

    fun newSalt(random: SecureRandom = SecureRandom()): String = randomB64(random, 16)

    /** A UID of all zero bytes (or none) identifies nothing. */
    fun usableUid(uid: ByteArray?): ByteArray? = uid?.takeIf { it.isNotEmpty() && it.any { b -> b.toInt() != 0 } }

    fun hash(salt: String, value: ByteArray): String {
        val md = MessageDigest.getInstance("SHA-256")
        md.update(salt.toByteArray(Charsets.UTF_8))
        md.update(0)
        md.update(value)
        return md.digest().joinToString("") { "%02x".format(it) }
    }

    /** null when the tag offers nothing to recognise it by. */
    fun register(uid: ByteArray?, token: String?, salt: String, now: Long): TagRegistration? {
        val u = usableUid(uid)
        val t = token?.takeIf { TOKEN.matches(it) }
        if (u == null && t == null) return null
        return TagRegistration(
            salt = salt,
            uidHash = u?.let { hash(salt, it) },
            tokenHash = t?.let { hash(salt, it.toByteArray(Charsets.UTF_8)) },
            registeredAt = now,
        )
    }

    fun matches(reg: TagRegistration, uid: ByteArray?, token: String?): Boolean {
        val u = usableUid(uid)
        if (u != null && reg.uidHash != null && same(reg.uidHash, hash(reg.salt, u))) return true
        val t = token?.takeIf { TOKEN.matches(it) }
        if (t != null && reg.tokenHash != null &&
            same(reg.tokenHash, hash(reg.salt, t.toByteArray(Charsets.UTF_8)))
        ) return true
        return false
    }

    private fun same(a: String, b: String) =
        MessageDigest.isEqual(a.toByteArray(Charsets.US_ASCII), b.toByteArray(Charsets.US_ASCII))

    private fun randomB64(random: SecureRandom, bytes: Int): String {
        val b = ByteArray(bytes).also(random::nextBytes)
        return Base64.getUrlEncoder().withoutPadding().encodeToString(b)
    }
}
