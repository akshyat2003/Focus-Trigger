package com.focustag.app.personal

import kotlinx.serialization.Serializable

/** Which experience the phone runs. Chosen once on first launch. */
@Serializable
enum class AppMode { ORGANIZATION, PERSONAL }

object PersonalMode {
    /** Enforcement owner id for personal sessions (org sessions use the enrolled device id). */
    const val OWNER_ID = "personal"
    const val ZONE_ID = "personal"

    /** "Lost my tag" unlock: available this long after it is requested. */
    const val EMERGENCY_DELAY_MS = 15 * 60 * 1000L

    /** Local history kept for Insights. */
    const val MAX_SESSIONS = 200

    /** Ignore repeat reads of the same tag inside this window (one tap = one toggle). */
    const val TAP_DEBOUNCE_MS = 3_000L

    /**
     * Always locked during a personal session on top of what the user picks,
     * so the lock cannot be switched off from Settings. The enforcement
     * strategy also always locks app installers, file managers and message apps
     * (same as organization mode).
     */
    val ALWAYS_LOCKED: Set<String> = setOf("com.android.settings")
}

@Serializable
enum class EndReason { TAG, EMERGENCY, SYSTEM }

/** One personal focus session. Stays on the phone; never sent anywhere. */
@Serializable
data class FocusSession(
    val id: String,
    val startedAt: Long,
    val endedAt: Long? = null,
    val endedBy: EndReason? = null,
    /** package -> how many times the lock bounced it during this session */
    val attempts: Map<String, Int> = emptyMap(),
) {
    fun durationMs(now: Long): Long = ((endedAt ?: now) - startedAt).coerceAtLeast(0)
    val attemptCount: Int get() = attempts.values.sum()
}

/**
 * The user's own tag. Only salted hashes are stored: of the tag's hardware UID
 * and of the random token FocusTag writes onto the tag (when it is writable).
 */
@Serializable
data class TagRegistration(
    val salt: String,
    val uidHash: String? = null,
    val tokenHash: String? = null,
    val registeredAt: Long,
)

@Serializable
data class PersonalState(
    val mode: AppMode? = null,
    val consent: Boolean = false,
    val tag: TagRegistration? = null,
    /** Packages the user locks. null until they edit the list: suggested defaults apply. */
    val selected: Set<String>? = null,
    val emergencyRequestedAt: Long? = null,
    val active: FocusSession? = null,
    val history: List<FocusSession> = emptyList(),
)

/** Suggested apps to lock the first time (the user can change the list). */
object PersonalDefaults {
    // ApplicationInfo.CATEGORY_* values (kept here so this stays JVM-testable).
    private const val CATEGORY_GAME = 0
    private const val CATEGORY_VIDEO = 2
    private const val CATEGORY_SOCIAL = 4
    private const val CATEGORY_NEWS = 5

    val knownDistracting: Set<String> = setOf(
        "com.instagram.android",
        "com.zhiliaoapp.musically", // TikTok
        "com.ss.android.ugc.trill", // TikTok (some regions)
        "com.facebook.katana",
        "com.facebook.lite",
        "com.google.android.youtube",
        "com.twitter.android",
        "com.snapchat.android",
        "com.reddit.frontpage",
        "com.pinterest",
        "com.netflix.mediaclient",
        "com.amazon.avod.thirdpartyclient", // Prime Video
        "in.startv.hotstar",
        "tv.twitch.android.app",
    )

    fun isSuggested(packageName: String, category: Int): Boolean =
        packageName in knownDistracting ||
            category == CATEGORY_GAME || category == CATEGORY_VIDEO ||
            category == CATEGORY_SOCIAL || category == CATEGORY_NEWS
}
