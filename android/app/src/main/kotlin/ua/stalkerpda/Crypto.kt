package ua.stalkerpda

import java.math.BigInteger
import java.security.MessageDigest
import java.security.SecureRandom
import javax.crypto.Mac
import javax.crypto.spec.SecretKeySpec

/** Те саме, що pairing.py на комп'ютері: ключ із шестизначного коду (SPEKE) і підписи команд. */
object Crypto {
    // Група 14 з RFC 3526
    val PRIME = BigInteger(
        "FFFFFFFFFFFFFFFFC90FDAA22168C234C4C6628B80DC1CD129024E088A67CC74" +
        "020BBEA63B139B22514A08798E3404DDEF9519B3CD3A431B302B0A6DF25F1437" +
        "4FE1356D6D51C245E485B576625E7EC6F44C42E9A637ED6B0BFF5CB6F406B7ED" +
        "EE386BFB5A899FA5AE9F24117C4B1FE649286651ECE45B3DC2007CB8A163BF05" +
        "98DA48361C55D39A69163FA8FD24CF5F83655D23DCA3AD961C62F356208552BB" +
        "9ED529077096966D670C354E4ABC9804F1746C08CA18217C32905E462E36CE3B" +
        "E39E772C180E86039B2783A2EC07A28FB5C55DF06F4C52C9DE2BCBF695581718" +
        "3995497CEA956AE515D2261898FA051015728E5A8AACAA68FFFFFFFFFFFFFFFF",
        16,
    )
    private const val SIZE = 256

    fun secret() = BigInteger(512, SecureRandom())

    fun public(code: String, secret: BigInteger): BigInteger = base(code).modPow(secret, PRIME)

    /** [phone] і [computer] це відкриті числа, [other] те з них, що надіслала інша сторона. */
    fun sharedKey(other: BigInteger, secret: BigInteger, phone: BigInteger, computer: BigInteger): ByteArray {
        require(other > BigInteger.ONE && other < PRIME - BigInteger.ONE)
        return sha256(fixed(other.modPow(secret, PRIME)) + fixed(phone) + fixed(computer))
    }

    fun mac(key: ByteArray, vararg parts: String): String {
        val mac = Mac.getInstance("HmacSHA256")
        mac.init(SecretKeySpec(key, "HmacSHA256"))
        return hex(mac.doFinal(parts.joinToString("\n").toByteArray()))
    }

    fun same(a: String, b: String) = MessageDigest.isEqual(a.toByteArray(), b.toByteArray())

    fun nonce() = hex(ByteArray(16).also { SecureRandom().nextBytes(it) })

    fun digest(body: ByteArray) = hex(sha256(body))

    fun hex(bytes: ByteArray) = bytes.joinToString("") { "%02x".format(it) }

    fun unhex(text: String) = ByteArray(text.length / 2) { text.substring(2 * it, 2 * it + 2).toInt(16).toByte() }

    private fun base(code: String): BigInteger {
        val raw = (0 until 8).fold(ByteArray(0)) { all, i -> all + sha256("stalker-pda $i $code".toByteArray()) }
        return BigInteger(1, raw).mod(PRIME).modPow(BigInteger.valueOf(2), PRIME)
    }

    private fun fixed(number: BigInteger): ByteArray {
        val raw = number.toByteArray().dropWhile { it == 0.toByte() }.toByteArray()
        return ByteArray(SIZE - raw.size) + raw
    }

    private fun sha256(body: ByteArray): ByteArray = MessageDigest.getInstance("SHA-256").digest(body)
}
