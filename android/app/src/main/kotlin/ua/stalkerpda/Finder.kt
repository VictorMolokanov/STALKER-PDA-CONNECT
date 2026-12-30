package ua.stalkerpda

import java.io.IOException
import java.net.Inet4Address
import java.net.NetworkInterface
import java.net.SocketException
import java.util.concurrent.Callable
import java.util.concurrent.ExecutionException
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit

/** Шукає клієнта в домашній мережі: питає порт 8765 у сусідніх адрес. */
object Finder {
    fun find(): String? {
        val hosts = neighbours()
        if (hosts.isEmpty()) return null
        val pool = Executors.newFixedThreadPool(48)
        return try {
            pool.invokeAll(hosts.map { Callable { it.takeIf(::answers) } }, 12, TimeUnit.SECONDS)
                .firstNotNullOfOrNull { result ->
                    try {
                        if (result.isCancelled) null else result.get()
                    } catch (error: ExecutionException) {
                        null
                    }
                }
        } finally {
            pool.shutdownNow()
        }
    }

    private fun answers(address: String) = try {
        Pc(address).info(700)
        true
    } catch (error: IOException) {
        false
    }

    private fun neighbours(): List<String> = try {
        NetworkInterface.getNetworkInterfaces()?.toList().orEmpty()
            .filter { it.isUp && !it.isLoopback && !it.isPointToPoint }
            .flatMap { it.inetAddresses.toList() }
            .filterIsInstance<Inet4Address>()
            .mapNotNull { it.hostAddress }
            .flatMap(::around)
            .distinct()
    } catch (error: SocketException) {
        emptyList()
    }

    /** Усі адреси з тими самими першими трьома числами, крім власної. */
    fun around(own: String): List<String> {
        val prefix = own.substringBeforeLast('.')
        return (1..254).map { "$prefix.$it" }.filter { it != own }.map { "$it:${Pc.PORT}" }.filter(Pc::isLocal)
    }
}
