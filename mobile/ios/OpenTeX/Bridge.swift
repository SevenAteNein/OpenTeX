import UIKit
import UniformTypeIdentifiers
import WebKit

/// What the pages may ask of the iPad (mobile/web/src/host.js): files in this app's folder, which the Files app
/// shows, too, the file picker and the share sheet.
final class Bridge: NSObject, WKScriptMessageHandlerWithReply, UIDocumentPickerDelegate {
    weak var view: UIView?
    private let folder = URL.documentsDirectory.resolvingSymlinksInPath()
    private let queue = DispatchQueue(label: "files")
    private var picked: ((Any?, String?) -> Void)?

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
        case "pick": pick(reply)
        case "share": share(name: path, data: data, reply)
        default:
            queue.async { [self] in // one after another, so that a file read after it was written is the new one
                let answer: (Any?, String?)
                do { answer = (try files(op, path, to: body["to"] as? String ?? "", data), nil) } catch { answer = (nil, error.localizedDescription) }
                DispatchQueue.main.async { reply(answer.0, answer.1) }
            }
        }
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
            sheet.popoverPresentationController?.sourceRect = CGRect(x: view.bounds.maxX - 150, y: view.safeAreaInsets.top + 50, width: 1, height: 1)
        }
        controller?.present(sheet, animated: true)
        reply(nil, nil)
    }

    private func pick(_ reply: @escaping (Any?, String?) -> Void) {
        picked?(nil, nil)
        picked = reply
        let picker = UIDocumentPickerViewController(forOpeningContentTypes: [.zip], asCopy: true)
        picker.delegate = self
        controller?.present(picker, animated: true)
    }

    func documentPicker(_: UIDocumentPickerViewController, didPickDocumentsAt urls: [URL]) {
        defer { picked = nil }
        guard let url = urls.first else { picked?(nil, nil); return }
        do { try picked?(["name": url.lastPathComponent, "data": Data(contentsOf: url).base64EncodedString()], nil) } catch { picked?(nil, error.localizedDescription) }
        try? FileManager.default.removeItem(at: url) // it was a copy
    }

    func documentPickerWasCancelled(_: UIDocumentPickerViewController) {
        picked?(nil, nil)
        picked = nil
    }
}
