package com.focustag.app

import android.app.Activity
import android.app.Application
import android.content.Context
import android.os.Build
import android.os.Bundle
import android.os.UserManager
import android.view.WindowManager
import com.focustag.app.data.local.SecureStore
import com.focustag.app.data.local.StateStore
import com.focustag.app.data.model.ClaimRequest
import com.focustag.app.data.model.Enrollment
import com.focustag.app.data.model.HubState
import com.focustag.app.data.remote.ApiClient
import com.focustag.app.data.remote.CommandChannel
import com.focustag.app.data.remote.HubAddress
import com.focustag.app.data.repository.HubInventory
import com.focustag.app.data.service.FocusWatchdogService
import com.focustag.app.data.sync.ReconcileWorker
import com.focustag.app.domain.Capabilities
import com.focustag.app.domain.EnforcementCoordinatorHub
import com.focustag.app.domain.HubCommandProcessor
import com.focustag.app.domain.SchoolOwnedPolicy
import com.focustag.app.domain.SessionLockStore
import com.focustag.app.domain.UninstallBlockController
import com.focustag.app.personal.PersonalController
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch
import java.security.cert.CertificateFactory
import java.security.cert.X509Certificate

class FocusTagApp : Application() {
    // Credential-encrypted state: only touched after the first unlock.
    val store: StateStore by lazy { StateStore(this) }
    val secure: SecureStore by lazy { SecureStore(this) }
    val api: ApiClient by lazy { ApiClient() }
    val processor: HubCommandProcessor by lazy { HubCommandProcessor(this, store) }
    val channel: CommandChannel by lazy { CommandChannel(this) }
    /** Personal mode (own NFC tag, phone-only analytics). Credential storage: after first unlock. */
    val personal: PersonalController by lazy { PersonalController(this, appScope) }

    /** SHA-256 of the site CA bundled in res/raw (the only CA the app trusts). */
    val caFingerprint: String? by lazy {
        runCatching {
            resources.openRawResource(R.raw.focustag_ca).use {
                val cert = CertificateFactory.getInstance("X.509").generateCertificate(it) as X509Certificate
                HubAddress.fingerprint(cert)
            }
        }.getOrNull()
    }

    fun describeConnectionError(e: Throwable, serverUrl: String): String =
        HubAddress.describe(e, serverUrl, caFingerprint)

    val appScope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
    @Volatile private var unlockedInitDone = false

    override fun onCreate() {
        super.onCreate()
        appContext = this
        registerActivityLifecycleCallbacks(object : ActivityLifecycleCallbacks {
            override fun onActivityCreated(activity: Activity, savedInstanceState: Bundle?) {
                activity.window.setFlags(
                    WindowManager.LayoutParams.FLAG_SECURE,
                    WindowManager.LayoutParams.FLAG_SECURE
                )
            }
            override fun onActivityStarted(activity: Activity) {}
            override fun onActivityResumed(activity: Activity) {}
            override fun onActivityPaused(activity: Activity) {}
            override fun onActivityStopped(activity: Activity) {}
            override fun onActivitySaveInstanceState(activity: Activity, outState: Bundle) {}
            override fun onActivityDestroyed(activity: Activity) {}
        })
        if (SchoolOwnedPolicy.isOwner(this)) SchoolOwnedPolicy.applyBaseline(this)
        if (SessionLockStore.isLocked(this)) {
            UninstallBlockController(this).setBlocked(true)
            if (isUserUnlocked()) FocusWatchdogService.setArmed(this, true)
        }
        if (isUserUnlocked()) onUserUnlocked()
    }

    fun isUserUnlocked(): Boolean = getSystemService(UserManager::class.java)?.isUserUnlocked != false

    /** First moment credential storage is readable: schedule sync, re-arm, reconnect. */
    @Synchronized
    fun onUserUnlocked() {
        if (unlockedInitDone || !isUserUnlocked()) return
        unlockedInitDone = true
        ReconcileWorker.schedule(this)
        EnforcementCoordinatorHub.requestHeadlessReconcile(this)
        onCapabilityMaybeChanged()
    }

    /**
     * Accessibility / notification access toggled, Device Owner changed, app
     * resumed: re-arm from the persisted snapshot and tell the Pi promptly. If
     * blocking was switched off the dashboard shows the student as UNAVAILABLE.
     */
    fun onCapabilityMaybeChanged() {
        if (!isUserUnlocked()) return
        appScope.launch {
            runCatching {
                val enr = store.enrollmentNow() ?: return@runCatching
                processor.reassert(enr.deviceId)?.let { channel.deliverAck(it) }
                if (!channel.heartbeatNow()) ReconcileWorker.runOnce(this@FocusTagApp)
            }
        }
    }

    suspend fun enroll(serverUrlRaw: String, code: String) {
        val serverUrl = normalizeServer(serverUrlRaw)
        val cap = Capabilities.current(this)
        val resp = api.claim(
            serverUrl,
            ClaimRequest(
                pairingCode = code.trim().uppercase(),
                model = Build.MODEL,
                manufacturer = Build.MANUFACTURER,
                androidVersion = Build.VERSION.RELEASE,
                sdkInt = Build.VERSION.SDK_INT,
                appVersion = appVersion(),
                deviceOwner = cap.deviceOwner,
                enforcementMode = cap.enforcementMode,
                enforcementActive = cap.enforcementActive,
            )
        )
        // A previous enrollment must not keep its session armed under the new one.
        EnforcementCoordinatorHub.releasePreviousOwner(this, resp.deviceId)
        secure.putToken(resp.deviceToken)
        store.saveEnrollment(
            Enrollment(
                serverUrl = serverUrl,
                deviceId = resp.deviceId,
                studentName = resp.student.displayName,
                commandPublicKey = resp.commandPublicKey,
                siteName = resp.siteName,
                heartbeatIntervalS = resp.heartbeatIntervalS,
            )
        )
        store.saveHub(HubState(serverEpoch = resp.serverEpoch))
        runCatching { uploadInventory() }
        channel.reconnect()
        ReconcileWorker.runOnce(this)
    }

    suspend fun uploadInventory() {
        val e = store.enrollmentNow() ?: return
        val t = secure.token() ?: return
        api.inventory(e.serverUrl, e.deviceId, t, HubInventory.collect(this))
        store.updateHub { it.copy(lastInventoryAt = System.currentTimeMillis()) }
    }

    fun appVersion(): String =
        runCatching { packageManager.getPackageInfo(packageName, 0).versionName }.getOrNull() ?: "?"

    companion object {
        @Volatile
        var appContext: Context? = null
            private set

        /** Only HTTPS is accepted; a bare host gets https:// and the default port. */
        fun normalizeServer(raw: String): String = HubAddress.normalize(raw)
    }
}
