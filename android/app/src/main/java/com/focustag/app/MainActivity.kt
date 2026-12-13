package com.focustag.app

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Apps
import androidx.compose.material.icons.outlined.Help
import androidx.compose.material.icons.outlined.MeetingRoom
import androidx.compose.material3.Icon
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.core.content.ContextCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LifecycleEventEffect
import com.focustag.app.data.receiver.PendingEnrollment
import com.focustag.app.domain.Capabilities
import com.focustag.app.domain.EnforcementCoordinatorHub
import com.focustag.app.ui.AppsScreen
import com.focustag.app.ui.ConsentScreen
import com.focustag.app.ui.DoorScreen
import com.focustag.app.ui.EnrollScreen
import com.focustag.app.ui.HelpScreen
import com.focustag.app.ui.acs.AcsRequiredGate
import com.focustag.app.ui.theme.FocusTagTheme
import kotlinx.coroutines.launch

class MainActivity : ComponentActivity() {
    private val app get() = application as FocusTagApp
    private val prefill = mutableStateOf<Pair<String, String?>?>(null)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        readEnrollLink(intent)
        if (prefill.value == null) prefill.value = PendingEnrollment.take(this)
        // The "Back to class" notification needs this on Android 13+.
        if (Build.VERSION.SDK_INT >= 33 &&
            ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        ) {
            requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), 1)
        }
        enableEdgeToEdge()
        setContent { FocusTagTheme { Root(app, prefill.value) } }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        readEnrollLink(intent)
    }

    override fun onStart() {
        super.onStart()
        // While the app is open it also hosts the channel, so status is live.
        app.channel.acquire(HOST)
    }

    override fun onStop() {
        app.channel.release(HOST)
        super.onStop()
    }

    /** focustag://enroll?server=https%3A%2F%2F192.168.50.10%3A8443&code=ABCD-EFGH-JKLM */
    private fun readEnrollLink(intent: Intent?) {
        val data: Uri = intent?.data ?: return
        if (data.scheme == "focustag" && data.host == "enroll") {
            val server = data.getQueryParameter("server") ?: return
            prefill.value = server to data.getQueryParameter("code")
        }
    }

    private companion object {
        const val HOST = "activity"
    }
}

private enum class Tab(val label: String) { ROOM("Room"), APPS("Apps"), HELP("Help") }

@Composable
private fun Root(app: FocusTagApp, prefill: Pair<String, String?>?) {
    val consent by app.store.consent.collectAsState(initial = null)
    val enrollment by app.store.enrollment.collectAsState(initial = null)
    val hub by app.store.hub.collectAsState(initial = null)
    // Capability is re-read whenever the student comes back from Settings.
    var tick by remember { mutableIntStateOf(0) }
    LifecycleEventEffect(Lifecycle.Event.ON_RESUME) {
        tick++
        app.onCapabilityMaybeChanged()
    }
    val cap = remember(tick, hub) { Capabilities.current(app) }

    when {
        consent == null -> Unit // loading
        consent == false -> ConsentScreen(onAccept = { app.appScope.launch { app.store.setConsent(true) } })
        enrollment == null -> EnrollScreen(app, prefill)
        // Fail-closed gates, same as the classroom app's door screen.
        !cap.enforcementActive -> AcsRequiredGate(
            body = "Your institution requires it. One switch, then tap your card at the room reader."
        )
        !Capabilities.notificationAccess(app) -> AcsRequiredGate(
            title = "Notification access is required",
            body = "One switch. Then come back and tap your card at the room reader.",
            buttonLabel = "Open notification access",
            settingsAction = Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS
        )
        else -> {
            val enr = enrollment ?: return
            val st = hub ?: return
            val coordinator = remember(enr.deviceId) { EnforcementCoordinatorHub.getCoordinator(app, enr.deviceId) }
            val status by coordinator.status.collectAsState()
            val blockedNow = remember(st, status) { coordinator.currentLedger().entries.keys }
            var tab by rememberSaveable { mutableStateOf(Tab.ROOM) }
            Scaffold(bottomBar = {
                NavigationBar {
                    Tab.entries.forEach { t ->
                        NavigationBarItem(
                            selected = tab == t,
                            onClick = { tab = t },
                            icon = {
                                Icon(when (t) {
                                    Tab.ROOM -> Icons.Outlined.MeetingRoom
                                    Tab.APPS -> Icons.Outlined.Apps
                                    Tab.HELP -> Icons.Outlined.Help
                                }, null)
                            },
                            label = { Text(t.label) },
                        )
                    }
                }
            }) { pad ->
                val m = Modifier.padding(pad)
                when (tab) {
                    Tab.ROOM -> DoorScreen(app, enr, st, cap, status, m)
                    Tab.APPS -> AppsScreen(app, st, blockedNow, m)
                    Tab.HELP -> HelpScreen(app, enr, st, cap, m)
                }
            }
        }
    }
}
