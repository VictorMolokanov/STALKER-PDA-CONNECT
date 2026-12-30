package ua.stalkerpda

import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Test
import java.math.BigInteger

/** Еталонні значення пораховано в pairing.py. */
class CryptoTest {
    private val phone = BigInteger("1234567890abcdef".repeat(4), 16)
    private val computer = BigInteger("fedcba0987654321".repeat(4), 16)
    private val a = Crypto.public("123456", phone)
    private val b = Crypto.public("123456", computer)

    @Test
    fun sameAsComputer() {
        assertEquals("c468bbe46693fa58d311399f2b4960fffcc697e29b1eee795744e7e487bd9439", Crypto.digest(a.toString(16).toByteArray()))
        assertEquals("c3037e93cc43d93c9460abb95057a3b3d409689a112ae239b74441c11bd236de", Crypto.digest(b.toString(16).toByteArray()))
        val key = Crypto.sharedKey(b, phone, a, b)
        assertEquals("c117af0538acee377256fdb46864a82afe28b7b76e7911923c94d6fd75c1f029", Crypto.hex(key))
        assertArrayEquals(key, Crypto.sharedKey(a, computer, a, b))
        assertEquals("3fea45c35db3450ab1dbf56efd496366ae97c415700e2afdc45865ddb2b391d5",
            Crypto.mac(key, "command", "n", "/app/start", Crypto.digest("{}".toByteArray())))
    }

    @Test
    fun weakNumbersAreRefused() {
        for (bad in listOf(BigInteger.ZERO, BigInteger.ONE, Crypto.PRIME - BigInteger.ONE, Crypto.PRIME)) {
            assertThrows(IllegalArgumentException::class.java) { Crypto.sharedKey(bad, phone, a, bad) }
        }
    }

    @Test
    fun hexRoundTrip() {
        val bytes = byteArrayOf(0, 1, 127, -128, -1)
        assertEquals("00017f80ff", Crypto.hex(bytes))
        assertArrayEquals(bytes, Crypto.unhex("00017f80ff"))
    }
}
