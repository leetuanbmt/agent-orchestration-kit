package dev.aok.companion

import java.net.URI
import java.net.URL
import java.util.Locale

/** The user enters an origin, never a credential-bearing launch URL. */
internal class Origin private constructor(private val uri: URI) {
    private val host = uri.host.lowercase(Locale.ROOT)
    private val port = effectivePort(uri)
    val url: String = uri.toASCIIString()
    // Companion's Host and Origin contract requires the actual listener port.
    val header: String = "https://$host:$port"

    fun endpoint(path: String): URL {
        require(path.startsWith("/") && !path.startsWith("//") && '?' !in path && '#' !in path)
        val value = URI("https", null, host, uri.port, path, null, null)
        require(permits(value.toASCIIString()))
        return value.toURL()
    }

    fun permits(candidate: String): Boolean = try {
        val next = URI(candidate)
        validHttps(next) && host.equals(next.host, ignoreCase = true) && port == effectivePort(next)
    } catch (_: Exception) {
        false
    }

    companion object {
        private fun effectivePort(uri: URI) = if (uri.port == -1) 443 else uri.port
        private fun validHttps(uri: URI) = !uri.isOpaque && uri.scheme.equals("https", true) &&
            uri.host != null && uri.rawUserInfo == null && effectivePort(uri) in 1..65535

        fun parse(input: String): Origin {
            val parsed = try {
                URI(input.trim())
            } catch (_: Exception) {
                throw IllegalArgumentException("Enter the HTTPS address printed by AOK.")
            }
            require(validHttps(parsed) && parsed.rawQuery == null && parsed.rawFragment == null &&
                (parsed.rawPath.isEmpty() || parsed.rawPath == "/")) {
                "Enter an HTTPS origin only, without a path, query, or code."
            }
            return Origin(URI("https", null, parsed.host.lowercase(Locale.ROOT), parsed.port, "/", null, null))
        }
    }
}
