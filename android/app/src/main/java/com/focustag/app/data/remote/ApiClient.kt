package com.focustag.app.data.remote

import com.focustag.app.data.model.AppJson
import com.focustag.app.data.model.ClaimRequest
import com.focustag.app.data.model.ClaimResponse
import com.focustag.app.data.model.PolicyAck
import com.focustag.app.data.model.PolicyCommand
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.IOException
import java.util.concurrent.TimeUnit

class ApiException(val httpCode: Int, val code: String?, message: String) : IOException(message)

/**
 * HTTPS client for the Pi. TLS trust comes from network_security_config.xml
 * (site CA only). No trust-all, no HTTP fallback (PRD 4.4, AT-24).
 */
class ApiClient(val http: OkHttpClient = defaultClient()) {

    suspend fun claim(serverUrl: String, body: ClaimRequest): ClaimResponse =
        post(serverUrl, "/api/v1/devices/enroll/claim", null, AppJson.encodeToString(ClaimRequest.serializer(), body))
            .let { AppJson.decodeFromString(ClaimResponse.serializer(), it) }

    suspend fun latestCommand(serverUrl: String, deviceId: String, token: String): PolicyCommand =
        get(serverUrl, "/api/v1/devices/$deviceId/commands", token)
            .let { AppJson.decodeFromString(PolicyCommand.serializer(), it) }

    suspend fun ack(serverUrl: String, deviceId: String, token: String, ack: PolicyAck) {
        post(serverUrl, "/api/v1/devices/$deviceId/ack", token, AppJson.encodeToString(PolicyAck.serializer(), ack))
    }

    suspend fun heartbeat(serverUrl: String, deviceId: String, token: String, body: JsonObject): String =
        post(serverUrl, "/api/v1/devices/$deviceId/heartbeat", token, body.toString())

    suspend fun inventory(serverUrl: String, deviceId: String, token: String, body: JsonObject) {
        post(serverUrl, "/api/v1/devices/$deviceId/inventory", token, body.toString())
    }

    suspend fun health(serverUrl: String): String = get(serverUrl, "/api/v1/health", null)

    private suspend fun get(base: String, path: String, token: String?): String = withContext(Dispatchers.IO) {
        val req = Request.Builder().url(base.trimEnd('/') + path).get().apply {
            if (token != null) header("Authorization", "Bearer $token")
        }.build()
        execute(req)
    }

    private suspend fun post(base: String, path: String, token: String?, json: String): String =
        withContext(Dispatchers.IO) {
            val req = Request.Builder().url(base.trimEnd('/') + path)
                .post(json.toRequestBody(JSON_TYPE)).apply {
                    if (token != null) header("Authorization", "Bearer $token")
                }.build()
            execute(req)
        }

    private fun execute(req: Request): String {
        http.newCall(req).execute().use { resp ->
            val text = resp.body?.string().orEmpty()
            if (!resp.isSuccessful) {
                val obj = runCatching { AppJson.parseToJsonElement(text).jsonObject }.getOrNull()
                val code = obj?.get("code")?.jsonPrimitive?.contentOrNull
                val msg = obj?.get("message")?.jsonPrimitive?.contentOrNull
                throw ApiException(resp.code, code, msg ?: "HTTP ${resp.code}")
            }
            return text
        }
    }

    companion object {
        private val JSON_TYPE = "application/json".toMediaType()

        fun defaultClient(): OkHttpClient = OkHttpClient.Builder()
            .connectTimeout(10, TimeUnit.SECONDS)
            .readTimeout(20, TimeUnit.SECONDS)
            .writeTimeout(20, TimeUnit.SECONDS)
            .pingInterval(25, TimeUnit.SECONDS)
            .retryOnConnectionFailure(true)
            .build()
    }
}
