# ADR-009: Accessibility-service enforcement on student-owned phones

- **Status:** Proposed. Needs approval per PRD §20 before pilot.
- **Revised:** 2026-12-12. Enforcement aligned with the classroom app; only activation differs.
- **Date:** 2026-12-12
- **Supersedes (in part):** ADR-006 and PRD §2.2 bullet 2, §11.1 release blocker, §20 bullet 3.

## Context

PRD v1.1 assumes institution-owned phones provisioned as **Device Owner**,
with apps blocked through `DevicePolicyManager.setPackagesSuspended()`. The
institution's decision is that students use **their own phones**, with the
FocusTag app made mandatory by institutional policy. Students grant the
Accessibility permission, and FocusTag blocks restricted apps through it.

## Decision

1. **Enforcement is the classroom app's, unchanged** (`Amartya2005/FocusTag`).
   An `AccessibilityService` arms a session snapshot resolved by its
   `PolicyEngine` and intercepts blocked apps (HOME + "Back to class" overlay,
   screen and notification). The `UninstallGuard` bounces installers, file
   managers, FocusTag's Settings app-info / Accessibility pages and launcher
   uninstall prompts. A `NotificationListenerService` clears message
   notifications, and a foreground watchdog keeps the process alive while
   armed. To recognise those screens the service reads window text in
   Settings, launcher and System UI windows (`canRetrieveWindowContent=true`).
2. **Device Owner is hardening only**, as in the classroom app: uninstall
   blocked, app-control / safe boot / debugging restricted, and only FocusTag
   permitted as an Accessibility service. Blocking still goes through
   Accessibility; package suspension is not used. The phone reports
   `enforcement_mode = ACCESSIBILITY` and `device_owner = true`.
3. **Only activation differs.** A session starts, moves or ends when the Pi
   sends a signed `APPLY_POLICY` after a zone-reader tap (CHECK_IN / TRANSFER
   start a session with the zone's package list; `zone_id = null` ends it),
   instead of a phone-side NFC/QR tap answered by Supabase. The Pi, the zone
   state machine, policy versioning and the command/ACK contract don't change.
   The ACK, heartbeat and HELLO messages add `enforcement_mode`,
   `enforcement_active` and `enforcement_issue`; `device_owner` is kept.
4. **Enforcement truth.** The Pi records `enforcement_capable` per device. If
   Accessibility is off the dashboard shows **UNAVAILABLE** with the reason and
   lists the student under exceptions. The phone keeps the session armed and
   starts blocking the moment Accessibility comes back, then re-ACKs.
   Missing notification access is reported as `PARTIAL`.
5. **Hosting.** While bound, the Accessibility service hosts the WSS command
   channel; the watchdog also holds it while a session is armed. WorkManager
   runs an HTTPS reconcile every 15 minutes, so the Pi still learns when
   blocking was switched off.
6. **Default-deny inside a zone**, as in the classroom app: every
   non-productivity launcher app is blocked during a session, and the zone
   policy adds productivity apps on top. The one deviation: the dialer, home
   screen and emergency info are always allowed (PRD §11.3).

## Consequences / accepted risks

- **This is cooperative, not tamper-proof.** A student can turn Accessibility
  off, force-stop the app, boot into safe mode or uninstall it. Mitigation:
  each of these is visible to staff as UNAVAILABLE or a disconnected phone.
  The mandate is enforced by institutional process.
- **Android 13+ restricted settings.** Sideloaded apps need "Allow restricted
  settings" in App info before Accessibility can be enabled. The app's Setup
  screen guides students through this.
- **OEM background killers.** Some vendors stop services aggressively. The
  Setup screen asks for the battery-optimisation exemption. Per-OEM guides and
  a soak test on each phone model (PRD §11.5, AT-34) are still required.
- **Window text is read in Settings, launcher and System UI** to catch
  uninstall / force-stop / Accessibility-off screens. It is not stored or sent.
  The privacy notice and Play declaration must say so.
- **Zone policies are additive to a default-deny baseline.** A zone that lists
  nothing still blocks social, browser, messaging and other non-productivity
  apps. Staff should know this when writing policies.
- **Apps installed mid-session** are picked up on the next command (tap,
  transfer or policy publish), as in the classroom app.
- **Play distribution.** Google Play reviews Accessibility API use and
  requires a prominent disclosure and consent, which the app's consent screen
  provides. Direct (sideloaded) distribution avoids store review but triggers
  restricted settings.
- **Acceptance tests to revise:** AT-15 (now: phone reports mode and
  capability; blocking off shows UNAVAILABLE), AT-16 and AT-17 (Accessibility
  mode reports NOT_INSTALLED or PROTECTED rather than OS refusal).
- **Privacy notice (PRD §15.3)** must mention the Accessibility permission and
  what it does and does not observe.
