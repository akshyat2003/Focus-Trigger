package com.focustag.app.ui

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.QrCodeScanner
import com.focustag.app.data.remote.EnrollLink
import com.journeyapps.barcodescanner.ScanContract
import com.journeyapps.barcodescanner.ScanOptions
import com.google.zxing.client.android.Intents
import androidx.compose.material3.Icon
import androidx.compose.foundation.layout.width
import android.content.pm.PackageManager
import android.text.format.DateUtils
import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import com.focustag.app.FocusTagApp
import com.focustag.app.data.model.Capability
import com.focustag.app.data.model.EnforcementStatus
import com.focustag.app.data.model.Enrollment
import com.focustag.app.data.remote.HubAddress
import com.focustag.app.data.model.HubState
import com.focustag.app.data.remote.ApiException
import com.focustag.app.data.remote.CommandChannel
import com.focustag.app.data.repository.InterceptionLog
import com.focustag.app.data.sync.ReconcileWorker
import com.focustag.app.ui.components.ClassroomTopBar
import com.focustag.app.ui.components.ErrorBanner
import com.focustag.app.ui.components.FunkyStage
import com.focustag.app.ui.components.PulseDot
import com.focustag.app.util.DeviceHardening
import kotlinx.coroutines.launch

// ------------------------------------------------------------------ consent
/**
 * Institution notice + prominent disclosure for the Accessibility and
 * notification-access permissions (PRD 11.2, 15.3). Shown before anything else.
 */
@Composable
fun ConsentScreen(onAccept: () -> Unit, onBack: (() -> Unit)? = null) {
    FunkyStage {
        Column(
            Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(24.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            ClassroomTopBar(title = "Before you start")
            Card {
                Text("Your institution uses FocusTag to keep rooms distraction-free. Please read how it works.")
            }
            Card("HOW IT STARTS") {
                Bullet("Tap your student card on a room's reader. The FocusTag hub sends that room's app policy to this phone.")
                Bullet("While you are checked in, apps the room doesn't allow are closed, and message notifications are cleared.")
                Bullet("Tap the same reader again to check out. Tapping another room's reader moves you there.")
                Bullet("There is no on/off switch on the phone. Only a reader tap starts or ends a session.")
            }
            Card("WHY IT NEEDS ACCESSIBILITY AND NOTIFICATION ACCESS") {
                Bullet("Accessibility lets FocusTag see which app is open, close blocked apps, and stop FocusTag from being uninstalled or switched off during a session.")
                Bullet("Notification access lets FocusTag clear message notifications so you can't reply from the shade during a session.")
                Bullet("FocusTag does nothing with either permission when you are not checked in to a room.")
            }
            Card("WHAT YOUR INSTITUTION CAN SEE") {
                Bullet("The room you last tapped into and when. This is not GPS or continuous location tracking.")
                Bullet("Which room policy is active on this phone and whether blocking is switched on.")
                Bullet("The list of installed app names, so staff can choose what a room allows.")
            }
            Card("WHAT IT NEVER COLLECTS") {
                Bullet("GPS location, contacts, message content, browsing history, photos or microphone.")
                Bullet("The camera is used only while you scan the pairing QR code. Nothing it sees is saved or sent.")
                Bullet("Which apps you tried to open during a session stays on this phone.")
            }
            Button(
                onClick = onAccept,
                modifier = Modifier.fillMaxWidth().height(52.dp),
                shape = RoundedCornerShape(16.dp)
            ) { Text("I understand and agree") }
            if (onBack != null) {
                TextButton(onClick = onBack, modifier = Modifier.fillMaxWidth()) {
                    Text("Not from an organization? Go back")
                }
            }
        }
    }
}

// ------------------------------------------------------------------ enrollment
@Composable
fun EnrollScreen(app: FocusTagApp, prefill: Pair<String, String?>?, onBack: (() -> Unit)? = null) {
    var server by remember { mutableStateOf(prefill?.first ?: "") }
    var code by remember { mutableStateOf(prefill?.second ?: "") }
    var busy by remember { mutableStateOf(false) }
    var message by remember { mutableStateOf<String?>(null) }
    var testResult by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()
    val scanner = rememberLauncherForActivityResult(ScanContract()) { result ->
        val parsed = EnrollLink.parse(result.contents)
        when {
            parsed != null -> {
                server = parsed.server
                parsed.code?.let { code = it }
                message = null
                testResult = if (parsed.code != null) "QR code scanned. Check the details, then tap Pair phone."
                else "Scanned the hub address. Type the pairing code."
            }
            result.contents != null -> message = "That QR code is not a FocusTag pairing code. Scan the code shown in the dashboard."
            result.originalIntent?.hasExtra(Intents.Scan.MISSING_CAMERA_PERMISSION) == true ->
                message = "Camera permission is needed to scan. You can type the hub address and code instead."
        }
    }

    FunkyStage {
        Column(
            Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(24.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            ClassroomTopBar(title = "Pair this phone")
            Card {
                Text("Scan the pairing QR code your administrator shows you, or type the details below.")
                Button(
                    enabled = !busy,
                    modifier = Modifier.fillMaxWidth().height(52.dp),
                    shape = RoundedCornerShape(16.dp),
                    onClick = {
                        scanner.launch(
                            ScanOptions()
                                .setDesiredBarcodeFormats(ScanOptions.QR_CODE)
                                .setPrompt("Point the camera at the pairing QR code")
                                .setBeepEnabled(false)
                                .setOrientationLocked(false)
                        )
                    },
                ) {
                    Icon(Icons.Filled.QrCodeScanner, contentDescription = null)
                    Spacer(Modifier.width(8.dp))
                    Text("Scan QR code")
                }
                OutlinedTextField(
                    value = server, onValueChange = { server = it }, singleLine = true,
                    label = { Text("FocusTag hub address") },
                    placeholder = { Text("https://192.168.50.10:8443") },
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri),
                    modifier = Modifier.fillMaxWidth(),
                )
                OutlinedTextField(
                    value = code, onValueChange = { code = it.uppercase() }, singleLine = true,
                    label = { Text("Pairing code") },
                    placeholder = { Text("ABCD-EFGH-JKLM") },
                    keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Characters),
                    modifier = Modifier.fillMaxWidth(),
                )
                Button(
                    enabled = !busy && server.isNotBlank() && code.length >= 6,
                    modifier = Modifier.fillMaxWidth().height(52.dp),
                    shape = RoundedCornerShape(16.dp),
                    onClick = {
                        busy = true
                        message = null
                        scope.launch {
                            message = try {
                                app.enroll(server, code)
                                null
                            } catch (e: ApiException) {
                                when (e.code) {
                                    "INVALID_PAIRING_TOKEN" -> "That code is invalid, expired or already used. Ask for a new one."
                                    "DEVICE_ALREADY_ACTIVE" -> "Another phone is already enrolled for you. Ask your administrator."
                                    else -> e.message
                                }
                            } catch (e: IllegalArgumentException) {
                                e.message
                            } catch (e: Exception) {
                                "Could not connect to the hub. " +
                                    app.describeConnectionError(e, runCatching { FocusTagApp.normalizeServer(server) }.getOrDefault(server))
                            }
                            busy = false
                        }
                    }
                ) { Text(if (busy) "Pairing…" else "Pair phone") }
                OutlinedButton(
                    enabled = !busy && server.isNotBlank(),
                    modifier = Modifier.fillMaxWidth(),
                    onClick = {
                        scope.launch {
                            testResult = try {
                                val url = FocusTagApp.normalizeServer(server)
                                app.api.health(url); "Hub reachable over HTTPS at $url"
                            } catch (e: IllegalArgumentException) {
                                e.message
                            } catch (e: Exception) {
                                "Cannot reach hub: " +
                                    app.describeConnectionError(e, runCatching { FocusTagApp.normalizeServer(server) }.getOrDefault(server))
                            }
                        }
                    }
                ) { Text("Test connection") }
                testResult?.let { Text(it, color = MaterialTheme.colorScheme.onSurfaceVariant) }
                HubAddress.shortFingerprint(app.caFingerprint)?.let {
                    Text("Trusted site CA: $it…", style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
            message?.let { ErrorBanner(it) }
            if (onBack != null) {
                TextButton(enabled = !busy, onClick = onBack, modifier = Modifier.fillMaxWidth()) {
                    Text("Using FocusTag for yourself? Go back")
                }
            }
        }
    }
}

// ------------------------------------------------------------------ door (home)
/**
 * The classroom app's "door" screen, driven by the Pi instead of a tag:
 * "At the door" until a reader tap checks the student in, then "In <room>".
 */
@Composable
fun DoorScreen(
    app: FocusTagApp, enr: Enrollment, hub: HubState, cap: Capability, status: EnforcementStatus,
    modifier: Modifier,
) {
    val conn by app.channel.status.collectAsState()
    val ctx = LocalContext.current
    val inRoom = hub.zoneId != null
    val wash by animateColorAsState(
        if (inRoom) Color(0x33C23B3B) else Color.Transparent, tween(500), label = "wash"
    )
    val caught = remember(hub.lastAppliedAt, status) { InterceptionLog.summary(ctx) }

    FunkyStage {
        Box(modifier.fillMaxSize().background(wash)) {
            Column(
                Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp, vertical = 12.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp)
            ) {
                ClassroomTopBar(
                    title = if (inRoom) "In ${hub.zoneName ?: "a room"}" else "At the door",
                    trailing = { PulseDot(active = inRoom) }
                )
                Surface(
                    shape = RoundedCornerShape(28.dp),
                    color = if (inRoom) Color(0xFF3A2424) else Color(0xFF16343A),
                    modifier = Modifier.fillMaxWidth()
                ) {
                    Column(Modifier.padding(24.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                        Text(
                            if (inRoom) "LIVE · ROOM LOCK" else "READY",
                            color = Color(0xFFE7B08A), style = MaterialTheme.typography.labelLarge
                        )
                        Text(
                            if (inRoom) "Focus on." else "Tap your card at the room reader.",
                            color = Color(0xFFF6F1E8), style = MaterialTheme.typography.displaySmall
                        )
                        Text(
                            if (inRoom) "Apps this room doesn't allow are closed until you tap the same reader again."
                            else "Hi ${enr.studentName.substringBefore(' ')}. Nothing is blocked right now.",
                            color = Color(0xFFF6F1E8).copy(alpha = 0.85f)
                        )
                    }
                }
                when {
                    inRoom && status == EnforcementStatus.ENFORCEMENT_DEGRADED ->
                        ErrorBanner("You're checked in, but the lock is not running. Turn Accessibility back on. Your administrator can see this.")
                    inRoom && status == EnforcementStatus.ENFORCEMENT_FAILED ->
                        ErrorBanner("The room lock did not arm. Show the Help screen to your administrator.")
                    hub.lastStatus == "PARTIAL" && cap.enforcementIssue != null ->
                        ErrorBanner(issueLabel(cap.enforcementIssue))
                }
                if (inRoom && caught.sessionId != null && caught.count > 0) {
                    Card("CAUGHT THIS SESSION") {
                        Text("${caught.count} time${if (caught.count == 1) "" else "s"}" +
                            (caught.lastPackage?.let { " · last: ${labelFor(ctx.packageManager, it)}" } ?: ""))
                    }
                }
                Card("HUB") {
                    KV("Connection", connLabel(conn))
                    KV("Room policy", hub.policyId?.let { "$it v${hub.policyVersion ?: "-"}" } ?: "None")
                    KV("Lock", statusLabel(status))
                    KV("Last sync", ago(hub.lastSyncAt))
                }
                if (!DeviceHardening.isIgnoringBatteryOptimizations(ctx)) {
                    Card("KEEP FOCUSTAG AWAKE") {
                        Text("Some phones put FocusTag to sleep and miss your reader taps. Allow it to run unrestricted.")
                        OutlinedButton(onClick = { DeviceHardening.requestUnrestrictedBattery(ctx) }) { Text("Allow") }
                    }
                }
                OutlinedButton(
                    modifier = Modifier.fillMaxWidth(),
                    onClick = { ReconcileWorker.runOnce(app); app.channel.reconnect() }
                ) { Text("Sync now") }
                Text(
                    "Your institution sees your last tap-confirmed room and lock status. FocusTag does not track your location.",
                    color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodyMedium,
                )
            }
        }
    }
}

// ------------------------------------------------------------------ apps (read-only)
@Composable
fun AppsScreen(app: FocusTagApp, hub: HubState, blockedNow: Set<String>, modifier: Modifier) {
    val ctx = LocalContext.current
    val rows = remember(blockedNow) {
        blockedNow.filter { it != ctx.packageName }
            .map { it to labelFor(ctx.packageManager, it) }
            .sortedBy { it.second.lowercase() }
    }
    FunkyStage {
        Column(modifier.fillMaxSize().padding(20.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            ClassroomTopBar(eyebrow = "READ ONLY", title = "Apps")
            Card {
                Text(
                    if (hub.zoneId == null) "Nothing is blocked. When you tap into a room, its list shows here."
                    else "Closed while you are in ${hub.zoneName ?: "this room"}: the room's policy, plus browsers, social " +
                        "and messaging apps, app stores, Settings, file managers and installers."
                )
            }
            if (rows.isNotEmpty()) {
                Surface(shape = RoundedCornerShape(24.dp), color = MaterialTheme.colorScheme.surface,
                    modifier = Modifier.fillMaxWidth().weight(1f)) {
                    LazyColumn(Modifier.padding(horizontal = 18.dp, vertical = 8.dp)) {
                        items(rows, key = { it.first }) { (pkg, label) ->
                            Column(Modifier.padding(vertical = 10.dp)) {
                                Text(label, fontWeight = FontWeight.Medium)
                                Text(
                                    if (pkg in hub.zoneBlocked) "Room policy" else "Classroom default",
                                    style = MaterialTheme.typography.bodyMedium,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant
                                )
                            }
                            HorizontalDivider()
                        }
                    }
                }
            }
        }
    }
}

// ------------------------------------------------------------------ help / diagnostics
@Composable
fun HelpScreen(app: FocusTagApp, enr: Enrollment, hub: HubState, cap: Capability, modifier: Modifier) {
    val conn by app.channel.status.collectAsState()
    val err by app.channel.lastError.collectAsState()
    var test by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()
    FunkyStage {
        Column(
            modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(20.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            ClassroomTopBar(title = "Help")
            Card("SHOW THIS TO YOUR ADMINISTRATOR") {
                KV("Support code", enr.deviceId.take(8).uppercase())
                KV("Student", enr.studentName)
                KV("Hub", enr.serverUrl)
                KV("Connection", connLabel(conn))
                err?.let { KV("Last error", it) }
                KV("Lock", if (cap.enforcementActive) "Accessibility on" else "Accessibility off")
                KV("School-owned", if (cap.deviceOwner) "Yes" else "No")
                cap.enforcementIssue?.let { KV("Issue", issueLabel(it)) }
                KV("Last command #", hub.lastAppliedSequence.toString())
                KV("Last ACK", hub.lastAck?.let { "${it.overallStatus} · ${it.appliedAt}" } ?: "—")
                KV("App version", app.appVersion())
            }
            OutlinedButton(modifier = Modifier.fillMaxWidth(), onClick = {
                scope.launch {
                    test = try { app.api.health(enr.serverUrl); "Hub reachable over TLS" }
                    catch (e: Exception) { "Failed: " + app.describeConnectionError(e, enr.serverUrl) }
                }
            }) { Text("Test hub connection") }
            OutlinedButton(modifier = Modifier.fillMaxWidth(), onClick = {
                app.channel.reconnect(); ReconcileWorker.runOnce(app)
            }) { Text("Reconnect") }
            test?.let { Text(it, color = MaterialTheme.colorScheme.onSurfaceVariant) }
        }
    }
}

// ------------------------------------------------------------------ bits
@Composable
internal fun Card(eyebrow: String? = null, content: @Composable () -> Unit) {
    Surface(
        shape = RoundedCornerShape(24.dp),
        color = MaterialTheme.colorScheme.surface,
        shadowElevation = 1.dp,
        modifier = Modifier.fillMaxWidth()
    ) {
        Column(Modifier.padding(18.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            if (eyebrow != null) {
                Text(eyebrow, style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.secondary,
                    fontWeight = FontWeight.Bold)
            }
            content()
        }
    }
}

@Composable
internal fun Bullet(text: String) {
    Row { Text("•  ", color = MaterialTheme.colorScheme.primary); Text(text) }
}

@Composable
internal fun KV(k: String, v: String) {
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.Top) {
        Text(k, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.weight(0.42f))
        Text(v, modifier = Modifier.weight(0.58f))
    }
}

private fun labelFor(pm: PackageManager, pkg: String): String = try {
    pm.getApplicationLabel(pm.getApplicationInfo(pkg, 0)).toString()
} catch (e: PackageManager.NameNotFoundException) {
    pkg
}

private fun connLabel(s: CommandChannel.Status) = when (s) {
    CommandChannel.Status.CONNECTED -> "Connected"
    CommandChannel.Status.CONNECTING -> "Connecting…"
    CommandChannel.Status.WAITING_RETRY -> "Offline – retrying (last room stays locked)"
    CommandChannel.Status.AUTH_FAILED -> "Not authorised – contact your administrator"
    CommandChannel.Status.NOT_ENROLLED -> "Not paired"
    CommandChannel.Status.IDLE -> "Background sync"
}

private fun statusLabel(s: EnforcementStatus) = when (s) {
    EnforcementStatus.ENFORCEMENT_ACTIVE -> "Armed"
    EnforcementStatus.ENFORCEMENT_DEGRADED -> "Checked in, lock not running"
    EnforcementStatus.ENFORCEMENT_FAILED -> "Failed to arm"
    EnforcementStatus.ENFORCEMENT_SIMULATED -> "Simulated"
    EnforcementStatus.CLEANUP_PENDING -> "Releasing…"
    EnforcementStatus.ENFORCEMENT_LOST -> "Lost"
    EnforcementStatus.IDLE, EnforcementStatus.DEVICE_OWNER_READY -> "Off (not in a room)"
    EnforcementStatus.NOT_DEVICE_OWNER -> "Off – Accessibility needed"
}

private fun issueLabel(issue: String) = when (issue) {
    "ACCESSIBILITY_SERVICE_DISABLED" -> "Accessibility is off. The room lock can't run."
    "ACCESSIBILITY_SERVICE_NOT_RUNNING" -> "Accessibility is on but Android hasn't started it yet."
    "NOTIFICATION_ACCESS_DISABLED" -> "Notification access is off, so message notifications are not being cleared."
    else -> issue
}

private fun ago(t: Long?): String =
    t?.let { DateUtils.getRelativeTimeSpanString(it, System.currentTimeMillis(), DateUtils.MINUTE_IN_MILLIS).toString() }
        ?: "Never"
