import SwiftUI

@main
struct OpenTeXApp: App {
    @State private var opened: Opened?

    var body: some Scene {
        WindowGroup {
            Pages(opened: opened)
                .onOpenURL { opened = Opened(url: $0) } // “Open in OpenTeX” in Files and elsewhere
                .ignoresSafeArea(.container)
                .background(Color("Launch"))
        }
    }
}
