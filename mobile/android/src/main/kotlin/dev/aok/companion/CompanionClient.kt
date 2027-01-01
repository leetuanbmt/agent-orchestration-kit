package dev.aok.companion

import java.io.ByteArrayOutputStream
import java.io.IOException
import java.net.CookieHandler
import java.net.URLEncoder
import java.nio.charset.StandardCharsets
import javax.net.ssl.HttpsURLConnection
import javax.net.ssl.SSLException

internal enum class Failure { TLS, NETWORK, REJECTED, UNCERTAIN_PAIRING, EXPIRED, NOT_FOUND, PROTOCOL, CANCELLED }

internal class CompanionFailure(val kind: Failure) : IOException(kind.name)

/**
 * Native HTTPS transport. No platform cookie jar, no automatic redirects and
 * no generic request method exposed to the UI. Pairing has one explicit POST.
 */
internal class CompanionClient(val origin: Origin) {
    private val lock = Any()
    private var active: HttpsURLConnection? = null
    private var cookie: String? = null
    private var closed = false
    private var generation = 0L

    val paired: Boolean get() = synchronized(lock) { !closed && cookie != null }

    fun probe() {
        val response = request("GET", "/pair", null, false)
        if (response.status != 200 || response.contentType != "text/html" || response.cookies.isNotEmpty())
            throw CompanionFailure(Failure.PROTOCOL)
        // Do not render the HTML form. The app owns its native pairing screen.
    }

    fun pair(code: String) {
        require(code.isNotBlank() && code.length <= 128)
        val before = synchronized(lock) {
            if (closed || cookie != null) throw CompanionFailure(Failure.CANCELLED)
            generation
        }
        val form = ("code=" + URLEncoder.encode(code, "UTF-8")).toByteArray(StandardCharsets.US_ASCII)
        val response = try {
            request("POST", "/pair", form, false)
        } catch (error: CompanionFailure) {
            if (error.kind == Failure.NETWORK) throw CompanionFailure(Failure.UNCERTAIN_PAIRING)
            throw error
        } finally {
            form.fill(0)
        }
        if (response.status == 403) throw CompanionFailure(Failure.REJECTED)
        if (response.status != 303 || response.locations != listOf("/") || response.body.isNotEmpty())
            throw CompanionFailure(Failure.PROTOCOL)
        val session = sessionCookie(response.cookies)
        synchronized(lock) {
            if (closed || generation != before) throw CompanionFailure(Failure.CANCELLED)
            cookie = session
        }
    }

    fun overview(): Overview = parse { Overview.parse(readJson("/api/overview")) }

    /** A task key can only be selected from the currently observed scoped overview. */
    fun detail(key: TaskKey, scope: Overview, membership: WorkflowDetail? = null): TaskDetail {
        require(key in scope.allowedKeys || (membership != null && membership.key in scope.workflowKeys &&
            key in membership.allowedKeys))
        return parse { TaskDetail.parse(key, readJson("/api/projects/${key.pid}/tasks/${key.tid}")) }
    }

    /** Complete membership is fetched only for a workflow observed in the selected scope. */
    fun workflow(key: WorkflowKey, scope: Overview): WorkflowDetail {
        require(key in scope.workflowKeys)
        return parse { WorkflowDetail.parse(key, readJson("/api/projects/${key.pid}/requests/${key.id}")) }
    }

    private inline fun <T> parse(block: () -> T): T = try {
        block()
    } catch (error: CompanionFailure) {
        throw error
    } catch (_: Exception) {
        throw CompanionFailure(Failure.PROTOCOL)
    }

    private fun readJson(path: String): String {
        val response = request("GET", path, null, true)
        if (response.status == 401) {
            synchronized(lock) { cookie = null }
            throw CompanionFailure(Failure.EXPIRED)
        }
        if (response.status == 404 && path.startsWith("/api/projects/"))
            throw CompanionFailure(Failure.NOT_FOUND)
        if (response.status != 200 || response.contentType != "application/json" ||
            response.cookies.isNotEmpty() || response.locations.isNotEmpty())
            throw CompanionFailure(Failure.PROTOCOL)
        return response.body.toString(StandardCharsets.UTF_8)
    }

    /** Backgrounding cancels outstanding work without silently re-pairing. */
    fun cancelCurrent() {
        val connection = synchronized(lock) {
            generation++
            active.also { active = null }
        }
        connection?.disconnect()
    }

    fun disconnect() {
        synchronized(lock) {
            closed = true
            cookie = null
        }
        cancelCurrent()
    }

    private data class Reply(
        val status: Int,
        val contentType: String,
        val cookies: List<String>,
        val locations: List<String>,
        val body: ByteArray
    )

    private fun request(method: String, path: String, form: ByteArray?, authenticated: Boolean): Reply {
        // This isolated companion process must not use a system/global cookie jar.
        if (CookieHandler.getDefault() != null) throw CompanionFailure(Failure.PROTOCOL)
        val connection = origin.endpoint(path).openConnection() as HttpsURLConnection
        val token = synchronized(lock) {
            if (closed || active != null) throw CompanionFailure(Failure.CANCELLED)
            val session = if (authenticated) cookie ?: throw CompanionFailure(Failure.EXPIRED) else null
            active = connection
            Pair(generation, session)
        }
        try {
            connection.instanceFollowRedirects = false
            connection.useCaches = false
            connection.connectTimeout = 8000
            connection.readTimeout = 10000
            connection.requestMethod = method
            connection.setRequestProperty("Origin", origin.header)
            // A Java implementation that silently suppresses Origin cannot pair.
            // Refuse before sending the one-use code rather than relaxing the server.
            if (connection.getRequestProperty("Origin") != origin.header) throw CompanionFailure(Failure.PROTOCOL)
            connection.setRequestProperty("Cache-Control", "no-store")
            connection.setRequestProperty("Accept", if (path == "/pair") "text/html" else "application/json")
            token.second?.let { connection.setRequestProperty("Cookie", it) }
            if (form != null) {
                connection.doOutput = true
                connection.setRequestProperty("Content-Type", "application/x-www-form-urlencoded")
                // Streaming prevents the HTTP stack buffering a redeemable POST for retries.
                connection.setFixedLengthStreamingMode(form.size)
                connection.outputStream.use { it.write(form) }
            }
            val status = connection.responseCode
            fun headers(name: String) = connection.headerFields.entries
                .filter { it.key?.equals(name, true) == true }.flatMap { it.value }
            val contentType = connection.contentType?.substringBefore(';')?.trim()?.lowercase() ?: ""
            val stream = when {
                status >= 400 -> connection.errorStream
                else -> connection.inputStream
            }
            val body = stream?.use { input ->
                val output = ByteArrayOutputStream()
                val buffer = ByteArray(8192)
                while (true) {
                    val count = input.read(buffer)
                    if (count < 0) break
                    if (output.size() + count > MAX_REPLY) throw CompanionFailure(Failure.PROTOCOL)
                    output.write(buffer, 0, count)
                }
                output.toByteArray()
            } ?: ByteArray(0)
            synchronized(lock) {
                if (closed || generation != token.first) throw CompanionFailure(Failure.CANCELLED)
            }
            return Reply(status, contentType, headers("Set-Cookie"), headers("Location"), body)
        } catch (error: CompanionFailure) {
            throw error
        } catch (_: SSLException) {
            throw CompanionFailure(Failure.TLS)
        } catch (_: IOException) {
            synchronized(lock) {
                if (closed || generation != token.first) throw CompanionFailure(Failure.CANCELLED)
            }
            throw CompanionFailure(Failure.NETWORK)
        } finally {
            synchronized(lock) { if (active === connection) active = null }
            connection.disconnect()
        }
    }

    companion object {
        private const val MAX_REPLY = 8 * 1024 * 1024
        private val token = Regex("bridge_session=[A-Za-z0-9_-]{43}")

        /** Admit only the server's exact host-only, session-cookie contract. */
        internal fun sessionCookie(headers: List<String>): String {
            if (headers.size != 1) throw CompanionFailure(Failure.PROTOCOL)
            val fields = headers.single().split(';').map { it.trim() }
            if (fields.size != 5 || !token.matches(fields[0]) ||
                fields.drop(1).map { it.lowercase() }.toSet() !=
                setOf("secure", "httponly", "samesite=strict", "path=/"))
                throw CompanionFailure(Failure.PROTOCOL)
            return fields[0]
        }
    }
}
