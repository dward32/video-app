// swift-tools-version: 6.2

import PackageDescription

let package = Package(
    name: "ClientGallery",
    // macOS is included so Xcode/Cursor can index and `swift build` on the host without SwiftUI resolving as legacy macOS APIs; the app is still intended for iOS clients.
    platforms: [.iOS(.v17), .macOS(.v14)],
    products: [
        .library(name: "ClientGallery", targets: ["ClientGallery"]),
    ],
    targets: [
        .target(
            name: "ClientGallery",
            path: "Sources/ClientGallery"
        ),
    ]
)
