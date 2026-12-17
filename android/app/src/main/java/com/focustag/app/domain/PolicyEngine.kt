package com.focustag.app.domain

import com.focustag.app.data.model.AppCategory
import com.focustag.app.data.model.AppInfo
import com.focustag.app.data.model.FocusAction
import com.focustag.app.data.model.ResolvedPolicy

object PolicyEngine {

    fun resolve(app: AppInfo, userBlockedSet: Set<String>): ResolvedPolicy {
        val action = when (app.category) {
            AppCategory.CORE -> FocusAction.PROTECTED
            AppCategory.RESTRICTED -> FocusAction.BLOCK
            AppCategory.ALLOWABLE -> {
                if (userBlockedSet.contains(app.packageName)) {
                    FocusAction.BLOCK
                } else {
                    FocusAction.ALLOW
                }
            }
            AppCategory.SYSTEM_REQUIRED, AppCategory.UNCLASSIFIED -> FocusAction.ALLOW
        }
        
        return ResolvedPolicy(app, action)
    }

    fun resolveList(apps: List<AppInfo>, userBlockedSet: Set<String>): List<ResolvedPolicy> {
        return apps.map { resolve(it, userBlockedSet) }
    }

    /**
     * Personal mode: block exactly the apps the user picked. FocusTag itself
     * stays PROTECTED and the dialer / home screen / emergency apps stay
     * allowed whatever the list says; everything else not picked is allowed.
     */
    fun resolveExact(app: AppInfo, blocked: Set<String>): ResolvedPolicy {
        val action = when (app.category) {
            AppCategory.CORE -> FocusAction.PROTECTED
            AppCategory.SYSTEM_REQUIRED -> FocusAction.ALLOW
            else -> if (app.packageName in blocked) FocusAction.BLOCK else FocusAction.ALLOW
        }
        return ResolvedPolicy(app, action)
    }

    fun resolveExactList(apps: List<AppInfo>, blocked: Set<String>): List<ResolvedPolicy> =
        apps.map { resolveExact(it, blocked) }
}
