import CoreImage
import SwiftUI
import WebKit

/// A file that somebody opens with this app; the same one twice is two times.
struct Opened: Equatable {
    let id = UUID()
    let url: URL
}

/// The pages of mobile/web in a web view that knows nothing but this app: no other address opens in it.
struct Pages: UIViewRepresentable {
    static let scheme = "opentex-app"
    var opened: Opened?

    func makeCoordinator() -> Coordinator { Coordinator() }

    func makeUIView(context: Context) -> Room {
        let config = WKWebViewConfiguration()
        config.setURLSchemeHandler(Bundled(), forURLScheme: Self.scheme)
        config.userContentController.addScriptMessageHandler(context.coordinator.bridge, contentWorld: .page, name: "opentex")
        let view = Page(frame: .zero, configuration: config)
        view.isOpaque = false
        view.backgroundColor = UIColor(named: "Launch")
        view.scrollView.isScrollEnabled = false
        view.scrollView.contentInsetAdjustmentBehavior = .never
        view.navigationDelegate = context.coordinator
        #if DEBUG
            view.isInspectable = true
        #endif
        context.coordinator.bridge.view = view
        view.cover()
        context.coordinator.bridge.shown = { [weak view] in view?.uncover() }
        view.load(URLRequest(url: URL(string: "\(Self.scheme)://app/index.html")!))
        return Room(view)
    }

    func updateUIView(_ room: Room, context: Context) {
        guard let opened, opened != context.coordinator.last else { return }
        context.coordinator.last = opened
        context.coordinator.bridge.incoming = opened.url
        room.page.evaluateJavaScript("globalThis.opentexIncoming?.()") // pages that aren't there yet ask by themselves
    }

    final class Coordinator: NSObject, WKNavigationDelegate {
        let bridge = Bridge()
        var last: Opened?

        func webView(_: WKWebView, decidePolicyFor action: WKNavigationAction) async -> WKNavigationActionPolicy {
            action.request.url?.scheme == Pages.scheme ? .allow : .cancel
        }

        func webView(_ webView: WKWebView, didFinish _: WKNavigation!) {
            (webView as? Page)?.tellCorner(again: true)
            DispatchQueue.main.asyncAfter(deadline: .now() + 3) { (webView as? Page)?.uncover() } // whatever the pages say
        }

        /// iPadOS ends the pages when memory is short. The files are saved; start over.
        func webViewWebContentProcessDidTerminate(_ webView: WKWebView) { webView.reload() }
    }
}

/// Leaves room for a keyboard on the screen. With a keyboard that is attached, iPadOS shows only a small pill, which
/// floats above the pages: a whole strip of the screen would be too much for it.
final class Room: UIView {
    let page: Page
    private var covered: CGFloat = 0

    init(_ page: Page) {
        self.page = page
        super.init(frame: .zero)
        backgroundColor = .systemBackground
        addSubview(page)
        NotificationCenter.default.addObserver(self, selector: #selector(keyboard), name: UIResponder.keyboardWillChangeFrameNotification, object: nil)
    }

    @available(*, unavailable) required init?(coder _: NSCoder) { nil }

    override func layoutSubviews() {
        super.layoutSubviews()
        page.frame = bounds.inset(by: UIEdgeInsets(top: 0, left: 0, bottom: covered, right: 0))
    }

    @objc private func keyboard(_ note: Notification) {
        guard let window, let screen = window.windowScene?.screen, let to = (note.userInfo?[UIResponder.keyboardFrameEndUserInfoKey] as? NSValue)?.cgRectValue else { return }
        // One that floats or is split covers what it covers.
        let docked = to.height > 150 && to.maxY >= screen.bounds.maxY - 1 && to.width > screen.bounds.width * 0.9
        let now = docked ? max(0, bounds.maxY - convert(to, from: screen.coordinateSpace).minY) : 0
        guard now != covered else { return }
        covered = now
        setNeedsLayout()
        UIView.animate(withDuration: note.userInfo?[UIResponder.keyboardAnimationDurationUserInfoKey] as? Double ?? 0.25) { self.layoutIfNeeded() }
    }
}

/// Shows the launch screen until the pages show the same, and tells them how much room the buttons of a window take in
/// its corner: CSS only knows the edges.
final class Page: WKWebView {
    private var told = ""
    private var launch: UIViewController?
    private var still: NSKeyValueObservation?

    /// Buttons for the next and the previous field, which an editor has no use for
    override var inputAccessoryView: UIView? { nil }
    override var inputAssistantItem: UITextInputAssistantItem {
        let item = super.inputAssistantItem
        item.leadingBarButtonGroups = []
        item.trailingBarButtonGroups = []
        return item
    }

    override func didMoveToWindow() {
        super.didMoveToWindow()
        // The pages scroll in their own panes. The web view would move all of them out of a keyboard's way.
        still = still ?? scrollView.observe(\.contentOffset) { scroll, _ in
            if scroll.contentOffset != .zero { scroll.contentOffset = .zero }
        }
    }

    func cover() {
        guard let same = UIStoryboard(name: "LaunchScreen", bundle: nil).instantiateInitialViewController(), let picture = same.view else { return }
        launch = same
        if let sheet = picture.subviews.first as? UIImageView, let image = sheet.image { sheet.image = Tint.recoloured(image) }
        picture.frame = bounds
        picture.autoresizingMask = [.flexibleWidth, .flexibleHeight]
        addSubview(picture)
    }

    func uncover() {
        guard let picture = launch?.view else { return }
        launch = nil
        UIView.animate(withDuration: 0.25) { picture.alpha = 0 } completion: { _ in picture.removeFromSuperview() }
    }

    override func layoutSubviews() {
        super.layoutSubviews()
        tellCorner()
    }

    override func safeAreaInsetsDidChange() {
        super.safeAreaInsetsDidChange()
        tellCorner()
    }

    func tellCorner(again: Bool = false) {
        #if compiler(>=6.2)
            guard #available(iOS 26.0, *) else { return }
            let asked = edgeInsets(for: .safeArea(cornerAdaptation: .horizontal)).left - safeAreaInsets.left
            // Some points are always asked for; only a window's buttons need real room.
            let beside = asked > 20 ? asked : 0
            let below = edgeInsets(for: .safeArea(cornerAdaptation: .vertical)).top - safeAreaInsets.top
            let css = "--beside: \(beside)px; --below: \(max(0, below))px"
            guard again || css != told else { return }
            told = css
            evaluateJavaScript("document.documentElement.style.cssText = '\(css)'")
        #endif
    }
}

/// Serves the folder `dist` in the app, in pieces: TeX's packages are 340 MB in one file.
final class Bundled: NSObject, WKURLSchemeHandler {
    private let root = Bundle.main.resourceURL!.appendingPathComponent("dist").standardizedFileURL
    private let queue = DispatchQueue(label: "pages", attributes: .concurrent)
    private var running = Set<ObjectIdentifier>() // only touched on the main thread

    private static let types = [
        "html": "text/html; charset=utf-8", "js": "text/javascript; charset=utf-8", "css": "text/css; charset=utf-8",
        "json": "application/json", "svg": "image/svg+xml", "png": "image/png", "wasm": "application/wasm",
    ]

    func webView(_: WKWebView, start task: WKURLSchemeTask) {
        let id = ObjectIdentifier(task)
        let url = task.request.url!
        let file = root.appendingPathComponent(url.path).standardizedFileURL
        guard file.path.hasPrefix(root.path + "/"), let handle = try? FileHandle(forReadingFrom: file),
              let size = try? handle.seekToEnd(), (try? handle.seek(toOffset: 0)) != nil
        else {
            task.didReceive(HTTPURLResponse(url: url, statusCode: 404, httpVersion: "HTTP/1.1", headerFields: nil)!)
            task.didFinish()
            return
        }
        running.insert(id)
        let type = Self.types[file.pathExtension.lowercased()] ?? "application/octet-stream"
        task.didReceive(HTTPURLResponse(url: url, statusCode: 200, httpVersion: "HTTP/1.1",
                                        headerFields: ["Content-Type": type, "Content-Length": String(size)])!)
        queue.async { [self] in
            var more = true
            while more {
                autoreleasepool {
                    let piece = (try? handle.read(upToCount: 1 << 22)) ?? nil
                    more = DispatchQueue.main.sync {
                        guard running.contains(id) else { return false }
                        if let piece, !piece.isEmpty {
                            task.didReceive(piece)
                            return true
                        }
                        running.remove(id)
                        task.didFinish()
                        return false
                    }
                }
            }
            try? handle.close()
        }
    }

    func webView(_: WKWebView, stop task: WKURLSchemeTask) { running.remove(ObjectIdentifier(task)) }
}

/// The colours that go with another accent (mobile/web/src/oklch.js): nine factors, row by row, for those of the launch
/// screen. The launch screen itself is always the original: iPadOS draws it before the app runs.
enum Tint {
    private static let file = URL.applicationSupportDirectory.appending(path: "tint")

    static func keep(_ factors: String) {
        guard numbers(factors) != nil else {
            try? FileManager.default.removeItem(at: file)
            return
        }
        try? FileManager.default.createDirectory(at: .applicationSupportDirectory, withIntermediateDirectories: true)
        try? Data(factors.utf8).write(to: file)
    }

    private static func numbers(_ factors: String) -> [CGFloat]? {
        let all = factors.split(separator: ",").compactMap { Double($0) }.filter(\.isFinite).map { CGFloat($0) }
        return all.count == 9 ? all : nil
    }

    static func recoloured(_ image: UIImage) -> UIImage {
        guard let data = try? Data(contentsOf: file), let m = numbers(String(decoding: data, as: UTF8.self)), let picture = image.cgImage else { return image }
        let row = { (i: Int) in CIVector(x: m[i], y: m[i + 1], z: m[i + 2], w: 0) }
        let before = CIImage(cgImage: picture)
        let after = before.applyingFilter("CIColorMatrix", parameters: ["inputRVector": row(0), "inputGVector": row(3), "inputBVector": row(6)])
        // Without a working space: the factors are for the colours as they are written.
        guard let done = CIContext(options: [.workingColorSpace: NSNull()]).createCGImage(after, from: before.extent) else { return image }
        return UIImage(cgImage: done)
    }
}
