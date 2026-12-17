package com.focustag.app.domain

import com.focustag.app.data.model.AppCategory
import com.focustag.app.data.model.AppInfo
import com.focustag.app.data.model.FocusAction
import org.junit.Assert.assertEquals
import org.junit.Test

class PolicyEngineExactTest {
    private fun app(pkg: String, cat: AppCategory) = AppInfo(pkg, pkg, cat)
    private val apps = listOf(
        app("com.focustag.app", AppCategory.CORE),
        app("com.android.dialer", AppCategory.SYSTEM_REQUIRED),
        app("com.instagram.android", AppCategory.RESTRICTED),
        app("com.android.chrome", AppCategory.RESTRICTED),
        app("com.notes", AppCategory.ALLOWABLE),
    )

    private fun actions(blocked: Set<String>) =
        PolicyEngine.resolveExactList(apps, blocked).associate { it.appInfo.packageName to it.action }

    @Test fun blocksExactlyTheChosenApps() {
        val a = actions(setOf("com.instagram.android", "com.notes"))
        assertEquals(FocusAction.BLOCK, a["com.instagram.android"])
        assertEquals(FocusAction.BLOCK, a["com.notes"])
        // RESTRICTED but not chosen: allowed in personal mode (organization mode would block it).
        assertEquals(FocusAction.ALLOW, a["com.android.chrome"])
    }

    @Test fun focusTagAndPhoneCanNeverBeBlocked() {
        val a = actions(setOf("com.focustag.app", "com.android.dialer"))
        assertEquals(FocusAction.PROTECTED, a["com.focustag.app"])
        assertEquals(FocusAction.ALLOW, a["com.android.dialer"])
    }

    @Test fun organizationRulesUnchanged() {
        val a = PolicyEngine.resolveList(apps, emptySet()).associate { it.appInfo.packageName to it.action }
        assertEquals(FocusAction.BLOCK, a["com.android.chrome"])
        assertEquals(FocusAction.ALLOW, a["com.notes"])
    }
}
