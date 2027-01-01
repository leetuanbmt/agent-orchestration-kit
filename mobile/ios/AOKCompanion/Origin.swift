import Foundation

/// HTTPS origin admission. Pairing data is never part of a launch URL.
struct Origin {
    let url: URL
    private let host: String
    private let port: Int

    enum Invalid: Error { case invalidOrigin }

    init(_ input: String) throws {
        guard let components = URLComponents(string: input.trimmingCharacters(in: .whitespacesAndNewlines)),
              let endpoint = Self.httpsEndpoint(components),
              components.percentEncodedPath.isEmpty || components.percentEncodedPath == "/",
              components.query == nil, components.fragment == nil else {
            throw Invalid.invalidOrigin
        }
        var canonical = components
        canonical.scheme = "https"
        canonical.path = "/"
        guard let canonicalURL = canonical.url else { throw Invalid.invalidOrigin }
        self.url = canonicalURL
        self.host = endpoint.host
        self.port = endpoint.port
    }

    private static func httpsEndpoint(_ parts: URLComponents) -> (host: String, port: Int)? {
        guard parts.scheme?.lowercased() == "https",
              let parsedHost = parts.host, !parsedHost.isEmpty,
              parts.user == nil, parts.password == nil else { return nil }
        let endpointPort = parts.port ?? 443
        guard (1...65535).contains(endpointPort) else { return nil }
        return (parsedHost.lowercased(), endpointPort)
    }

    func permits(_ candidate: URL?) -> Bool {
        guard let candidate = candidate,
              let parts = URLComponents(url: candidate, resolvingAgainstBaseURL: false),
              let endpoint = Self.httpsEndpoint(parts) else { return false }
        return endpoint.host == host && endpoint.port == port
    }
}
