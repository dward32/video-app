import Foundation

actor GalleryAPI {
    private let baseURL: URL
    private let session: URLSession

    init(baseURL: URL = AppConfig.apiBaseURL) {
        self.baseURL = baseURL
        let config = URLSessionConfiguration.default
        config.timeoutIntervalForRequest = 60
        config.timeoutIntervalForResource = 300
        self.session = URLSession(configuration: config)
    }

    func exchangeCode(_ code: String) async throws -> SessionResponse {
        let url = baseURL.appendingPathComponent("v1/gallery/session")
        var request = URLRequest(url: url)
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        struct CodePayload: Encodable { let code: String }
        request.httpBody = try JSONEncoder().encode(CodePayload(code: code.trimmingCharacters(in: .whitespacesAndNewlines)))
        return try await decode(SessionResponse.self, from: request)
    }

    func listFiles(token: String) async throws -> [GalleryItem] {
        let url = baseURL.appendingPathComponent("v1/gallery/files")
        var request = URLRequest(url: url)
        request.httpMethod = "GET"
        request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        let list = try await decode(FileListResponse.self, from: request)
        return list.items
    }

    private func decode<T: Decodable>(_ type: T.Type, from request: URLRequest) async throws -> T {
        let (data, response) = try await session.data(for: request)
        guard let http = response as? HTTPURLResponse else {
            throw GalleryAPIError.http(-1, nil)
        }
        guard (200 ..< 300).contains(http.statusCode) else {
            let text = String(data: data, encoding: .utf8)
            throw GalleryAPIError.http(http.statusCode, text)
        }
        let decoder = JSONDecoder()
        decoder.dateDecodingStrategy = .iso8601
        do {
            return try decoder.decode(T.self, from: data)
        } catch {
            throw GalleryAPIError.decoding(error)
        }
    }
}
