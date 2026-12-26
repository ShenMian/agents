# Tooling and Versions Reference

This file collects installation, CLI, erasure checks, and known limitations from the Creusot guide, plus the differences between `v0.16.0` and the dev version. Verification date: 2026-12-25. The guide root path shows the dev version; the latest stable release is `v0.16.0` (released 2026-12-02).

## Table of Contents

- [1. Determining Versions and Differences](#1-determining-versions-and-differences)
- [2. Installation and Platforms](#2-installation-and-platforms)
- [3. Project Initialization](#3-project-initialization)
- [4. Command Cheat Sheet](#4-command-cheat-sheet)
- [5. Proof Loop and Artifacts](#5-proof-loop-and-artifacts)
- [6. Editor Configuration](#6-editor-configuration)
- [7. Erasure Check](#7-erasure-check)
- [8. Known Limitations](#8-known-limitations)
- [9. Upgrading and Troubleshooting](#9-upgrading-and-troubleshooting)
- [10. Reference Sources](#10-reference-sources)
- [11. Rust Ecosystem Integration Pitfalls](#11-rust-ecosystem-integration-pitfalls)

## 1. Determining Versions and Differences

Run and record first:

```sh
cargo creusot version
```

It prints both the Creusot version and the matching toolchain; editor configuration, `rust-toolchain`, and dependency versions should all be based on this output, not hardcoded from documentation.

| Topic | `v0.16.0` (stable) | dev / master guide (at verification) |
| --- | --- | --- |
| Documentation entry point | `https://guide.creusot.rs/v0.16.0/quickstart.html` | `https://guide.creusot.rs/` |
| Matching toolchain | the nightly corresponding to the release date; CHANGELOG records `nightly-2026-10-26` | at verification, the editor section example is `nightly-2026-12-06`; use `cargo creusot version` as the source of truth |
| `vec!` macro | `Vec` examples use `creusot_std::vec![...]` (the prelude also shadows the standard `vec!`); the guide lists the standard `vec!` as a known limitation and substitutes `creusot_std::vec!` | dev guide examples use ordinary `vec!`; this entry has been removed from Known limitations |
| Trait contracts | the `v0.16.0` guide has no trait contracts chapter; the source already contains some refinement machinery | the dev guide adds "Contracts in traits": refinement, inheritance, `#[unspecified]` |
| `new` / `init` options | the `v0.16.0` CLI documentation includes `--creusot-path` (for local dev repositories); `new` has `--tests`/`--no-std` | the dev guide removes `--creusot-path`; both `new` and `init` list `--tests`/`--no-std`; use `--help` as the source of truth |
| Upgrade configuration | stable releases should use `creusot-std` from crates.io; do not keep the dev local patch | dev-version projects need `.cargo/config.toml`'s `[patch.crates-io]` to point at local `creusot-std`; `cargo creusot config --update` can configure it and is used to undo it when upgrading back to a release |

Practical rules:

- When the user's project is `v0.16.0`, do not copy trait contract syntax or `vec!` behavior unique to the dev guide; first use `cargo creusot --only=coma` to verify syntax/feature support on the target version.
- When writing "generic" annotations, prefer forms supported by both versions; the reference examples in this skill are mainly based on `v0.16.0`, and dev-only features are marked separately.
- An error message such as `The creusot_std crate is loaded, but the following items are missing: ... Maybe your version of creusot-std is wrong?` means the tool and `creusot-std` versions do not match; use `cargo creusot init` or `Cargo.toml`/`.cargo/config.toml` to align versions, not code edits guessing at the API.
- Ghost container method names have a known inconsistency between documentation and source: the guide's Ghost structures / Linked List and part of the tutorial code use the `_ghost` suffix (`push_ghost`, `len_ghost`, etc.), while `v0.16.0` and the master source/tests at verification use `Seq::new() -> Ghost<Seq<_>>` plus `push_back`, `len`, etc. (auto-deref inside `ghost!`). Use the local `cargo creusot --only=coma` and the installed version's API as the source of truth; do not mix the two sets of names.

## 2. Installation and Platforms

Installation paths documented by the official guide:

- **INSTALL script (Linux/macOS and other Unix environments)**: requires `cargo`, `opam`, `curl`; the script creates a local opam switch, installs `why3`, `why3find`, and provers that lack binary packages (such as `colibri2`/`alt-ergo` on some platforms), and downloads provers including `alt-ergo`, `z3`, `cvc5`, and `colibri2`.

  ```sh
  git clone https://github.com/creusot-rs/creusot
  cd creusot
  ./INSTALL
  ```

- **Nix**: no need to clone the repository.

  ```sh
  nix shell "github:creusot-rs/creusot"
  ```

  Projects can refer to `example-flake.nix` in the guide, using `mkCreusotWrapped` to include `cargo`, provers, and optionally `rust-analyzer` in a devShell; note that `rustup` and the wrapper may conflict.

- **Manual installation**: the core is installing `cargo-creusot`, `creusot-rustc`, the prelude package, `why3find.json`, and `creusot_why3.conf`, and preparing `why3`, `why3find`, and provers. The data directory is determined by `CREUSOT_DATA_HOME` or the platform default directory. Unless the user explicitly asks, do not have the agent autonomously perform this reinstall procedure; check the existing `cargo creusot version` first.

Practical Linux/headless installation notes (when installation is requested or approved):

- `opam` needs `unzip`, `rsync`, `autoconf`, `pkg-config`, a C toolchain, and usually `libgmp-dev`; minimal containers/Arch may lack `unzip`/`rsync` and fail during `opam init` or fetching a local `creusot-deps.opam`.
- Use non-interactive setup and skip the GUI `why3-ide` package (it pulls GTK/cairo dependencies) on CI:
  ```sh
  export PATH="$HOME/.local/bin:$PATH"
  opam init --bare --disable-sandboxing --yes
  opam --cli=2.1 var --global in-creusot-ci=true
  ```
  `in-creusot-ci=true` is the upstream Creusot CI switch for omitting `why3-ide`.
- If the pinned Why3 repository on Inria GitLab is unavailable/temporarily busy, the pinned commit may exist on a mirror. Only as an installation workaround, replace the URL in the **local clone's** `creusot-deps.opam` while keeping the exact pinned commit hash, then re-run `./INSTALL`; do not change the commit/version. Example fallback used in CI:
  ```sh
  if ! git ls-remote https://gitlab.inria.fr/why3/why3.git >/dev/null 2>&1; then
    sed -i 's#https://gitlab.inria.fr/why3/why3.git#https://github.com/AdaCore/why3.git#g' creusot-deps.opam
  fi
  ```
- `cargo creusot version` may print a `bad CVC5 version` warning because of cvc5's multi-line version banner; it is a detection warning, not necessarily a broken prover.
- A CI job for Creusot should be separate from ordinary build/test jobs, run on Linux, cache `~/.opam`, `~/.local/share/creusot`, `~/.cargo/registry`, `~/.cargo/git`, `~/.cargo/bin`, and `target`, and end with a full `cargo creusot` (after adding `~/.local/bin` and `~/.cargo/bin` to `PATH`).

Platform notes:

- The official installation documentation only gives procedures for Linux, macOS, and Nix; it **does not list native Windows as a supported path**. On Windows, check `cargo creusot version` first; if unavailable, recommend WSL/Linux containers/a remote Linux environment, and clearly tell the user that proofs cannot run on the current machine.
- Proof results depend on the target architecture: `usize::MAX`, `repr(Rust)` layout, compiler optimizations, etc., can change proof conditions. After changing the target architecture or toolchain, old proofs cannot be assumed to remain automatically valid.

## 3. Project Initialization

```sh
cargo creusot new <name>          # create a directory and initialize a Creusot project
cargo creusot new <name> --main   # generate main.rs (by default only lib.rs is generated)
cargo creusot init                # add Creusot to an existing Rust project
cargo creusot init --main         # same as above, for a binary
```

- `new` generates at least `Cargo.toml`, `why3find.json`, and `src/lib.rs`; `src/lib.rs` comes with an `add_one` example that has a contract.
- `init` in a project that already has a `Cargo.toml` adds/updates the **`creusot-std` dependency matching the current Creusot version** and adds `why3find.json`. The dev version also generates a `.cargo/config.toml` patch pointing at local `creusot-std` (the exact form changes between versions; use the actual `init` output and `--help` as the source of truth).
- Do not fill in the `creusot-std` version by hand arbitrarily; letting `cargo creusot init` align it is most reliable. When the installed version is dev, changing the Creusot installation path may require rerunning `cargo creusot init` or correcting the patch path.
- For `no_std` / embedded / non-Linux projects, disable default features on `creusot-std`:
  ```toml
  creusot-std = { version = "0.16.0", default-features = false }
  ```
  The crate keeps building with contracts erased when Creusot is not installed; do not enable `std` unconditionally.
- Track `why3find.json` (project proof configuration), and ignore generated `verif/`, `.why3find/`, and proof artifact directories (`why3find.proofs`, `_creusot_erasure` as appropriate). CI cache keys can include `why3find.json`.
- When using `#[cfg(creusot)]`, declare the custom cfg to avoid `unexpected_cfgs` warnings:
  ```toml
  [lints.rust]
  unexpected_cfgs = { level = "warn", check-cfg = ['cfg(creusot)'] }
  ```
  Generated `DeepModel` model types or trusted/dead items can trip `missing_docs`/`dead_code`; a common scoped allowance is:
  ```rust
  #![cfg_attr(creusot, allow(missing_docs, dead_code))]
  ```

## 4. Command Cheat Sheet

```text
cargo creusot
  [-p <PACKAGE>] [--only=(coma|prove)]
  [--erasure-check] <PATTERN>* [-i|--ide-on-fail|--ide-always]
  [--replay] [--why3session] [--why3find-arg <ARG>] [--dry-run-why3find]
  [-- <CARGO_OPTIONS>]
```

| Command | Purpose and notes |
| --- | --- |
| `cargo creusot` | Compiles to Coma under `verif/` and runs Why3find to prove all selected goals. Success means the contract is proved (under the target architecture and versions). |
| `cargo creusot --only=coma` | Only type-checks and generates Coma, without invoking provers. Run this first after editing annotations. |
| `cargo creusot --only=prove` | Only runs provers, **without regenerating Coma**; after changing Rust code or annotations it may prove old code. |
| `cargo creusot <PATTERN>...` | Only proves matching Coma files. Patterns include `name`, `name::*`, `m/*/f`; separators may be `::` or `/`; full paths are usually most reliable, e.g. `verif/<crate>_rlib/<crate>/<fn>.coma`. |
| `cargo creusot <PATTERN> -i` / `--ide-on-fail` | Opens the Why3 IDE when proving fails; requires a GUI. |
| `cargo creusot <COMAPATH> --ide-always` | Opens the Why3 IDE regardless of success or failure; the pattern must match exactly one file. |
| `cargo creusot why3 ide <COMAPATH\|why3session.xml>` | Expert/legacy debugging entry point: only starts `why3 ide`, without recompiling or searching for proofs; you must ensure the Coma/session is up to date yourself; prefer `-i` / `--ide-always` for daily use. |
| `cargo creusot ... --replay` | Does not generate new proofs, only reuses/checks existing proofs; suitable when failures are known and you only want to view old context in the IDE. Do not use it for a first proof. |
| `cargo creusot --why3session` | Generates `why3session.xml` (implied by `-i`/`--ide-always`). |
| `cargo creusot -p <PACKAGE>` | In a multi-package workspace, only build/prove the specified package. Default members follow Cargo's default members rules; the dev guide also supports overriding with `[workspace.metadata.creusot].default-members`. For multi-package projects, explicitly passing `-p` is most reliable. |
| `cargo creusot --erasure-check[=no\|warn\|error]` | Controls the level of `#[erasure]` checks; default is `warn`. See [Section 7](#7-erasure-check). |
| `cargo creusot clean [--force] [--dry-run]` | Deletes orphaned proof files (`proof.json`, `why3session.xml`) left behind when functions are renamed/deleted. |
| `cargo creusot doc` | Like `cargo doc`, additionally renders contracts (`requires`/`ensures`) and logic functions. |
| `cargo creusot config [--update]` | Checks/updates the user-level Cargo configuration (dev local `creusot-std` patch when switching between old and new versions). |
| `cargo creusot version` | Prints Creusot and matching tool versions; the first troubleshooting command. |
| `cargo creusot -- <CARGO_OPTIONS>` | Forwards arguments to Cargo; e.g. `-Zbuild-std` for erasure checks that need recompiling `core`/`std`/`alloc`/`proc-macro`. |
| `--why3find-arg <ARG>` | Passes extra arguments directly to `why3find prove`; repeatable. |
| `--dry-run-why3find` | Prints the `why3find` command that would be executed without running it. |

Scope and limitations:

- Creusot only compiles **libraries and binaries** in the package, not `tests/`, `examples/`, or benches. Test code can be run with `cargo test`, but it is not in proof scope.
- In a multi-package workspace, omitting `-p` only processes default members; confirm which packages were actually proved.
- `verif/` holds generated Coma; `proof.json`/`why3session.xml` are proof artifacts associated per function; `target/creusot` is the build cache; `_creusot_erasure` stores definition metadata needed for cross-crate erasure checks.

## 5. Proof Loop and Artifacts

Recommended loop:

```sh
cargo creusot --only=coma
cargo creusot
# on failure (with a GUI):
cargo creusot verif/<...>.coma -i
# after debugging/editing, repeat, and finally run the full:
cargo creusot
```

- Before running only `--only=prove`, confirm Coma is fresh: after modifying Rust files, run full `cargo creusot` or `--only=coma` first.
- Before trusting a selective `--only=prove <PATTERN>` run, confirm the pattern actually matched files:
  ```sh
  cargo creusot --only=prove --dry-run-why3find <PATTERN>
  ```
  Patterns can be deceptive: in one real run `config` matched zero files and reported `No problems found.` with success, while `config::*` matched the module files. Never treat an empty run as verification.
- `.why3find/` is a generated proof cache used by why3find; deleting it forces fresh proof search. It is normal for a clean CI run to take longer than a cached local run.
- In the Why3 IDE opened by `-i`: the left goal tree shows proved/unproved; the right Task tab has hypotheses and goals, the source tab highlights goals in yellow and hypotheses in green; this is the fastest way to locate "which invariant is missing".
- `why3find.json`: the guide recommends **not modifying the configuration first**; if you really need to experiment, adjustable fields are `fast`, `time` (prover timeout in seconds), `depth` (search depth pruning), and `tactics` (parameterless Why3 transformations such as `compute_in_goal`, `inline_goal`; do not write tactics that require parameters). Prefer improving proofs by adding assertions/lemmas or splitting functions on the Rust side. In particular, a huge function with a huge conjunctive postcondition can make `split_vc` preprocessing explode; lowering `time` or raising timeouts does not fix that, factoring helper functions with narrower contracts does.
- `--replay` only reuses existing `proof.json` and does not prove new obligations; if proofs fail after changes, do not use `--replay` to mask "stale Coma / proofs not updated".

## 6. Editor Configuration

The VS Code configuration given by the guide (for other editors, use the corresponding rust-analyzer options) makes rust-analyzer check Pearlite with `cargo creusot --only=coma` on save, and supports navigation in logic code:

```json
{
  "rust-analyzer.check.overrideCommand": [
    "cargo",
    "creusot",
    "--only=coma",
    "--",
    "--message-format=json"
  ],
  "rust-analyzer.cargo.extraEnv": {
    "RUSTUP_TOOLCHAIN": "<nightly toolchain printed by cargo creusot version>",
    "RUSTFLAGS": "--cfg creusot --cfg feature=\"creusot\""
  }
}
```

- Do not copy `RUSTUP_TOOLCHAIN` from the documentation date; use the output of `cargo creusot version`. The dev guide example is `nightly-2026-12-06`; the `v0.16.0` CHANGELOG records `nightly-2026-10-26`.
- This only applies to rustup-managed toolchains, not Nix; enable it only in workspaces of Creusot projects, to avoid affecting ordinary Rust projects.
- If rust-analyzer still shows lots of macro errors, first confirm ordinary `cargo creusot --only=coma` succeeds, then check the editor environment variables.

## 7. Erasure Check

Background: the `Ghost`/`Snapshot`, `ghost!`, `snapshot!`, `proof_assert!`, and contract attributes added during verification are erased in ordinary compilation. To make a checkable link between "the verified function `f2`" and "the function `f` actually compiled and run", you can annotate `f2` with `#[erasure(f)]`.

```rust
#[erasure(f)]
#[requires(...)]
#[ensures(...)]
fn f2(x: A) -> B {
    // may contain Ghost/Snapshot/ghost!/proof_assert!; after erasure it should behave the same as f
}
```

- `#[erasure(f)]` is a **syntactic/structural check**: it erases ghost and proof constructs, replaces calls with the erasure of each callee, and compares the residual function bodies in A-normal form. It does not replace the proof itself.
- **Same crate**: `#[erasure(f)]` is checked directly.
- **Cross crate**: two compilations are needed so that the dependent side exports the relevant THIR information; metadata is stored in `_creusot_erasure`, and is preserved even if `target/creusot` is deleted and rebuilt. After adding/modifying erasure annotations or updating dependencies, recompile twice. Guide procedure:

  ```sh
  cargo creusot --only=coma
  rm -r target/creusot
  cargo creusot --erasure-check
  ```

  (On Windows, delete `target\creusot` accordingly; without a shell, use a file system tool to delete it.) The default level `warn` reports cross-crate check failures as warnings; `--erasure-check`/`=error` promotes these failures to errors, and `=no` disables them. Because right after a rebuild it may first report "missing bodies" and only later give the real check failure after compiling, the guide provides `--erasure-check` to treat such failures as errors.
- **`core`/`std`**: writing `#[erasure(f)]` for functions from them requires `-Zbuild-std` (e.g. `cargo creusot ... -- -Zbuild-std`) and installing `rust-src`: `rustup component add rust-src --toolchain <toolchain>`.
- **Private functions**: `#[erasure(private crate_name::path::to::f)]`.
- **Nested functions**: `#[erasure]` matches nested functions automatically; nested functions inside `f2` do not need separate annotations, but their names must match the corresponding functions in `f`.
- **Ghost functions**: functions such as `Ghost::split` and `Ghost::borrow` that can appear in ordinary code but are fully erasable are marked with `#[trusted] #[erasure(_)]`.
- **`#[trusted]`**: `#[trusted]` functions skip `#[erasure]` checks because they do not generate verification conditions in the first place; using it means the function is outside both proof and erasure guarantees.

## 8. Known Limitations

Known limitations from the guide's `v0.16.0` (the dev version has removed the `vec!` entry, see [Section 1](#1-determining-versions-and-differences)):

- **Some panics can still occur**: methods on `Vec` that increase capacity (`push`, `insert`, `extend`, etc.) panic on capacity overflow, and current `creusot-std` contracts do not rule this out. Usually memory runs out before capacity overflows, but a `Vec` of zero-sized elements (ZST) is an easily triggered blind spot. Do not claim to the user that all `Vec` operations are proved panic-free.
- **Architecture dependence**: Coma and proofs are generated for the selected target architecture; constants such as `usize::MAX` and layouts of `repr(Rust)` types depend on the architecture and optimizations, so proofs cannot be transferred unconditionally to other targets.
- **`vec!` limitation in `v0.16.0`**: the standard library's magical `vec!` initialization is not supported by this version; use `creusot_std::vec!` (or the same-named substitute obtained via `use creusot_std::prelude::*`). Its behavior is equivalent but may be slightly less efficient (initializing on the stack first, then moving to the heap). The dev guide no longer lists this limitation.
- **Default partial correctness**: ordinary functions do not require termination; when termination is needed use `#[check(terminates)]`, and mutual recursion/recursive traits/recursive associated types, etc., are currently unsupported (see the guide's Termination).
- **Verification scope**: only libraries/binaries; tests, examples, and benches are out of proof scope. The Creusot project introduction also notes that it is currently better suited to data structures and algorithm implementations, and less suited to systems that interact heavily with the outside world.
- **`dyn Trait` is largely unsupported**: Creusot 0.16 only allows `dyn` for a small whitelist (`Any`, `Error`, `Debug`, `Display`, `Write`). Business trait objects must be rewritten as generics (`R: Trait + ?Sized`) or kept behind a trusted boundary.
- **Float conversions are unsupported**: `IntToFloat` casts such as `i16 as f32` fail translation; isolate/trust the floating-point conversion layer and still verify the integer/bit decoding feeding it.
- **External crates/methods without specs**: a call to an external function with no contract is not automatically assumed safe; Creusot treats it as having an impossible precondition (`requires(false)` / contractless warning). Provide `extern_spec!` declarations or wrap the call in a verified helper/trusted boundary.

## 9. Upgrading and Troubleshooting

- **Switching stable ↔ dev**:
  - Non-Nix projects on the dev version (master branch, `X.Y.Z-dev`) usually need `.cargo/config.toml`'s `[patch.crates-io]` to point at local `creusot-std` (configure with `cargo creusot init` or `cargo creusot config --update`; Nix environments are handled by the wrapper).
  - When switching back to a release, remove the local patch and use the matching version from crates.io; `cargo creusot config [--update]` is used to check/undo dev configuration.
- **Toolchain/dependency mismatch**: first align with `cargo creusot init`. The guide's failure example: `creusot_std` loaded but items missing → add a `[patch.crates-io]` pointing at local `creusot-std` in `Cargo.toml` (dev version) or align versions (release).
- **Dangling proof warnings after renaming functions**: preview with `cargo creusot clean --dry-run`, delete with `cargo creusot clean --force`; if you want to migrate old proofs to a renamed function, first move `proof.json`/`why3session.xml` manually, then run proofs.
- **`cargo creusot` not found**: check `PATH`, and whether you are in the shell/Nix devShell where the toolchain is installed; on Windows see [Section 2](#2-installation-and-platforms).
- **Prover timeout or environment anomalies**: first run `cargo creusot version` to confirm provers are recognized; then `cargo creusot --dry-run-why3find` to see the actual invocation; return to [Proof troubleshooting](proof-debugging.md) and prefer changing proof scripts/annotations. Do not blindly reduce verification scope.

## 10. Reference Sources

- Creusot User Guide (dev, verified 2026-12-25; corresponds to `master`, commit `1037e9c62cc1de57d4c3d8011b4b1591f606b390` at verification): <https://guide.creusot.rs/>, especially Quick start, CLI, Erasure check, Known limitations, Termination.
- Creusot User Guide `v0.16.0`: <https://guide.creusot.rs/v0.16.0/quickstart.html>.
- Upstream repository `v0.16.0` (released 2026-12-02): <https://github.com/creusot-rs/creusot/releases/tag/v0.16.0>; the version differences in this skill come from the diff of `guide/src` between `v0.16.0` and `master`, and from `CHANGELOG.md`.
- `creusot_std` API documentation: <https://doc.creusot.rs/creusot_std/>.
- Official tutorial and verified solutions: <https://github.com/creusot-rs/tutorial> (`src/solutions/`).
- Why3 IDE documentation: <https://www.why3.org/doc/starting.html>.

## 11. Rust Ecosystem Integration Pitfalls

Experiences from verifying a `no_std` embedded-hal driver with bitflags, custom derives, and external traits:

### `dyn Trait` and public API compatibility

- Creusot rejects most `dyn Trait` types. A source-compatible workaround is to generalize public methods from `&dyn Trait` to:
  ```rust
  pub fn read_register<R: Register + ?Sized>(&mut self, reg: &R) -> Result<u8, Error>
  ```
  Existing `&dyn Trait` callers still compile, but the function item signature changes; call this out explicitly in the report.

### Derives, `DeepModel`, `Debug`, and `Hash`

- Under `cfg(creusot)`, core `PartialEq` specifications require `DeepModel`. Types deriving `PartialEq`/`Eq` need `#[derive(DeepModel)]` (or manual impls), otherwise proofs fail with `T: DeepModel is not satisfied`.
- Prefer the Creusot derive macros for `Clone`, `Default`, `PartialEq`/`Eq`, `PartialOrd`/`Ord` on your own types to avoid `__refines` proof failures, e.g. import from `creusot_std::std::{clone::Clone, cmp::{Eq, PartialEq}, default::Default}`.
- Do **not** blindly glob-import `creusot_std::prelude::*` in modules that also expand third-party macros or rely on standard derives: the Creusot derive macros shadow built-ins and can break macro-generated structs (especially `bitflags!`). Use selective imports of macros/logic items, or isolate generated code.
- Built-in `#[derive(Debug)]` / `#[derive(Hash)]` generate calls to contractless core formatting/hashing methods in Creusot mode. For non-essential formatting/hash traits, manual implementations marked `#[trusted]` (listed in the trust boundary) are usually cleaner than weakening business proofs.
- `DeepModel` derive can generate public helper types with no docs; combine with `#![cfg_attr(creusot, allow(missing_docs, dead_code))]` rather than disabling `missing_docs` for normal builds.

### Private fields and contracts of public functions

- A `pub fn` contract that directly mentions a **private struct field** can be lowered to invalid Coma such as `packet.ERROR_UNBOUND_field` (syntax error). Expose private fields to specs through `#[logic]` accessors:
  ```rust
  #[logic]
  pub(crate) fn packet_temperature_is_16_bit(p: FifoPacket) -> bool {
      p.temperature_is_16_bit
  }
  ```
  and use that accessor in `#[ensures]` / `#[invariant]` / `parse_spec` predicates.

### Logic function visibility and erasure in ordinary builds

- `#[logic]` items are deleted in ordinary (non-Creusot) builds. Do not write a normal `use crate::logic_helper;` outside spec/logic code; it fails when Creusot is not active. Use qualified paths inside specs/logic functions, or gate imports with `#[cfg(creusot)]`.
- For internal `pub(crate)` logic helpers, prefer `#[logic(open(crate))]`; plain `#[logic(open)]` on a `pub(crate)` function that calls another crate-private helper can trigger `Cannot make ... transparent ... less-visible item`.
- `#[constant(eval)]` is often needed on constants referenced in specs (e.g. bit masks, `BitRange` field constants); remember that a nested module (such as a `fields` module) needs its own import of the `constant` attribute.
- `#[bitwise_proof]` plus explicit bit predicates (`nth_bit` / `bit_is_set` / low-mask logic) makes `u8` mask/extract/insert proofs much more tractable. Apply it locally; adding it to a large parsing function can make proofs harder.

### Third-party macros and vendoring

- Macros like `bitflags!` expand a large amount of implementation code into the user crate; Creusot will translate/prove it unless trusted. This can create hundreds of Coma files, trigger `mir_for_ctfe` ICEs on associated constants, fail `DeepModel`/`IteratorSpec` bounds, and hit contractless `Debug`/`Hash` calls.
- When possible, keep third-party generated implementations in a dedicated `#[trusted] mod generated { ... }` re-exported from the parent, and never put your own business logic in that trusted module. Document the assumption.
- If the macro cannot be contained this way, vendor the exact crate version with minimal `cfg(creusot)` patches and record the diff/upgrade cost; verify ordinary builds still use the same public API and behavior.

### External traits and contractless `Result` adapters

- Declare opaque hardware/dependency traits with `extern_spec!` to avoid `requires(false)` contractless calls, e.g.:
  ```rust
  extern_spec! {
      mod embedded_hal {
          mod spi {
              trait SpiBus<Word: Copy + 'static> {
                  fn read(&mut self, words: &mut [Word]) -> Result<(), Self::Error>;
                  fn write(&mut self, words: &[Word]) -> Result<(), Self::Error>;
                  fn flush(&mut self) -> Result<(), Self::Error>;
              }
          }
      }
  }
  ```
  These declarations only establish that calls are panic-free/opaque; they do **not** prove device behavior, timing, or register contents—report them as external assumptions.
- Common methods such as `Result::map_err` may also be contractless in Creusot. For proofable driver control flow, replace them with small generic match helpers (e.g. `fn spi_result<T, E>(out: Result<T, E>) -> Result<T, Error>`) or give explicit extern specs.
- When a verified helper reads a field that an external `&mut self` call could mutate, add explicit postconditions/frame contracts (e.g. `ensures((^self).bank == self.bank)`) rather than assuming the call preserved unrelated fields.
