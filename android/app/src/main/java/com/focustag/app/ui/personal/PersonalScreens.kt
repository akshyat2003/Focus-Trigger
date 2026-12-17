package com.focustag.app.ui.personal

import android.provider.Settings
import android.text.format.DateUtils
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Apps
import androidx.compose.material.icons.outlined.Business
import androidx.compose.material.icons.outlined.Insights
import androidx.compose.material.icons.outlined.Lock
import androidx.compose.material.icons.outlined.Nfc
import androidx.compose.material.icons.outlined.Person
import androidx.compose.material.icons.outlined.Settings
import androidx.compose.material3.Button
import androidx.compose.material3.Checkbox
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.focustag.app.FocusTagApp
import com.focustag.app.personal.AppMode
import com.focustag.app.personal.EndReason
import com.focustag.app.personal.FocusSession
import com.focustag.app.personal.FocusStats
import com.focustag.app.personal.PersonalMode
import com.focustag.app.personal.PersonalState
import com.focustag.app.personal.PickerApp
import com.focustag.app.personal.TagEvent
import com.focustag.app.ui.Bullet
import com.focustag.app.ui.Card
import com.focustag.app.ui.KV
import com.focustag.app.ui.components.ClassroomTopBar
import com.focustag.app.ui.components.ErrorBanner
import com.focustag.app.ui.components.FunkyStage
import com.focustag.app.ui.components.PulseDot
import com.focustag.app.util.DeviceHardening
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.time.ZoneId

private val LockedInk = Color(0xFF3A2424)
private val ReadyInk = Color(0xFF16343A)
private val CardText = Color(0xFFF6F1E8)
private val CardEyebrow = Color(0xFFE7B08A)

// ------------------------------------------------------------------ first launch
/** First screen after install: who is this phone's FocusTag for? */
@Composable
fun ModeChooserScreen(onPick: (AppMode) -> Unit) {
    FunkyStage {
        Column(
            Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(24.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp),
        ) {
            ClassroomTopBar(title = "Welcome")
            Text(
                "How will you use FocusTag?",
                style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Bold,
            )
            ModeCard(
                icon = Icons.Outlined.Business,
                title = "Organization",
                body = "Your school, college or workplace gave you FocusTag. Tap your card at room readers; your organization sets the rules and sees your room on its dashboard.",
                onClick = { onPick(AppMode.ORGANIZATION) },
            )
            ModeCard(
                icon = Icons.Outlined.Person,
                title = "Personal",
                body = "You have your own FocusTag. Tap it to lock the apps you choose and tap again to unlock. Your focus stats stay on this phone.",
                onClick = { onPick(AppMode.PERSONAL) },
            )
        }
    }
}

@Composable
private fun ModeCard(icon: ImageVector, title: String, body: String, onClick: () -> Unit) {
    Surface(
        onClick = onClick,
        shape = RoundedCornerShape(28.dp),
        color = MaterialTheme.colorScheme.surface,
        shadowElevation = 2.dp,
        modifier = Modifier.fillMaxWidth(),
    ) {
        Row(Modifier.padding(22.dp), verticalAlignment = Alignment.CenterVertically) {
            Box(
                Modifier.size(52.dp).background(MaterialTheme.colorScheme.primary.copy(alpha = 0.14f), CircleShape),
                contentAlignment = Alignment.Center,
            ) { Icon(icon, null, tint = MaterialTheme.colorScheme.primary) }
            Spacer(Modifier.width(16.dp))
            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text(title, style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.SemiBold)
                Text(body, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
    }
}

// ------------------------------------------------------------------ personal notice
/** Prominent disclosure for personal mode (Accessibility + notification access). */
@Composable
fun PersonalIntroScreen(onAccept: () -> Unit, onBack: () -> Unit) {
    FunkyStage {
        Column(
            Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(24.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            ClassroomTopBar(eyebrow = "FOCUSTAG · PERSONAL", title = "How it works")
            Card("TAP TO LOCK, TAP TO UNLOCK") {
                Bullet("Register your FocusTag once. After that, tapping it on the back of your phone locks the apps you chose.")
                Bullet("Tap the same tag again to unlock. No other tag works, and there is no unlock button.")
                Bullet("While locked, Settings, app installers, file managers and message apps are locked too, so the lock can't be switched off or skipped.")
                Bullet("Calls, the home screen and FocusTag itself always work.")
            }
            Card("LOST YOUR TAG?") {
                Bullet("Ask for an emergency unlock in FocusTag. It unlocks after a ${PersonalMode.EMERGENCY_DELAY_MS / 60_000}-minute wait, or straight away if you find your tag and tap it.")
            }
            Card("WHY IT NEEDS ACCESSIBILITY AND NOTIFICATION ACCESS") {
                Bullet("Accessibility lets FocusTag see which app is open, close locked apps, and stop FocusTag from being uninstalled or switched off while you're locked.")
                Bullet("Notification access lets FocusTag clear message notifications so you can't reply from the shade while you're locked.")
                Bullet("FocusTag does nothing with either permission while you're unlocked.")
            }
            Card("YOUR DATA STAYS ON THIS PHONE") {
                Bullet("No account and no organization dashboard. Your focus time, sessions and which apps you tried to open are kept only on this phone.")
                Bullet("FocusTag stores a scrambled fingerprint of your tag, not the tag's data.")
            }
            Button(
                onClick = onAccept,
                modifier = Modifier.fillMaxWidth().height(52.dp),
                shape = RoundedCornerShape(16.dp),
            ) { Text("Set up personal mode") }
            TextButton(onClick = onBack, modifier = Modifier.fillMaxWidth()) { Text("Back") }
        }
    }
}

@Composable
fun NfcMissingScreen(onBack: () -> Unit) {
    FunkyStage {
        Column(
            Modifier.fillMaxSize().padding(24.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp, Alignment.CenterVertically),
        ) {
            ClassroomTopBar(eyebrow = "FOCUSTAG · PERSONAL", title = "NFC needed")
            Card {
                Text("This phone doesn't have NFC, so it can't read a FocusTag. Personal mode needs a phone with NFC.")
            }
            OutlinedButton(onClick = onBack, modifier = Modifier.fillMaxWidth()) { Text("Back") }
        }
    }
}

// ------------------------------------------------------------------ tag registration
@Composable
fun RegisterTagScreen(app: FocusTagApp, nfcOn: Boolean, onCancel: (() -> Unit)? = null) {
    val controller = app.personal
    DisposableEffect(Unit) {
        controller.registering.value = true
        onDispose { controller.registering.value = false }
    }
    val event by controller.event.collectAsState()
    val ctx = LocalContext.current
    val started = remember { System.currentTimeMillis() }
    FunkyStage {
        Column(
            Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(24.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            ClassroomTopBar(eyebrow = "FOCUSTAG · PERSONAL", title = "Register your tag", trailing = { PulseDot(active = nfcOn) })
            Surface(shape = RoundedCornerShape(28.dp), color = ReadyInk, modifier = Modifier.fillMaxWidth()) {
                Column(Modifier.padding(24.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    Icon(Icons.Outlined.Nfc, null, tint = CardEyebrow, modifier = Modifier.size(40.dp))
                    Text("Hold your FocusTag to the back of the phone.", color = CardText, style = MaterialTheme.typography.headlineSmall)
                    Text(
                        "Keep it there for a second. Only this tag will lock and unlock your apps.",
                        color = CardText.copy(alpha = 0.85f),
                    )
                }
            }
            if (!nfcOn) {
                ErrorBanner("NFC is off. Turn it on to read your tag.")
                OutlinedButton(
                    modifier = Modifier.fillMaxWidth(),
                    onClick = { runCatching { ctx.startActivity(android.content.Intent(Settings.ACTION_NFC_SETTINGS)) } },
                ) { Text("Turn on NFC") }
            }
            event?.takeIf { it.at >= started && it.kind == TagEvent.Kind.ERROR }?.let { ErrorBanner(it.message) }
            Card("GOOD TO KNOW") {
                Bullet("Any NFC sticker, key fob or card works. FocusTag writes a small code onto blank tags so it can open itself when you tap.")
                Bullet("Tags that already hold someone else's data are never overwritten.")
            }
            if (onCancel != null) {
                TextButton(onClick = onCancel, modifier = Modifier.fillMaxWidth()) { Text("Cancel") }
            }
        }
    }
}

// ------------------------------------------------------------------ home
private enum class PTab(val label: String, val icon: ImageVector) {
    FOCUS("Focus", Icons.Outlined.Lock),
    APPS("Apps", Icons.Outlined.Apps),
    INSIGHTS("Insights", Icons.Outlined.Insights),
    SETTINGS("Settings", Icons.Outlined.Settings),
}

@Composable
fun PersonalHome(app: FocusTagApp, state: PersonalState, nfcOn: Boolean, onSwitchToOrganization: () -> Unit) {
    val controller = app.personal
    val coordinator = remember { controller.coordinator() }
    val status by coordinator.status.collectAsState()
    val locked = remember(status, state.active) { controller.isLocked() }
    var tab by rememberSaveable { mutableStateOf(PTab.FOCUS) }
    var replacing by rememberSaveable { mutableStateOf(false) }
    LaunchedEffect(state.tag?.registeredAt) { replacing = false }

    if (replacing && !locked) {
        RegisterTagScreen(app, nfcOn, onCancel = { replacing = false })
        return
    }
    Scaffold(bottomBar = {
        NavigationBar {
            PTab.entries.forEach { t ->
                NavigationBarItem(
                    selected = tab == t,
                    onClick = { tab = t },
                    icon = { Icon(t.icon, null) },
                    label = { Text(t.label) },
                )
            }
        }
    }) { pad ->
        val m = Modifier.padding(pad)
        when (tab) {
            PTab.FOCUS -> FocusTab(app, state, locked, nfcOn, m)
            PTab.APPS -> AppsTab(app, state, locked, m)
            PTab.INSIGHTS -> InsightsTab(app, state, m)
            PTab.SETTINGS -> SettingsTab(app, state, locked, nfcOn, onReplaceTag = { replacing = true }, onSwitchToOrganization, m)
        }
    }
}

@Composable
private fun rememberNow(periodMs: Long = 1_000): Long {
    val now by produceState(System.currentTimeMillis()) {
        while (true) {
            delay(periodMs)
            value = System.currentTimeMillis()
        }
    }
    return now
}

@Composable
private fun FocusTab(app: FocusTagApp, state: PersonalState, locked: Boolean, nfcOn: Boolean, modifier: Modifier) {
    val controller = app.personal
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    val now = rememberNow()
    val event by controller.event.collectAsState()
    val active = state.active
    val stats = remember(state.history, active?.id, now / 60_000) {
        FocusStats.compute(state.history, active, now, ZoneId.systemDefault())
    }
    val lockCount by produceState<Int?>(null, state.selected) {
        value = withContext(Dispatchers.IO) {
            runCatching { controller.selectedPackages().count { controller.isInstalled(it) } }.getOrNull()
        }
    }

    FunkyStage {
        Column(
            modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp, vertical = 12.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            ClassroomTopBar(
                eyebrow = "FOCUSTAG · PERSONAL",
                title = if (locked) "Locked" else "Ready",
                trailing = { PulseDot(active = locked) },
            )
            Surface(
                shape = RoundedCornerShape(28.dp),
                color = if (locked) LockedInk else ReadyInk,
                modifier = Modifier.fillMaxWidth(),
            ) {
                Column(Modifier.padding(24.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    Text(if (locked) "LIVE · FOCUS LOCK" else "READY", color = CardEyebrow, style = MaterialTheme.typography.labelLarge)
                    Text(
                        if (locked) "Focus on." else "Tap your tag to lock.",
                        color = CardText, style = MaterialTheme.typography.displaySmall,
                    )
                    Text(
                        if (locked) "Your chosen apps stay closed until you tap your FocusTag again."
                        else "Hold your FocusTag to the back of the phone." +
                            (lockCount?.let { n -> " ${if (n == 1) "1 app" else "$n apps"} will lock, plus Settings and message apps." } ?: ""),
                        color = CardText.copy(alpha = 0.85f),
                    )
                    if (locked && active != null) {
                        Text(
                            "Focused for ${DateUtils.formatElapsedTime(active.durationMs(now) / 1000)}",
                            color = CardText, style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.SemiBold,
                        )
                    }
                }
            }
            event?.takeIf { now - it.at < 8_000 }?.let { e ->
                when (e.kind) {
                    TagEvent.Kind.ERROR, TagEvent.Kind.WRONG_TAG -> ErrorBanner(e.message)
                    else -> InfoBanner(e.message)
                }
            }
            if (!nfcOn) {
                ErrorBanner(
                    if (locked) "NFC is off. Turn it on from the quick settings panel, then tap your tag to unlock."
                    else "NFC is off. Turn it on to use your tag."
                )
                if (!locked) {
                    OutlinedButton(
                        modifier = Modifier.fillMaxWidth(),
                        onClick = { runCatching { ctx.startActivity(android.content.Intent(Settings.ACTION_NFC_SETTINGS)) } },
                    ) { Text("Turn on NFC") }
                }
            }
            Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                StatTile("Today", FocusStats.formatMinutes(stats.todayMinutes), Modifier.weight(1f))
                StatTile("Streak", "${stats.streakDays} day${if (stats.streakDays == 1) "" else "s"}", Modifier.weight(1f))
                StatTile(
                    if (locked) "Caught" else "This week",
                    if (locked) "${active?.attemptCount ?: 0}" else FocusStats.formatMinutes(stats.weekMinutes),
                    Modifier.weight(1f),
                )
            }
            if (locked) {
                EmergencyCard(app, state, now, onUnlock = {
                    scope.launch { withContext(Dispatchers.IO) { controller.emergencyUnlock() } }
                })
            }
            if (!DeviceHardening.isIgnoringBatteryOptimizations(ctx)) {
                Card("KEEP FOCUSTAG AWAKE") {
                    Text("Some phones put FocusTag to sleep and the lock can drop. Allow it to run unrestricted.")
                    OutlinedButton(onClick = { DeviceHardening.requestUnrestrictedBattery(ctx) }) { Text("Allow") }
                }
            }
            Text(
                "Your focus stats stay on this phone. Nothing is sent to an organization dashboard.",
                color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodyMedium,
            )
        }
    }
}

@Composable
private fun EmergencyCard(app: FocusTagApp, state: PersonalState, now: Long, onUnlock: () -> Unit) {
    val controller = app.personal
    val requestedAt = state.emergencyRequestedAt
    Card("LOST YOUR TAG?") {
        if (requestedAt == null) {
            Text("Emergency unlock opens your apps after a ${PersonalMode.EMERGENCY_DELAY_MS / 60_000}-minute wait. Tapping your tag still unlocks straight away.")
            OutlinedButton(onClick = { controller.requestEmergencyUnlock() }) { Text("Start emergency unlock") }
        } else {
            val remaining = (requestedAt + PersonalMode.EMERGENCY_DELAY_MS - now).coerceAtLeast(0)
            if (remaining > 0) {
                Text("Emergency unlock in ${DateUtils.formatElapsedTime(remaining / 1000)}", fontWeight = FontWeight.SemiBold)
                Text("Still want to focus? Cancel it.", color = MaterialTheme.colorScheme.onSurfaceVariant)
                OutlinedButton(onClick = { controller.cancelEmergencyUnlock() }) { Text("Cancel") }
            } else {
                Text("The wait is over. You can unlock without your tag.")
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Button(onClick = onUnlock) { Text("Unlock now") }
                    OutlinedButton(onClick = { controller.cancelEmergencyUnlock() }) { Text("Keep focusing") }
                }
            }
        }
    }
}

@Composable
private fun InfoBanner(message: String) {
    Surface(
        shape = RoundedCornerShape(16.dp),
        color = MaterialTheme.colorScheme.primaryContainer,
        modifier = Modifier.fillMaxWidth(),
    ) {
        Text(message, modifier = Modifier.padding(14.dp), color = MaterialTheme.colorScheme.onPrimaryContainer)
    }
}

@Composable
private fun StatTile(label: String, value: String, modifier: Modifier = Modifier) {
    Surface(shape = RoundedCornerShape(20.dp), color = MaterialTheme.colorScheme.surface, shadowElevation = 1.dp, modifier = modifier) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            Text(label.uppercase(), style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.secondary, fontWeight = FontWeight.Bold)
            Text(value, style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.SemiBold, maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
    }
}

// ------------------------------------------------------------------ apps picker
@Composable
private fun AppsTab(app: FocusTagApp, state: PersonalState, locked: Boolean, modifier: Modifier) {
    val controller = app.personal
    val apps by produceState<List<PickerApp>?>(null) {
        value = withContext(Dispatchers.IO) { controller.pickerApps() }
    }
    val list = apps
    val selected = remember(state.selected, list) { list?.let { controller.selectedPackages(it) } ?: emptySet() }

    Column(modifier.fillMaxSize().background(MaterialTheme.colorScheme.background)) {
        Column(Modifier.padding(horizontal = 20.dp, vertical = 12.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            ClassroomTopBar(eyebrow = "FOCUSTAG · PERSONAL", title = "Apps to lock")
            Text(
                if (locked) "You're locked. The list can be changed after you unlock."
                else "Ticked apps close while you're locked. ${selected.size} selected.",
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            Text(
                "Always locked during focus: Settings, app installers, file managers and message apps. Calls and the home screen always work.",
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            if (!locked && list != null) {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedButton(onClick = {
                        controller.setSelected(list.filter { it.suggested }.map { it.packageName }.toSet())
                    }) { Text("Suggested") }
                    OutlinedButton(onClick = { controller.setSelected(list.map { it.packageName }.toSet()) }) { Text("All") }
                    OutlinedButton(onClick = { controller.setSelected(emptySet()) }) { Text("None") }
                }
            }
        }
        HorizontalDivider()
        if (list == null) {
            Text("Loading apps…", modifier = Modifier.padding(20.dp))
        } else {
            LazyColumn(Modifier.fillMaxSize()) {
                items(list, key = { it.packageName }) { a ->
                    val checked = a.packageName in selected
                    Row(
                        Modifier.fillMaxWidth()
                            .clickable(enabled = !locked) {
                                controller.setSelected(if (checked) selected - a.packageName else selected + a.packageName)
                            }
                            .padding(horizontal = 12.dp, vertical = 2.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Checkbox(checked = checked, enabled = !locked, onCheckedChange = { on ->
                            controller.setSelected(if (on) selected + a.packageName else selected - a.packageName)
                        })
                        Column(Modifier.weight(1f)) {
                            Text(a.label, maxLines = 1, overflow = TextOverflow.Ellipsis)
                            if (a.suggested) {
                                Text("Suggested", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.secondary)
                            }
                        }
                    }
                }
            }
        }
    }
}

// ------------------------------------------------------------------ insights
@Composable
private fun InsightsTab(app: FocusTagApp, state: PersonalState, modifier: Modifier) {
    val controller = app.personal
    val now = rememberNow(30_000)
    val stats = remember(state.history, state.active, now) {
        FocusStats.compute(state.history, state.active, now, ZoneId.systemDefault())
    }
    FunkyStage {
        Column(
            modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp, vertical = 12.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            ClassroomTopBar(eyebrow = "FOCUSTAG · PERSONAL", title = "Insights")
            Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                StatTile("Today", FocusStats.formatMinutes(stats.todayMinutes), Modifier.weight(1f))
                StatTile("7 days", FocusStats.formatMinutes(stats.weekMinutes), Modifier.weight(1f))
                StatTile("Streak", "${stats.streakDays}d", Modifier.weight(1f))
            }
            Card("FOCUS THIS WEEK") {
                WeekChart(stats)
            }
            Card("SESSIONS") {
                KV("Total sessions", stats.totalSessions.toString())
                KV("Longest", FocusStats.formatMinutes(stats.longestMinutes))
                KV("Average", FocusStats.formatMinutes(stats.averageMinutes))
                KV("Emergency unlocks (7 days)", stats.emergencyUnlocksThisWeek.toString())
            }
            Card("APPS YOU REACHED FOR (7 DAYS)") {
                if (stats.topApps.isEmpty()) {
                    Text("Nothing yet. When the lock closes an app, it shows up here.", color = MaterialTheme.colorScheme.onSurfaceVariant)
                } else {
                    Text("${stats.attemptsThisWeek} blocked attempt${if (stats.attemptsThisWeek == 1) "" else "s"}", fontWeight = FontWeight.SemiBold)
                    stats.topApps.forEach { (pkg, n) -> KV(controller.labelFor(pkg), "$n×") }
                }
            }
            Card("RECENT SESSIONS") {
                if (stats.recent.isEmpty()) {
                    Text("Tap your tag to start your first session.", color = MaterialTheme.colorScheme.onSurfaceVariant)
                } else {
                    stats.recent.forEach { s -> SessionRow(s, now) }
                }
            }
            Text(
                "Calculated and stored on this phone only.",
                color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall,
            )
        }
    }
}

@Composable
private fun WeekChart(stats: FocusStats) {
    val max = (stats.week.maxOfOrNull { it.minutes } ?: 0L).coerceAtLeast(1L)
    Row(
        Modifier.fillMaxWidth().height(150.dp),
        horizontalArrangement = Arrangement.spacedBy(8.dp),
        verticalAlignment = Alignment.Bottom,
    ) {
        stats.week.forEachIndexed { i, day ->
            val isToday = i == stats.week.lastIndex
            Column(Modifier.weight(1f), horizontalAlignment = Alignment.CenterHorizontally) {
                Text(
                    if (day.minutes > 0) FocusStats.formatMinutes(day.minutes) else "",
                    style = MaterialTheme.typography.labelSmall, maxLines = 1,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                Box(
                    Modifier.fillMaxWidth()
                        .height((96f * day.minutes / max).coerceAtLeast(4f).dp)
                        .background(
                            if (isToday) MaterialTheme.colorScheme.secondary else MaterialTheme.colorScheme.primary,
                            RoundedCornerShape(topStart = 8.dp, topEnd = 8.dp, bottomStart = 2.dp, bottomEnd = 2.dp),
                        )
                )
                Spacer(Modifier.height(4.dp))
                Text(day.label, style = MaterialTheme.typography.labelSmall, fontWeight = if (isToday) FontWeight.Bold else FontWeight.Normal)
            }
        }
    }
}

@Composable
private fun SessionRow(s: FocusSession, now: Long) {
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) {
            Text(
                DateUtils.getRelativeTimeSpanString(s.startedAt, now, DateUtils.MINUTE_IN_MILLIS).toString(),
                fontWeight = FontWeight.SemiBold,
            )
            Text(
                buildString {
                    append(if (s.endedBy == EndReason.EMERGENCY) "Emergency unlock" else "Unlocked with tag")
                    if (s.attemptCount > 0) append(" · ${s.attemptCount} caught")
                },
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
        Text(FocusStats.formatMinutes(s.durationMs(now) / 60_000), fontWeight = FontWeight.SemiBold)
    }
}

// ------------------------------------------------------------------ settings
@Composable
private fun SettingsTab(
    app: FocusTagApp,
    state: PersonalState,
    locked: Boolean,
    nfcOn: Boolean,
    onReplaceTag: () -> Unit,
    onSwitchToOrganization: () -> Unit,
    modifier: Modifier,
) {
    val controller = app.personal
    val ctx = LocalContext.current
    var confirmClear by remember { mutableStateOf(false) }
    FunkyStage {
        Column(
            modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp, vertical = 12.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            ClassroomTopBar(eyebrow = "FOCUSTAG · PERSONAL", title = "Settings")
            Card("YOUR TAG") {
                KV("Registered", state.tag?.let {
                    DateUtils.formatDateTime(ctx, it.registeredAt, DateUtils.FORMAT_SHOW_DATE or DateUtils.FORMAT_SHOW_YEAR)
                } ?: "—")
                KV("NFC", if (nfcOn) "On" else "Off")
                OutlinedButton(enabled = !locked, onClick = onReplaceTag) { Text("Replace tag") }
                if (locked) Text("Unlock first to replace your tag.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            Card("YOUR DATA") {
                Text("${state.history.size} session${if (state.history.size == 1) "" else "s"} stored on this phone.")
                if (!confirmClear) {
                    OutlinedButton(enabled = state.history.isNotEmpty(), onClick = { confirmClear = true }) { Text("Clear focus history") }
                } else {
                    Text("Delete all past sessions and stats?", fontWeight = FontWeight.SemiBold)
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Button(onClick = { controller.clearHistory(); confirmClear = false }) { Text("Delete") }
                        OutlinedButton(onClick = { confirmClear = false }) { Text("Cancel") }
                    }
                }
            }
            Card("MODE") {
                Text("This phone uses FocusTag in Personal mode.")
                OutlinedButton(enabled = !locked, onClick = onSwitchToOrganization) { Text("Switch to Organization") }
                if (locked) Text("Unlock first to switch modes.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            Card("ABOUT") {
                KV("App version", app.appVersion())
                KV("Emergency unlock wait", "${PersonalMode.EMERGENCY_DELAY_MS / 60_000} minutes")
            }
        }
    }
}

