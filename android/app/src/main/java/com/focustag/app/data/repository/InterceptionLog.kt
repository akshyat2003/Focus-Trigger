package com.focustag.app.data.repository

import android.content.Context

/**
 * Local stand-in for the classroom app's interception analytics: counts how
 * often the lock bounced the student in the current session. Kept on the
 * phone only (PRD 15.3: no usage data leaves the device).
 */
object InterceptionLog {
    private const val PREFS = "focus_interceptions"
    private const val KEY_SESSION = "session_id"
    private const val KEY_COUNT = "count"
    private const val KEY_LAST_PKG = "last_package"
    private const val KEY_LAST_AT = "last_at"

    data class Summary(val sessionId: String?, val count: Int, val lastPackage: String?, val lastAt: Long)

    fun record(context: Context, sessionId: String, packageName: String) {
        val p = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        val sameSession = p.getString(KEY_SESSION, null) == sessionId
        val count = if (sameSession) p.getInt(KEY_COUNT, 0) + 1 else 1
        p.edit()
            .putString(KEY_SESSION, sessionId)
            .putInt(KEY_COUNT, count)
            .putString(KEY_LAST_PKG, packageName)
            .putLong(KEY_LAST_AT, System.currentTimeMillis())
            .apply()
    }

    fun summary(context: Context): Summary {
        val p = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        return Summary(
            p.getString(KEY_SESSION, null),
            p.getInt(KEY_COUNT, 0),
            p.getString(KEY_LAST_PKG, null),
            p.getLong(KEY_LAST_AT, 0L)
        )
    }
}
