package com.focustag.app.data.repository

import android.content.Context
import android.content.Intent
import android.content.pm.ApplicationInfo
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/**
 * Launchable-app inventory reported to the Pi so admins pick real package
 * names (PRD 7.3). Identifiers and labels only; no usage data (PRD 15.3).
 */
object HubInventory {
    fun collect(ctx: Context): JsonObject {
        val pm = ctx.packageManager
        val launcher = Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER)
        val apps = pm.queryIntentActivities(launcher, 0)
            .map { it.activityInfo.applicationInfo }
            .distinctBy { it.packageName }
            .filter { it.packageName != ctx.packageName }
            .sortedBy { it.packageName }
        return buildJsonObject {
            put("packages", buildJsonArray {
                apps.forEach { ai ->
                    add(buildJsonObject {
                        put("package_name", ai.packageName)
                        put("label", pm.getApplicationLabel(ai).toString())
                        put("system", (ai.flags and ApplicationInfo.FLAG_SYSTEM) != 0)
                        // The Accessibility lock can intercept any launchable app.
                        put("suspendable", true)
                    })
                }
            })
        }
    }
}
