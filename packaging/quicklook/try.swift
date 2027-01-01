// swiftc Preview.swift try.swift: the page for a file, without Finder. The build looks at it.
import Foundation

@main
struct Try {
    static func main() throws {
        let url = URL(fileURLWithPath: CommandLine.arguments[1])
        print(Preview.html(try String(contentsOf: url, encoding: .utf8), name: url.lastPathComponent, suffix: url.pathExtension))
    }
}
