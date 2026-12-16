# Homebrew formula for Veilo's backend and command line (`veilo`). This repository is its own tap:
#   brew tap rudini/hybrid https://github.com/rudini/Hybrid
#   brew trust rudini/hybrid                  # Homebrew 6+: the cask needs this formula from the same tap
#   brew install --cask rudini/hybrid/veilo   # the app (Casks/veilo.rb), pulls in this formula
#   brew install rudini/hybrid/veilo          # only the command line
# url, sha256 and the bottle block are filled in by .github/workflows/bottle.yml for each release tag.
class Veilo < Formula
  include Language::Python::Virtualenv

  desc "Ask about your files: a local model reads them, the cloud only sees placeholders"
  homepage "https://rudini.github.io/Hybrid/"
  url "https://github.com/rudini/Hybrid/archive/refs/tags/v0.3.0.tar.gz"
  sha256 "f6d76ddd11092cd278f5c3deb9a82f15f92350a64f88ec228490bfd2463994dd"
  license "Apache-2.0"

  bottle do
    root_url "https://github.com/rudini/Hybrid/releases/download/v0.3.0"
    sha256 arm64_sequoia: "bec582ebd176682a95dbee5d38efec73ce69601e9c45f262a4ac12f1b1483f40"
  end

  # The built-in local model (MLX) needs Apple Silicon and macOS 13+.
  depends_on "uv" => :build
  depends_on arch: :arm64
  depends_on macos: :ventura
  depends_on "python@3.12"

  def python3
    Formula["python@3.12"].opt_bin/"python3.12"
  end

  def install
    ENV["UV_CACHE_DIR"] = buildpath/".uv-cache"
    ENV["UV_PYTHON_DOWNLOADS"] = "never"

    # Exactly the versions in uv.lock, checked against its hashes.
    system "uv", "export", "--frozen", "--no-dev", "--no-emit-project", "--format", "requirements-txt",
           "--output-file", "requirements.txt"
    virtualenv_create(libexec, python3)
    system "uv", "pip", "install", "--python", libexec/"bin/python", "--require-hashes", "--no-deps",
           "-r", "requirements.txt"
    # The build backend too: hatchling and its dependencies from uv.lock with their hashes, and no build
    # isolation, so building Veilo itself fetches nothing unpinned from PyPI.
    system "uv", "export", "--frozen", "--only-group", "build", "--no-emit-project", "--format", "requirements-txt",
           "--output-file", "build-requirements.txt"
    system "uv", "pip", "install", "--python", libexec/"bin/python", "--require-hashes", "--no-deps",
           "-r", "build-requirements.txt"
    system "uv", "pip", "install", "--python", libexec/"bin/python", "--no-deps", "--no-build-isolation", "--offline", "."

    bin.install_symlink libexec/"bin/veilo"
  end

  def caveats
    <<~EOS
      For the Veilo app in /Applications (Launchpad, Dock):
        brew trust rudini/hybrid
        brew install --cask rudini/hybrid/veilo

      Or use Veilo from the terminal:
        veilo --ui

      Veilo also needs a cloud AI command-line tool you are signed in to, such as Claude Code (`claude`).
    EOS
  end

  test do
    assert_match "usage: veilo", shell_output("#{bin}/veilo --help")
    system libexec/"bin/python", "-c", "import veilo.core, veilo.gate, veilo.localmodel"
  end
end
