import UIKit
import WebKit

/// Tessera for iOS: the bundled mobile app (www/) in a WKWebView. Links that leave the app open
/// in Safari. No JavaScript bridge, no private APIs.
@main
final class AppDelegate: UIResponder, UIApplicationDelegate {
    var window: UIWindow?

    func application(_ application: UIApplication, didFinishLaunchingWithOptions launchOptions: [UIApplication.LaunchOptionsKey: Any]?) -> Bool {
        let w = UIWindow(frame: UIScreen.main.bounds)
        w.rootViewController = WebController()
        w.backgroundColor = WebController.navy
        w.makeKeyAndVisible()
        window = w
        return true
    }
}

final class WebController: UIViewController, WKNavigationDelegate, WKUIDelegate {
    static let navy = UIColor(red: 9 / 255, green: 13 / 255, blue: 21 / 255, alpha: 1)
    private var web: WKWebView!

    override var preferredStatusBarStyle: UIStatusBarStyle { .lightContent }

    override func loadView() {
        let cfg = WKWebViewConfiguration()
        cfg.websiteDataStore = .default()                        // keeps the remembered server URL
        web = WKWebView(frame: .zero, configuration: cfg)
        web.navigationDelegate = self
        web.uiDelegate = self
        web.isOpaque = false
        web.backgroundColor = Self.navy
        web.scrollView.backgroundColor = Self.navy
        web.scrollView.contentInsetAdjustmentBehavior = .never   // the page handles safe areas itself
        web.allowsBackForwardNavigationGestures = true
        view = web
    }

    override func viewDidLoad() {
        super.viewDidLoad()
        guard let www = Bundle.main.url(forResource: "www", withExtension: nil) else { return }
        var page = www.appendingPathComponent("index.html")
        // Optional start tab: `simctl launch <device> <bundle> -startTab options` (used by the CI smoke test).
        if let tab = UserDefaults.standard.string(forKey: "startTab"),
           tab.range(of: "^[a-z]+(/[A-Z0-9]+)?$", options: .regularExpression) != nil,
           let u = URL(string: page.absoluteString + "#" + tab) { page = u }
        web.loadFileURL(page, allowingReadAccessTo: www)
    }

    // Our own bundled pages stay in the app; everything else goes to Safari.
    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let url = action.request.url else { return decisionHandler(.cancel) }
        if url.isFileURL || url.scheme == "about" { return decisionHandler(.allow) }
        if url.scheme == "https" || url.scheme == "http" || url.scheme == "mailto" {
            UIApplication.shared.open(url)
        }
        decisionHandler(.cancel)
    }

    // window.open(...) / target=_blank
    func webView(_ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration, for action: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
        if let url = action.request.url, url.scheme == "https" || url.scheme == "http" { UIApplication.shared.open(url) }
        return nil
    }

    // Keep alert() working (used for input errors).
    func webView(_ webView: WKWebView, runJavaScriptAlertPanelWithMessage message: String, initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping () -> Void) {
        let a = UIAlertController(title: nil, message: message, preferredStyle: .alert)
        a.addAction(UIAlertAction(title: "OK", style: .default) { _ in completionHandler() })
        present(a, animated: true)
    }

    // If the web content process is killed in the background, reload instead of showing a blank page.
    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) { webView.reload() }
}
