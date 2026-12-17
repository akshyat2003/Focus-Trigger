package com.focustag.app.personal

import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId
import java.time.format.TextStyle
import java.util.Locale

data class DayBar(val date: LocalDate, val label: String, val minutes: Long)

/** Everything the Insights tab shows. Computed on the phone from the local session log. */
data class FocusStats(
    val todayMinutes: Long,
    val week: List<DayBar>,
    val weekMinutes: Long,
    val totalSessions: Int,
    val longestMinutes: Long,
    val averageMinutes: Long,
    val streakDays: Int,
    val attemptsThisWeek: Int,
    val topApps: List<Pair<String, Int>>,
    val emergencyUnlocksThisWeek: Int,
    val recent: List<FocusSession>,
) {
    companion object {
        private const val MINUTE = 60_000L
        private const val STREAK_LOOKBACK_DAYS = 366L

        /**
         * @param history finished sessions (any order)
         * @param active the running session, if any (counted up to [now])
         */
        fun compute(
            history: List<FocusSession>,
            active: FocusSession?,
            now: Long,
            zone: ZoneId,
            locale: Locale = Locale.getDefault(),
        ): FocusStats {
            val all = history + listOfNotNull(active)
            val today = Instant.ofEpochMilli(now).atZone(zone).toLocalDate()

            fun dayStart(d: LocalDate) = d.atStartOfDay(zone).toInstant().toEpochMilli()
            fun focusedMs(d: LocalDate): Long {
                val from = dayStart(d)
                val to = dayStart(d.plusDays(1))
                return all.sumOf { s ->
                    val start = maxOf(s.startedAt, from)
                    val end = minOf(s.endedAt ?: now, to, now)
                    (end - start).coerceAtLeast(0)
                }
            }

            val week = (6 downTo 0).map { back ->
                val d = today.minusDays(back.toLong())
                DayBar(d, d.dayOfWeek.getDisplayName(TextStyle.SHORT, locale), focusedMs(d) / MINUTE)
            }

            // Streak: consecutive days with any focus, ending today (or yesterday
            // when today has none yet, so the streak isn't "lost" before you start).
            var streak = 0
            var d = if (focusedMs(today) > 0) today else today.minusDays(1)
            val earliest = all.minOfOrNull { it.startedAt }
            if (earliest != null) {
                val floor = maxOf(
                    Instant.ofEpochMilli(earliest).atZone(zone).toLocalDate(),
                    today.minusDays(STREAK_LOOKBACK_DAYS),
                )
                while (!d.isBefore(floor) && focusedMs(d) > 0) {
                    streak++
                    d = d.minusDays(1)
                }
            }

            val weekFrom = dayStart(today.minusDays(6))
            val thisWeek = all.filter { (it.endedAt ?: now) >= weekFrom }
            val attempts = mutableMapOf<String, Int>()
            thisWeek.forEach { s -> s.attempts.forEach { (pkg, n) -> attempts[pkg] = (attempts[pkg] ?: 0) + n } }

            val finished = history.filter { it.endedAt != null }
            return FocusStats(
                todayMinutes = focusedMs(today) / MINUTE,
                week = week,
                weekMinutes = week.sumOf { it.minutes },
                totalSessions = all.size,
                longestMinutes = (all.maxOfOrNull { it.durationMs(now) } ?: 0L) / MINUTE,
                averageMinutes = if (finished.isEmpty()) 0 else finished.sumOf { it.durationMs(now) } / finished.size / MINUTE,
                streakDays = streak,
                attemptsThisWeek = attempts.values.sum(),
                topApps = attempts.entries.sortedWith(compareByDescending<Map.Entry<String, Int>> { it.value }.thenBy { it.key })
                    .take(5).map { it.key to it.value },
                emergencyUnlocksThisWeek = thisWeek.count { it.endedBy == EndReason.EMERGENCY },
                recent = finished.sortedByDescending { it.startedAt }.take(5),
            )
        }

        fun formatMinutes(minutes: Long): String = when {
            minutes < 60 -> "${minutes}m"
            minutes % 60 == 0L -> "${minutes / 60}h"
            else -> "${minutes / 60}h ${minutes % 60}m"
        }
    }
}
