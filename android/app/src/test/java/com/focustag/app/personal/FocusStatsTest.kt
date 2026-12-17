package com.focustag.app.personal

import org.junit.Assert.assertEquals
import org.junit.Test
import java.time.LocalDateTime
import java.time.ZoneId
import java.util.Locale

class FocusStatsTest {
    private val zone = ZoneId.of("Asia/Kolkata")
    private fun at(day: Int, hour: Int, minute: Int = 0) =
        LocalDateTime.of(2026, 3, day, hour, minute).atZone(zone).toInstant().toEpochMilli()

    private fun session(start: Long, end: Long?, by: EndReason? = EndReason.TAG, attempts: Map<String, Int> = emptyMap()) =
        FocusSession("s$start", start, end, if (end == null) null else by, attempts)

    private val now = at(10, 18) // Tue 10 March 2026, 18:00

    @Test fun emptyHistory() {
        val s = FocusStats.compute(emptyList(), null, now, zone, Locale.ENGLISH)
        assertEquals(0, s.todayMinutes)
        assertEquals(7, s.week.size)
        assertEquals(0, s.streakDays)
        assertEquals(0, s.totalSessions)
        assertEquals(emptyList<Pair<String, Int>>(), s.topApps)
    }

    @Test fun todayIncludesActiveSessionUpToNow() {
        val done = session(at(10, 9), at(10, 10, 30))
        val active = session(at(10, 17, 15), null)
        val s = FocusStats.compute(listOf(done), active, now, zone, Locale.ENGLISH)
        assertEquals(90 + 45, s.todayMinutes)
        assertEquals(2, s.totalSessions)
        assertEquals(90, s.longestMinutes)
        assertEquals(90, s.averageMinutes)
    }

    @Test fun sessionAcrossMidnightIsSplitBetweenDays() {
        val s = FocusStats.compute(listOf(session(at(9, 23), at(10, 1))), null, now, zone, Locale.ENGLISH)
        assertEquals(60, s.week[5].minutes) // Monday 9th
        assertEquals(60, s.week[6].minutes) // today
        assertEquals("Tue", s.week[6].label)
    }

    @Test fun streakCountsConsecutiveDaysAndSurvivesAnEmptyToday() {
        val hist = listOf(
            session(at(7, 10), at(7, 11)),
            session(at(8, 10), at(8, 11)),
            session(at(9, 10), at(9, 11)),
            session(at(5, 10), at(5, 11)), // gap on the 6th breaks the run
        )
        assertEquals(3, FocusStats.compute(hist, null, now, zone).streakDays)
        val withToday = hist + session(at(10, 8), at(10, 9))
        assertEquals(4, FocusStats.compute(withToday, null, now, zone).streakDays)
    }

    @Test fun attemptsAndTopAppsCoverTheLast7Days() {
        val hist = listOf(
            session(at(9, 10), at(9, 11), attempts = mapOf("a" to 3, "b" to 1)),
            session(at(10, 10), at(10, 11), by = EndReason.EMERGENCY, attempts = mapOf("b" to 4)),
            session(at(1, 10), at(1, 11), attempts = mapOf("old" to 50)), // older than 7 days
        )
        val s = FocusStats.compute(hist, null, now, zone)
        assertEquals(8, s.attemptsThisWeek)
        assertEquals(listOf("b" to 5, "a" to 3), s.topApps)
        assertEquals(1, s.emergencyUnlocksThisWeek)
        assertEquals(at(10, 10), s.recent.first().startedAt)
    }

    @Test fun formatsMinutes() {
        assertEquals("0m", FocusStats.formatMinutes(0))
        assertEquals("45m", FocusStats.formatMinutes(45))
        assertEquals("2h", FocusStats.formatMinutes(120))
        assertEquals("1h 5m", FocusStats.formatMinutes(65))
    }
}
