import Foundation
import SwiftUI

@MainActor
public final class GallerySession: ObservableObject {
    @Published private(set) var token: String?
    @Published private(set) var galleryTitle: String?
    @Published private(set) var items: [GalleryItem] = []
    @Published var isLoading = false
    @Published var errorMessage: String?

    public init() {
        token = KeychainStore.loadToken()
    }

    public func signOut() {
        KeychainStore.deleteToken()
        token = nil
        galleryTitle = nil
        items = []
    }

    public func connect(code: String) async {
        errorMessage = nil
        isLoading = true
        defer { isLoading = false }
        do {
            let session = try await GalleryAPI().exchangeCode(code)
            KeychainStore.saveToken(session.token)
            token = session.token
            galleryTitle = session.galleryTitle
            await refreshFiles()
        } catch {
            errorMessage = (error as? LocalizedError)?.errorDescription ?? error.localizedDescription
        }
    }

    public func refreshFiles() async {
        guard let token else { return }
        errorMessage = nil
        isLoading = true
        defer { isLoading = false }
        do {
            items = try await GalleryAPI().listFiles(token: token)
        } catch {
            if case GalleryAPIError.http(let code, _) = error, code == 401 {
                signOut()
            }
            errorMessage = (error as? LocalizedError)?.errorDescription ?? error.localizedDescription
        }
    }
}
