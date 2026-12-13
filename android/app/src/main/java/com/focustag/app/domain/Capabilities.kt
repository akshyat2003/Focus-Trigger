package com.focustag.app.domain

import android.content.Context
import com.focustag.app.data.model.AccessibilityCapability
import com.focustag.app.data.model.Capability
import com.focustag.app.data.repository.AppInventoryRepository
import com.focustag.app.data.service.FocusTagAccessibilityService
import com.focustag.app.util.AccessibilityCapabilityChecker
import com.focustag.app.util.DeviceHardening
import com.focustag.app.util.NotificationAccessChecker

object Modes {
    /** Same as the classroom app: blocking is always done by the Accessibility service. */
    const val ACCESSIBILITY = "ACCESSIBILITY"
}

object Issues {
    const val ACCESSIBILITY_DISABLED = "ACCESSIBILITY_SERVICE_DISABLED"
    const val ACCESSIBILITY_NOT_BOUND = "ACCESSIBILITY_SERVICE_NOT_RUNNING"
    const val NOTIFICATION_ACCESS_DISABLED = "NOTIFICATION_ACCESS_DISABLED"
}

/**
 * What the phone can enforce right now, reported to the Pi in HELLO /
 * HEARTBEAT / ACK (ADR-009). Device Owner (school-owned) only adds the
 * hardening in [SchoolOwnedPolicy]; it does not change the blocking mechanism.
 */
object Capabilities {

    fun accessibilityReady(ctx: Context): Boolean =
        AccessibilityCapabilityChecker.checkAccessibilityCapability(ctx) == AccessibilityCapability.ACCESSIBILITY_READY

    fun notificationAccess(ctx: Context): Boolean = NotificationAccessChecker.isEnabled(ctx)

    fun batteryOptimizationIgnored(ctx: Context): Boolean = DeviceHardening.isIgnoringBatteryOptimizations(ctx)

    fun current(ctx: Context): Capability {
        val acs = accessibilityReady(ctx)
        val issue = when {
            !acs -> Issues.ACCESSIBILITY_DISABLED
            !FocusTagAccessibilityService.isConnected -> Issues.ACCESSIBILITY_NOT_BOUND
            !notificationAccess(ctx) -> Issues.NOTIFICATION_ACCESS_DISABLED
            else -> null
        }
        // Enabled-in-settings is what makes blocking possible; the system binds
        // the service shortly after, so "not running" is an issue, not UNAVAILABLE.
        return Capability(
            enforcementMode = Modes.ACCESSIBILITY,
            enforcementActive = acs,
            enforcementIssue = issue,
            deviceOwner = SchoolOwnedPolicy.isOwner(ctx)
        )
    }

    /**
     * Packages a zone policy may never block: FocusTag, the OS shell, and the
     * SYSTEM_REQUIRED set (home screen, dialer, emergency).
     */
    fun protectedPackages(ctx: Context): Set<String> =
        setOf(ctx.packageName, "android", "com.android.systemui") +
            AppInventoryRepository(ctx).systemRequiredPackages()
}
