---
name: rust-api-guidelines
description: 'Use when designing, reviewing, auditing, or refactoring the public API of a Rust crate or library against the Rust API Guidelines (rust-lang.github.io/api-guidelines): naming and casing, as_/to_/into_ conversions, getter and iterator conventions, common trait implementations (Debug, Clone, PartialEq, Default, Send, Sync), From/TryFrom vs Into, Serde, error types, macros, rustdoc examples, Cargo metadata and features, predictability, generic flexibility, object safety, newtypes, bitflags, builders, validation, destructors, sealed traits, private fields, semver/future-proofing, stability, and licensing. Also use when the user asks for a Rust API review, public API audit, idiomatic crate interface design, a guideline ID such as C-GOOD-ERR or C-COMMON-TRAITS, or feedback on docs.rs/rustdoc output. Not for general Rust compilation errors, runtime debugging, or formal verification.'
---

# Rust API Guidelines: Design and Review

The [Rust API Guidelines](https://rust-lang.github.io/api-guidelines/) are the Rust library team's recommendations for designing and presenting public Rust APIs. They are **guidelines, not mandates**: some are firm ecosystem conventions, some are trade-offs, and some are deliberately vague. Crates that follow them compose better with the ecosystem.

Each guideline has a stable ID (`C-CASE`, `C-GOOD-ERR`, ...) from the official [checklist](https://rust-lang.github.io/api-guidelines/checklist.html). This skill turns those guidelines into a review and design workflow; cite IDs in findings and decisions so users can look up the rationale.

**Scope:** the public API — items reachable from outside the crate, their trait impls, macros, feature flags, documentation, and public dependencies. Not internal style unless it leaks through the public API.

Sources checked 2026-12-26:

- Book: <https://rust-lang.github.io/api-guidelines/>
- Checklist: <https://rust-lang.github.io/api-guidelines/checklist.html>
- Source repository (dual-licensed MIT OR Apache-2.0): <https://github.com/rust-lang/api-guidelines>

## Core principles

1. **Optimize for the caller, not the implementation.** Every finding should answer "what goes wrong for a downstream user?" A recommendation without a caller-visible consequence is taste, not a guideline.
2. **Cite the ID and explain the impact.** Write `C-GOOD-ERR` plus the concrete cost (e.g., "errors cannot be used with `?`, `Error::source`, or `anyhow`"). IDs make the review verifiable and teach the rationale.
3. **Distinguish firm conventions from trade-offs.** Use `Fix` for clear checklist misses with low regret, `Consider` for guidelines that involve real trade-offs (generics vs. trait objects, consuming vs. non-consuming builders, sealing), and `Question` when the owner's intent is needed. Do not present every guideline as mandatory.
4. **Consistency with `std` and the ecosystem breaks ties.** Prefer the standard library's names, traits, and patterns over private conventions; consistency across a crate matters as much as per-item cleverness.
5. **Treat the public API as a semver commitment.** Public fields, trait bounds on structs, unsealed traits, and exported macros are hard to change later. Flag breaking implications before refactoring.
6. **Do not over-apply.** Many guidelines state their own exceptions. Check whether an exception applies before proposing a change (see "Common traps and exceptions" below).
7. **Report only what was verified.** Separate "read the code" from "ran `cargo check` / `cargo test --doc` / `cargo doc`". A guidelines review is not proof of correctness, and an unrun command is not a verification result.

## Workflow

### 1. Classify the request

| Request | Mode | Primary output |
| --- | --- | --- |
| Design a new crate, type, trait, or function | Design | Rust API sketch + decisions with IDs |
| Review / audit an existing public API | Audit | Prioritized findings table + fixes |
| Rename, add trait impls, refactor | Refactor | Minimal diff + breaking-change list |
| Improve rustdoc, Cargo metadata, macros | Docs | Checklist of missing pieces + edits |

For an **Audit**, do not edit code unless asked; propose changes. For a **Refactor**, identify breaking changes before editing and confirm if the user's intent is ambiguous. For a **Design**, agree on semantics and constraints first; the API sketch comes before implementation.

### 2. Inventory the public surface

Guidelines interact (getters with conversions, constructors with `Default`, docs with traits), so inspect the whole public surface before judging items.

- Read `Cargo.toml`: `[package]` metadata, `[features]`, public dependencies (crates whose types appear in public signatures or impls), edition/MSRV.
- Enumerate public items. Remember that `pub use` re-exports are public API too, and `pub` items in private modules are not public unless re-exported.
- Note the crate-level docs in `src/lib.rs`, exported macros, and manual trait impls.

```sh
cargo doc --no-deps            # renders the public surface; also catches intra-doc link errors
cargo public-api --simplified  # if cargo-public-api is installed
rg -n '^\s*pub\s+(struct|enum|trait|fn|mod|const|static|type|use)\b' src
rg -n '#\[macro_export\]|macro_rules!' src
rg -n 'impl\b[^{]*\bfor\b' src
```

If `cargo public-api` is unavailable, use `cargo doc` or the searches. State the scope covered (files/modules or "whole crate") and anything excluded (tests, examples, benches, generated code).

### 3. High-signal pass

These checks catch most real-world guideline violations. Confirm each by reading the affected code and cite IDs.

| Check | IDs | What good looks like |
| --- | --- | --- |
| Public types implement `Debug`; its output is never empty | `C-DEBUG`, `C-DEBUG-NONEMPTY` | Derive or implement `Debug`; empty values render as `""`/`[]`, not an empty string |
| Applicable common traits implemented eagerly | `C-COMMON-TRAITS` | Consider `Copy`, `Clone`, `Eq`, `PartialEq`, `Ord`, `PartialOrd`, `Hash`, `Display`, `Default`; an empty `new()` should coexist with a consistent `Default` |
| Errors are real types, never `()` | `C-GOOD-ERR` | Implements `Error + Display + Debug + Send + Sync`; lowercase `Display` without trailing punctuation; no `description()`; `source()` where useful |
| Conversions use standard traits and prefixes | `C-CONV`, `C-CONV-TRAITS`, `C-CONV-SPECIFIC` | `From`/`TryFrom`/`AsRef`/`AsMut`; never manual `Into`/`TryInto`; `as_` free borrowed→borrowed, `to_` costly or owned output, `into_` owned→owned; put conversions on the more specific type |
| Getters drop `get_` | `C-GETTER` | `name()`, `name_mut()`; `get`/`get_mut` for fallible lookups; `_unchecked` variants when validation cost matters; `get_` only when there is one obvious thing to get |
| Collections follow iterator naming | `C-ITER`, `C-ITER-TY` | `iter`/`iter_mut`/`into_iter` returning `Iter`/`IterMut`/`IntoIter` (or domain names like `chars`, `bytes` for non-trivial collections) |
| Constructors are inherent static methods | `C-CTOR` | `new()` for the primary constructor; domain names (`open`, `connect`, `bind`) where clearer; `from_*` for unsafe, extra-argument, or ambiguous conversions |
| Clear receiver means method; no out-parameters | `C-METHOD`, `C-NO-OUT` | `foo(&self, ...)` over `foo(foo: &Foo, ...)`; return tuples/structs instead of `&mut` outputs (except reused buffers like `Read::read`) |
| Only smart pointers use `Deref`/`DerefMut`; smart pointers add no inherent methods | `C-DEREF`, `C-SMART-PTR` | No `Deref` for newtypes/inheritance; `Box`/`Rc`/`Arc`/`Cow`-style wrappers expose no confusing inherent methods |
| No surprising operator overloads | `C-OVERLOAD` | `Mul` behaves like multiplication; arithmetic traits respect expected algebraic properties |
| Ownership and generics are caller-friendly | `C-CALLER-CONTROL`, `C-GENERIC`, `C-INTERMEDIATE` | Take ownership only when needed, borrow otherwise; accept `I: IntoIterator` rather than `&Vec<T>` when only iterating; expose useful intermediate results (indices, prior values, partial progress) |
| Trait object suitability is deliberate | `C-OBJECT` | Traits intended as `dyn Trait` are object-safe; generic methods exclude themselves with `where Self: Sized` or the trait documents why it is not a trait object |
| Arguments carry meaning in types | `C-CUSTOM-TYPE`, `C-NEWTYPE`, `C-BITFLAG`, `C-BUILDER` | Custom enums/newtypes instead of `bool`/`Option` soup; bitflags for flag sets; builders for complex construction (non-consuming preferred; consuming builders take/return `self` in every method) |
| Validation and teardown are safe and explicit | `C-VALIDATE`, `C-DTOR-FAIL`, `C-DTOR-BLOCK` | Static enforcement first, then runtime checks; `_unchecked`/`raw` opt-outs documented; `Drop` never fails or blocks; provide `close()`/teardown returning `Result` |
| Types are future-proof | `C-STRUCT-PRIVATE`, `C-SEALED`, `C-NEWTYPE-HIDE`, `C-STRUCT-BOUNDS` | Private fields unless passive C-style data; seal traits not meant for downstream impls; newtypes hide iterator/complex representations; no duplicated derivable bounds on generic structs |
| Documentation is complete and example-driven | `C-CRATE-DOC`, `C-EXAMPLE`, `C-QUESTION-MARK`, `C-FAILURE`, `C-LINK`, `C-HIDDEN` | Crate-level overview + example; each public item has an example or links to one; examples use `?` (never `unwrap`/`try!`); `# Errors`, `# Panics`, `# Safety` sections; intra-doc links; hide implementation-only impls with `#[doc(hidden)]` |
| Cargo metadata and features are publishable | `C-METADATA`, `C-FEATURE`, `C-SERDE`, `C-RELNOTES` | `authors`, `description`, `license`, `repository`, `keywords`, `categories`; meaningful, additive feature names (`std`, `serde`, not `use-std`/`with-serde`); release notes document breaking changes |
| Dependencies and licensing are ecosystem-compatible | `C-STABLE`, `C-PERMISSIVE` | A 1.0+ crate exposes only stable public dependencies; permissive license such as `MIT OR Apache-2.0`, with compatible dependencies |
| Macros are well-behaved | `C-EVOCATIVE`, `C-MACRO-ATTR`, `C-ANYWHERE`, `C-MACRO-VIS`, `C-MACRO-TY` | Input syntax mirrors output; per-item attributes supported; works at module and function scope; `pub` respected; `$t:ty` accepts primitives, relative/absolute/upward paths, generics |
| Interop traits where relevant | `C-COLLECT`, `C-SERDE`, `C-SEND-SYNC`, `C-NUM-FMT`, `C-RW-VALUE` | Custom collections implement `FromIterator`/`Extend`; data structures can derive Serialize/Deserialize behind a `serde` feature; types are `Send`/`Sync` where possible; binary numeric types implement `Hex`/`Octal`/`Binary`; generic `Read`/`Write` parameters taken by value |

### 4. Load the relevant reference chapters

| Family | Reference | Covers |
| --- | --- | --- |
| Naming | [naming.md](references/naming.md) | casing, `as_`/`to_`/`into_`, getters, iterators, feature names, word order |
| Interoperability | [interoperability.md](references/interoperability.md) | common traits, conversions, `FromIterator`/`Extend`, Serde, `Send`/`Sync`, errors, number formatting, `Read`/`Write` by value |
| Macros | [macros.md](references/macros.md) | evocative input, attributes, item scope, visibility, type fragments |
| Documentation | [documentation.md](references/documentation.md) | crate docs, examples, `?`, Errors/Panics/Safety, links, metadata, release notes, hidden impls |
| Predictability | [predictability.md](references/predictability.md) | smart pointers, conversion placement, methods, out-params, operators, `Deref`, constructors |
| Flexibility | [flexibility.md](references/flexibility.md) | intermediate results, caller-controlled ownership, generics vs. `dyn`, object safety |
| Type safety | [type-safety.md](references/type-safety.md) | newtypes, custom argument types, `bitflags`, builders |
| Dependability | [dependability.md](references/dependability.md) | argument validation, destructors that fail or block |
| Debuggability | [debuggability.md](references/debuggability.md) | `Debug` on every public type, non-empty representation |
| Future proofing | [future-proofing.md](references/future-proofing.md) | sealed traits, private fields, hiding representations, derived bounds |
| Necessities | [necessities.md](references/necessities.md) | stable public dependencies, permissive licensing |
| Checklist | [checklist.md](references/checklist.md) | all 54 guidelines as checkboxes, linked to details |

For a full audit, read [checklist.md](references/checklist.md) first, then load chapters for items that need nuance. For a focused task, load only the relevant families.

### 5. Produce actionable output

For an **audit**, use this report shape:

```markdown
## API review: <crate> <version>

**Scope:** <modules/files/items reviewed; what was excluded>
**Verification:** <commands actually run with results, or "not run">
**Guideline families checked:** <list>

### Fix
| ID | Location | Finding | Caller impact | Suggested change | Breaking? |
| --- | --- | --- | --- | --- | --- |
| C-GOOD-ERR | src/error.rs:12 | `AppError` does not implement `Error` | Cannot use `?`/`source`/`downcast` | Implement `std::error::Error` + `Display`; add `source()` | No |

### Consider
| ID | Location | Finding | Trade-off / suggestion | Breaking? |
| --- | --- | --- | --- | --- |

### Question
| ID | Location | Why it needs the owner |
| --- | --- | --- |

### Checked and compliant
- <brief list of notable guidelines that already hold, if useful>
```

Rules for findings:

- One finding per row; order by severity, then guideline ID. Do not pad the report by repeating the same issue across every item; group related locations when the fix is identical.
- Include `path:line` (or the item path) whenever possible.
- `Breaking?` is `No`, `Yes` (with what breaks), or `Maybe` (semver nuance).
- State what was **not** checked. Semantic guidelines such as `C-SEND-SYNC` for raw-pointer types, macro behavior at module/function scope, public dependency stability, and license compatibility require reading code or tooling the quick pass cannot do.
- If the user asked for a quick answer, give the top 3-5 findings first and offer the full report; do not dump the whole checklist when only part is relevant.

For a **design**, output: (1) a compact Rust signature sketch, (2) decisions mapped to IDs and the trade-offs chosen, (3) rejected alternatives, and (4) evolution/semver notes (e.g., why fields are private or a trait is sealed).

### 6. Optional heuristic scan

`scripts/audit_public_api.py` automates a first pass over common mechanically detectable issues: Cargo metadata/features/license, missing `Debug`, public fields, derived bounds, `get_*`, `into_*` receivers, manual `Into`/`TryInto`, `Result<T, ()>`, missing error impls, missing docs/examples, `# Errors`/`# Safety`, `unwrap`/`try!` in doc examples, and exported macros/traits/type inventory.

```sh
python scripts/audit_public_api.py /path/to/crate
python scripts/audit_public_api.py /path/to/crate --format json
```

The script is a **grep/AST-light heuristic**, not a semantic analyzer. Treat its findings as leads to verify against the code; a clean scan does not mean compliance. On Python 3.11+ it uses `tomllib`; otherwise a reduced TOML fallback is used.

### 7. Verify changes

After editing code, docs, or macros (not when only reviewing), run what the project supports:

```sh
cargo check --all-features
cargo check --no-default-features   # when features such as std/serde are optional
cargo test
cargo test --doc                    # rustdoc examples are compiled and run
cargo doc --no-deps                 # catches broken intra-doc links
```

- For `Send`/`Sync` claims, prefer a compile-time test:

```rust
#[test]
fn assert_send_sync() {
    fn assert_send_sync<T: Send + Sync>() {}
    assert_send_sync::<MyType>();
}
```

- Report only commands you actually ran. If a tool is unavailable (e.g., `cargo public-api`, `cargo-semver-checks`), say so rather than claiming the API is verified.

## Common traps and exceptions

- **`get_` is not banned.** `Cell::get`, `HashMap::get`, `get_mut`, `get_or_insert`, and similar fallible/combinator accessors are correct. Check `C-GETTER` in [naming.md](references/naming.md#c-getter).
- **`From` vs. `from_*` constructor.** Use `From` when the source type alone determines the conversion; use a `from_*` associated function when the conversion can be unsafe, needs extra arguments, or the input is an ambiguous bag of bits (`u64::from_be`, `String::from_utf8`). `Box::from_raw` is unsafe, so it cannot be a `From` impl.
- **Never implement `Into`/`TryInto` manually.** They have blanket impls from `From`/`TryFrom`; implementing them directly is explicitly forbidden by `C-CONV-TRAITS`.
- **`Copy` is not a performance hint.** The guideline says not to use `Copy` as a bound to signal cheap copies; check `C-CALLER-CONTROL`.
- **Trait bounds on generic structs.** `#[derive(Clone, Debug, PartialEq)] struct S<T>` is preferred over `struct S<T: Clone + Debug + PartialEq>`; the latter makes adding derived traits a breaking change. `C-STRUCT-BOUNDS` lists exceptions (associated types, `?Sized`, `Drop` impls).
- **Sealed traits are not unchangeable.** Sealing (`pub trait Foo: private::Sealed`) lets you add methods without a semver break, but changing or removing public methods is still breaking; document that the trait is sealed (`C-SEALED`).
- **Builders have two shapes.** Non-consuming builders (`&mut self -> &mut Self` configuration, terminal method taking `&self`/`&mut self`) are preferred when the product does not need ownership. If the terminal method must consume ownership, make every builder method take and return `self`, not a mix.
- **`Deref` is for smart pointers, not inheritance or free code reuse.** A newtype that derefs to its inner type exposes all inner methods and breaks encapsulation; prefer explicit methods or `AsRef` where appropriate (`C-DEREF`, `C-NEWTYPE-HIDE`).
- **Generic reader/writer functions take `R: Read` / `W: Write` by value.** `&mut R` works because `std` implements `Read for &mut R`; mention in docs that callers can pass `&mut reader` to retain ownership (`C-RW-VALUE`).
- **Object safety is a design choice, not a default.** Decide early whether a trait is used as `dyn Trait`; generic methods can be excluded with `where Self: Sized`. Conversely, not every trait needs to be object-safe.
- **Documentation guidelines are "within reason".** A public helper may link to an example elsewhere, and documenting every conceivable panic from caller-provided `Display` is excessive; when in doubt, document more (`C-EXAMPLE`, `C-FAILURE`).
- **Features must be additive.** Avoid negative feature names (`no-std`) and placeholder prefixes (`use-std`, `with-serde`); Cargo features are unified across the dependency graph (`C-FEATURE`). A serde integration feature should be named exactly `serde` (`C-SERDE`).
- **Licensing.** The ecosystem norm is dual `MIT OR Apache-2.0`; Apache-only is discouraged, and a permissively licensed crate should not depend on non-permissive licenses (`C-PERMISSIVE`).

## Reference files

- [checklist.md](references/checklist.md) — every guideline ID as a scan-friendly checklist, linked to the chapters below.
- [naming.md](references/naming.md) — C-CASE through C-WORD-ORDER.
- [interoperability.md](references/interoperability.md) — common traits, conversions, collections, Serde, `Send`/`Sync`, errors, numeric formatting, `Read`/`Write`.
- [macros.md](references/macros.md) — macro input design, attributes, scope, visibility, type fragments.
- [documentation.md](references/documentation.md) — crate docs, examples, failure sections, links, metadata, release notes, hidden items.
- [predictability.md](references/predictability.md) — smart pointers, conversion placement, methods, out-params, operators, `Deref`, constructors.
- [flexibility.md](references/flexibility.md) — intermediate results, caller control, generics, object safety.
- [type-safety.md](references/type-safety.md) — newtypes, custom argument types, bitflags, builders.
- [dependability.md](references/dependability.md) — validation, destructor failure/blocking.
- [debuggability.md](references/debuggability.md) — `Debug` for public types, non-empty output.
- [future-proofing.md](references/future-proofing.md) — sealed traits, private fields, hidden representations, derived bounds.
- [necessities.md](references/necessities.md) — stable public dependencies, permissive licensing.

The reference chapters are adapted from the official Rust API Guidelines (dual-licensed MIT OR Apache-2.0; license texts are included as `references/LICENSE-APACHE` and `references/LICENSE-MIT`); the authoritative live version is <https://rust-lang.github.io/api-guidelines/>.
