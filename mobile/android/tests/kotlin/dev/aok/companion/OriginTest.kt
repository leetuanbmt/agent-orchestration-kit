package dev.aok.companion

fun main() {
    val origin = Origin.parse(" https://Example.COM:8766/ ")
    check(origin.permits("https://example.com:8766/pair"))
    check(origin.permits("https://example.com:8766/#view=tasks"))
    for (candidate in listOf(
        "http://example.com:8766/", "https://example.com:8767/",
        "https://example.com.evil.test:8766/", "https://example.com@evil.test:8766/",
        "https://u@example.com:8766/", "file:///etc/passwd", "content://private/",
        "data:text/html,hello", "javascript:alert(1)", "//example.com:8766/",
        "https://example.com:99999/", "https://example.com:0/", "https://example.com/"
    )) check(!origin.permits(candidate))
    for (invalid in listOf(
        "http://example.com", "https://example.com/pair", "https://example.com/?code=secret",
        "https://example.com/#session", "https://user@example.com", "https://example.com:0",
        "https://example.com:99999", "https:///path", "file:///tmp/aok", "https://example.com\\@test"
    )) check(runCatching { Origin.parse(invalid) }.isFailure)
    check(Origin.parse("https://example.com").permits("https://example.com:443"))
    check(Origin.parse("https://[::1]:8766").permits("https://[::1]:8766/pair"))
    println("AOK Android Kotlin origin: 27 checks PASS")
}
