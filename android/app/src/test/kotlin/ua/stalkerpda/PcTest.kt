package ua.stalkerpda

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Test

class PcTest {
    @Test
    fun onlyLocalAddresses() {
        assertEquals("192.168.0.10:8765", Pc.clean(" http://192.168.0.10:8765/ "))
        assertEquals("10.0.0.2:8765", Pc.clean("10.0.0.2"))
        assertEquals("172.31.1.1:9000", Pc.clean("172.31.1.1:9000"))
        for (bad in listOf("8.8.8.8", "172.32.0.1", "example.com", "192.168.0.1.example.com", "192.168.0.300", "192.168.0.1:0",
            "192.168.0.1:99999", "192.168.0.1:80/x", "192.168.0.1@8.8.8.8:80", "", "[::1]:80")) assertNull(bad, Pc.clean(bad))
        assertThrows(IllegalArgumentException::class.java) { Pc("8.8.8.8:80") }
    }

    @Test
    fun neighbours() {
        val found = Finder.around("192.168.0.7")
        assertEquals(253, found.size)
        assertFalse("192.168.0.7:8765" in found)
        assertEquals(emptyList<String>(), Finder.around("100.64.0.7"))
    }

    @Test
    fun commandNeedsKey() {
        val error = assertThrows(PcError::class.java) { Pc("127.0.0.1:1").command("/app/start") }
        assertEquals(PcError.Kind.NOT_PAIRED, error.kind)
    }
}
