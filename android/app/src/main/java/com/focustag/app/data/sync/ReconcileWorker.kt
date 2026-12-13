package com.focustag.app.data.sync

import android.content.Context
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import com.focustag.app.FocusTagApp
import com.focustag.app.data.remote.ApiException
import com.focustag.app.domain.Capabilities
import com.focustag.app.domain.HubCommandProcessor
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.io.IOException
import java.util.concurrent.TimeUnit

/**
 * Durable recovery path (PRD 11.6): heartbeat + fetch the single latest
 * desired state over HTTPS, apply it, ACK it. Runs periodically and on demand,
 * independent of whether the WebSocket host is alive. Also how the Pi learns
 * that a student switched blocking off while the socket was down.
 */
class ReconcileWorker(ctx: Context, params: WorkerParameters) : CoroutineWorker(ctx, params) {

    override suspend fun doWork(): Result {
        val app = applicationContext as FocusTagApp
        val enr = app.store.enrollmentNow() ?: return Result.success()
        val token = app.secure.token() ?: return Result.success()
        return try {
            app.processor.reassert(enr.deviceId)?.let { app.api.ack(enr.serverUrl, enr.deviceId, token, it) }
            val cap = Capabilities.current(app)
            val st = app.store.hubNow()
            app.api.heartbeat(enr.serverUrl, enr.deviceId, token, buildJsonObject {
                put("last_applied_sequence", st.lastAppliedSequence)
                put("enforcement_mode", cap.enforcementMode)
                put("enforcement_active", cap.enforcementActive)
                cap.enforcementIssue?.let { put("enforcement_issue", it) }
                put("device_owner", cap.deviceOwner)
                put("app_version", app.appVersion())
                put("battery_optimization_ignored", Capabilities.batteryOptimizationIgnored(app))
                put("notification_access", Capabilities.notificationAccess(app))
            })
            val cmd = app.api.latestCommand(enr.serverUrl, enr.deviceId, token)
            val ack = when (val out = app.processor.apply(cmd, enr.commandPublicKey, enr.deviceId)) {
                is HubCommandProcessor.Outcome.Applied -> out.ack
                is HubCommandProcessor.Outcome.Repeat -> out.ack
                is HubCommandProcessor.Outcome.Rejected -> out.ack
            }
            if (ack != null) app.api.ack(enr.serverUrl, enr.deviceId, token, ack)
            app.store.updateHub { it.copy(lastSyncAt = System.currentTimeMillis()) }
            val lastInv = app.store.hubNow().lastInventoryAt ?: 0L
            if (System.currentTimeMillis() - lastInv > TimeUnit.HOURS.toMillis(12)) {
                runCatching { app.uploadInventory() }
            }
            Result.success()
        } catch (e: ApiException) {
            // 401: device revoked. Keep restrictions as they are; stop retrying hard.
            if (e.httpCode == 401 || e.httpCode == 403) Result.success() else Result.retry()
        } catch (e: IOException) {
            Result.retry()
        }
    }

    companion object {
        private const val PERIODIC = "focustag_reconcile"
        private const val ONCE = "focustag_reconcile_now"
        private val network = Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build()

        fun schedule(ctx: Context) {
            val req = PeriodicWorkRequestBuilder<ReconcileWorker>(15, TimeUnit.MINUTES)
                .setConstraints(network)
                .build()
            WorkManager.getInstance(ctx).enqueueUniquePeriodicWork(PERIODIC, ExistingPeriodicWorkPolicy.KEEP, req)
        }

        fun runOnce(ctx: Context) {
            val req = OneTimeWorkRequestBuilder<ReconcileWorker>().setConstraints(network).build()
            WorkManager.getInstance(ctx).enqueueUniqueWork(ONCE, ExistingWorkPolicy.REPLACE, req)
        }
    }
}
