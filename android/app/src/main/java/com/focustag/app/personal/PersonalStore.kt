package com.focustag.app.personal

import android.content.Context
import com.focustag.app.data.model.AppJson
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

/**
 * Personal-mode state, kept only on this phone (SharedPreferences; app backup
 * is off). Synchronous so the Accessibility service can count blocked attempts
 * without a coroutine; the UI observes [state].
 */
class PersonalStore(context: Context) {
    private val prefs = context.applicationContext.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
    private val _state = MutableStateFlow(load())
    val state: StateFlow<PersonalState> = _state.asStateFlow()

    fun now(): PersonalState = _state.value

    @Synchronized
    fun update(fn: (PersonalState) -> PersonalState): PersonalState {
        val next = fn(_state.value)
        if (next != _state.value) {
            prefs.edit().putString(KEY, AppJson.encodeToString(PersonalState.serializer(), next)).apply()
            _state.value = next
        }
        return next
    }

    private fun load(): PersonalState =
        prefs.getString(KEY, null)
            ?.let { runCatching { AppJson.decodeFromString(PersonalState.serializer(), it) }.getOrNull() }
            ?: PersonalState()

    private companion object {
        const val PREFS = "focustag_personal"
        const val KEY = "state"
    }
}
