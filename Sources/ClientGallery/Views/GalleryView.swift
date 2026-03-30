import SwiftUI

struct GalleryView: View {
    @EnvironmentObject private var session: GallerySession
    private let columns = [GridItem(.adaptive(minimum: 160), spacing: 12)]

    var body: some View {
        NavigationStack {
            Group {
                if session.isLoading && session.items.isEmpty {
                    ProgressView("Loading…")
                        .frame(maxWidth: .infinity, maxHeight: .infinity)
                } else if session.items.isEmpty {
                    ContentUnavailableView("No files yet", systemImage: "photo.on.rectangle.angled", description: Text("Ask your photographer if uploads are complete."))
                } else {
                    ScrollView {
                        LazyVGrid(columns: columns, spacing: 12) {
                            ForEach(session.items) { item in
                                NavigationLink {
                                    MediaDetailView(item: item)
                                } label: {
                                    GalleryThumbnailCell(item: item)
                                }
                                .buttonStyle(.plain)
                            }
                        }
                        .padding()
                    }
                }
            }
            .navigationTitle(session.galleryTitle ?? "Gallery")
            #if os(iOS)
            .navigationBarTitleDisplayMode(.large)
            #endif
            .toolbar {
                #if os(iOS)
                ToolbarItem(placement: .topBarLeading) {
                    Button("Sign out") { session.signOut() }
                }
                ToolbarItem(placement: .topBarTrailing) {
                    Button {
                        Task { await session.refreshFiles() }
                    } label: {
                        Image(systemName: "arrow.clockwise")
                    }
                    .disabled(session.isLoading)
                }
                #else
                ToolbarItem(placement: .cancellationAction) {
                    Button("Sign out") { session.signOut() }
                }
                ToolbarItem(placement: .primaryAction) {
                    Button {
                        Task { await session.refreshFiles() }
                    } label: {
                        Image(systemName: "arrow.clockwise")
                    }
                    .disabled(session.isLoading)
                }
                #endif
            }
            .refreshable { await session.refreshFiles() }
            .overlay {
                if session.isLoading, !session.items.isEmpty {
                    ProgressView()
                        .padding(12)
                        .background {
                            Capsule().fill(.ultraThinMaterial)
                        }
                }
            }
        }
        .task {
            if session.items.isEmpty, session.token != nil {
                await session.refreshFiles()
            }
        }
        .alert("Error", isPresented: Binding(
            get: { session.errorMessage != nil && !session.items.isEmpty },
            set: { if !$0 { session.errorMessage = nil } }
        )) {
            Button("OK", role: .cancel) { session.errorMessage = nil }
        } message: {
            Text(session.errorMessage ?? "")
        }
    }
}

struct GalleryThumbnailCell: View {
    let item: GalleryItem

    var body: some View {
        ZStack(alignment: .bottomTrailing) {
            Group {
                if let thumb = item.thumbnailUrl, let u = URL(string: thumb) {
                    AsyncImage(url: u) { phase in
                        switch phase {
                        case .empty:
                            Rectangle().fill(Color.secondary.opacity(0.2))
                                .overlay { ProgressView() }
                        case .success(let image):
                            image
                                .resizable()
                                .scaledToFill()
                        case .failure:
                            placeholder
                        @unknown default:
                            placeholder
                        }
                    }
                } else {
                    placeholder
                }
            }
            .frame(minHeight: 140)
            .clipped()
            .clipShape(RoundedRectangle(cornerRadius: 10))

            if item.isVideo {
                Image(systemName: "play.circle.fill")
                    .font(.title2)
                    .symbolRenderingMode(.palette)
                    .foregroundStyle(.white, .black.opacity(0.35))
                    .padding(8)
            }
        }
        .aspectRatio(1, contentMode: .fit)
    }

    private var placeholder: some View {
        ZStack {
            Rectangle().fill(Color.secondary.opacity(0.15))
            Image(systemName: item.isVideo ? "film" : "photo")
                .font(.largeTitle)
                .foregroundStyle(.secondary)
        }
    }
}
