import Foundation

func expect(_ condition: Bool, _ label: String) {
    precondition(condition, label)
}

let origin = try Origin(" https://Example.COM:8766/ ")
for valid in ["https://example.com:8766/pair", "https://example.com:8766/#view=tasks"] {
    expect(origin.permits(URL(string: valid)), valid)
}
for blocked in [
    "http://example.com:8766/", "https://example.com:8767/",
    "https://example.com.evil.test:8766/", "https://example.com@evil.test:8766/",
    "https://u@example.com:8766/", "file:///etc/passwd", "content://private/",
    "data:text/html,hello", "javascript:alert(1)", "//example.com:8766/",
    "https://example.com:99999/", "https://example.com:0/", "https://example.com/"
] {
    expect(!origin.permits(URL(string: blocked)), blocked)
}
for bad in [
    "http://example.com", "https://example.com/pair", "https://example.com/?code=secret",
    "https://example.com/#session", "https://user@example.com", "https://example.com:0",
    "https://example.com:99999", "https:///path", "file:///tmp/aok", "https://example.com\\@test"
] {
    do {
        _ = try Origin(bad)
        fatalError("invalid origin accepted")
    } catch Origin.Invalid.invalidOrigin {}
}
expect(try Origin("https://example.com").permits(URL(string: "https://example.com:443")), "default port")
expect(try Origin("https://[::1]:8766").permits(URL(string: "https://[::1]:8766/pair")), "IPv6")
print("AOK iOS origin: 27 checks PASS")
