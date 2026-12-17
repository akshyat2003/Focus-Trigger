package com.focustag.app.personal

import android.nfc.NdefMessage
import android.nfc.NdefRecord
import android.nfc.Tag
import android.nfc.tech.Ndef
import android.nfc.tech.NdefFormatable
import android.util.Log

/** Reading and (carefully) writing the FocusTag token on an NFC tag. */
object NfcTagIO {
    private const val TAG = "NfcTagIO"
    private const val APP_PACKAGE = "com.focustag.app"

    fun tokenFrom(messages: Array<NdefMessage>?): String? =
        messages.orEmpty().asSequence()
            .flatMap { it.records.asSequence() }
            .mapNotNull { r -> runCatching { r.toUri()?.toString() }.getOrNull() }
            .mapNotNull { PersonalTag.tokenFrom(it) }
            .firstOrNull()

    /** The token already on the tag (from the NDEF data read during discovery). */
    fun readToken(tag: Tag): String? =
        runCatching { Ndef.get(tag)?.cachedNdefMessage }.getOrNull()?.let { tokenFrom(arrayOf(it)) }

    /**
     * Writes `focustag://tag?k=<token>` plus an Android Application Record, so
     * tapping the tag opens FocusTag. Only touches tags that are blank or
     * already carry a FocusTag token: never overwrites someone else's data.
     * Best effort: false when the tag is read-only, too small or foreign.
     */
    fun writeToken(tag: Tag, token: String): Boolean {
        val message = NdefMessage(
            arrayOf(
                NdefRecord.createUri(PersonalTag.uriFor(token)),
                NdefRecord.createApplicationRecord(APP_PACKAGE),
            )
        )
        Ndef.get(tag)?.let { ndef ->
            if (!isBlankOrOurs(ndef.cachedNdefMessage)) return false
            return runCatching {
                ndef.connect()
                try {
                    if (!ndef.isWritable || ndef.maxSize < message.byteArrayLength) false
                    else { ndef.writeNdefMessage(message); true }
                } finally {
                    runCatching { ndef.close() }
                }
            }.onFailure { Log.w(TAG, "NDEF write failed: ${it.message}") }.getOrDefault(false)
        }
        NdefFormatable.get(tag)?.let { f ->
            return runCatching {
                f.connect()
                try { f.format(message); true } finally { runCatching { f.close() } }
            }.onFailure { Log.w(TAG, "NDEF format failed: ${it.message}") }.getOrDefault(false)
        }
        return false
    }

    private fun isBlankOrOurs(msg: NdefMessage?): Boolean {
        if (msg == null) return true
        val records = msg.records.filter { it.tnf != NdefRecord.TNF_EMPTY }
        if (records.isEmpty()) return true
        return tokenFrom(arrayOf(msg)) != null
    }
}
