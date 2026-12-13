package com.focustag.app.data.model

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json

val AppJson = Json {
    ignoreUnknownKeys = true
    explicitNulls = false
    encodeDefaults = true
}

/** Saved after a successful pairing. The device token itself lives in [com.focustag.app.data.local.SecureStore]. */
@Serializable
data class Enrollment(
    val serverUrl: String,
    val deviceId: String,
    val studentName: String,
    val commandPublicKey: String,
    val siteName: String = "",
    val heartbeatIntervalS: Int = 30,
    val enrolledAt: Long = System.currentTimeMillis(),
)

/** Policy command from the Pi (PRD 13.4). */
@Serializable
data class PolicyCommand(
    val type: String = "APPLY_POLICY",
    @SerialName("command_id") val commandId: String,
    @SerialName("device_id") val deviceId: String,
    val sequence: Long,
    @SerialName("server_epoch") val serverEpoch: Int = 1,
    @SerialName("zone_id") val zoneId: String? = null,
    @SerialName("zone_name") val zoneName: String? = null,
    @SerialName("policy_id") val policyId: String? = null,
    @SerialName("policy_version") val policyVersion: Int? = null,
    @SerialName("desired_blocked_packages") val desiredBlockedPackages: List<String> = emptyList(),
    @SerialName("issued_at") val issuedAt: String,
    @SerialName("expires_at") val expiresAt: String? = null,
    val signature: String,
)

@Serializable
data class FailedPackage(val `package`: String, val reason: String)

/** Acknowledgement to the Pi (PRD 13.5 + ADR-009 enforcement fields). */
@Serializable
data class PolicyAck(
    val type: String = "POLICY_ACK",
    @SerialName("command_id") val commandId: String,
    val sequence: Long,
    @SerialName("overall_status") val overallStatus: String,
    @SerialName("applied_packages") val appliedPackages: List<String>,
    @SerialName("not_installed_packages") val notInstalledPackages: List<String>,
    @SerialName("failed_packages") val failedPackages: List<FailedPackage>,
    @SerialName("device_owner") val deviceOwner: Boolean,
    @SerialName("enforcement_mode") val enforcementMode: String,
    @SerialName("enforcement_active") val enforcementActive: Boolean,
    @SerialName("enforcement_issue") val enforcementIssue: String? = null,
    @SerialName("applied_at") val appliedAt: String,
)

/** Capability snapshot sent in HELLO / HEARTBEAT / enroll. */
@Serializable
data class Capability(
    @SerialName("enforcement_mode") val enforcementMode: String,
    @SerialName("enforcement_active") val enforcementActive: Boolean,
    @SerialName("enforcement_issue") val enforcementIssue: String? = null,
    @SerialName("device_owner") val deviceOwner: Boolean,
)

@Serializable
data class ClaimRequest(
    @SerialName("pairing_code") val pairingCode: String,
    val model: String,
    val manufacturer: String,
    @SerialName("android_version") val androidVersion: String,
    @SerialName("sdk_int") val sdkInt: Int,
    @SerialName("app_version") val appVersion: String,
    @SerialName("device_owner") val deviceOwner: Boolean,
    @SerialName("enforcement_mode") val enforcementMode: String,
    @SerialName("enforcement_active") val enforcementActive: Boolean,
)

@Serializable
data class StudentRef(val id: String, @SerialName("display_name") val displayName: String)

@Serializable
data class ClaimResponse(
    @SerialName("device_id") val deviceId: String,
    @SerialName("device_token") val deviceToken: String,
    val student: StudentRef,
    @SerialName("server_epoch") val serverEpoch: Int,
    @SerialName("command_public_key") val commandPublicKey: String,
    @SerialName("heartbeat_interval_s") val heartbeatIntervalS: Int = 30,
    @SerialName("site_name") val siteName: String = "",
)

@Serializable
data class PackageResult(val packageName: String, val status: String, val reason: String? = null)

/**
 * What the Pi last told this phone, plus the ACK we sent back (PRD 7.4 step 6).
 * The *enforcement* itself (snapshot + ledger + status) lives in
 * EnforcementRepository exactly like the classroom app; this is the hub sync
 * record that decides which command is new and what to re-ACK.
 */
@Serializable
data class HubState(
    val lastAppliedSequence: Long = 0,
    val lastCommandId: String? = null,
    val serverEpoch: Int = 0,
    /** null = NO_ZONE: the Pi says the student is not checked in anywhere. */
    val zoneId: String? = null,
    val zoneName: String? = null,
    val policyId: String? = null,
    val policyVersion: Int? = null,
    /** The zone's desired block list as received (after protected-package filtering). */
    val zoneBlocked: Set<String> = emptySet(),
    val packageResults: List<PackageResult> = emptyList(),
    val lastStatus: String? = null,
    val lastAppliedAt: Long? = null,
    val lastSyncAt: Long? = null,
    val lastAck: PolicyAck? = null,
    val lastInventoryAt: Long? = null,
)
