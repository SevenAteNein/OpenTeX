// What Quick Look shows of a source (the space bar in Finder): its title, its headings, and the text in colours.
// It may read the chosen file and nothing beside it, so it cannot show the PDF that OpenTeX keeps in the project.
import Foundation

enum Preview {
    static let most = 400_000  // characters: nobody reads more of a preview

    static func html(_ source: String, name: String, suffix: String) -> String {
        let text = String(source.prefix(most)).replacingOccurrences(of: "\r\n", with: "\n")
        let typst = suffix == "typ"
        let title = self.title(text, typst: typst)
        let heads = self.heads(text, typst: typst)
        var page = "<!DOCTYPE html><html><head><meta charset=\"utf-8\"><title>\(escape(name))</title><style>\(style)</style></head><body><header>"
        page += "<h1>\(escape(title.isEmpty ? name : title))</h1>"
        let lines = text.components(separatedBy: "\n")
        page += "<p>\(title.isEmpty ? "" : escape(name) + " · ")\(lines.count) lines</p></header>"
        if heads.count > 1 {
            page += "<nav>" + heads.prefix(60).map { "<div style=\"padding-left:\(Double($0.level) * 1.2)em\">\(escape($0.text))</div>" }.joined() + "</nav>"
        }
        page += "<pre>"
        for (n, line) in lines.enumerated() {
            page += "<i>\(n + 1)</i>\(coloured(line, typst: typst))\n"
        }
        return page + "</pre></body></html>"
    }

    static func escape(_ s: String) -> String {
        s.replacingOccurrences(of: "&", with: "&amp;").replacingOccurrences(of: "<", with: "&lt;").replacingOccurrences(of: ">", with: "&gt;")
    }

    private static let tex = try! NSRegularExpression(pattern: #"(?<comment>(?<!\\)%.*$)|(?<math>(?<!\\)\$(?:\\.|[^$\\])+\$)|(?<command>\\(?:[A-Za-z@]+\*?|.))|(?<sign>[{}\[\]])"#)
    private static let typ = try! NSRegularExpression(pattern: #"(?<comment>//.*$)|(?<math>\$[^$]+\$)|(?<command>#[A-Za-z][\w.-]*|^\s*=+ .*$)|(?<sign>"(?:\\.|[^"\\])*")"#)

    static func coloured(_ line: String, typst: Bool) -> String {
        let whole = line as NSString
        var out = "", at = 0
        for m in (typst ? typ : tex).matches(in: line, range: NSRange(location: 0, length: whole.length)) {
            out += escape(whole.substring(with: NSRange(location: at, length: m.range.location - at)))
            let kind = ["comment", "math", "command", "sign"].first { m.range(withName: $0).location != NSNotFound } ?? "sign"
            out += "<span class=\"\(kind)\">\(escape(whole.substring(with: m.range)))</span>"
            at = m.range.location + m.range.length
        }
        return out + escape(whole.substring(from: at))
    }

    /// What is between the braces that begin at `from`
    private static func group(_ text: NSString, _ from: Int) -> String? {
        var depth = 0, i = from
        while i < min(text.length, from + 2000) {
            let c = text.character(at: i)
            if c == 92 { i += 2; continue }  // a backslash
            if c == 123 { depth += 1 }
            if c == 125 { depth -= 1; if depth == 0 { return text.substring(with: NSRange(location: from + 1, length: i - from - 1)) } }
            i += 1
        }
        return nil
    }

    private static func plain(_ s: String) -> String {
        var t = s.replacingOccurrences(of: #"\\(?:thanks|label|footnote)\s*\{[^{}]*\}"#, with: "", options: .regularExpression)
        t = t.replacingOccurrences(of: #"\\\\(?:\[[^\]]*\])?|\\[A-Za-z]+\*?|[{}$~]"#, with: " ", options: .regularExpression)
        return t.split(whereSeparator: \.isWhitespace).joined(separator: " ")
    }

    static func title(_ text: String, typst: Bool) -> String {
        let whole = text as NSString
        let rx = try! NSRegularExpression(pattern: typst ? #"#set\s+document\s*\([^)]*?title:\s*"((?:\\.|[^"\\])*)""# : #"^[^%\n]*?\\title\s*(?:\[[^\]]*\])?\s*(?=\{)"#, options: .anchorsMatchLines)
        guard let m = rx.firstMatch(in: text, range: NSRange(location: 0, length: whole.length)) else { return "" }
        if typst { return whole.substring(with: m.range(at: 1)) }
        return plain(group(whole, m.range.location + m.range.length) ?? "")
    }

    static func heads(_ text: String, typst: Bool) -> [(level: Int, text: String)] {
        let whole = text as NSString
        let all = NSRange(location: 0, length: whole.length)
        if typst {
            let rx = try! NSRegularExpression(pattern: #"^(=+)[ \t]+(.+?)[ \t]*$"#, options: .anchorsMatchLines)
            return rx.matches(in: text, range: all).map { ($0.range(at: 1).length - 1, whole.substring(with: $0.range(at: 2))) }
        }
        let names = ["part", "chapter", "section", "subsection", "subsubsection", "paragraph"]
        let rx = try! NSRegularExpression(pattern: #"^[^%\n]*?\\(part|chapter|section|subsection|subsubsection|paragraph)\*?\s*(?:\[[^\]]*\])?\s*(?=\{)"#, options: .anchorsMatchLines)
        let found = rx.matches(in: text, range: all).compactMap { m -> (Int, String)? in
            guard let said = group(whole, m.range.location + m.range.length) else { return nil }
            return (names.firstIndex(of: whole.substring(with: m.range(at: 1)))!, plain(said))
        }
        let least = found.map(\.0).min() ?? 0
        return found.map { ($0.0 - least, $0.1) }
    }

    private static let style = """
    :root { color-scheme: light dark; --text: #1c1c1e; --bg: #fff; --muted: #8a8a92; --accent: #6a58e0; --math: #b3541e; --side: #f4f4f6; }
    @media (prefers-color-scheme: dark) { :root { --text: #f2f2f4; --bg: #1c1c1e; --muted: #85858d; --accent: #a397fa; --math: #f0a46b; --side: #2a2a2d; } }
    body { margin: 0; padding: 24px 28px; background: var(--bg); color: var(--text); font: 13px/1.5 -apple-system, sans-serif; }
    h1 { margin: 0; font-size: 21px; } header p { margin: 2px 0 16px; color: var(--muted); }
    nav { margin: 0 0 18px; padding: 10px 14px; border-radius: 10px; background: var(--side); }
    pre { margin: 0; font: 12px/1.55 ui-monospace, Menlo, monospace; white-space: pre-wrap; overflow-wrap: anywhere; padding-left: 44px; }
    pre i { float: left; width: 34px; margin-left: -44px; text-align: right; font-style: normal; color: var(--muted); opacity: 0.7; user-select: none; }
    .comment { color: var(--muted); } .command { color: var(--accent); } .math { color: var(--math); } .sign { color: var(--muted); }
    """
}
