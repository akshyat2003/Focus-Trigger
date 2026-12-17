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
import androidx.compose.ui.platform.LocalContext
import androidx.core.content.ContextCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LifecycleEventEffect
import com.focustag.app.data.receiver.PendingEnrollment
import com.focustag.app.data.remote.EnrollLink
import com.focustag.app.domain.Capabilities
import com.focustag.app.domain.EnforcementCoordinatorHub
import com.focustag.app.ui.AppsScreen
import com.focustag.app.ui.ConsentScreen
import com.focustag.app.ui.DoorScreen
import com.focustag.app.ui.EnrollScreen
import com.focustag.app.ui.HelpScreen
import com.focustag.app.ui.acs.AcsRequiredGate
import com.focustag.app.personal.AppMode
import com.focustag.app.personal.PersonalState
import com.focustag.app.ui.personal.ModeChooserScreen
import com.focustag.app.ui.personal.NfcMissingScreen
import com.focustag.app.ui.personal.PersonalHome
import com.focustag.app.ui.personal.PersonalIntroScreen
import com.focustag.app.ui.personal.RegisterTagScreen
import com.focustag.app.ui.theme.FocusTagTheme
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.produceState
import androidx.core.content.IntentCompat
import androidx.lifecycle.lifecycleScope
import androidx.lifecycle.repeatOnLifecycle
import android.nfc.NdefMessage
import android.nfc.NfcAdapter
import android.nfc.Tag
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

class MainActivity : ComponentActivity() {
    private val app get() = application as FocusTagApp
    private val prefill = mutableStateOf<Pair<String, String?>?>(null)
    private val nfc: NfcAdapter? by lazy { NfcAdapter.getDefaultAdapter(this) }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        readEnrollLink(intent)
        readTagIntent(intent)
        if (prefill.value == null) prefill.value = PendingEnrollment.take(this)
        // The "Back to class" / "Back to focus" notification needs this on Android 13+.
        if (Build.VERSION.SDK_INT >= 33 &&
            ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        ) {
            requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), 1)
        }
        // Personal mode: while FocusTag is open, any tag tap goes to FocusTag
        // (reader mode), whichever mode screen is showing.
        lifecycleScope.launch {
            repeatOnLifecycle(Lifecycle.State.RESUMED) {
                app.personal.store.state.map { it.mode == AppMode.PERSONAL }.distinctUntilChanged()
                    .collect { personal -> setReaderMode(personal) }
            }
        }
        enableEdgeToEdge()
        setContent { FocusTagTheme { Root(app, prefill.value) } }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        readEnrollLink(intent)
        readTagIntent(intent)
    }

    override fun onStart() {
        super.onStart()
        // While the app is open it also hosts the channel, so status is live.
        app.channel.acquire(HOST)
    }

    override fun onPause() {
        setReaderMode(false)
        super.onPause()
    }

    override fun onStop() {
        app.channel.release(HOST)
        super.onStop()
    }

    private fun setReaderMode(on: Boolean) {
        val adapter = nfc ?: return
        runCatching {
            if (on) {
                adapter.enableReaderMode(
                    this,
                    { tag -> app.personal.onTagDiscovered(tag) },
                    NfcAdapter.FLAG_READER_NFC_A or NfcAdapter.FLAG_READER_NFC_B or
                        NfcAdapter.FLAG_READER_NFC_F or NfcAdapter.FLAG_READER_NFC_V,
                    null,
                )
            } else {
                adapter.disableReaderMode(this)
            }
        }
    }

    /** focustag://enroll?server=https%3A%2F%2F192.168.50.10%3A8443&code=ABCD-EFGH-JKLM */
    private fun readEnrollLink(intent: Intent?) {
        if (intent?.action == NfcAdapter.ACTION_NDEF_DISCOVERED) return
        val data: Uri = intent?.data ?: return
        EnrollLink.parse(data.toString())?.let { prefill.value = it.server to it.code }
    }

    /** A tap on the user's own tag (focustag://tag?k=...) while FocusTag was closed. */
    private fun readTagIntent(intent: Intent?) {
        if (intent?.action != NfcAdapter.ACTION_NDEF_DISCOVERED) return
        if (app.personal.store.now().mode != AppMode.PERSONAL) return
        val tag = IntentCompat.getParcelableExtra(intent, NfcAdapter.EXTRA_TAG, Tag::class.java)
        val messages = IntentCompat.getParcelableArrayExtra(intent, NfcAdapter.EXTRA_NDEF_MESSAGES, NdefMessage::class.java)
            ?.filterIsInstance<NdefMessage>()?.toTypedArray()
        app.personal.onTagIntent(tag, messages)
        // Handled: don't re-handle it after a configuration change.
        intent.action = Intent.ACTION_MAIN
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
    val personal by app.personal.store.state.collectAsState()
    // Capability is re-read whenever the user comes back from Settings.
    var tick by remember { mutableIntStateOf(0) }
    LifecycleEventEffect(Lifecycle.Event.ON_RESUME) {
        tick++
        app.onCapabilityMaybeChanged()
    }
    val agreed = consent ?: return // loading
    val mode = when {
        enrollment != null -> AppMode.ORGANIZATION // enrolled phones stay organization phones
        personal.mode != null -> personal.mode
        agreed -> AppMode.ORGANIZATION // installed before personal mode existed
        else -> null
    }
    when (mode) {
        null -> ModeChooserScreen(onPick = { m -> app.personal.store.update { it.copy(mode = m) } })
        AppMode.PERSONAL -> PersonalRoot(app, personal, tick)
        AppMode.ORGANIZATION -> OrganizationRoot(app, prefill, agreed, enrollment, tick, onBack = {
            app.personal.store.update { it.copy(mode = null) }
            app.appScope.launch { app.store.setConsent(false) }
        })
    }
}

/** Personal: own NFC tag locks/unlocks, analytics on the phone only. */
@Composable
private fun PersonalRoot(app: FocusTagApp, state: PersonalState, tick: Int) {
    val controller = app.personal
    val ctx = LocalContext.current
    val adapter = remember { NfcAdapter.getDefaultAdapter(ctx) }
    // NFC can be toggled from quick settings without leaving the app.
    val nfcOn by produceState(adapter?.isEnabled == true, adapter) {
        while (true) {
            value = adapter?.isEnabled == true
            delay(1_500)
        }
    }
    val cap = remember(tick) { Capabilities.current(app) }
    val locked = remember(tick, state.active) { controller.isLocked() }
    LaunchedEffect(tick) { withContext(Dispatchers.IO) { controller.sync() } }
    val back: (() -> Unit)? = if (locked) null else ({ controller.store.update { it.copy(mode = null) } })

    when {
        !state.consent -> PersonalIntroScreen(
            onAccept = { controller.store.update { it.copy(consent = true) } },
            onBack = { controller.store.update { it.copy(mode = null) } },
        )
        adapter == null -> NfcMissingScreen(onBack = { controller.store.update { it.copy(mode = null) } })
        !cap.enforcementActive -> AcsRequiredGate(
            title = "Turn on Accessibility",
            body = "FocusTag needs it to lock the apps you choose. One switch, then come back.",
            eyebrow = "PERSONAL SETUP",
            onBack = back,
        )
        !Capabilities.notificationAccess(app) -> AcsRequiredGate(
            title = "Notification access is required",
            body = "So message notifications can't be answered from the shade while you're locked. One switch, then come back.",
            buttonLabel = "Open notification access",
            settingsAction = Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS,
            eyebrow = "PERSONAL SETUP",
            onBack = back,
        )
        state.tag == null -> RegisterTagScreen(app, nfcOn)
        else -> PersonalHome(
            app, state, nfcOn,
            onSwitchToOrganization = { controller.store.update { it.copy(mode = AppMode.ORGANIZATION) } },
        )
    }
}

/** Organization: unchanged flow (consent, pairing with the Pi hub, room readers). */
@Composable
private fun OrganizationRoot(
    app: FocusTagApp,
    prefill: Pair<String, String?>?,
    consent: Boolean,
    enrollment: com.focustag.app.data.model.Enrollment?,
    tick: Int,
    onBack: () -> Unit,
) {
    val hub by app.store.hub.collectAsState(initial = null)
    val cap = remember(tick, hub) { Capabilities.current(app) }

    when {
        !consent -> ConsentScreen(onAccept = { app.appScope.launch { app.store.setConsent(true) } }, onBack = onBack)
        enrollment == null -> EnrollScreen(app, prefill, onBack = onBack)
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
