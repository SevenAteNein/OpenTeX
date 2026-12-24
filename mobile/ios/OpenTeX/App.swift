import SwiftUI

@main
struct OpenTeXApp: App {
    var body: some Scene {
        WindowGroup {
            Pages()
                .ignoresSafeArea(.container)
                .background(Color("Launch"))
        }
    }
}
