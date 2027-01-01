import UIKit
import WebKit

@main
final class AppDelegate: UIResponder, UIApplicationDelegate {
    var window: UIWindow?
    func application(
        _ application: UIApplication,
        didFinishLaunchingWithOptions launchOptions: [UIApplication.LaunchOptionsKey: Any]? = nil
    ) -> Bool {
        let display = UIWindow(frame: UIScreen.main.bounds)
        display.rootViewController = CompanionController()
        display.makeKeyAndVisible()
        window = display
        return true
    }
}

/// Native companion shell. The actual project/workflow UI is served by AOK.
/// No JavaScript bridge, delegated execution or native credential collection.
final class CompanionController: UIViewController, WKNavigationDelegate, WKUIDelegate {
    private var origin: Origin?
    private var browser: WKWebView?
    private var status: UILabel?
    private var navigationFailed = false

    override func viewDidLoad() {
        super.viewDidLoad()
        showSetup()
    }

    private func label(_ value: String, style: UIFont.TextStyle = .body) -> UILabel {
        let result = UILabel()
        result.text = value
        result.numberOfLines = 0
        result.font = .preferredFont(forTextStyle: style)
        result.adjustsFontForContentSizeCategory = true
        return result
    }

    private func button(_ title: String, action: @escaping () -> Void) -> UIButton {
        let item = UIButton(type: .system)
        var configuration = UIButton.Configuration.plain()
        configuration.title = title
        configuration.contentInsets = NSDirectionalEdgeInsets(top: 10, leading: 8, bottom: 10, trailing: 8)
        item.configuration = configuration
        item.addAction(UIAction { _ in action() }, for: .touchUpInside)
        item.heightAnchor.constraint(greaterThanOrEqualToConstant: 44).isActive = true
        return item
    }

    private func reset() {
        view.subviews.forEach { $0.removeFromSuperview() }
        view.backgroundColor = .systemBackground
    }

    private func showSetup(previous: String = "") {
        reset()
        origin = nil
        status = nil
        let scroll = UIScrollView()
        scroll.keyboardDismissMode = .interactive
        scroll.translatesAutoresizingMaskIntoConstraints = false
        let form = UIStackView()
        form.axis = .vertical
        form.spacing = 14
        form.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(scroll)
        scroll.addSubview(form)
        let safe = view.safeAreaLayoutGuide
        NSLayoutConstraint.activate([
            scroll.topAnchor.constraint(equalTo: safe.topAnchor),
            scroll.bottomAnchor.constraint(equalTo: view.keyboardLayoutGuide.topAnchor),
            scroll.leadingAnchor.constraint(equalTo: safe.leadingAnchor),
            scroll.trailingAnchor.constraint(equalTo: safe.trailingAnchor),
            form.topAnchor.constraint(equalTo: scroll.contentLayoutGuide.topAnchor, constant: 30),
            form.leadingAnchor.constraint(equalTo: scroll.contentLayoutGuide.leadingAnchor, constant: 24),
            form.trailingAnchor.constraint(equalTo: scroll.contentLayoutGuide.trailingAnchor, constant: -24),
            form.bottomAnchor.constraint(equalTo: scroll.contentLayoutGuide.bottomAnchor, constant: -24),
            form.widthAnchor.constraint(equalTo: scroll.frameLayoutGuide.widthAnchor, constant: -48)
        ])
        form.addArrangedSubview(label("AOK Companion", style: .largeTitle))
        form.addArrangedSubview(label("Your engineering workspace, on your phone."))
        form.setCustomSpacing(28, after: form.arrangedSubviews.last!)
        form.addArrangedSubview(label("Connect to an AOK host", style: .title2))
        form.addArrangedSubview(label("Use the HTTPS address printed by your AOK companion server. Pair on the next screen with the one-time code. This app cannot execute agents or approve work."))
        let input = UITextField()
        input.placeholder = "https://host.example:8766"
        input.accessibilityLabel = "Host HTTPS origin"
        input.accessibilityIdentifier = "host-origin"
        input.borderStyle = .roundedRect
        input.keyboardType = .URL
        input.autocorrectionType = .no
        input.autocapitalizationType = .none
        input.clearButtonMode = .whileEditing
        input.font = .preferredFont(forTextStyle: .body)
        input.adjustsFontForContentSizeCategory = true
        input.text = previous
        input.heightAnchor.constraint(greaterThanOrEqualToConstant: 48).isActive = true
        form.addArrangedSubview(input)
        let errorText = label("", style: .footnote)
        errorText.textColor = .systemRed
        form.addArrangedSubview(errorText)
        let connect = button("Connect") { [weak self, weak input, weak errorText] in
            guard let self = self, let input = input else { return }
            do {
                let selected = try Origin(input.text ?? "")
                input.resignFirstResponder()
                self.connect(selected)
            } catch {
                errorText?.text = "Enter an HTTPS origin only, without a path, query, or code."
                UIAccessibility.post(notification: .announcement, argument: errorText?.text)
            }
        }
        connect.configuration = .filled()
        connect.configuration?.title = "Connect"
        form.addArrangedSubview(connect)
        form.addArrangedSubview(label("Connect only to a host you control. TLS certificates are verified by your device; unsafe connections are rejected.", style: .footnote))
    }

    private func connect(_ selected: Origin) {
        reset()
        origin = selected
        navigationFailed = false
        let configuration = WKWebViewConfiguration()
        configuration.websiteDataStore = .nonPersistent()
        configuration.defaultWebpagePreferences.allowsContentJavaScript = true
        configuration.preferences.javaScriptCanOpenWindowsAutomatically = false
        configuration.allowsInlineMediaPlayback = false
        configuration.mediaTypesRequiringUserActionForPlayback = .all
        let web = WKWebView(frame: .zero, configuration: configuration)
        browser = web
        web.navigationDelegate = self
        web.uiDelegate = self
        web.allowsBackForwardNavigationGestures = false
        web.allowsLinkPreview = false
        let title = label("AOK · Observer", style: .headline)
        let reload = button("Reload") { [weak self] in self?.reloadRoot() }
        let disconnect = button("Disconnect") { [weak self] in self?.disconnect() }
        let bar = UIStackView(arrangedSubviews: [title, reload, disconnect])
        bar.axis = .horizontal
        bar.spacing = 4
        bar.alignment = .center
        title.setContentHuggingPriority(.defaultLow, for: .horizontal)
        let progress = label("Connecting securely…", style: .footnote)
        status = progress
        let stack = UIStackView(arrangedSubviews: [bar, progress, web])
        stack.axis = .vertical
        stack.spacing = 3
        stack.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(stack)
        let safe = view.safeAreaLayoutGuide
        NSLayoutConstraint.activate([
            stack.topAnchor.constraint(equalTo: safe.topAnchor),
            stack.bottomAnchor.constraint(equalTo: view.keyboardLayoutGuide.topAnchor),
            stack.leadingAnchor.constraint(equalTo: safe.leadingAnchor, constant: 8),
            stack.trailingAnchor.constraint(equalTo: safe.trailingAnchor, constant: -8),
        ])
        web.load(URLRequest(url: selected.url, cachePolicy: .reloadIgnoringLocalCacheData))
    }

    private func reloadRoot() {
        guard let origin = origin else { return }
        navigationFailed = false
        status?.text = "Loading workspace…"
        // Never automatically retry a pairing POST.
        browser?.load(URLRequest(url: origin.url, cachePolicy: .reloadIgnoringLocalCacheData))
    }

    private func disconnect() {
        let previous = origin?.url.absoluteString ?? ""
        browser?.stopLoading()
        browser?.navigationDelegate = nil
        browser?.uiDelegate = nil
        browser?.removeFromSuperview()
        browser = nil   // releases the non-persistent WebKit data store
        showSetup(previous: previous)
    }

    private func error(_ text: String) {
        navigationFailed = true
        status?.text = text
        UIAccessibility.post(notification: .announcement, argument: text)
    }

    func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard webView === browser,
              navigationAction.targetFrame?.isMainFrame == true,
              origin?.permits(navigationAction.request.url) == true else {
            error("Navigation outside the paired host was blocked.")
            decisionHandler(.cancel)
            return
        }
        decisionHandler(.allow)
    }

    func webView(_ webView: WKWebView, decidePolicyFor navigationResponse: WKNavigationResponse,
                 decisionHandler: @escaping (WKNavigationResponsePolicy) -> Void) {
        guard webView === browser, navigationResponse.isForMainFrame,
              navigationResponse.canShowMIMEType,
              origin?.permits(navigationResponse.response.url) == true else {
            error("External content or download was blocked.")
            decisionHandler(.cancel)
            return
        }
        if let response = navigationResponse.response as? HTTPURLResponse {
            guard (200..<400).contains(response.statusCode) else {
                error("Host returned HTTP \(response.statusCode). Follow the page or reload.")
                decisionHandler(.allow)
                return
            }
        }
        decisionHandler(.allow)
    }

    func webView(_ webView: WKWebView, didReceive challenge: URLAuthenticationChallenge,
                 completionHandler: @escaping (URLSession.AuthChallengeDisposition, URLCredential?) -> Void) {
        // Delegate server trust to the OS. No user-supplied credential or certificate bypass.
        let space = challenge.protectionSpace
        if space.authenticationMethod == NSURLAuthenticationMethodServerTrust {
            completionHandler(.performDefaultHandling, nil)
        } else {
            completionHandler(.cancelAuthenticationChallenge, nil)
        }
    }

    func webView(_ webView: WKWebView, didStartProvisionalNavigation navigation: WKNavigation!) {
        navigationFailed = false
        status?.text = "Loading workspace…"
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        if !navigationFailed, let origin = origin {
            status?.text = "Connected to " + origin.url.absoluteString
        }
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!,
                 withError failure: Error) {
        error("Connection failed. Check the HTTPS host, network and its trusted certificate, then reload.")
    }

    func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError failure: Error) {
        error("Connection interrupted. Reload or reconnect.")
    }

    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
        disconnect()
    }

    func webView(_ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration,
                 for navigationAction: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
        error("Opening another window is not supported.")
        return nil
    }
}
