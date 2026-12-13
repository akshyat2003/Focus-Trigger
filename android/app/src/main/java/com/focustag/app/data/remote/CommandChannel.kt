package com.focustag.app.data.remote

import android.util.Log
import com.focustag.app.FocusTagApp
import com.focustag.app.data.model.AppJson
import com.focustag.app.data.model.Enrollment
import com.focustag.app.data.model.PolicyAck
import com.focustag.app.data.model.PolicyCommand
import com.focustag.app.domain.Capabilities
import com.focustag.app.domain.HubCommandProcessor
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.put
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import kotlin.math.min
import kotlin.random.Random

/**
 * Persistent authenticated WSS channel to the Pi (PRD 11.6). Hosted while at
 * least one "host" (Accessibility service, watchdog service, open UI) holds
 * it; WorkManager covers the gaps with HTTP reconcile. Losing the socket never
 * clears restrictions: the last applied policy stays in force.
 */
class CommandChannel(private val app: FocusTagApp) {
    enum class Status { IDLE, CONNECTING, CONNECTED, WAITING_RETRY, AUTH_FAILED, NOT_ENROLLED }

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val hosts = mutableSetOf<String>()
    private var loopJob: Job? = null
    @Volatile private var socket: WebSocket? = null

    private val _status = MutableStateFlow(Status.IDLE)
    val status: StateFlow<Status> = _status.asStateFlow()
    private val _lastError = MutableStateFlow<String?>(null)
    val lastError: StateFlow<String?> = _lastError.asStateFlow()
    private val _lastMessageAt = MutableStateFlow<Long?>(null)
    val lastMessageAt: StateFlow<Long?> = _lastMessageAt.asStateFlow()

    @Synchronized
    fun acquire(host: String) {
        hosts += host
        if (loopJob?.isActive != true) loopJob = scope.launch { runLoop() }
    }

    @Synchronized
    fun release(host: String) {
        hosts -= host
        if (hosts.isEmpty()) {
            loopJob?.cancel()
            loopJob = null
            socket?.close(1000, "idle")
            socket = null
            _status.value = Status.IDLE
        }
    }

    /** Drop the current socket and reconnect now (e.g. after enrollment). */
    @Synchronized
    fun reconnect() {
        socket?.cancel()
        loopJob?.cancel()
        loopJob = if (hosts.isNotEmpty()) scope.launch { runLoop() } else null
    }

    private suspend fun runLoop() {
        var attempt = 0
        while (currentCoroutineContext().isActive) {
            val enr = app.store.enrollmentNow()
            val token = app.secure.token()
            if (enr == null || token == null) {
                _status.value = Status.NOT_ENROLLED
                delay(30_000)
                continue
            }
            _status.value = Status.CONNECTING
            val closed = CompletableDeferred<Int>()
            var opened = false
            val req = Request.Builder()
                .url(enr.serverUrl.trimEnd('/').replaceFirst("https://", "wss://") +
                    "/api/v1/devices/${enr.deviceId}/commands")
                .header("Authorization", "Bearer $token")
                .build()
            val ws = app.api.http.newWebSocket(req, object : WebSocketListener() {
                override fun onOpen(webSocket: WebSocket, response: Response) {
                    opened = true
                    _status.value = Status.CONNECTED
                    _lastError.value = null
                    scope.launch { sendHello(webSocket) }
                }

                override fun onMessage(webSocket: WebSocket, text: String) {
                    _lastMessageAt.value = System.currentTimeMillis()
                    scope.launch { handle(webSocket, enr, token, text) }
                }

                override fun onClosing(webSocket: WebSocket, code: Int, reason: String) {
                    webSocket.close(code, null)
                }

                override fun onClosed(webSocket: WebSocket, code: Int, reason: String) {
                    closed.complete(code)
                }

                override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
                    _lastError.value = t.message ?: t.javaClass.simpleName
                    closed.complete(response?.code ?: -1)
                }
            })
            socket = ws
            val hb = scope.launch { heartbeatLoop(ws, enr) }
            val code = try {
                closed.await()
            } finally {
                hb.cancel()
                ws.cancel()
                socket = null
            }
            if (code == 4401 || code == 4403 || code == 401 || code == 403) {
                // Revoked or unknown device: do not hammer the Pi.
                _status.value = Status.AUTH_FAILED
                delay(5 * 60_000L)
                continue
            }
            attempt = if (opened) 0 else attempt + 1
            _status.value = Status.WAITING_RETRY
            // Exponential backoff, capped, with jitter.
            val base = min(60_000L, 1_000L shl min(attempt, 6))
            delay(base / 2 + Random.nextLong(base / 2 + 1))
        }
    }

    private suspend fun capabilityJson(type: String): JsonObject {
        val cap = Capabilities.current(app)
        val st = app.store.hubNow()
        return buildJsonObject {
            put("type", type)
            put("last_applied_sequence", st.lastAppliedSequence)
            put("server_epoch", st.serverEpoch)
            put("enforcement_mode", cap.enforcementMode)
            put("enforcement_active", cap.enforcementActive)
            cap.enforcementIssue?.let { put("enforcement_issue", it) }
            put("device_owner", cap.deviceOwner)
            put("battery_optimization_ignored", Capabilities.batteryOptimizationIgnored(app))
            put("notification_access", Capabilities.notificationAccess(app))
        }
    }

    private suspend fun sendHello(ws: WebSocket) {
        ws.send(capabilityJson("HELLO").toString())
    }

    private suspend fun heartbeatLoop(ws: WebSocket, enr: Enrollment) {
        val interval = enr.heartbeatIntervalS.coerceIn(10, 300) * 1000L
        while (currentCoroutineContext().isActive) {
            delay(interval)
            if (_status.value == Status.CONNECTED) ws.send(capabilityJson("HEARTBEAT").toString())
        }
    }

    /** Push a capability update immediately if connected. Returns false if not. */
    suspend fun heartbeatNow(): Boolean {
        val ws = socket ?: return false
        return _status.value == Status.CONNECTED && ws.send(capabilityJson("HEARTBEAT").toString())
    }

    private suspend fun handle(ws: WebSocket, enr: Enrollment, token: String, text: String) {
        val obj = runCatching { AppJson.parseToJsonElement(text).jsonObject }.getOrNull() ?: return
        when (obj["type"]?.jsonPrimitive?.contentOrNull) {
            "APPLY_POLICY" -> {
                val cmd = runCatching { AppJson.decodeFromJsonElement(PolicyCommand.serializer(), obj) }.getOrNull()
                    ?: return
                val ack = when (val out = app.processor.apply(cmd, enr.commandPublicKey, enr.deviceId)) {
                    is HubCommandProcessor.Outcome.Applied -> out.ack
                    is HubCommandProcessor.Outcome.Repeat -> out.ack
                    is HubCommandProcessor.Outcome.Rejected -> out.ack
                } ?: return
                deliverAck(ack, ws, enr, token)
            }
            "ACK_RESULT" -> app.store.updateHub { it.copy(lastSyncAt = System.currentTimeMillis()) }
            "ERROR" -> _lastError.value = obj["code"]?.jsonPrimitive?.contentOrNull
            else -> Unit // WELCOME, HEARTBEAT_OK
        }
    }

    /** Send an ACK over the socket, falling back to HTTPS POST. */
    suspend fun deliverAck(ack: PolicyAck, ws: WebSocket? = socket, enr: Enrollment? = null, token: String? = null) {
        val json = AppJson.encodeToString(PolicyAck.serializer(), ack)
        if (ws != null && _status.value == Status.CONNECTED && ws.send(json)) return
        val e = enr ?: app.store.enrollmentNow() ?: return
        val t = token ?: app.secure.token() ?: return
        runCatching { app.api.ack(e.serverUrl, e.deviceId, t, ack) }
            .onFailure { Log.w(TAG, "ACK POST failed; WorkManager will reconcile", it) }
    }

    private companion object {
        const val TAG = "FocusTagChannel"
    }
}
