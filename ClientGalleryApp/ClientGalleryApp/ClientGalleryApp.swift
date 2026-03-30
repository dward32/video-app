import ClientGallery
import SwiftUI

@main
struct ClientGalleryApp: App {
    @StateObject private var session = GallerySession()

    var body: some Scene {
        WindowGroup {
            RootView()
                .environmentObject(session)
        }
    }
}
