# Homebrew cask for the Veilo app. It puts Veilo.app into /Applications and installs the backend
# (Formula/veilo.rb) as a dependency, which the app finds in /opt/homebrew/bin:
#   brew tap rudini/hybrid https://github.com/rudini/Hybrid
#   brew trust rudini/hybrid   # Homebrew 6+ trusts a tap's items only one by one; the dependency needs it too
#   brew install --cask rudini/hybrid/veilo
# version and sha256 are filled in by .github/workflows/bottle.yml for each release tag.
cask "veilo" do
  version "0.4.10"
  sha256 "3a613c0a52dd27bc7b64aea4090a10cf14412e7b16ec5073998d47f444f7ef38"

  url "https://github.com/rudini/Hybrid/releases/download/v#{version}/Veilo-#{version}.zip"
  name "Veilo"
  desc "Ask about your files: a local model reads them, the cloud only sees placeholders"
  homepage "https://rudini.github.io/Hybrid/"

  depends_on arch: :arm64
  depends_on formula: "rudini/hybrid/veilo"
  depends_on macos: :ventura

  app "Veilo.app"

  # Veilo.app is not yet signed with an Apple Developer ID, so Gatekeeper would refuse the downloaded app.
  # It was built from this repository by the release workflow; take away the download quarantine.
  postflight_steps do
    run "/usr/bin/xattr",
        args:           ["-dr", "com.apple.quarantine", "{{appdir}}/Veilo.app"],
        writable_paths: ["Veilo.app"],
        writable_base:  :appdir
  end

  # ~/.hybrid, ~/.config/hybrid and local.hybrid.app: left by versions up to 0.1.3, before the rename to Veilo
  zap trash: [
    "~/.config/hybrid",
    "~/.config/veilo",
    "~/.hybrid",
    "~/.veilo",
    "~/Library/Caches/local.hybrid.app",
    "~/Library/Caches/local.veilo.app",
    "~/Library/HTTPStorages/local.hybrid.app",
    "~/Library/HTTPStorages/local.veilo.app",
    "~/Library/Preferences/local.hybrid.app.plist",
    "~/Library/Preferences/local.veilo.app.plist",
    "~/Library/Saved Application State/local.hybrid.app.savedState",
    "~/Library/Saved Application State/local.veilo.app.savedState",
    "~/Library/WebKit/local.hybrid.app",
    "~/Library/WebKit/local.veilo.app",
  ]

  caveats <<~EOS
    Veilo also needs a cloud AI command-line tool you are signed in to, such as Claude Code (`claude`).
  EOS
end
