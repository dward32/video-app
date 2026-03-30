import Foundation

struct SessionResponse: Codable {
    let token: String
    let galleryTitle: String
    let expiresAt: Date?
}

struct FileListResponse: Codable {
    let items: [GalleryItem]
}

struct GalleryItem: Identifiable, Codable, Hashable {
    let id: String
    let filename: String
    let contentType: String?
    let sizeBytes: Int64?
    let thumbnailUrl: String?
    let downloadUrl: String

    var isVideo: Bool {
        let t = (contentType ?? "").lowercased()
        if t.hasPrefix("video/") { return true }
        let ext = (filename as NSString).pathExtension.lowercased()
        return ["mp4", "mov", "m4v", "webm"].contains(ext)
    }

    var isImage: Bool {
        let t = (contentType ?? "").lowercased()
        if t.hasPrefix("image/") { return true }
        let ext = (filename as NSString).pathExtension.lowercased()
        return ["jpg", "jpeg", "png", "heic", "webp", "gif"].contains(ext)
    }
}

enum GalleryAPIError: LocalizedError {
    case invalidURL
    case http(Int, String?)
    case decoding(Error)
    case missingDownloadURL

    var errorDescription: String? {
        switch self {
        case .invalidURL:
            return "Invalid request URL."
        case .http(let code, let body):
            return "Server error (\(code)): \(body ?? "no details")"
        case .decoding:
            return "Could not read the server response."
        case .missingDownloadURL:
            return "Missing download link for this file."
        }
    }
}
