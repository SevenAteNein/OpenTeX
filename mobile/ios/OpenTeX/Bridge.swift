import UIKit
import UniformTypeIdentifiers
import WebKit

/// What the pages may ask of the iPad (mobile/web/src/host.js): files in this app's folder, which the Files app
/// shows, too, the file picker, and the share sheet.
final class Bridge: NSObject, WKScriptMessageHandlerWithReply, UIDocumentPickerDelegate {
    weak var view: UIView?
    private let folder = URL.documentsDirectory.resolvingSymlinksInPath()
    private let queue = DispatchQueue(label: "files")
    private var picked: ((Any?, String?) -> Void)?
    private var wantsFolder = false
    var incoming: URL?
    var shown: (() -> Void)? // the pages' own start is on the screen

    private struct Refused: LocalizedError {
        let errorDescription: String?
        init(_ text: String) { errorDescription = text }
    }

    func userContentController(_: WKUserContentController, didReceive message: WKScriptMessage, replyHandler reply: @escaping (Any?, String?) -> Void) {
        guard message.frameInfo.isMainFrame, message.frameInfo.securityOrigin.protocol == Pages.scheme,
              let body = message.body as? [String: Any], let op = body["op"] as? String
        else { return reply(nil, "Not understood") }
        let path = body["path"] as? String ?? "", data = body["data"] as? String ?? ""
        switch op {
        case "shown":
            shown?()
            reply(nil, nil)
        case "tint": // the accent's colours, for the first picture of the next start
            Tint.keep(path)
            reply(nil, nil)
        case "pick": pick([.zip], reply)
        case "picture": pick([.image, .pdf, .svg], reply)
        case "folder": pick([.folder], reply)
        case "visit":
            if let url = URL(string: path), url.scheme == "https", ["github.com", "www.github.com", "hosted.weblate.org"].contains(url.host()) { UIApplication.shared.open(url) }
            reply(nil, nil)
        case "reveal": // a project's folder, in the Files app: without the slash, it would show what is around it
            guard let url = try? place(path), let shown = URL(string: "shareddocuments://" + url.path(percentEncoded: true) + "/") else { return reply(nil, "Not a place for a file: \(path)") }
            UIApplication.shared.open(shown) { reply(nil, $0 ? nil : "The Files app did not open.") }
        case "awake": // while co-working: a tablet that sleeps drops out
            UIApplication.shared.isIdleTimerDisabled = !path.isEmpty
            reply(nil, nil)
        case "incoming":
            guard let url = incoming else { return reply(nil, nil) }
            incoming = nil
            answer(reply) { try self.take(url) }
        case "share": share(name: path, data: data, reply)
        default:
            answer(reply) { try self.files(op, path, to: body["to"] as? String ?? "", data) }
        }
    }

    /// One after another, so that a file read after it was written is the new one
    private func answer(_ reply: @escaping (Any?, String?) -> Void, _ work: @escaping () throws -> Any?) {
        queue.async {
            let answer: (Any?, String?)
            do { answer = (try work(), nil) } catch { answer = (nil, error.localizedDescription) }
            DispatchQueue.main.async { reply(answer.0, answer.1) }
        }
    }

    /// Where a file or folder is in this app's own folder, if it is there
    private func own(_ url: URL) -> String? {
        let path = url.standardizedFileURL.resolvingSymlinksInPath().path
        return path.hasPrefix(folder.path + "/") ? String(path.dropFirst(folder.path.count + 1)) : nil
    }

    /// A file that this app was opened with: its place in a project, or what is in it
    private func take(_ url: URL) throws -> Any? {
        let allowed = url.startAccessingSecurityScopedResource()
        defer { if allowed { url.stopAccessingSecurityScopedResource() } }
        let path = own(url)
        if let path, path.contains("/"), !path.hasPrefix("Inbox/") { return ["path": path] }
        let data = try Data(contentsOf: url)
        if let path, path.hasPrefix("Inbox/") { try? FileManager.default.removeItem(at: url) } // iPadOS made this copy for us
        return ["name": url.lastPathComponent, "data": data.base64EncodedString()]
    }

    /// Copies a folder among the projects; one that is there already is only named.
    private func adopt(_ url: URL) throws -> String {
        if let path = own(url) { return String(path.split(separator: "/")[0]) }
        if (folder.path + "/").hasPrefix(url.standardizedFileURL.resolvingSymlinksInPath().path + "/") {
            throw Refused("All of your projects are in there. Choose the folder of one of them.")
        }
        let allowed = url.startAccessingSecurityScopedResource()
        defer { if allowed { url.stopAccessingSecurityScopedResource() } }
        let fm = FileManager.default
        var size = 0, tex = false
        let keys: Set<URLResourceKey> = [.isRegularFileKey, .fileSizeKey]
        for case let f as URL in fm.enumerator(at: url, includingPropertiesForKeys: Array(keys)) ?? .init() {
            let v = try f.resourceValues(forKeys: keys)
            guard v.isRegularFile == true else { continue }
            tex = tex || ["tex", "typ"].contains(f.pathExtension.lowercased())
            size += v.fileSize ?? 0
            if size > 500_000_000 { throw Refused("This folder is larger than 500 MB. Choose the folder of a single project.") }
        }
        guard tex else { throw Refused("There is no .tex or .typ file in this folder.") }
        var name = url.lastPathComponent, n = 2
        while fm.fileExists(atPath: folder.appendingPathComponent(name).path) {
            name = "\(url.lastPathComponent) \(n)"
            n += 1
        }
        try fm.copyItem(at: url, to: folder.appendingPathComponent(name))
        return name
    }

    /// Nothing outside the app's folder, nor the folder itself
    private func place(_ path: String) throws -> URL {
        let url = folder.appendingPathComponent(path).standardizedFileURL
        let parent = url.deletingLastPathComponent().resolvingSymlinksInPath()
        guard !path.isEmpty, url.path.hasPrefix(folder.path + "/"), (parent.path + "/").hasPrefix(folder.path + "/") else { throw Refused("Not a place for a file: \(path)") }
        return url
    }

    private func files(_ op: String, _ path: String, to: String, _ data: String) throws -> Any? {
        let fm = FileManager.default
        switch op {
        case "list":
            let keys: Set<URLResourceKey> = [.isRegularFileKey, .fileSizeKey, .contentModificationDateKey]
            var all: [[String: Any]] = []
            for case let f as URL in fm.enumerator(at: folder, includingPropertiesForKeys: Array(keys)) ?? .init() {
                let v = try f.resourceValues(forKeys: keys)
                guard v.isRegularFile == true, f.resolvingSymlinksInPath().path.hasPrefix(folder.path + "/") else { continue }
                all.append([
                    "path": String(f.resolvingSymlinksInPath().path.dropFirst(folder.path.count + 1)),
                    "size": v.fileSize ?? 0, "time": v.contentModificationDate?.timeIntervalSince1970 ?? 0,
                ])
            }
            return all
        case "read":
            return try Data(contentsOf: place(path)).base64EncodedString()
        case "write":
            guard let bytes = Data(base64Encoded: data) else { throw Refused("Damaged data") }
            let url = try place(path)
            try fm.createDirectory(at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
            try bytes.write(to: url, options: .atomic)
        case "move":
            let new = try place(to)
            try fm.createDirectory(at: new.deletingLastPathComponent(), withIntermediateDirectories: true)
            try fm.moveItem(at: place(path), to: new)
        case "remove":
            try fm.removeItem(at: place(path))
        default: throw Refused("Not understood")
        }
        return nil
    }

    private var controller: UIViewController? {
        var top = view?.window?.rootViewController
        while let next = top?.presentedViewController { top = next }
        return top
    }

    private func share(name: String, data: String, _ reply: @escaping (Any?, String?) -> Void) {
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        let file = folder.appendingPathComponent((name as NSString).lastPathComponent)
        do {
            guard let bytes = Data(base64Encoded: data) else { throw Refused("Damaged data") }
            try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
            try bytes.write(to: file)
        } catch { return reply(nil, error.localizedDescription) }
        let sheet = UIActivityViewController(activityItems: [file], applicationActivities: nil)
        sheet.completionWithItemsHandler = { _, _, _, _ in try? FileManager.default.removeItem(at: folder) }
        if let view {
            sheet.popoverPresentationController?.sourceView = view
            sheet.popoverPresentationController?.sourceRect = CGRect(x: view.bounds.maxX - 78, y: view.safeAreaInsets.top + 50, width: 1, height: 1)
        }
        controller?.present(sheet, animated: true)
        reply(nil, nil)
    }

    private func pick(_ types: [UTType], _ reply: @escaping (Any?, String?) -> Void) {
        picked?(nil, nil)
        picked = reply
        wantsFolder = types == [.folder]
        let picker = UIDocumentPickerViewController(forOpeningContentTypes: types, asCopy: !wantsFolder)
        picker.delegate = self
        controller?.present(picker, animated: true)
    }

    func documentPicker(_: UIDocumentPickerViewController, didPickDocumentsAt urls: [URL]) {
        defer { picked = nil }
        guard let url = urls.first, let reply = picked else { picked?(nil, nil); return }
        if wantsFolder { return answer(reply) { try self.adopt(url) } }
        do { try picked?(["name": url.lastPathComponent, "data": Data(contentsOf: url).base64EncodedString()], nil) } catch { picked?(nil, error.localizedDescription) }
        try? FileManager.default.removeItem(at: url) // it was a copy
    }

    func documentPickerWasCancelled(_: UIDocumentPickerViewController) {
        picked?(nil, nil)
        picked = nil
    }
}
