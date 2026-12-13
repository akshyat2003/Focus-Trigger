package com.focustag.app.data.remote

import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test
import java.net.ConnectException
import java.net.SocketTimeoutException
import java.net.UnknownHostException
import java.security.cert.CertPathValidatorException
import java.security.cert.CertificateException
import javax.net.ssl.SSLHandshakeException
import javax.net.ssl.SSLPeerUnverifiedException

class HubAddressTest {
    private val url = "https://192.168.1.20:8443"
    private val fp = "FD:8F:E6:01:02:03:04:05"

    @Test fun bareIpGetsSchemeAndHubPort() {
        assertEquals("https://192.168.1.20:8443", HubAddress.normalize(" 192.168.1.20 "))
        assertEquals("https://192.168.1.20:9000", HubAddress.normalize("192.168.1.20:9000/"))
        assertEquals("https://hub.campus.edu", HubAddress.normalize("https://hub.campus.edu"))
    }

    @Test fun plainHttpAndGarbageAreRejected() {
        assertThrows(IllegalArgumentException::class.java) { HubAddress.normalize("http://192.168.1.20:8443") }
        assertThrows(IllegalArgumentException::class.java) { HubAddress.normalize("   ") }
        assertThrows(IllegalArgumentException::class.java) { HubAddress.normalize("https://") }
    }

    @Test fun hostnameMismatchNamesTheAddress() {
        val msg = HubAddress.describe(SSLPeerUnverifiedException("Hostname 192.168.1.20 not verified"), url, fp)
        assertTrue(msg, msg.contains("not valid for \"192.168.1.20\""))
        assertTrue(msg, msg.contains("--ip 192.168.1.20"))
    }

    @Test fun unknownCaMentionsTheBundledCa() {
        val e = SSLHandshakeException("handshake").apply {
            initCause(CertificateException(CertPathValidatorException("Trust anchor for certification path not found.")))
        }
        val msg = HubAddress.describe(e, url, fp)
        assertTrue(msg, msg.contains("not issued by the CA built into this app"))
        assertTrue(msg, msg.contains("FD:8F:E6:01:02:03"))
    }

    @Test fun dotLocalLookupSuggestsTheIp() {
        val msg = HubAddress.describe(UnknownHostException("focustag-edge.local"), "https://focustag-edge.local:8443", fp)
        assertTrue(msg, msg.contains("Use the Pi's IP address"))
    }

    @Test fun refusedAndTimeoutAreToldApart() {
        val refused = ConnectException("Failed to connect to /192.168.1.20:8443").apply {
            initCause(ConnectException("ECONNREFUSED (Connection refused)"))
        }
        assertTrue(HubAddress.describe(refused, url, fp).contains("0.0.0.0"))
        assertTrue(HubAddress.describe(SocketTimeoutException("timeout"), url, fp).contains("same Wi-Fi"))
    }

    @Test fun hubErrorsPassThrough() {
        assertEquals("Bad code", HubAddress.describe(ApiException(400, "X", "Bad code"), url, fp))
        assertTrue(HubAddress.describe(ApiException(404, null, "HTTP 404"), url, fp).contains("FocusTag hub"))
    }
}
