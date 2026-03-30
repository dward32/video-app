import Foundation
import Photos

enum MediaSaver {
    static func requestPhotoAccess() async -> PHAuthorizationStatus {
        await withCheckedContinuation { cont in
            PHPhotoLibrary.requestAuthorization(for: .addOnly) { status in
                cont.resume(returning: status)
            }
        }
    }

    static func saveRemoteFile(from url: URL, isVideo: Bool) async throws {
        let status = await requestPhotoAccess()
        guard status == .authorized || status == .limited else {
            throw NSError(domain: "ClientGallery", code: 1, userInfo: [NSLocalizedDescriptionKey: "Photo library access denied."])
        }

        let (localURL, _) = try await URLSession.shared.download(from: url)
        let temp = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString + "-" + url.lastPathComponent)
        try? FileManager.default.removeItem(at: temp)
        try FileManager.default.moveItem(at: localURL, to: temp)

        try await withCheckedThrowingContinuation { (cont: CheckedContinuation<Void, Error>) in
            PHPhotoLibrary.shared().performChanges {
                if isVideo {
                    PHAssetChangeRequest.creationRequestForAssetFromVideo(atFileURL: temp)
                } else {
                    PHAssetChangeRequest.creationRequestForAssetFromImage(atFileURL: temp)
                }
            } completionHandler: { ok, error in
                try? FileManager.default.removeItem(at: temp)
                if let error {
                    cont.resume(throwing: error)
                } else if !ok {
                    cont.resume(throwing: NSError(domain: "ClientGallery", code: 2, userInfo: [NSLocalizedDescriptionKey: "Could not save to Photos."]))
                } else {
                    cont.resume()
                }
            }
        }
    }
}
