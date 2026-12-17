package com.focustag.app.personal

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class PersonalTagTest {
    private val uid = byteArrayOf(0x04, 0x1A, 0x2B, 0x3C, 0x4D, 0x5E, 0x6F)
    private val token = "AbCdEfGhIjKlMnOpQrStUvWx12_-"

    @Test fun tokenRoundTripsThroughUri() {
        assertEquals(token, PersonalTag.tokenFrom(PersonalTag.uriFor(token)))
        assertEquals(token, PersonalTag.tokenFrom("FOCUSTAG://TAG?k=$token"))
        assertEquals(token, PersonalTag.tokenFrom("focustag://tag?x=1&k=$token"))
    }

    @Test fun foreignOrMalformedUrisHaveNoToken() {
        assertNull(PersonalTag.tokenFrom(null))
        assertNull(PersonalTag.tokenFrom(""))
        assertNull(PersonalTag.tokenFrom("https://example.com/?k=$token"))
        assertNull(PersonalTag.tokenFrom("focustag://enroll?k=$token"))
        assertNull(PersonalTag.tokenFrom("focustag://tag"))
        assertNull(PersonalTag.tokenFrom("focustag://tag?k=short"))
        assertNull(PersonalTag.tokenFrom("focustag://tag?k=bad%20chars%20here%20!!"))
    }

    @Test fun newTokensAreValidAndUnique() {
        val a = PersonalTag.newToken()
        val b = PersonalTag.newToken()
        assertNotEquals(a, b)
        assertEquals(a, PersonalTag.tokenFrom(PersonalTag.uriFor(a)))
    }

    @Test fun matchesByUidOrToken() {
        val reg = PersonalTag.register(uid, token, "salt", 1L)!!
        assertTrue(PersonalTag.matches(reg, uid, null))
        assertTrue(PersonalTag.matches(reg, null, token))
        // Randomised UID (e.g. some cards) still matches by token.
        assertTrue(PersonalTag.matches(reg, byteArrayOf(9, 9, 9, 9), token))
        assertFalse(PersonalTag.matches(reg, byteArrayOf(9, 9, 9, 9), null))
        assertFalse(PersonalTag.matches(reg, null, "ZZZZZZZZZZZZZZZZZZZZZZZZ"))
        assertFalse(PersonalTag.matches(reg, null, null))
    }

    @Test fun storesOnlySaltedHashes() {
        val reg = PersonalTag.register(uid, token, "salt", 1L)!!
        assertFalse(reg.tokenHash!!.contains(token))
        assertNotEquals(reg.uidHash, PersonalTag.register(uid, token, "other", 1L)!!.uidHash)
    }

    @Test fun readOnlyTagRegistersByUidAlone() {
        val reg = PersonalTag.register(uid, null, "salt", 1L)
        assertNotNull(reg)
        assertNull(reg!!.tokenHash)
        assertTrue(PersonalTag.matches(reg, uid, null))
    }

    @Test fun tagWithNothingToRecogniseIsRejected() {
        assertNull(PersonalTag.register(null, null, "salt", 1L))
        assertNull(PersonalTag.register(byteArrayOf(0, 0, 0, 0), null, "salt", 1L))
        assertNull(PersonalTag.register(ByteArray(0), "short", "salt", 1L))
    }

    @Test fun suggestedDefaults() {
        assertTrue(PersonalDefaults.isSuggested("com.instagram.android", -1))
        assertTrue(PersonalDefaults.isSuggested("com.some.game", 0)) // CATEGORY_GAME
        assertTrue(PersonalDefaults.isSuggested("com.some.video", 2))
        assertFalse(PersonalDefaults.isSuggested("com.some.notes", 7)) // CATEGORY_PRODUCTIVITY
        assertFalse(PersonalDefaults.isSuggested("com.some.app", -1))
    }
}
