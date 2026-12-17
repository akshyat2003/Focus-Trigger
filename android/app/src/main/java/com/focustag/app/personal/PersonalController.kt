package com.focustag.app.personal

import android.content.Context
import android.nfc.NdefMessage
import android.nfc.Tag
import android.util.Log
import com.focustag.app.data.model.AppCategory
import com.focustag.app.data.repository.AppInventoryRepository
import com.focustag.app.domain.Capabilities
import com.focustag.app.domain.EnforcementCoordinator
import com.focustag.app.domain.EnforcementCoordinatorHub
import com.focustag.app.domain.NotificationReplyGuard
import com.focustag.app.domain.UninstallGuard
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import java.util.UUID

/** What happened on the last tag tap, for the Focus screen. */
data class TagEvent(val kind: Kind, val message: String, val at: Long = System.currentTimeMillis()) {
    enum class Kind { LOCKED, UNLOCKED, REGISTERED, WRONG_TAG, ERROR }
}

data class PickerApp(val packageName: String, val label: String, val suggested: Boolean)

/**
 * Personal mode: the user's own NFC tag locks and unlocks the apps they chose.
 * Uses the same enforcement as organization mode (EnforcementCoordinator +
 * Accessibility), owned by [PersonalMode.OWNER_ID] instead of an enrolled
 * device. Nothing here talks to a hub or a dashboard.
 */
class PersonalController(context: Context, private val scope: CoroutineScope) {
    private val ctx = context.applicationContext
    val store = PersonalStore(ctx)

    private val _event = MutableStateFlow<TagEvent?>(null)
    val event: StateFlow<TagEvent?> = _event.asStateFlow()

    /** True while the "register your tag" screen is open: the next tap registers. */
    val registering = MutableStateFlow(false)

    private val mutex = Mutex()
    @Volatile private var lastTapAt = 0L

    fun coordinator(): EnforcementCoordinator =
        EnforcementCoordinatorHub.getCoordinator(ctx, PersonalMode.OWNER_ID)

    fun isLocked(): Boolean = coordinator().hasActiveSession()

    // ------------------------------------------------------------ tag taps

    /** Tap read while FocusTag is open (reader mode, binder thread). */
    fun onTagDiscovered(tag: Tag) = handleTap(tag, PersonalTag.usableUid(tag.id), NfcTagIO.readToken(tag))

    /** Tap that opened FocusTag through the focustag://tag record on the tag. */
    fun onTagIntent(tag: Tag?, messages: Array<NdefMessage>?) =
        handleTap(tag, PersonalTag.usableUid(tag?.id), NfcTagIO.tokenFrom(messages) ?: tag?.let(NfcTagIO::readToken))

    private fun handleTap(tag: Tag?, uid: ByteArray?, token: String?) {
        val now = System.currentTimeMillis()
        if (now - lastTapAt < PersonalMode.TAP_DEBOUNCE_MS) return
        lastTapAt = now
        scope.launch(Dispatchers.IO) {
            mutex.withLock {
                runCatching {
                    if (registering.value) register(tag, uid, token) else toggle(uid, token)
                }.onFailure {
                    Log.e(TAG, "Tag tap failed", it)
                    emit(TagEvent.Kind.ERROR, "Something went wrong. Try tapping again.")
                }
            }
        }
    }

    private suspend fun toggle(uid: ByteArray?, token: String?) {
        val reg = store.now().tag
        if (reg == null) {
            emit(TagEvent.Kind.ERROR, "Register your FocusTag first.")
            return
        }
        if (!PersonalTag.matches(reg, uid, token)) {
            emit(TagEvent.Kind.WRONG_TAG, "That isn't your FocusTag.")
            return
        }
        if (isLocked()) {
            unlock(EndReason.TAG)
            emit(TagEvent.Kind.UNLOCKED, "Unlocked. Nice focus.")
        } else {
            val err = lock()
            if (err == null) emit(TagEvent.Kind.LOCKED, "Locked. Focus on.")
            else emit(TagEvent.Kind.ERROR, err)
        }
    }

    private fun register(tag: Tag?, uid: ByteArray?, existingToken: String?) {
        if (isLocked()) {
            emit(TagEvent.Kind.ERROR, "Unlock with your current tag before registering a new one.")
            return
        }
        val fresh = PersonalTag.newToken()
        val token = when {
            tag != null && NfcTagIO.writeToken(tag, fresh) -> fresh
            else -> existingToken // read-only tag that already carries a FocusTag token
        }
        val reg = PersonalTag.register(uid, token, PersonalTag.newSalt(), System.currentTimeMillis())
        if (reg == null) {
            emit(TagEvent.Kind.ERROR, "This tag can't be used. Try a different NFC tag or card.")
            return
        }
        store.update { it.copy(tag = reg) }
        registering.value = false
        emit(TagEvent.Kind.REGISTERED, "Tag registered. Tap it to lock your apps.")
    }

    // ------------------------------------------------------------ lock / unlock

    /** @return null on success, otherwise a message for the user. */
    suspend fun lock(): String? {
        if (!Capabilities.accessibilityReady(ctx)) return "Turn on Accessibility for FocusTag first."
        if (store.now().tag == null) return "Register your FocusTag first."
        val c = coordinator()
        c.startEnforcement(PersonalMode.ZONE_ID, blockedPackages(), exact = true)
        if (!c.hasActiveSession()) {
            return "Couldn't lock. Another focus session (from an organization) is active on this phone."
        }
        val now = System.currentTimeMillis()
        store.update {
            it.copy(active = it.active ?: FocusSession(UUID.randomUUID().toString(), now), emergencyRequestedAt = null)
        }
        return null
    }

    suspend fun unlock(reason: EndReason) {
        coordinator().stopEnforcement()
        endSession(reason)
    }

    private fun endSession(reason: EndReason) {
        val now = System.currentTimeMillis()
        store.update { s ->
            val a = s.active ?: return@update s.copy(emergencyRequestedAt = null)
            s.copy(
                active = null,
                emergencyRequestedAt = null,
                history = (s.history + a.copy(endedAt = now, endedBy = reason)).takeLast(PersonalMode.MAX_SESSIONS),
            )
        }
    }

    fun requestEmergencyUnlock() {
        if (!isLocked()) return
        store.update { it.copy(emergencyRequestedAt = it.emergencyRequestedAt ?: System.currentTimeMillis()) }
    }

    fun cancelEmergencyUnlock() = store.update { it.copy(emergencyRequestedAt = null) }

    fun emergencyRemainingMs(now: Long = System.currentTimeMillis()): Long? =
        store.now().emergencyRequestedAt?.let { (it + PersonalMode.EMERGENCY_DELAY_MS - now).coerceAtLeast(0) }

    /** Unlock without the tag, once the waiting period is over. */
    suspend fun emergencyUnlock(): Boolean = mutex.withLock {
        if (emergencyRemainingMs() != 0L) return@withLock false
        unlock(EndReason.EMERGENCY)
        true
    }

    /** Keep the local session log in step with the enforcement state (e.g. after a reboot). */
    fun sync() {
        val locked = isLocked()
        val s = store.now()
        when {
            locked && s.active == null ->
                store.update { it.copy(active = FocusSession(UUID.randomUUID().toString(), System.currentTimeMillis())) }
            !locked && s.active != null -> endSession(EndReason.SYSTEM)
        }
    }

    /** Called by the Accessibility service each time it bounces an app during a personal session. */
    fun recordAttempt(packageName: String) {
        store.update { s ->
            val a = s.active ?: return@update s
            s.copy(active = a.copy(attempts = a.attempts + (packageName to (a.attempts[packageName] ?: 0) + 1)))
        }
    }

    // ------------------------------------------------------------ app list

    fun selectedPackages(apps: List<PickerApp> = pickerApps()): Set<String> =
        store.now().selected ?: apps.filter { it.suggested }.map { it.packageName }.toSet()

    fun setSelected(packages: Set<String>) {
        if (isLocked()) return // the list can't be loosened mid-session
        store.update { it.copy(selected = packages) }
    }

    /** The user's picks + Settings, minus anything that must stay usable (dialer, home, FocusTag). */
    fun blockedPackages(): Set<String> =
        (selectedPackages() + PersonalMode.ALWAYS_LOCKED) - Capabilities.protectedPackages(ctx)

    /** Launcher apps the user can choose from (FocusTag, phone, home and always-locked apps left out). */
    fun pickerApps(): List<PickerApp> {
        val pm = ctx.packageManager
        val alwaysLocked = PersonalMode.ALWAYS_LOCKED + UninstallGuard.alwaysBlockedPackages +
            NotificationReplyGuard.messagingPackages
        return AppInventoryRepository(ctx).getInstalledApps()
            .filter { it.category != AppCategory.CORE && it.category != AppCategory.SYSTEM_REQUIRED }
            .filter { it.packageName !in alwaysLocked }
            .map { app ->
                val category = runCatching {
                    pm.getApplicationInfo(app.packageName, 0).category
                }.getOrDefault(-1)
                PickerApp(app.packageName, app.appName, PersonalDefaults.isSuggested(app.packageName, category))
            }
    }

    fun labelFor(pkg: String): String = runCatching {
        val pm = ctx.packageManager
        pm.getApplicationLabel(pm.getApplicationInfo(pkg, 0)).toString()
    }.getOrDefault(pkg)

    fun isInstalled(pkg: String): Boolean = runCatching {
        ctx.packageManager.getApplicationInfo(pkg, 0); true
    }.getOrDefault(false)

    fun clearHistory() = store.update { it.copy(history = emptyList()) }

    private fun emit(kind: TagEvent.Kind, message: String) {
        _event.value = TagEvent(kind, message)
    }

    private companion object {
        const val TAG = "PersonalController"
    }
}
