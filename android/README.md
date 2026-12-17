# FocusTag student app (Android, Kotlin + Jetpack Compose)

Same enforcement as the classroom app ([Amartya2005/FocusTag](https://github.com/Amartya2005/FocusTag)).
Only the **activation** is different:

| | Classroom app | This app (FocusTag-Pi) |
|---|---|---|
| Starts a session | Student taps an NFC tag / scans a QR on the phone → Supabase `tap_focus` | Student taps their card on a **zone reader** (ESP32) → the **Pi hub** resolves CHECK_IN / TRANSFER / CHECK_OUT and pushes a signed `APPLY_POLICY` |
| Ends a session | Same tag / QR again | Same reader again (Pi sends `zone_id = null`) |
| Block list source | Class block list from Supabase | Zone policy (`desired_blocked_packages`) from the Pi |
| Identity | Supabase sign-in | One-time pairing code / QR from the dashboard |

Everything below the activation layer is the classroom app's code, carried over
file-for-file where possible:

| Piece | File | Origin |
|---|---|---|
| Strategy interface, Accessibility strategy, no-op strategy | `domain/EnforcementStrategy.kt`, `AccessibilityEnforcementStrategy.kt`, `NoOpEnforcementStrategy.kt` | verbatim |
| Policy engine (CORE / RESTRICTED / ALLOWABLE → PROTECTED / BLOCK / ALLOW) | `domain/PolicyEngine.kt` | verbatim |
| Uninstall guard (installers, file managers, Settings app-info, launcher "uninstall", Accessibility settings) | `domain/UninstallGuard.kt` | verbatim |
| Notification reply guard + listener | `domain/NotificationReplyGuard.kt`, `data/service/FocusNotificationGuardService.kt` | verbatim |
| Session lock across reboot (device-protected storage) | `domain/SessionLockStore.kt` | verbatim |
| School-owned (Device Owner) baseline | `domain/SchoolOwnedPolicy.kt`, `UninstallBlockController.kt` | verbatim |
| Accessibility service (HOME/BACK, overlay banner, "Back to class" screen + notification) | `data/service/FocusTagAccessibilityService.kt`, `CaughtBannerActivity.kt` | verbatim + hosts the Pi channel; interceptions logged locally instead of Supabase |
| Foreground watchdog while armed | `data/service/FocusWatchdogService.kt` | verbatim + keeps the Pi channel open; FGS start wrapped so a background refusal can't crash |
| Snapshot / ledger / status persistence | `data/repository/EnforcementRepository.kt`, `data/model/EnforcementModels.kt` | verbatim |
| Coordinator + hub | `domain/EnforcementCoordinator.kt`, `EnforcementCoordinatorHub.kt` | Supabase history removed; `classBlocked` → zone policy |
| App classification | `data/repository/AppInventoryRepository.kt` | verbatim **+ dialer, home screen and emergency are SYSTEM_REQUIRED (never blocked)** |
| Boot / direct-boot re-arm, FLAG_SECURE, ACS + notification gates, theme | `data/receiver/FocusBootReceiver.kt`, `FocusTagApp.kt`, `ui/acs/AcsRequiredGate.kt`, `ui/theme/*`, `ui/components/ClassroomChrome.kt` | verbatim + Pi wiring |

### What a session blocks (same as the classroom app)

While the phone is checked in to a zone:

- every launcher app that is not a *productivity* app, plus the always-restricted
  list (Settings, Play Store, browsers, Instagram, TikTok, YouTube, X, Snapchat, Facebook)
- productivity apps that the **zone policy** lists
- package installers and file managers (uninstall guard)
- messaging apps (WhatsApp, Telegram, Signal, Messages, …), and their
  notifications are cleared
- Settings / launcher / System UI screens that would uninstall FocusTag, force
  stop it, or switch its Accessibility service off

Never blocked: FocusTag itself, the home screen, the phone dialer and emergency info.

### Activation layer (the only new code)

| PRD | Where |
|---|---|
| 7.4 verify signature + sequence, then start/stop the session, persist, ACK | `domain/HubCommandProcessor.kt` |
| Command signature (ECDSA P-256, pinned at enrollment) | `domain/CommandVerifier.kt` ↔ `backend/app/security.py` |
| 11.3 keep the last session offline; re-arm after reboot / process death | `HubCommandProcessor.reassert()`, `FocusBootReceiver`, `FocusTagApp` |
| 11.6 WSS channel + durable HTTPS reconcile | `data/remote/CommandChannel.kt`, `data/sync/ReconcileWorker.kt` |
| 13.4 / 13.5 command + ACK contracts | `data/model/HubModels.kt` |
| 15.1 device token in protected storage | `data/local/SecureStore.kt` (Android Keystore AES-GCM) |
| 7.3 package inventory for the dashboard | `data/repository/HubInventory.kt` |
| ADR-009 capability (mode / active / issue) | `domain/Capabilities.kt` |

ACK semantics: `applied_packages` are the zone-listed packages that are in the
armed ledger. `UNAVAILABLE` while Accessibility is off (the session is still
armed and starts blocking the moment it is switched on). `PARTIAL` when a
listed package is not installed / not launchable, or notification access is off.

## Build

Requirements: JDK 17 or newer (21 tested), Android SDK platform 35 and
build-tools 35.0.0 (Android Studio Ladybug or newer installs these for you).

1. Generate the site certificates (once per site). Re-running the script reuses
   an existing `ca.pem`/`ca.key`, so you can re-issue the Pi's server
   certificate for a new IP without rebuilding the app:
   `python tools/gen_site_ca.py --out backend/data/tls --ip <PI_IP> --dns focustag-edge.local`
2. Copy the **public** CA cert into the app:
   `mkdir -p android/app/src/main/res/raw && cp backend/data/tls/ca.pem android/app/src/main/res/raw/focustag_ca.pem`
   The build fails without it on purpose. The app only trusts this CA and
   never uses plain HTTP (PRD §4.4). The file is git-ignored because it is
   per-site.
3. Point Gradle at the SDK (`android/local.properties`, git-ignored):
   `sdk.dir=/path/to/android-sdk`, or set `ANDROID_HOME`.
4. `cd android && ./gradlew assembleDebug` (or open the folder in Android Studio).
   The APK is written to `app/build/outputs/apk/debug/app-debug.apk`.

Keep `ca.key` private and backed up. Every APK you ship trusts that CA: if the
key is lost, a new CA means rebuilding and reinstalling the app on every phone.

> **Build status.** The whole app, including the Compose UI, compiles and
> `assembleDebug` produces a signed debug APK (compileSdk/targetSdk 35,
> minSdk 26) with 3 deprecation warnings and no errors. The classroom app's
> `UninstallGuardTest` passes. It has not yet been run on a physical phone or
> emulator. A release build needs your own signing key (`*.jks` is git-ignored).

School-owned phone (no accounts on the device):

```bash
adb shell dpm set-device-owner com.focustag.app/.data.receiver.FocusDeviceAdminReceiver
```

## Student flow

1. **Consent** – what Accessibility and notification access are used for, what
   the institution sees (PRD §11.2, §15.3).
2. **Pair** – scan the dashboard QR (`focustag://enroll?server=…&code=…`) or type
   the hub address and code.
3. **Gates (fail-closed, same as the classroom door screen)** – Accessibility
   on, then notification access on. On Android 13+ sideloaded installs, first
   use *App info → ⋮ → Allow restricted settings*.
4. **Room** – "At the door" until a reader tap; "In <room>" with the lock
   status, hub connection and how often the lock bounced you. **Apps** is a
   read-only list of what is closed right now. **Help** shows diagnostics and a
   support code. There is no on/off switch.

## Personal mode (individual buyers)

On first launch the app asks **Organization** or **Personal**. Organization is
everything above, unchanged. Personal is for someone who bought a FocusTag for
themselves: no hub, no pairing, no dashboard.

| | Organization | Personal |
|---|---|---|
| Starts / ends a session | Card tap on a zone reader → signed `APPLY_POLICY` from the Pi | Tap **your own NFC tag** on the phone (any NFC sticker, fob or card) |
| What is locked | Zone policy from the dashboard (RESTRICTED always blocked) | Exactly the apps the user ticks, plus Settings; installers, file managers and message apps are always locked (same strategy as org) |
| Where analytics go | Pi + dashboard | **Phone only** – Insights tab (today, 7-day chart, streak, sessions, apps you reached for) |
| Lost tag | Ask the admin | Emergency unlock after a 15-minute wait (logged in Insights) |

How it works:

1. **Choose Personal** → short notice (Accessibility + notification access, data stays on the phone).
2. **Gates** – Accessibility, then notification access (same fail-closed gates as org).
3. **Register the tag** – hold it to the phone. FocusTag writes
   `focustag://tag?k=<random token>` plus an Android Application Record onto
   blank (or already-FocusTag) tags, so a tap opens FocusTag even when it is
   closed. Tags carrying someone else's data are never overwritten. Only salted
   SHA-256 hashes of the tag UID and token are stored; a tap matches either, so
   read-only tags (UID) and tags with random UIDs (token) both work.
4. **Focus / Apps / Insights / Settings** tabs. Tap the tag to lock, tap again
   to unlock. A different tag shows "That isn't your FocusTag". The app list,
   tag and mode can't be changed while locked.

Under the hood personal mode reuses the same `EnforcementCoordinator` +
Accessibility strategy with owner id `personal` (org uses the enrolled device
id, so the two can't both own the lock). The only engine change is
`PolicyEngine.resolveExact` (block exactly the chosen list; FocusTag stays
PROTECTED, dialer / home / emergency stay allowed), selected by
`startEnforcement(..., exact = true)`; org calls are untouched. Code:
`personal/` (store, controller, tag matching, NFC read/write, stats) and
`ui/personal/PersonalScreens.kt`. Pure logic is unit-tested
(`PersonalTagTest`, `FocusStatsTest`, `PolicyEngineExactTest`).

Phones already enrolled with an organization (or that accepted the org notice
before this version) go straight to Organization; the chooser only appears on
fresh installs. Org screens before pairing have a "go back" link to the chooser.

## Testing without a phone

`tools/sim_device.py` speaks the same protocol (enroll, HELLO, verify the
signature, ACK). See the root README.
