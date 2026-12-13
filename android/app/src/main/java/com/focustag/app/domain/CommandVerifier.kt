package com.focustag.app.domain

import android.util.Base64
import com.focustag.app.data.model.PolicyCommand
import java.security.KeyFactory
import java.security.Signature
import java.security.spec.X509EncodedKeySpec

/**
 * Verifies the Pi's ECDSA P-256 signature on each command against the public
 * key pinned at enrollment (PRD 7.4 step 1-2).
 * Must stay byte-identical with backend/app/security.py canonical_command_string.
 */
object CommandVerifier {
    fun canonical(c: PolicyCommand): String = listOf(
        "FOCUSTAG-CMD-V1",
        c.commandId,
        c.deviceId,
        c.sequence.toString(),
        c.serverEpoch.toString(),
        c.zoneId ?: "",
        c.policyId ?: "",
        c.policyVersion?.toString() ?: "",
        c.desiredBlockedPackages.sorted().joinToString(","),
        c.issuedAt,
    ).joinToString("\n")

    fun verify(c: PolicyCommand, publicKeyB64: String): Boolean = try {
        val pub = KeyFactory.getInstance("EC")
            .generatePublic(X509EncodedKeySpec(Base64.decode(publicKeyB64, Base64.DEFAULT)))
        Signature.getInstance("SHA256withECDSA").run {
            initVerify(pub)
            update(canonical(c).toByteArray(Charsets.UTF_8))
            verify(Base64.decode(c.signature, Base64.DEFAULT))
        }
    } catch (e: Exception) {
        false
    }
}
