# Veilo

**English** · [Deutsch](README.de.md) · [Website](https://rudini.github.io/Hybrid/) · [Manual](https://rudini.github.io/Hybrid/en/manual.html)

Veilo is a Mac app for asking questions about your own documents. A cloud AI plans the work and searches the web,
a model on your Mac reads the files, and a local Privacy Gate decides what may leave the Mac.
Detected names, Swiss social security (AHV) numbers, bank accounts and addresses only go out as placeholders such as
`[PERSON_1]`; Veilo puts the real values back into the answer on your Mac and highlights them in yellow.

The app, the terminal interface, the website and the manual are available in German, English, French and Italian.

![Veilo answering a question about a Swiss salary statement](docs/veilo_sneak_peek.png)

## Three ways to use Veilo

| | Start | |
|---|---|---|
| **Mac app** (desktop) | from the Dock or Launchpad, or `open -a Veilo` | its own window; drag files into it |
| **Browser** (web) | `veilo --ui` | the same interface in Safari, Chrome or Firefox, served on 127.0.0.1 only |
| **Terminal** (TUI) | `veilo --tui` | for working in the terminal; Shift+Tab switches to Local only, `/help` lists the commands |

All three use the same Privacy Gate, audit log, settings and Local only switch. The Homebrew cask installs the app
together with the `veilo` command. For a single question without an interface: `veilo "…"` (see [Usage](#usage)).

## How a question travels

1. **Read locally.** The cloud AI has no file access of its own. Through a local MCP server it gets the tools
   `list_files`, `read_file` and `ask_local`, which only read inside connected folders.
   The local model reads the content, including PDF, Word, Excel, scans and photos.
2. **Checked.** Before text leaves the Mac, the Privacy Gate looks for private values in it:
   [PII-Tracer](https://huggingface.co/perplexity-ai/PII-Tracer) (MIT, pinned to a fixed revision) plus fixed
   patterns with checksums for IBAN, AHV and credit card numbers. `read_file` does not hand files with strong findings
   to the cloud at all; only the local model reads them.
3. **Placeholders only.** The cloud AI works with `[PERSON_1]`, `[IBAN_1]` and so on.
4. **Put back.** The answer comes back and Veilo replaces the placeholders with the real values.

Every text that goes to the cloud AI, a search engine or a web page is listed in the audit log with its character
count and the number of values replaced (`~/.veilo/audit.jsonl`, in the app under "Audit log").

With **Local only** (`--local`, a switch in the app) only the local model answers; nothing goes to the cloud AI.

With **Approve before sending** (Settings, `review_outgoing = true`) the app and the browser show each text before it
goes to the cloud AI, exactly as the cloud would get it: placeholders in black, everything else as it stands. You can
select more text to be replaced (also in all later conversations, if you tick "always replace"), send it, or keep it
back. A text nobody approves within 25 minutes stays on the Mac. In the terminal interface: `/review on` (`--save` to
keep it); there you type the passage to replace.

## What Veilo does not promise

- The check is best effort. Whatever it does not recognise as private goes to the cloud AI unchanged.
- Harmless details such as clock times, timetables, hotlines or a company's imprint stay readable on purpose. In
  context even a time can reveal something, for example with a doctor's appointment.
- Names of well-known large companies that you type yourself, and names you have released (`public_names`),
  stay readable.
- If the local model runs on another device, that device reads your files unredacted. The audit log then also
  lists every file it read.
- Once file contents are in the conversation, Claude and Antigravity open no more web pages. Codex still can within
  the same answer; from the next question on, Codex and OpenCode have no web access at all. OpenCode never opens web
  pages.

For payroll, health and tax data or client names, use Local only.

## Requirements

- macOS 13 or later. The built-in local model needs Apple Silicon (MLX); otherwise use your own
  OpenAI-compatible server such as LM Studio or Ollama.
- Python 3.12 and [uv](https://docs.astral.sh/uv/).
- At least one cloud AI command-line tool, signed in:
  [Claude Code](https://claude.com/claude-code) (`claude`, recommended), Codex (`codex`), OpenCode (`opencode`)
  or Antigravity (`agy`). Codex, OpenCode and Antigravity are experimental.
- About 5 GB of disk space for PyTorch and Transformers (Privacy Gate), plus the local model (see below).

## Installation

### With Homebrew (Apple Silicon)

```sh
brew tap rudini/hybrid https://github.com/rudini/Hybrid
brew trust rudini/hybrid   # Homebrew 6+: trust the tap, the app needs its backend formula too
brew install --cask rudini/hybrid/veilo
```

This puts Veilo.app into /Applications and installs the backend with it.
For the command line only (`veilo`): `brew install rudini/hybrid/veilo`.

The app comes from the cask [`Casks/veilo.rb`](Casks/veilo.rb), the backend from the formula [`Formula/veilo.rb`](Formula/veilo.rb).
On macOS 15 and later Homebrew installs the backend as a prebuilt bottle; on older versions it builds it from source.
A release is started by hand under Actions → [`release`](.github/workflows/release.yml) → Run workflow, with the new
version (empty: the one in `pyproject.toml`). It sets the version, tags `v<version>` and creates the release;
[`bottle.yml`](.github/workflows/bottle.yml) then builds the bottle and the app and attaches them to it.
The app is not yet signed with an Apple Developer ID; the cask removes the download quarantine
so that macOS opens it.

### From source

```sh
git clone https://github.com/rudini/Hybrid.git
cd Hybrid
uv sync
```

On first use the Privacy Gate downloads the PII-Tracer model from Hugging Face.

### Build the macOS app

```sh
macos/build_app.sh            # creates dist/Veilo.app
```

The script compiles the Swift wrapper (Cocoa and WebKit), creates the icon if `rsvg-convert` is installed, and signs
the app ad hoc. The app runs `veilo --ui` in the background and looks for the program in this order: in the app
bundle under `Resources/venv`, in `.venv` of the project folder it was built from, then on `PATH`.
After `uv sync` it works without further steps, as long as the project folder stays where it is.

## Usage

```sh
uv run veilo --ui                    # browser interface on 127.0.0.1
uv run veilo --tui                   # interactive interface in the terminal
uv run veilo "Summarise contract.pdf" # a single question
uv run veilo --local "…"             # local model only, nothing goes to a cloud
```

By default the current folder is connected. Main options:

| Option | Effect |
|---|---|
| `--dir PATH` | another folder the tools may read (repeatable) |
| `--no-cwd` | do not connect the current folder, only `--dir` |
| `--cloud claude\|codex\|opencode\|antigravity` | choose the cloud AI |
| `--model NAME` | cloud AI model (OpenCode: `provider/model`) |
| `--strict` | block web search once file contents are in the conversation |
| `--lang de\|en\|fr\|it` | interface language |
| `--no-open` | with `--ui`: print the address, do not open a browser |
| `--stop-gate` | stop the Privacy Gate process at once; it otherwise keeps running after you quit and ends one hour after the last check |

In the terminal interface (`--tui`) the commands are `/local`, `/hybrid`, `/strict`, `/review`, `/lang de|en|fr|it`, `/login`,
`/status`, `/help` and `/quit`.

## Local model

Two options, set in the app under "Settings" or in `config.toml` with `local_mode`:

- **Built in** (`builtin`, Apple Silicon): Veilo downloads a Qwen model in MLX format once from Hugging Face and
  runs it on 127.0.0.1. The recommended one is the largest that fits in about 75 % of the Mac's memory:

  | Model | Download |
  |---|---|
  | Qwen3.5 2B | 1.7 GB |
  | Qwen3.5 9B | 6.0 GB |
  | Qwen3.8 27B | 16.1 GB |
  | Qwen3.6 35B-A3B | 20.4 GB |
  | Qwen3.5 122B-A10B | 69.6 GB |

  All revisions are pinned. The model stops with the app.
- **Your own server** (`network`, default): an OpenAI-compatible endpoint, for example
  `http://localhost:1234/v1` (LM Studio) or `http://localhost:11434/v1` (Ollama). Unencrypted HTTP is only
  allowed on this Mac or over Tailscale.

## Configuration

The app writes the settings itself. By hand: `~/.config/veilo/config.toml`. Unknown keys are an error.
An excerpt:

```toml
cloud = "claude"                     # claude | codex | opencode | antigravity
language = "en"                      # de | en | fr | it
local_mode = "network"               # network | builtin
local_url = "http://localhost:1234/v1"
local_model = "qwen3.6-35b-a3b-splash"
strict_privacy = false
review_outgoing = false              # show each text before it goes to the cloud (app and browser)
private_terms = ["Project Lindwurm"] # always replaced (clients, code names), 4+ characters
public_names = []                    # released names, sent to the cloud as typed
always_local = ["*/Payroll/*"]       # blocked: readable only in Local only mode
upload_anyway = []                   # sent unchecked (private_terms are still replaced)
save_history = false                 # keep history on this Mac (opt-in)
history_days = 90

[mcp_servers]
# notes = { command = "uvx", args = ["some-mcp-server"] }
# local = true only for a server that keeps data on this Mac and does not go online.
```

All keys, with comments, are in `DEFAULTS` in [`veilo/core.py`](veilo/core.py).

The API key for a local server does not belong in `config.toml`. Put it in the environment variable
`VEILO_LOCAL_API_KEY` or in `~/.config/veilo/.env`. Both files are readable only by your user account.

### Where data is stored

| Path | Contents |
|---|---|
| `~/.config/veilo/` | settings, API key, skills |
| `~/.veilo/audit.jsonl` | audit log of what left the Mac |
| `~/.veilo/conversations/` | history, only with `save_history = true` |
| `~/.veilo/gate.*`, `localmodel.*` | socket, logs and state of the background processes |

## Development

### Layout

| File | Job |
|---|---|
| `veilo/app.py` | command line, session, MCP server with the tools for the cloud AI, audit log |
| `veilo/core.py` | pure logic: config, path guard, patterns, placeholders; no model, no network |
| `veilo/gate.py` | Privacy Gate as a resident process (`python -m veilo.gate`), exits when idle |
| `veilo/localmodel.py` | built-in MLX model: choice by memory, download, server on loopback |
| `veilo/runner.py` | one conversation turn, shared by the browser and terminal interfaces |
| `veilo/ui.py`, `ui.html` | browser interface; answers stream back as NDJSON |
| `veilo/tui.py` | terminal interface (Rich and prompt_toolkit) |
| `veilo/history.py` | local history |
| `veilo/agy_hook.py` | guard hook for Antigravity: only the veilo tools and web search may run |
| `veilo/i18n.py` | strings in German, English, French and Italian |
| `macos/` | Swift wrapper of the app, icon, build script |
| `eval/` | evaluation of routing and redaction |
| `site/` | marketing website |

### Tests

The tests replace PII-Tracer, the cloud AI and the local model with stand-ins, so they need neither PyTorch nor a
model. Each file runs on its own:

```sh
PYTHONPATH=. uv run python tests/test_core.py
PYTHONPATH=. uv run python tests/test_ui.py
PYTHONPATH=. uv run python tests/test_ui_e2e.py   # browser, with Playwright
```

The full list is in [`.github/workflows/tests.yml`](.github/workflows/tests.yml); they run there on Ubuntu and
macOS for every pull request.

### Evaluation

`uv run python -m eval.bench_gate` measures the Privacy Gate on about 1500 documents,
`uv run python -m eval.run_eval` the whole chain with a simulated cloud AI. Data, method and latest results
(in German): [`eval/README.md`](eval/README.md) and `eval/reports/`. The full run with PII-Tracer runs weekly in
[`.github/workflows/eval.yml`](.github/workflows/eval.yml).

## License

Apache License 2.0, see [LICENSE](LICENSE). Copyright 2026 Roger Rudin.
The licence covers the code; it grants no right to use the name Veilo.
