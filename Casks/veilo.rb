# Homebrew cask for the Veilo app. It puts Veilo.app into /Applications and installs the backend
# (Formula/veilo.rb) as a dependency, which the app finds in /opt/homebrew/bin:
#   brew tap rudini/hybrid https://github.com/rudini/Hybrid
#   brew install --cask rudini/hybrid/veilo
# version and sha256 are filled in by .github/workflows/bottle.yml for each release tag.
cask "veilo" do
  version "0.1.0"
  sha256 :no_check

  url "https://github.com/rudini/Hybrid/releases/download/v#{version}/Veilo-#{version}.zip"
  name "Veilo"
  desc "Ask about your files: a local model reads them, the cloud only sees placeholders"
  homepage "https://rudini.github.io/Hybrid/"

  depends_on arch: :arm64
  depends_on macos: ">= :ventura"
  depends_on formula: "rudini/hybrid/veilo"

  app "Veilo.app"

  # Veilo.app is not yet signed with an Apple Developer ID, so Gatekeeper would refuse the downloaded app.
  # It was built from this repository by the release workflow; take away the download quarantine.
  postflight do
    system_command "/usr/bin/xattr",
                   args: ["-dr", "com.apple.quarantine", "#{appdir}/Veilo.app"]
  end

  zap trash: [
    "~/.config/hybrid",
    "~/Library/Caches/local.hybrid.app",
    "~/Library/HTTPStorages/local.hybrid.app",
    "~/Library/Preferences/local.hybrid.app.plist",
    "~/Library/Saved Application State/local.hybrid.app.savedState",
    "~/Library/WebKit/local.hybrid.app",
  ]

  caveats <<~EOS
    Veilo also needs a cloud AI command-line tool you are signed in to, such as Claude Code (`claude`).
  EOS
end
