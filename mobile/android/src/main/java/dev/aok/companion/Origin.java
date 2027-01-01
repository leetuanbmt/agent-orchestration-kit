package dev.aok.companion;

import java.net.URI;
import java.net.URISyntaxException;

/** Structural same-origin policy shared by navigation and resource admission. */
final class Origin {
    private final URI uri;
    private final int port;

    private Origin(URI uri) {
        this.uri = uri;
        this.port = effectivePort(uri);
    }

    static Origin parse(String input) {
        try {
            URI parsed = new URI(input.trim());
            if (!validHttps(parsed) || parsed.getRawQuery() != null
                    || parsed.getRawFragment() != null
                    || !(parsed.getRawPath().isEmpty() || parsed.getRawPath().equals("/"))) {
                throw new IllegalArgumentException("Enter an HTTPS origin only, without a path, query, or code.");
            }
            URI canonical = new URI("https", null, parsed.getHost(), parsed.getPort(), "/", null, null);
            return new Origin(canonical);
        } catch (URISyntaxException | NullPointerException e) {
            throw new IllegalArgumentException("Enter the HTTPS address printed by AOK.");
        }
    }

    private static int effectivePort(URI value) {
        return value.getPort() == -1 ? 443 : value.getPort();
    }

    private static boolean validHttps(URI value) {
        return !value.isOpaque() && "https".equalsIgnoreCase(value.getScheme())
                && value.getHost() != null && value.getRawUserInfo() == null
                && effectivePort(value) > 0 && effectivePort(value) <= 65535;
    }

    String url() {
        return uri.toASCIIString();
    }

    boolean permits(String candidate) {
        try {
            URI next = new URI(candidate);
            return validHttps(next) && uri.getHost().equalsIgnoreCase(next.getHost())
                    && port == effectivePort(next);
        } catch (URISyntaxException | NullPointerException e) {
            return false;
        }
    }
}
