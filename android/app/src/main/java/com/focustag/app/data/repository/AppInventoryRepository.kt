package com.focustag.app.data.repository

import android.content.Context
import android.content.Intent
import android.content.pm.ApplicationInfo
import android.content.pm.PackageManager
import android.net.Uri
import com.focustag.app.data.model.AppCategory
import com.focustag.app.data.model.AppInfo

/**
 * Same classification as the classroom app: FocusTag itself is CORE, the
 * always-restricted list and every non-productivity launcher app are
 * RESTRICTED (blocked for the whole session), productivity apps are ALLOWABLE
 * (blocked only when the zone policy lists them).
 *
 * One addition: the phone dialer, the home screen and emergency info are
 * SYSTEM_REQUIRED so a student can always place a call while checked in.
 */
open class AppInventoryRepository(private val context: Context?) {

    private val alwaysRestrictedPackages = setOf(
        "com.android.settings",
        "com.android.vending", // Play Store
        "com.android.chrome",
        "org.mozilla.firefox",
        "com.microsoft.emmx", // Edge
        "com.sec.android.app.sbrowser", // Samsung Internet
        "com.opera.browser",
        "com.brave.browser",
        "com.instagram.android",
        "com.zhiliaoapp.musically", // TikTok
        "com.facebook.katana",
        "com.google.android.youtube",
        "com.twitter.android",
        "com.snapchat.android"
    )

    private val emergencyPackages = setOf(
        "com.android.emergency",
        "com.google.android.apps.safetyhub",
        "com.android.server.telecom",
        "com.android.phone"
    )

    open fun systemRequiredPackages(): Set<String> {
        val pm = context!!.packageManager
        val out = emergencyPackages.toMutableSet()
        val home = Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_HOME)
        pm.queryIntentActivities(home, 0).forEach { out += it.activityInfo.packageName }
        val dial = Intent(Intent.ACTION_DIAL, Uri.parse("tel:"))
        pm.queryIntentActivities(dial, 0).forEach { out += it.activityInfo.packageName }
        return out
    }

    open fun getInstalledApps(): List<AppInfo> {
        val pm = context!!.packageManager
        val intent = Intent(Intent.ACTION_MAIN, null).apply {
            addCategory(Intent.CATEGORY_LAUNCHER)
        }

        val resolveInfos = pm.queryIntentActivities(intent, 0)
        val myPackageName = context.packageName
        val systemRequired = systemRequiredPackages()

        return resolveInfos.map { resolveInfo ->
            val packageName = resolveInfo.activityInfo.packageName
            val appName = resolveInfo.loadLabel(pm).toString()

            val appInfo = try {
                pm.getApplicationInfo(packageName, 0)
            } catch (e: PackageManager.NameNotFoundException) {
                null
            }

            val category = when {
                packageName == myPackageName -> AppCategory.CORE
                systemRequired.contains(packageName) -> AppCategory.SYSTEM_REQUIRED
                alwaysRestrictedPackages.contains(packageName) -> AppCategory.RESTRICTED
                appInfo?.category == ApplicationInfo.CATEGORY_PRODUCTIVITY -> AppCategory.ALLOWABLE
                else -> AppCategory.RESTRICTED
            }

            AppInfo(packageName, appName, category)
        }.distinctBy { it.packageName }.sortedBy { it.appName }
    }

    open fun isInstalled(packageName: String): Boolean = try {
        context!!.packageManager.getApplicationInfo(packageName, 0)
        true
    } catch (e: PackageManager.NameNotFoundException) {
        false
    }
}
