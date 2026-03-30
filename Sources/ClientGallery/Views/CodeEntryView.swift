import SwiftUI

struct CodeEntryView: View {
    @EnvironmentObject private var session: GallerySession
    @State private var code = ""
    @FocusState private var codeFocused: Bool
    @AppStorage("gallery_api_base_override") private var apiBaseOverride = ""
    @State private var apiBaseDraft = ""

    var body: some View {
        NavigationStack {
            VStack(spacing: 24) {
                Text("Enter the gallery code from your photographer.")
                    .font(.body)
                    .foregroundStyle(.secondary)
                    .multilineTextAlignment(.center)
                    .padding(.horizontal)

                TextField("Gallery code", text: $code)
                    .modifier(GalleryCodeFieldStyle())
                    .padding()
                    .background {
                        RoundedRectangle(cornerRadius: 12, style: .continuous)
                            .fill(.ultraThinMaterial)
                    }
                    .focused($codeFocused)

                Button {
                    Task { await session.connect(code: code) }
                } label: {
                    if session.isLoading {
                        ProgressView()
                            .tint(.white)
                            .frame(maxWidth: .infinity)
                    } else {
                        Text("Open gallery")
                            .fontWeight(.semibold)
                            .frame(maxWidth: .infinity)
                    }
                }
                .buttonStyle(.borderedProminent)
                .disabled(code.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty || session.isLoading)

                if let err = session.errorMessage {
                    Text(err)
                        .font(.footnote)
                        .foregroundStyle(.red)
                        .multilineTextAlignment(.center)
                }

                VStack(alignment: .leading, spacing: 8) {
                    Text("Server URL")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                    Group {
                        #if os(iOS)
                        TextField("https://your-service.onrender.com", text: $apiBaseDraft)
                            .textInputAutocapitalization(.never)
                            .autocorrectionDisabled()
                            .keyboardType(.URL)
                            .textContentType(.URL)
                        #else
                        TextField("https://your-service.onrender.com", text: $apiBaseDraft)
                            .autocorrectionDisabled()
                        #endif
                    }
                    .padding(10)
                    .background {
                        RoundedRectangle(cornerRadius: 10, style: .continuous)
                            .fill(.ultraThinMaterial)
                    }

                    HStack {
                        Button("Use URL") {
                            apiBaseOverride = apiBaseDraft.trimmingCharacters(in: .whitespacesAndNewlines)
                        }
                        .buttonStyle(.bordered)

                        Button("Use Local") {
                            apiBaseOverride = ""
                            apiBaseDraft = ""
                        }
                        .buttonStyle(.bordered)
                    }
                }

                Spacer()
            }
            .padding()
            .navigationTitle("Your gallery")
            .onAppear {
                codeFocused = true
                apiBaseDraft = apiBaseOverride
            }
        }
    }
}

private struct GalleryCodeFieldStyle: ViewModifier {
    func body(content: Content) -> some View {
        #if os(iOS)
        content
            .textContentType(.oneTimeCode)
            .textInputAutocapitalization(.characters)
            .autocorrectionDisabled()
        #else
        content
            .autocorrectionDisabled()
        #endif
    }
}
