package com.focustag.app.domain

import android.content.Context
import com.focustag.app.data.local.StateStore
import com.focustag.app.data.model.FailedPackage
import com.focustag.app.data.model.HubState
import com.focustag.app.data.model.PackageResult
import com.focustag.app.data.model.PolicyAck
import com.focustag.app.data.model.PolicyCommand
import com.focustag.app.data.repository.AppInventoryRepository
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.TimeZone

/**
 * The activation layer. This is the only part that differs from the
 * classroom app: instead of an NFC/QR tap answered by Supabase `tap_focus`,
 * the phone receives a signed APPLY_POLICY from the Pi hub after the student
 * taps a zone reader.
 *
 *  1-2. verify signature + device id + sequence/epoch (PRD 7.4)
 *  3.   zone_id present  -> EnforcementCoordinator.startEnforcement(zone, zone policy)
 *       zone_id null     -> EnforcementCoordinator.stopEnforcement()
 *  4.   persist what was applied and build the ACK the dashboard shows.
 *
 * Enforcement itself (PolicyEngine, AccessibilityEnforcementStrategy, guards,
 * uninstall lock, notification guard, watchdog) is the classroom app's, unchanged.
 */
class HubCommandProcessor(private val ctx: Context, private val store: StateStore) {
    private val mutex = Mutex()

    sealed interface Outcome {
        data class Applied(val ack: PolicyAck) : Outcome
        /** Same command delivered again: re-send the stored ACK (lost-ACK recovery). */
        data class Repeat(val ack: PolicyAck) : Outcome
        data class Rejected(val reason: String, val ack: PolicyAck?) : Outcome
    }

    suspend fun apply(cmd: PolicyCommand, pinnedKey: String, expectedDeviceId: String): Outcome = mutex.withLock {
        val prev = store.hubNow()
        val cap = Capabilities.current(ctx)

        if (cmd.deviceId != expectedDeviceId || !CommandVerifier.verify(cmd, pinnedKey)) {
            // Forged or mis-addressed: do not touch enforcement. Report FAILED so
            // the dashboard never shows APPLIED for it.
            val ack = buildAck(cmd, "FAILED", emptyList(), emptyList(),
                listOf(FailedPackage("*", "INVALID_SIGNATURE")), cap.enforcementActive, cap.enforcementIssue, cap.deviceOwner)
            return Outcome.Rejected("INVALID_SIGNATURE", ack)
        }
        val newEpoch = cmd.serverEpoch > prev.serverEpoch && prev.serverEpoch != 0
        if (!newEpoch && cmd.sequence <= prev.lastAppliedSequence) {
            if (cmd.commandId == prev.lastCommandId && prev.lastAck != null) return Outcome.Repeat(prev.lastAck)
            return Outcome.Rejected("STALE_SEQUENCE", null)
        }

        val inventory = AppInventoryRepository(ctx)
        val protected = Capabilities.protectedPackages(ctx)
        val desired = cmd.desiredBlockedPackages.toSet()
        val rejectedProtected = desired.filter { it in protected }
        val zoneBlocked = desired - protected

        val coordinator = EnforcementCoordinatorHub.getCoordinator(ctx, expectedDeviceId)
        if (cmd.zoneId == null) {
            coordinator.stopEnforcement()
        } else {
            // CHECK_IN, TRANSFER and a republished zone policy all start a fresh
            // session snapshot, exactly like a new class tap.
            coordinator.startEnforcement(cmd.zoneId, zoneBlocked)
        }
        coordinator.refreshStatus(cap.enforcementActive)

        val armed = coordinator.hasActiveSession()
        val ledger = coordinator.currentLedger().entries.keys
        val notInstalled = zoneBlocked.filterNot { inventory.isInstalled(it) }
        val failed = rejectedProtected.map { FailedPackage(it, "PROTECTED_PACKAGE") }.toMutableList()
        // Installed but not a launchable app: the policy engine has nothing to block.
        zoneBlocked.filter { it !in notInstalled && it !in ledger }
            .forEach { failed += FailedPackage(it, "NOT_LAUNCHABLE") }
        if (cmd.zoneId != null && !armed) failed += FailedPackage("*", "SESSION_NOT_ARMED")

        val applied = if (cap.enforcementActive) zoneBlocked.filter { it in ledger } else emptyList()
        val notificationGap = armed && cap.enforcementIssue == Issues.NOTIFICATION_ACCESS_DISABLED
        val overall = when {
            !cap.enforcementActive -> "UNAVAILABLE"
            failed.isNotEmpty() || notInstalled.isNotEmpty() || notificationGap -> "PARTIAL"
            else -> "APPLIED"
        }
        val results = zoneBlocked.map { p ->
            val f = failed.firstOrNull { it.`package` == p }
            when {
                p in notInstalled -> PackageResult(p, "NOT_INSTALLED")
                f != null -> PackageResult(p, "FAILED", f.reason)
                !cap.enforcementActive -> PackageResult(p, "UNSUPPORTED", cap.enforcementIssue)
                else -> PackageResult(p, "RESTRICTED")
            }
        } + rejectedProtected.map { PackageResult(it, "FAILED", "PROTECTED_PACKAGE") }

        val ack = buildAck(cmd, overall, applied, notInstalled, failed, cap.enforcementActive, cap.enforcementIssue,
            cap.deviceOwner)
        val now = System.currentTimeMillis()
        store.saveHub(
            prev.copy(
                lastAppliedSequence = cmd.sequence,
                lastCommandId = cmd.commandId,
                serverEpoch = cmd.serverEpoch,
                zoneId = cmd.zoneId,
                zoneName = cmd.zoneName,
                policyId = cmd.policyId,
                policyVersion = cmd.policyVersion,
                zoneBlocked = zoneBlocked,
                packageResults = results,
                lastStatus = overall,
                lastAppliedAt = now,
                lastSyncAt = now,
                lastAck = ack,
            )
        )
        Outcome.Applied(ack)
    }

    /**
     * Process start / reboot / Accessibility toggled: re-arm from the persisted
     * snapshot (or release an orphan) and, if capability changed since the last
     * ACK, return a fresh ACK for the same command so the dashboard is honest.
     */
    suspend fun reassert(deviceId: String): PolicyAck? = mutex.withLock {
        val st = store.hubNow()
        val cap = Capabilities.current(ctx)
        val coordinator = EnforcementCoordinatorHub.getCoordinator(ctx, deviceId)
        if (st.zoneId != null) {
            if (coordinator.hasActiveSession()) coordinator.reconcile()
            else coordinator.startEnforcement(st.zoneId, st.zoneBlocked)
        } else {
            coordinator.checkAndHandleOrphans()
        }
        coordinator.refreshStatus(cap.enforcementActive)

        val last = st.lastAck ?: return@withLock null
        if (last.enforcementActive == cap.enforcementActive && last.enforcementIssue == cap.enforcementIssue &&
            last.deviceOwner == cap.deviceOwner) {
            return@withLock null
        }
        val ledger = coordinator.currentLedger().entries.keys
        val notInstalled = st.zoneBlocked.filterNot { AppInventoryRepository(ctx).isInstalled(it) }
        val notificationGap = st.zoneId != null && cap.enforcementIssue == Issues.NOTIFICATION_ACCESS_DISABLED
        val overall = when {
            !cap.enforcementActive -> "UNAVAILABLE"
            notInstalled.isNotEmpty() || last.failedPackages.isNotEmpty() || notificationGap -> "PARTIAL"
            else -> "APPLIED"
        }
        val ack = last.copy(
            overallStatus = overall,
            appliedPackages = if (cap.enforcementActive) st.zoneBlocked.filter { it in ledger }.sorted() else emptyList(),
            notInstalledPackages = notInstalled.sorted(),
            enforcementMode = Modes.ACCESSIBILITY,
            enforcementActive = cap.enforcementActive,
            enforcementIssue = cap.enforcementIssue,
            deviceOwner = cap.deviceOwner,
            appliedAt = isoNow(),
        )
        store.saveHub(st.copy(lastAck = ack, lastStatus = overall))
        ack
    }

    private fun buildAck(
        cmd: PolicyCommand, status: String, applied: List<String>, notInstalled: List<String>,
        failed: List<FailedPackage>, active: Boolean, issue: String?, deviceOwner: Boolean,
    ) = PolicyAck(
        commandId = cmd.commandId,
        sequence = cmd.sequence,
        overallStatus = status,
        appliedPackages = applied.sorted(),
        notInstalledPackages = notInstalled.sorted(),
        failedPackages = failed,
        deviceOwner = deviceOwner,
        enforcementMode = Modes.ACCESSIBILITY,
        enforcementActive = active,
        enforcementIssue = issue,
        appliedAt = isoNow(),
    )

    companion object {
        fun isoNow(): String = SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss'Z'", Locale.US)
            .apply { timeZone = TimeZone.getTimeZone("UTC") }
            .format(Date())
    }
}
