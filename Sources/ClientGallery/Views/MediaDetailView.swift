import AVKit
import SwiftUI

struct MediaDetailView: View {
    let item: GalleryItem
    @State private var player: AVPlayer?
    @State private var saving = false
    @State private var saveMessage: String?

    var body: some View {
        Group {
            if item.isVideo, let u = URL(string: item.downloadUrl) {
                VideoPlayer(player: player ?? AVPlayer(url: u))
                    .onAppear {
                        if player == nil {
                            let p = AVPlayer(url: u)
                            player = p
                        }
                    }
                    .onDisappear { player?.pause() }
            } else if let u = URL(string: item.downloadUrl) {
                AsyncImage(url: u) { phase in
                    switch phase {
                    case .empty:
                        ProgressView().frame(maxWidth: .infinity, maxHeight: .infinity)
                    case .success(let image):
                        image
                            .resizable()
                            .scaledToFit()
                    case .failure:
                        ContentUnavailableView("Could not load image", systemImage: "exclamationmark.triangle")
                    @unknown default:
                        EmptyView()
                    }
                }
            } else {
                ContentUnavailableView("Invalid link", systemImage: "link.badge.plus")
            }
        }
        .navigationTitle(item.filename)
        #if os(iOS)
        .navigationBarTitleDisplayMode(.inline)
        #endif
        .toolbar {
            #if os(iOS)
            ToolbarItem(placement: .topBarTrailing) {
                saveButton
            }
            #else
            ToolbarItem(placement: .primaryAction) {
                saveButton
            }
            #endif
        }
        .alert("Saved", isPresented: Binding(
            get: { saveMessage != nil },
            set: { if !$0 { saveMessage = nil } }
        )) {
            Button("OK", role: .cancel) { saveMessage = nil }
        } message: {
            Text(saveMessage ?? "")
        }
    }

    @ViewBuilder
    private var saveButton: some View {
        Button {
            Task { await saveToPhotos() }
        } label: {
            if saving {
                ProgressView()
            } else {
                Label("Save to Photos", systemImage: "square.and.arrow.down")
            }
        }
        .disabled(saving || URL(string: item.downloadUrl) == nil)
    }

    private func saveToPhotos() async {
        guard let u = URL(string: item.downloadUrl) else { return }
        saving = true
        defer { saving = false }
        do {
            try await MediaSaver.saveRemoteFile(from: u, isVideo: item.isVideo)
            saveMessage = "Added to your photo library."
        } catch {
            saveMessage = error.localizedDescription
        }
    }
}
