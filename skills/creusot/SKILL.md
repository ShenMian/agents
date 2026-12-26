---
name: creusot
description: 'Use when writing, reviewing, or debugging statically verifiable contracts and proofs in Rust with Creusot: deductive verification, formal verification, contract programming, #[requires]/#[ensures]/#[invariant], loop invariants, Pearlite, logic functions, snapshot/ghost code, type invariants, DeepModel, proof_assert, cargo creusot, why3find, Why3, proof failures or timeouts, and converting existing Rust algorithms, data structures, or unsafe pointer code into Creusot-verifiable versions. Use whenever the user mentions Creusot, creusot_std, Pearlite, cargo creusot, why3find, or Why3, or asks to formally verify Rust code with contracts. Not for ordinary Rust unit testing, Kani, Prusti, Verus, or Miri.'
---

# Creusot Contract Programming and Formal Verification

Creusot is a deductive verifier for Rust: Rust code with contracts is first compiled to Coma, and then Why3/Why3find sends the verification conditions to SMT solvers. A successful proof means: **for all** inputs satisfying the preconditions, if the function returns, the result satisfies the postconditions. It proves the specification, not "the tests pass", and by default guarantees only partial correctness.

The goal is Creusot code with **faithful specifications, no vacuity, and reproducible proofs**. Do not weaken specifications to turn goals green, silently widen the trust boundary, or describe code whose proofs have not been run as "verified".

Official resources (checked 2026-12-25):

- Guide (dev version): <https://guide.creusot.rs/> (current latest stable version is `v0.16.0`: <https://guide.creusot.rs/v0.16.0/quickstart.html>)
- API: <https://doc.creusot.rs/creusot_std/>
- Verified tutorial repository: <https://github.com/creusot-rs/tutorial>

## Core principles

1. **Fix the specification before writing the proof.** First ask "what must the function guarantee for all valid inputs", then "which invariants and lemmas make that visible to the solver". When a proof fails, strengthen the argument first rather than weakening `ensures`.
2. **Distinguish code correctness from specification correctness.** Vacuous preconditions (such as `requires(false)`), trivially true postconditions (such as `ensures(true)`), and overly strong preconditions all make proofs pass easily without proving the property the user wants.
3. **Report only what the tool actually checked.** Without running `cargo creusot` and seeing success, say only "annotations written, not yet verified". `cargo creusot --only=coma` only compiles/type-checks and emits Coma; it does not mean the proof passed.
4. **Record the trust boundary explicitly.** `#[trusted]`, `proof_assert!` marked `#[trusted]`, and unproven `assume`-style axioms move obligations outside the proof. Before using them, confirm this is acceptable to the user, and list them in the final report.
5. **Versions matter.** The root of `guide.creusot.rs` shows the dev version; stable `v0.16.0` may differ in `vec!`, trait contracts, CLI flags, and toolchain. Run `cargo creusot version` first, and do not copy dev-only features into older versions.
6. **Partial correctness is the default.** A non-terminating function can still satisfy "if it returns, the postcondition holds". When total correctness is needed, explicitly use `#[check(terminates)]` and prove `#[variant]`.

## Workflow

### 0. Preflight: environment and version

Check the tools and project state first:

```sh
cargo creusot version
cargo creusot --help
```

- Note the Creusot version and toolchain. For differences between `0.16.0` and dev/master, see [Tooling and versions](references/tooling-and-versions.md).
- New project: `cargo creusot new <name>`; existing project: run `cargo creusot init` in the project directory. `init` modifies `Cargo.toml` and may add `why3find.json` and `.cargo/config.toml`; run it only when the user wants to adopt Creusot.
- If `cargo creusot` is missing: do not claim anything was proved, and do not unilaterally swap in a different tool such as Kani or Verus. Official installation docs only cover Linux, macOS, and Nix; native Windows usually needs WSL, a Linux container, or a remote environment. You can still write contracts and implementations, but mark the result as "Creusot not run; proof status unknown". Installing the full toolchain (`opam`, Why3, SMT provers) requires the user's consent first. For Linux/headless installation pitfalls (missing `unzip`/`rsync`, skipping `why3-ide`/GTK with `opam --cli=2.1 var --global in-creusot-ci=true`, pinned Why3 fallback mirror, CI caching), see [Tooling and versions](references/tooling-and-versions.md#2-installation-and-platforms).
- `no_std`/embedded/Windows projects: do not pull `creusot-std`'s default `std` feature. Use `creusot-std = { version = "0.16.0", default-features = false }`; ordinary builds erase contracts and must still build/test/clippy without any verifier installed. Add `unexpected_cfgs` check-cfg for `creusot` when using `#[cfg(creusot)]`.
- **Existing mixed codebases**: Creusot compiles and translates the whole package, including functions without contracts (they still receive panic, indexing, overflow, and contractless-external-call VCs). Unsupported constructs anywhere in the crate—serde/thiserror derives, `Debug`/`Hash` derives, `IntToFloat` casts, or iterator adapters lacking `IteratorSpec`—break the Creusot build. Gate genuinely unverified modules/functions/imports and their re-exports with `#[cfg(not(creusot))]`, keep ordinary builds complete and unchanged, and use `cfg_attr(not(creusot), derive(...))` plus matching helper attributes (`serde(...)`, `error(...)`) for third-party derives. See [Tooling and versions §12](references/tooling-and-versions.md#12-mixed-crate-compilation-and-cfgcreusot-isolation).
- **Floating-point `PartialEq` types**: `f32`/`f64` have no faithful `DeepModel` (NaN and signed zero make logical equality incompatible with Rust `==`). For float-containing structs, omit `PartialEq` under `cfg(creusot)` and compare fields with an explicit helper in internal code; never invent a fake `DeepModel`. See [Tooling and versions §11](references/tooling-and-versions.md#derives-deepmodel-debug-and-hash).
- **Iterator support is incomplete**: adapters such as `skip_while`, `flat_map`, `flatten`, and some composed forms lack `IteratorSpec` and fail Rust type-checking even in unverified code. Rewrite verified hot loops to index `while` loops, or gate unverified code; see [Tooling and versions §13](references/tooling-and-versions.md#13-standard-iterator-support-and-iteratorspec).
- **Recursive logic functions can poison a whole function's proof context**: recursion over symbolic-length `Seq` in contracts/loop invariants can make every goal in that function time out, even unrelated ones. Prefer non-recursive bounded lookup/unrolling, ghost sequence witnesses, or a separate validation helper with a narrow contract; see [Proof debugging §3.8](references/proof-debugging.md#38-recursive-logic-or-quantifier-heavy-context-causes-global-timeouts).

### 1. Distill the specification

Before changing code, pin down the following in a few sentences; infer directly when existing code or tests make it unambiguous, and state the assumptions at the end:

- **Preconditions `requires`**: what inputs must satisfy (lengths, index ranges, ordering, nonzero divisors, bounds that prevent overflow, well-formedness of data structures). Write only what the function actually needs.
- **Postconditions `ensures`**: how return values relate to inputs; return values on error paths; the final state of mutable borrows, frame conditions (what stays unchanged), lengths, and permutation relations.
- **Runtime-failure policy**: plain integer arithmetic generates overflow obligations; array/slice indexing generates bounds obligations; division generates nonzero-divisor obligations. Choose either "prove it cannot happen" or "explicitly use wrapping/saturating/checked semantics and write that into the specification". Do not merely weaken `ensures` while keeping a plain `+` that can overflow. When "exact results for all inputs" conflicts with "wrapping allowed" (for example, triangular numbers over the full `u64` range cannot all fit exactly in `u64`), make the trade-off explicit to the user: exact results plus an input bound, or a wrapping/modular specification; do not quietly pick one for them.
- **Termination**: does the user actually need total correctness? If so, use `#[check(terminates)]` and `#[variant]`; otherwise do not claim termination.
- **Vacuity check**: is the specification satisfiable? Are any behaviors left unconstrained (for example, only saying the result is nonnegative without saying what it equals)?

### 2. Choose the modeling approach

| Scenario | Preferred modeling | Key points |
| --- | --- | --- |
| Pure functions, integer relations | `requires` / `ensures`, `@` converts to `Int` | Machine-integer overflow is proved separately on the code side |
| Slice, `Vec` contents | `v@` produces `Seq<T>` | Use `Int` for logical indices; mind binder types in quantifiers |
| Mutable borrows | `*x` and `^x`, `v@` and `(^v)@` | `*x` is the value on entry, `^x` the final value |
| Need to remember old state | `snapshot!` | Snapshots have no runtime cost and do not take ownership |
| Loops | `#[invariant]` | Holds on entry, preserved by each iteration, strong enough on exit to imply the postcondition |
| `for` loops | special `produced` variable | Sequence of elements produced so far; the loop variable itself is usually not in scope |
| Reusable predicates | `#[logic(open)]` | Required to use a function's body across modules; recursion needs `#[variant]` or structural recursion |
| Generic comparison, sorting | `DeepModel` + `OrdLogic` | Compare via `deep_model()`, not `<=` directly on generic values |
| Data-structure well-formedness | `impl Invariant` | Checked automatically at function boundaries; logic functions do not get type invariants automatically |
| Proof-only state | `ghost!` / `Ghost<T>` | Ghost containers use `Seq`, `FMap`, `FSet`, and `_ghost` methods |
| `unsafe` raw pointers | `Perm` + ghost permissions | Do not bypass with `#[trusted]`; put ownership/aliasing conditions into the type invariant |

Common templates:

```rust
use creusot_std::prelude::*;

#[requires(x@ < i64::MAX@)]
#[ensures(result@ == x@ + 1)]
pub fn add_one(x: i64) -> i64 {
    x + 1
}
```

```rust
#[requires(*counter < u32::MAX)]
#[ensures(result == *counter)]
#[ensures((^counter)@ == (*counter)@ + 1)]
pub fn next_u32(counter: &mut u32) -> u32 {
    let n = *counter;
    *counter += 1;
    n
}
```

```rust
#[requires(n@ * (n@ + 1) / 2 <= u32::MAX@)]
#[ensures(result@ == n@ * (n@ + 1) / 2)]
pub fn sum_first_n(n: u32) -> u32 {
    let mut sum = 0;
    let mut i = 0;
    #[invariant(sum@ == i@ * (i@ + 1) / 2)]
    #[invariant(i@ <= n@)]
    while i < n {
        i += 1;
        sum += i;
    }
    sum
}
```

The two invariants of `sum_first_n` each have a job: `i@ <= n@` proves `i += 1` does not overflow and yields `i == n` on exit; the algebraic invariant ties `sum` to `i` and is used to prove `sum += i` does not overflow and to derive the postcondition. For more complete patterns verified upstream, see [Verified patterns](references/patterns.md).

For language details (Pearlite quantifiers, logic functions, lemmas/laws, `View`/`DeepModel`, snapshots, ghost code, type invariants, trait contracts), read [Language and contracts](references/language-and-contracts.md) as needed.

### 3. Run the proof loop

First use compile-only mode to rule out syntax and type errors, then run the proofs:

```sh
cargo creusot --only=coma       # compile to Coma only, check annotation types; does not prove
cargo creusot                   # compile and prove (all targets)
cargo creusot <COMAPATH>        # prove only the given Coma file, path found under verif/
cargo creusot <COMAPATH> -i     # open the Why3 IDE when a proof fails
```

- Coma files live under `verif/`; guide examples have paths like `verif/creusot_tutorial_rlib/creusot_tutorial/sum_up_to.coma`. Patterns such as `name`, `name::*`, and `m/*/f` also work; using the actual generated path is safest.
- **Never trust a selective run without checking what matched:** a pattern such as `cargo creusot --only=prove config` may match zero files and still print `No problems found.` with exit code 0. Always confirm with `cargo creusot --only=prove --dry-run-why3find <PATTERN>` (non-empty command) or use the full `cargo creusot` run before claiming success.
- `-i` only helps when an interactive GUI is available; in headless environments, locate the failing goal from its context, and add `proof_assert!` to isolate facts when needed. `--ide-always` forces the IDE open; `--replay` only reuses/checks existing proofs without searching again.
- **Headless goal diagnosis**: pass `--why3session` to emit per-function `why3session.xml` and read goal names/labels (`expl="loop invariant #N"`, `expl="solve ensures #0"`, `status="valid|unknown|timeout"`) instead of guessing from the file-level failure. Use `-j 2` or `-j 4` for CI/reproducible runs; the default parallel prover fan-out (`-j 24` locally) can cause spurious timeouts from CPU contention.
- For multi-package workspaces use `-p <PACKAGE>`; Creusot only compiles libraries and binaries, and does not verify `tests/`, `examples/`, or benches.
- Large multi-branch functions with big conjunctive postconditions can make `why3find`/`split_vc` preprocessing explode before any prover timeout helps. Factor private helper functions with narrow contracts (for example `parse_high_resolution` / `parse_standard`) and keep the public function as a small validator/dispatcher rather than tuning timeouts. A small wrapper that calls an algorithm helper and then a separate validated postcondition checker can also keep heavy aggregate invariants out of the main loop context.
- Avoid recursive `#[logic(open)]` aggregate functions or huge quantifier packs in the invariants of a large function; they can make all sibling goals time out. Prefer bounded non-recursive expansions (e.g. groups have at most four options), `Ghost<Seq<i64>>` prefix witnesses, and isolated checker helpers. See [Proof debugging §3.8](references/proof-debugging.md#38-recursive-logic-or-quantifier-heavy-context-causes-global-timeouts).
- Casts in `proof_assert!` and contracts are a frequent compilation trap: avoid `((x as usize) * 2)@`-style expressions; introduce a typed local, assert its `@` equality, cast to the next type, assert again. Saturating/checked operations and `i64::abs` have specific preconditions/specs (e.g. `abs` requires `x != i64::MIN`).
- `why3find.json` is project configuration and should be tracked; ignore generated `verif/`, `.why3find/`, and proof artifacts. `--only=prove` never regenerates Coma, so it may prove stale code after edits.

Classify failing goals when debugging:

| Failing goal | Suspect first | Preferred fix |
| --- | --- | --- |
| `f requires` at a call site | Caller lacks a fact required by the callee | Strengthen the caller's `requires` / loop invariants / `proof_assert!` |
| `loop invariant` | Not established on entry, not preserved by the loop body, or missing bounds/equalities | Add equalities, bounds, and frame conditions that hold both on entry and after each iteration |
| `ensures` | Invariants too weak; old value not saved; wrong use of `^`; helper predicate opaque | Strengthen invariants, `snapshot!` before the loop, annotate with `#[logic(open)]`, or add lemmas |
| `integer overflow` | Specification gives no upper/lower bound on the arithmetic result | Strengthen preconditions or invariants; or switch to wrapping/wider types and update the specification accordingly |
| Index, division goals | Missing bounds or nonzero conditions | Write bounds into `requires` / invariants; check for off-by-one errors |
| `assertion` (from `proof_assert!`) | The intermediate fact is not implied by the context | Split into smaller assertions, add a lemma or intermediate equality |
| `variant decreases` | The termination measure does not strictly decrease or is not well-founded | Adjust `#[variant]`; pair it with `#[check(terminates)]` when total correctness is needed |
| Type-invariant goal | The invariant is not re-established at construction/return/end of a mutable borrow | Prove `inv(...)` at the boundary; if necessary, break it temporarily inside the function and restore it before returning |

Debugging principles:

1. **First distinguish "bug in the code/specification" from "the solver lacks a fact".** If a counterexample shows the implementation does not meet the specification, fix the implementation or confirm the specification with the user; do not quietly weaken the specification to make the proof pass.
2. **Prefer adding intermediate facts over editing `why3find.json`.** The guide advises against first changing timeout/depth settings; make proofs more robust by adding assertions, helper invariants, and lemmas. Rewriting division as multiplication equalities, splitting conjunctions, and writing intermediate equalities explicitly is often more effective than tuning timeouts.
3. **Helper predicates must be visible.** Logic predicates used across modules are opaque by default; they need `#[logic(open)]`. Lemmas that rely only on `ensures` can stay opaque by default.
4. **One invariant, one concept**: write bounds, state equalities, frame conditions, and quantified properties as separate items; they are easier to maintain, and easier for the Why3 IDE to show which one failed.

For a fuller symptom table, solver techniques, and soundness pitfalls, see [Proof debugging](references/proof-debugging.md).

### 4. Wrap-up and audit

- Base the final result on a full `cargo creusot` run (with `-p` if needed), not just `--only=coma` or a single file. If there are too many targets, at least confirm every modified target was proved, and state whether any targets were not run.
- Run tests as a supplement: `cargo test` (if present). Keep ordinary `cargo build` working: the v0.16.0 guide notes that a function with `#[invariant]` but no `requires`/`ensures` may hit `E0658` on stable Rust because of expression attributes; add a real contract, or at least `#[ensures(true)]`. For `no_std`/cross-platform projects also run the relevant `cargo check --lib --target <bare-metal>` and a Windows target check (for example `cargo check --all-targets --target x86_64-pc-windows-gnu`); all ordinary builds must work without Creusot installed.
- Audit every `#[trusted]`, every `proof_assert!` marked `#[trusted]`, `#[opaque]`/`dead`, and special trait-contract handling; keep only what is genuinely necessary and was explained to the user. Clearly report external hardware/trait assumptions, vendored/third-party trusted modules, and any public API changes made for verifier compatibility (for example replacing `&dyn Trait` with `R: Trait + ?Sized`).
- If maintaining an "original implementation + verified copy", or the user requires the proof and compiled code to agree, use `#[erasure(f)]` and run `cargo creusot --erasure-check`; for extra steps across crates/`std` see [Tooling and versions](references/tooling-and-versions.md). When contracts live in the single implementation (no separate copy), native macro erasure is normally sufficient; do not add meaningless `#[erasure]` wrappers.
- State the proof scope explicitly: partial correctness by default; `Vec` growth (`push`, `insert`, `extend`, etc.) can panic on capacity overflow, a known blind spot in `creusot-std`; proofs depend on the target architecture (`usize::MAX`, `repr(Rust)` layout, etc.); external trait methods declared only with `extern_spec!` do not prove hardware behavior.
- Distinguish **structural/safety contracts** from full functional or numerical correctness. Report weaker specifications explicitly (for example "index safety and result bound" instead of full graph reachability equivalence, or "panic-free" instead of exact serialized output). Floating-point recognition accuracy, heuristic scoring, `f32` optimality, and external parsers need separate reporting as unverified assumptions; do not let structural proofs imply visual correctness.
- `#[ensures(true)]` used only to make loop attributes compile on stable builds is an escape hatch, not a proof of behavior; prefer a real contract, and explicitly mark such functions as only checked for panic-freedom/loop safety.
- Public fields can bypass constructor invariants: if a struct invariant is established only in `new`/constructors but fields are public, state that it is a caller/constructor invariant rather than a global type invariant (or enforce it through `Invariant`).
- If proofs were not actually run, the final reply must mark the result "unverified" and explain the missing tool or blocker.

Keep the final report concise and include at least:

```markdown
## Result
- Verified: <functions/files> (`cargo creusot`, Creusot version)
- Unverified/not run: <targets> (reason)

## Specification highlights
- Preconditions: ...
- Postconditions: ... (including overflow, old/final values, frame conditions)
- Termination: partial correctness / proved with `#[check(terminates)]`

## Trust boundary and risks
- `#[trusted]` / axioms / unproven assumptions: ...
- Remaining risks such as platform, Vec capacity panics, architecture dependence: ...
```

## Reference files

- [Language and contracts](references/language-and-contracts.md): Pearlite syntax, `requires`/`ensures`, `*`/`^`, logic functions and lemmas/laws, `View`/`DeepModel`, snapshots, ghost code, type invariants, trait contracts. Read when writing specifications or annotations.
- [Proof debugging](references/proof-debugging.md): verification condition categories, common failure symptoms (including `IteratorSpec`, macro derive failures, recursive-logic timeouts), solver-friendly rewrites, anti-patterns, and soundness checks. Read when a proof fails or times out.
- [Tooling and versions](references/tooling-and-versions.md): installation and platforms, CLI, proof artifacts, editor setup, `#[erasure]`, known limitations, mixed-crate `cfg(creusot)` isolation, iterator support, ghost sequences, CI workflow, and differences between v0.16.0 and dev. Read when setting up a project, integrating into existing crates, upgrading, or checking version-specific behavior.
- [Verified patterns](references/patterns.md): complete code patterns from the official guide and verified tutorial (loops, sorting, type invariants, ghost permissions, specification vocabulary), plus integration patterns for parser helper splitting, private-field logic accessors, `extern_spec!` hardware/std traits, bitfields, ghost prefix witnesses, helper validators, mixed-crate cfg isolation, and trusted third-party macro code. Read when you need a starting point you can adapt directly.
