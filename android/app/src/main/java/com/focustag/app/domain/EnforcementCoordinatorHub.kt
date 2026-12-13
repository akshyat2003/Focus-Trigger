package com.focustag.app.domain

import android.content.Context
import android.util.Log
import com.focustag.app.data.repository.AppInventoryRepository
import com.focustag.app.data.repository.EnforcementRepository
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch

/**
 * A process-lifetime singleton that manages the EnforcementCoordinator graph.
 * Both the UI, the hub command processor and the AccessibilityService reach
 * the same logical authority through here.
 */
object EnforcementCoordinatorHub {
    private const val TAG = "EnforcementHub"
    private val hubScope = CoroutineScope(SupervisorJob() + Dispatchers.IO)

    private val coordinators = mutableMapOf<String, EnforcementCoordinator>()

    fun getCoordinator(context: Context, userId: String): EnforcementCoordinator = synchronized(this) {
        return coordinators.getOrPut(userId) {
            Log.d(TAG, "Creating new EnforcementCoordinator.")
            val appContext = context.applicationContext
            EnforcementCoordinator(
                userId = userId,
                inventoryRepository = AppInventoryRepository(appContext),
                enforcementRepository = EnforcementRepository(appContext, userId),
                strategy = AccessibilityEnforcementStrategy()
            )
        }
    }

    /**
     * Headless reconciliation from the device-scoped active owner. Called by
     * the AccessibilityService on connect and by the boot receiver.
     */
    fun requestHeadlessReconcile(context: Context) {
        hubScope.launch {
            try {
                val enforcementRepo = EnforcementRepository(context.applicationContext, "")
                val activeOwnerId = enforcementRepo.getDeviceEnforcementOwnerId()

                if (activeOwnerId != null) {
                    Log.i(TAG, "Headless reconciliation requested.")
                    getCoordinator(context, activeOwnerId).reconcile()
                } else {
                    Log.d(TAG, "Headless reconciliation ignored: No active enforcement owner found.")
                }
            } catch (e: Exception) {
                Log.e(TAG, "Error during headless reconciliation: ${e.message}")
            }
        }
    }

    /** Before a new enrollment takes over: release whatever the old one armed. */
    suspend fun releasePreviousOwner(context: Context, newOwnerId: String) {
        val repo = EnforcementRepository(context.applicationContext, "")
        val previous = repo.getDeviceEnforcementOwnerId() ?: return
        if (previous != newOwnerId) getCoordinator(context, previous).stopEnforcement()
    }
}
