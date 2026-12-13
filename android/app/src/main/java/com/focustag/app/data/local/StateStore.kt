package com.focustag.app.data.local

import com.focustag.app.data.model.AppJson
import com.focustag.app.data.model.Enrollment
import com.focustag.app.data.model.HubState

import android.content.Context
import androidx.datastore.preferences.core.booleanPreferencesKey
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map

private val Context.dataStore by preferencesDataStore(name = "focustag_state")

/** Durable app state backed by DataStore (PRD 4.2). */
class StateStore(private val context: Context) {
    private val kEnrollment = stringPreferencesKey("enrollment")
    private val kState = stringPreferencesKey("hub_state")
    private val kConsent = booleanPreferencesKey("consent_acknowledged")

    val enrollment: Flow<Enrollment?> = context.dataStore.data.map { p ->
        p[kEnrollment]?.let { runCatching { AppJson.decodeFromString<Enrollment>(it) }.getOrNull() }
    }
    val hub: Flow<HubState> = context.dataStore.data.map { p ->
        p[kState]?.let { runCatching { AppJson.decodeFromString<HubState>(it) }.getOrNull() }
            ?: HubState()
    }
    val consent: Flow<Boolean> = context.dataStore.data.map { it[kConsent] ?: false }

    suspend fun enrollmentNow(): Enrollment? = enrollment.first()
    suspend fun hubNow(): HubState = hub.first()

    suspend fun saveEnrollment(e: Enrollment) {
        context.dataStore.edit { it[kEnrollment] = AppJson.encodeToString(Enrollment.serializer(), e) }
    }

    suspend fun saveHub(s: HubState) {
        context.dataStore.edit { it[kState] = AppJson.encodeToString(HubState.serializer(), s) }
    }

    suspend fun updateHub(fn: (HubState) -> HubState): HubState {
        var out = HubState()
        context.dataStore.edit { p ->
            val cur = p[kState]?.let { runCatching { AppJson.decodeFromString<HubState>(it) }.getOrNull() }
                ?: HubState()
            out = fn(cur)
            p[kState] = AppJson.encodeToString(HubState.serializer(), out)
        }
        return out
    }

    suspend fun setConsent(v: Boolean) {
        context.dataStore.edit { it[kConsent] = v }
    }

    suspend fun clearEnrollment() {
        context.dataStore.edit { it.remove(kEnrollment) }
    }
}
