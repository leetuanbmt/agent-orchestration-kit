package dev.aok.companion;

/** JVM tests, also used before compiling either Android artifact. */
public final class OriginTest {
    public static void main(String[] args) {
        Origin origin = Origin.parse(" https://Example.COM:8766/ ");
        require(origin.permits("https://example.com:8766/pair"), "pair");
        require(origin.permits("https://example.com:8766/#view=tasks"), "fragment");
        for (String blocked : new String[] {
            "http://example.com:8766/", "https://example.com:8767/",
            "https://example.com.evil.test:8766/", "https://example.com@evil.test:8766/",
            "https://u@example.com:8766/", "file:///etc/passwd", "content://private/",
            "data:text/html,hello", "javascript:alert(1)", "//example.com:8766/",
            "https://example.com:99999/", "https://example.com:0/", "https://example.com/"
        }) require(!origin.permits(blocked), "blocked: " + blocked);
        for (String badOrigin : new String[] {
            "http://example.com", "https://example.com/pair", "https://example.com/?code=secret",
            "https://example.com/#session", "https://user@example.com", "https://example.com:0",
            "https://example.com:99999", "https:///path", "file:///tmp/aok", "https://example.com\\@test"
        }) {
            try { Origin.parse(badOrigin); throw new AssertionError("accepted: " + badOrigin); }
            catch (IllegalArgumentException expected) {}
        }
        require(Origin.parse("https://example.com").permits("https://example.com:443"), "default port");
        require(Origin.parse("https://[::1]:8766").permits("https://[::1]:8766/pair"), "IPv6");
        System.out.println("AOK Android origin: 27 checks PASS");
    }
    private static void require(boolean truth, String label) {
        if (!truth) throw new AssertionError(label);
    }
}
