import Foundation

enum AppConfig {
    /// Base URL for the gallery API (no trailing slash).
    ///
    /// **Simulator on the same Mac:** `http://127.0.0.1:8000` works if the backend runs locally.
    ///
    /// **Physical iPhone:** `127.0.0.1` is the phone itself, not your Mac. Use your Mac’s LAN IP, e.g. `http://192.168.1.50:8000`, and run the server with `--host 0.0.0.0`.
    ///
    /// **Production:** your real HTTPS URL (e.g. `https://api.yourdomain.com`).
    ///
    /// Override anytime: Xcode → Scheme → Run → Arguments → Environment → `GALLERY_API_BASE`
    static var apiBaseURL: URL {
        if let raw = ProcessInfo.processInfo.environment["GALLERY_API_BASE"], let u = URL(string: raw), !raw.isEmpty {
            return u
        }
        if let raw = UserDefaults.standard.string(forKey: "gallery_api_base_override"),
           let u = URL(string: raw),
           !raw.isEmpty {
            return u
        }
        // Default: local backend (see `backend/run_dev.sh`). Replace or set GALLERY_API_BASE for device/production.
        return URL(string: "http://127.0.0.1:8000")!
    }
}
