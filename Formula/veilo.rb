# Homebrew formula for Veilo. This repository is its own tap:
#   brew tap rudini/hybrid https://github.com/rudini/Hybrid
#   brew install rudini/hybrid/veilo
# url, sha256 and the bottle block are filled in by .github/workflows/bottle.yml for each release tag.
class Veilo < Formula
  include Language::Python::Virtualenv

  desc "Ask about your files: a local model reads them, the cloud only sees placeholders"
  homepage "https://rudini.github.io/Hybrid/"
  url "https://github.com/rudini/Hybrid/archive/refs/tags/v0.1.0.tar.gz"
  sha256 "72de6839b0fa002a7162bbf2be66b7b75b5b0060435497eb17edb65a9e6760ca"
  license "Apache-2.0"

  bottle do
    root_url "https://github.com/rudini/Hybrid/releases/download/v0.1.0"
    sha256 arm64_sequoia: "6bb393faf779ef10c1d089e411a24d21ac4bbf25949656cf0438f85ffdd5c2ae"
  end

  # The built-in local model (MLX) and the Swift app need Apple Silicon and macOS 13+.
  depends_on "librsvg" => :build # app icon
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

    bin.install_symlink libexec/"bin/hybrid"
    bin.install_symlink libexec/"bin/hybrid" => "veilo"

    # Veilo.app finds `hybrid` in /opt/homebrew/bin.
    system "bash", "macos/build_app.sh", prefix/"Veilo.app", "--no-project-dir"
  end

  def caveats
    <<~EOS
      To open Veilo from Launchpad and the Dock, copy the app:
        cp -R #{opt_prefix}/Veilo.app /Applications/

      Or use it from the terminal:
        hybrid --ui

      Veilo also needs a cloud AI command-line tool you are signed in to, such as Claude Code (`claude`).
    EOS
  end

  test do
    assert_match "usage: hybrid", shell_output("#{bin}/hybrid --help")
    system libexec/"bin/python", "-c", "import hybrid.core, hybrid.gate, hybrid.localmodel"
    assert_path_exists prefix/"Veilo.app/Contents/MacOS/Veilo"
  end
end
