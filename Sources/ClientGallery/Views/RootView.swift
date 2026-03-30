import SwiftUI

public struct RootView: View {
    @EnvironmentObject private var session: GallerySession

    public init() {}

    public var body: some View {
        Group {
            if session.token != nil {
                GalleryView()
            } else {
                CodeEntryView()
            }
        }
        .animation(.easeInOut(duration: 0.2), value: session.token != nil)
    }
}
