package com.focustag.app.domain

import android.util.Log
import com.focustag.app.data.model.EnforcementLedger
import com.focustag.app.data.model.EnforcementResult
import com.focustag.app.data.model.EnforcementSnapshot
import com.focustag.app.data.model.EnforcementStatus
import com.focustag.app.data.repository.AppInventoryRepository
import com.focustag.app.data.repository.EnforcementRepository
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import java.util.UUID

private const val TAG = "EnforcementCoord"

/**
 * Same coordinator as the classroom app. The only difference is who calls it:
 * there a tag tap answered by Supabase; here a signed APPLY_POLICY from the
 * Pi hub after the student taps a zone reader (CHECK_IN / TRANSFER start a
 * session with that zone's block list, NO_ZONE stops it).
 *
 * `userId` is the enrolled device id, so enforcement stays owned by exactly
 * one enrollment (re-enrolling releases the previous owner first).
 */
open class EnforcementCoordinator(
    private val userId: String,
    private val inventoryRepository: AppInventoryRepository,
    private val enforcementRepository: EnforcementRepository,
    private val strategy: EnforcementStrategy
) {

    companion object {
        private val globalMutex = Mutex()
    }

    private val _status = MutableStateFlow(enforcementRepository.getStatus())
    open val status = _status.asStateFlow()

    init {
        refreshStatus()
    }

    open fun refreshStatus(isAccessibilityReady: Boolean = true) {
        val current = enforcementRepository.getStatus()
        val isDo = enforcementRepository.isDeviceOwner()

        val snapshot = enforcementRepository.getSnapshot()
        val owner = enforcementRepository.getDeviceEnforcementOwnerId()
        val isSessionActive = owner == userId && snapshot != null

        val next = when {
            isSessionActive -> {
                if (isAccessibilityReady) EnforcementStatus.ENFORCEMENT_ACTIVE
                else EnforcementStatus.ENFORCEMENT_DEGRADED
            }
            !isAccessibilityReady && !isDo -> EnforcementStatus.NOT_DEVICE_OWNER
            else -> EnforcementStatus.DEVICE_OWNER_READY
        }

        if (next != current) {
            updateStatus(next)
        }
    }

    /**
     * @param zoneId the zone the Pi checked the student into (was: tagId)
     * @param zoneBlocked the zone policy's package list (was: classBlocked)
     * @param exact personal mode: block exactly [zoneBlocked] instead of the
     *   classroom rules (RESTRICTED always blocked). Organization calls leave it false.
     */
    open suspend fun startEnforcement(
        zoneId: String? = null,
        zoneBlocked: Set<String> = emptySet(),
        exact: Boolean = false,
    ) = globalMutex.withLock {
        Log.d(TAG, "Starting enforcement for zone $zoneId")

        // Check for device owner conflict
        val currentOwner = enforcementRepository.getDeviceEnforcementOwnerId()
        if (currentOwner != null && currentOwner != userId) {
            Log.e(TAG, "Device enforcement already owned by another enrollment")
            updateStatus(EnforcementStatus.ENFORCEMENT_FAILED)
            return@withLock
        }

        // 1. Resolve policy (same PolicyEngine as the classroom app)
        val apps = inventoryRepository.getInstalledApps()
        val resolvedPolicies = if (exact) PolicyEngine.resolveExactList(apps, zoneBlocked)
        else PolicyEngine.resolveList(apps, zoneBlocked)

        // 2. Create immutable snapshot
        val snapshot = EnforcementSnapshot(
            sessionId = UUID.randomUUID().toString(),
            userId = userId,
            timestamp = System.currentTimeMillis(),
            policies = resolvedPolicies
        )

        // 3. Persist snapshot
        enforcementRepository.saveSnapshot(snapshot)
        enforcementRepository.setDeviceEnforcementOwnerId(userId)

        // 4. Invoke Strategy
        val result = strategy.apply(snapshot)

        // 5. Update Status and Ledger
        handleEnforcementResult(result)
    }

    open suspend fun stopEnforcement() = globalMutex.withLock {
        Log.d(TAG, "Stopping enforcement...")

        val currentOwner = enforcementRepository.getDeviceEnforcementOwnerId()
        if (currentOwner == null) {
            // Nothing armed (e.g. NO_ZONE on a phone that was never checked in).
            strategy.release(EnforcementLedger())
            updateStatus(EnforcementStatus.IDLE)
            return@withLock
        }
        if (currentOwner != userId) {
            Log.w(TAG, "Cannot stop: Device enforcement is owned by $currentOwner")
            return@withLock
        }

        val ledger = enforcementRepository.getLedger()

        val result = strategy.release(ledger)
        if (result is EnforcementResult.Success || result is EnforcementResult.Simulated) {
            enforcementRepository.saveLedger(EnforcementLedger())
            enforcementRepository.saveSnapshot(null)
            enforcementRepository.setDeviceEnforcementOwnerId(null)
            updateStatus(EnforcementStatus.IDLE)
        } else {
            updateStatus(EnforcementStatus.CLEANUP_PENDING)
        }
    }

    open suspend fun reconcile() {
        globalMutex.withLock {
            val currentOwner = enforcementRepository.getDeviceEnforcementOwnerId()
            if (currentOwner != userId) {
                Log.w(TAG, "Cannot reconcile: Device enforcement is owned by $currentOwner")
                return@withLock
            }

            val snapshot = enforcementRepository.getSnapshot()
            if (snapshot == null) {
                Log.d(TAG, "No active session to reconcile")
                return@withLock
            }

            val ledger = enforcementRepository.getLedger()
            val result = strategy.reconcile(snapshot, ledger)
            handleEnforcementResult(result)
        }
    }

    /**
     * Snapshot exists but the Pi says NO_ZONE (e.g. the checkout command was
     * applied while the process was dying): release and clean up.
     */
    open suspend fun checkAndHandleOrphans() = globalMutex.withLock {
        val snapshot = enforcementRepository.getSnapshot()
        val owner = enforcementRepository.getDeviceEnforcementOwnerId()

        if (snapshot != null && owner == userId) {
            Log.i(TAG, "Orphaned session detected. Cleaning up.")
            strategy.release(enforcementRepository.getLedger())
            enforcementRepository.saveLedger(EnforcementLedger())
            enforcementRepository.saveSnapshot(null)
            enforcementRepository.setDeviceEnforcementOwnerId(null)
            updateStatus(EnforcementStatus.IDLE)
        }
    }

    open fun hasActiveSession(): Boolean =
        enforcementRepository.getDeviceEnforcementOwnerId() == userId && enforcementRepository.getSnapshot() != null

    open fun currentLedger(): EnforcementLedger = enforcementRepository.getLedger()

    private fun handleEnforcementResult(result: EnforcementResult) {
        val newStatus = when (result) {
            is EnforcementResult.Success -> {
                enforcementRepository.saveLedger(result.appliedLedger)
                EnforcementStatus.ENFORCEMENT_ACTIVE
            }
            is EnforcementResult.Simulated -> {
                enforcementRepository.saveLedger(result.appliedLedger)
                EnforcementStatus.ENFORCEMENT_SIMULATED
            }
            EnforcementResult.PartialFailure -> EnforcementStatus.ENFORCEMENT_DEGRADED
            EnforcementResult.Failure -> EnforcementStatus.ENFORCEMENT_FAILED
            EnforcementResult.Unavailable -> EnforcementStatus.ENFORCEMENT_FAILED
        }
        updateStatus(newStatus)
    }

    private fun updateStatus(newStatus: EnforcementStatus) {
        _status.update { newStatus }
        enforcementRepository.saveStatus(newStatus)
    }
}
