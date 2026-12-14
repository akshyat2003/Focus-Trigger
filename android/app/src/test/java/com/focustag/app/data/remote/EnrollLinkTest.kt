package com.focustag.app.data.remote

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class EnrollLinkTest {
    @Test fun dashboardQrUri() {
        val p = EnrollLink.parse("focustag://enroll?server=https%3A%2F%2F192.168.1.20%3A8443&code=ABCD-EFGH-JKLM")
        assertEquals(EnrollLink.Parsed("https://192.168.1.20:8443", "ABCD-EFGH-JKLM"), p)
    }

    @Test fun jsonPayloadAndLowercaseCode() {
        val p = EnrollLink.parse("""{"v": 1, "server": "https://10.0.0.5:8443", "code": "abcd-efgh"}""")
        assertEquals(EnrollLink.Parsed("https://10.0.0.5:8443", "ABCD-EFGH"), p)
    }

    @Test fun serverWithoutCodeStillPrefillsTheAddress() {
        assertEquals(EnrollLink.Parsed("https://10.0.0.5:8443", null), EnrollLink.parse("focustag://enroll?server=https%3A%2F%2F10.0.0.5%3A8443"))
    }

    @Test fun otherQrCodesAreRejected() {
        assertNull(EnrollLink.parse("https://example.com/?server=x&code=y"))
        assertNull(EnrollLink.parse("WIFI:S:campus;T:WPA;P:secret;;"))
        assertNull(EnrollLink.parse("focustag://enroll?code=ABCD"))
        assertNull(EnrollLink.parse(""))
        assertNull(EnrollLink.parse(null))
    }
}
