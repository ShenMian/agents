# Proof Debugging Guide

Proof failures are usually not "the solver is inadequate"; they are one of the following four problems: **an incorrect/too-weak specification, a genuine bug in the code, a missing intermediate fact, or incorrect annotation placement**. Work backward from the failing goal using this guide; do not start by changing timeout parameters or weakening the specification.

## Contents

- [1. Triage First](#1-triage-first)
- [2. Reading Verification Conditions](#2-reading-verification-conditions)
- [3. Symptoms and Fixes Table](#3-symptoms-and-fixes-table)
- [4. Solver-Friendly Rewrites](#4-solver-friendly-rewrites)
- [5. Mini Case Studies](#5-mini-case-studies)
- [6. Soundness and Anti-Patterns](#6-soundness-and-anti-patterns)
- [7. Checks Before Finishing](#7-checks-before-finishing)

## 1. Triage First

1. **`cargo creusot --only=coma` fails**: Rust type error, macro expansion error, or Pearlite specification type error. Fix these first; do not rush to inspect proofs.
2. **Coma generation succeeds, but `cargo creusot` proof fails**: look at the failing goal name (`[loop invariant]`, `[fn ensures]`, `[integer overflow]`, etc.) and the corresponding source location. If the GUI is installed, open the Why3 IDE with `cargo creusot <COMAPATH> -i`; the left side is the goal tree, the right Task tab shows hypotheses and goals, and the source tab highlights what is to be proved in yellow and available hypotheses in green.
3. **All proofs succeed, but the specification or implementation has been changed so that it no longer expresses user intent**: return to specification review. The tool proves the contract you wrote, not the contract you think you wrote.
4. **Proof timeout/unknown**: first add intermediate facts and split the proof following [Section 4](#4-solver-friendly-rewrites); only if that still fails, consider solver/search configuration.

Remember that by default the conclusion only covers "when the function returns": if the function may loop forever, `ensures` can still hold (partial correctness). For termination proofs, see [Language and Contracts §3](language-and-contracts.md#3-loop-invariants-and-variants).

## 2. Reading Verification Conditions

Label text may differ slightly across versions, but the semantics are stable. In the Why3 IDE, source highlighting explains "where this goal comes from" better than labels do.

| Goal/Label | Meaning | Typical Cause |
| --- | --- | --- |
| `<callee> requires` | A call site must satisfy one of the callee's preconditions | The caller lacks facts such as bounds, well-formedness, or ordering; or the callee's specification itself is too strong |
| `<fn> ensures` | At function exit (or code after loop exit), a postcondition must hold | Loop invariant too weak, missing old-value snapshot, `^`/`*` used incorrectly, helper predicate opaque, return path not covered |
| `loop invariant` | Established when entering the loop, or still preserved after one execution of the loop body (related goals may also appear at loop exit sometimes) | Initialization does not satisfy it, loop body update breaks it, missing equality/bounds/frame condition |
| `integer overflow` / overflow-related goals | A machine integer operation cannot be guaranteed not to overflow | Missing result bounds; need to widen the type or use explicit wrapping and update the specification accordingly |
| index/slice-related `requires` | Index and slice ranges must be valid | Missing `i < len` / `0 <= i`; off-by-one error; range lost after a variable update |
| `division by zero` (including modulo) | The divisor must be nonzero | Missing a `d != 0` precondition or invariant |
| `assertion` (from `proof_assert!`) | An intermediate fact is required here | The fact is not yet implied by the context; need to break it down, add a lemma, or change the assertion |
| type invariant goals (e.g. `type invariant`) | `inv(...)` must hold when parameters are passed in, when values are returned, and when a mutable borrow's lifetime ends | The invariant is not restored after construction/modification; logic functions do not automatically obtain type invariants |
| `variant decreases` | The termination measure must strictly decrease | Wrong `#[variant]` chosen for the loop/recursion, or one path does not decrease |
| `<method>__refines` (dev trait contract) | The trait implementation's contract must refine the declaration | The implementation's precondition is stronger or its postcondition is weaker |

## 3. Symptoms and Fixes Table

### 3.1 Compilation/Type-Check Errors: `--only=coma` Stage

| Symptom | Possible Cause | Fix |
| --- | --- | --- |
| `Cannot take the view of ...` / `no implementation for T@` | Forgot `@`, or the type has no `View` | Add `@` to machine integers/slices; implement `View` for the custom type, or use `DeepModel` instead |
| Type mismatch for `+`, `-` in specifications | Mixing machine integers and `Int`, or performing logical arithmetic on machine integers | First view the value as `Int` with `@`, for example `x@ + 1` |
| Index type error in quantifiers | The bound variable is `usize`, but `Seq` indexing requires `Int` | Write `s[i@]`, or declare the bound as `forall<i: Int>` |
| `forall`/`exists`/`==>` not recognized in a `#[logic]` function body | The function body is not wrapped in `pearlite!{}` | Wrap it in `pearlite! { ... }`; this is not needed in `requires`/`ensures` |
| `&&` in Pearlite has mismatched operand types, or `if` branches have mismatched types | Pearlite is a strongly typed expression language | Add explicit type annotations/conversions, or split into multiple specifications |
| A helper logic predicate "cannot be unfolded" in another module | Logic functions are opaque externally by default and expose only `requires`/`ensures` | Add `#[logic(open)]` to the predicate; or provide adequate `ensures` lemmas for the opaque function |
| Using `^x` in a `#[logic]` function reports an error | Ordinary logic functions cannot observe prophecy | Mark it `#[logic(prophetic)]`, but then it cannot be used with `snapshot!` or ordinary logic calls |
| Loop attributes report `E0658` under plain `cargo build` | The function has only `#[invariant]` and no function-level contract for the macro to strip the loop attributes | Give the function a real `requires`/`ensures`, or at least `#[ensures(true)]` |
| Cannot find `creusot_std` items or reports item missing | The `creusot-std` version does not match `cargo creusot` | Use `cargo creusot init` to align dependencies with the tool version; for the dev version, check `[patch.crates-io]` in `.cargo/config.toml` |
| Coma syntax error / `ERROR_UNBOUND_field` | A `pub fn` contract accesses a private struct field | Add a `#[logic]` accessor for the private field and use the accessor in specs/invariants/predicates |
| `Cannot make ... transparent ... as it would call a less-visible item` | `#[logic(open)]` on a `pub(crate)` helper calls another crate-private symbol | Use `#[logic(open(crate))]` for internal logic helpers |
| `forbidden dyn type: dyn MyTrait` | Creusot only supports `dyn` for a small whitelist (`Any`, `Error`, `Debug`, `Display`, `Write`) | Generalize to `R: MyTrait + ?Sized` (keeps `&dyn` callers source-compatible; document the signature change) or keep it in an explicit trusted boundary |
| `Unsupported pointer cast ... IntToFloat` | Creusot does not translate `i32 as f32` and similar casts | Isolate/trust the floating-point layer (`#[trusted]`) and still verify integer/bit decoding separately |
| `T: DeepModel is not satisfied` / `__refines` failures on derived `PartialEq`/`Eq` | Under `cfg(creusot)`, core comparison traits require `DeepModel`; built-in derives lack matching specs | Derive `DeepModel`, and prefer Creusot derives from `creusot_std::std::{clone::Clone, cmp::{Eq, PartialEq}, default::Default}` for your own types |
| `missing documentation` / `dead_code` errors in Creusot mode | `DeepModel` derive generates helper model types; trusted/manual impls can look unused | Scope allowances with `#![cfg_attr(creusot, allow(missing_docs, dead_code))]`; keep `missing_docs` enforced in normal builds |
| `cannot find attribute constant` | `#[constant(eval)]` used in a nested module (for example `fields`) without importing it there | Import the macro/in attribute in each module that uses it; use `#[constant(eval)]` on spec-referenced constants so their values are known |
| `contractless external function ... impossible precondition` / `precondition_*` with `false` axiom | External crate/trait method has no specification; Creusot gives it `requires(false)` | Add `extern_spec!` declarations for dependency traits or standard methods (e.g. `String::push` with exact `(^self)@ == self@.snoc(c)` spec), or replace common adapters such as `Result::map_err` with small verified match helpers |
| `E0277 ... IteratorSpec is not satisfied` on `.skip_while`/`.flat_map`/`.flatten`/`.any`/`.collect` | The standard iterator adapter has no `IteratorSpec`; Rust type-checking of the whole package rejects it even in functions without contracts | Rewrite verified loops as explicit index `while` loops, or gate unverified modules/functions with `cfg(not(creusot))`; see Tooling §13 |
| `forbidden dyn type: dyn serde::de::Expected` or generated `vc_fmt_*`/`vc_hash_*` failures | serde/thiserror/`Debug`/`Hash` derives expand unsupported or contractless code into the local crate | `#[cfg_attr(not(creusot), derive(...))]` plus gated helper attrs (`serde(...)`, `error(...)`); keep ordinary builds unchanged; see Tooling §12 |
| Compile error `expected ','` / `called logic function ... in program context` inside `ghost!` | `@` view operator or a logic-only constructor (`Seq::singleton`/`Seq::create`) used in ghost program code | Use `Seq::new()` + ghost `push_back`/`push_front` on runtime `i64` values (e.g. `Ghost<Seq<i64>>`), and read `prefix@` only in contracts/specs |
| `Cannot make ... transparent ... as it would call a less-visible item` (including recursive self-calls) | An `#[logic(open)]` body accesses a symbol/field/function (or itself) with insufficient visibility | Use `#[logic(open(crate))]`, or raise helper/field visibility (`pub` in a private module, `pub(crate)` fields) / add logic accessors; check recursive self-calls too |

### 3.2 `requires` Failures at Call Sites

A callee precondition that looks "obviously true" is not derived from the caller's context. Common cases include:

- Missing bounds: the loop index range is not included in the invariant; at loop exit `i < len` is false, but `i <= len` is still needed to derive `i == len`.
- Missing state equality: the accumulator's value is not tied to the loop variable, so calls to functions requiring `x <= bound` or `sum + i <= MAX` fail.
- Missing frame condition: the `permutation_of` relation between the snapshot saved before the loop and the current array is not written into the inner loop invariant.
- Insufficient quantifier coverage: the outer invariant only talks about the first `i` elements, while the inner loop needs a range that includes `i` itself.
- Callee contract too strong: for example, to make its own proof easier, the callee's precondition was written to accept only specific inputs. In this case, change the callee's contract/implementation instead of piling irrelevant conditions at each call site.

Fix order: first add `proof_assert!(condition required by the callee)` before the call and check whether it is **provable but missed by the solver**; if the assertion itself cannot be proved, add the missing fact to the loop invariant or precondition; if the fact is false, inspect the code or renegotiate the specification.

When a function is split into private helpers, every precondition needed to reconstruct type invariants or decode relationships must be on the helper itself, not left implicit in the caller's earlier branches. For example, a parsing helper that constructs a type with an `Invariant` needs both field-decoding facts and boundary facts such as `!header_is_empty(header)` and `header_raw(header) == buffer@[0]`. Likewise, if a `From<u8>` conversion is used to build a struct whose raw byte appears in a callee precondition or postcondition, give the conversion an `ensures` linking the result back to the input byte; otherwise callers cannot connect `header` to `buffer[0]`.

### 3.3 `loop invariant` Failures

First determine which kind of goal it is:

- **Fails when entering the loop**: the initialization path cannot establish the invariant. Check whether the initial `i = 0`, `sum = 0` satisfy the equality; write the "requirement on elements not yet processed" in a form that holds for the empty range (e.g. `forall<j> 0 <= j && j < produced.len() ==> ...`, where initially `produced.len() == 0`).
- **Fails to be preserved by the loop body**: the updated state has lost some bound or relation. Common fixes are adding an equality (e.g. `sum@ == i@ * (i@ + 1) / 2`) or an upper bound (e.g. `sum@ + i@ <= MAX`) to prove that the next operation does not overflow and that the relation is preserved.
- **Nested inner/outer loops**: every inner invariant must hold when entering the inner loop; if an outer invariant refers to variables modified in the inner loop, it must also be repeated and preserved in the inner loop. Inner invariants usually also need "finer structure" beyond the outer ones (for example, the ordering of the inner working range).
- **`for` loops**: the invariant cannot reference the iteration variable; use `produced` to describe the elements produced so far. If the proof gets stuck on division, replace the `x / 2` form with a multiplication equality (the guide's `sum_up_to` example).
- **Properties needed only after the loop ends**: they must be written as invariants (usually preserved in every iteration); you cannot rely on putting a `proof_assert!` after the loop to "patch things up after the fact".

### 3.4 `ensures` Failures

Check in the following order:

1. **Old value or final value?** For `v: &mut [T]`, `v@` is the value on entry and `(^v)@` is the final value. Writing only `v@` to express the final contents will not update as the value is modified; writing only `(^v)@` to describe the old contents requires first taking a `snapshot!`. For `counter: &mut u32`, `*counter` is the old value and `^counter` is the final value.
2. **Was the old state saved before the loop?** Without `let old = snapshot! { v };`, there is no logic variable that can refer to the initial contents after the loop. The snapshot must be created before modification and included in the relevant invariants.
3. **Are the invariants sufficient to imply the postcondition?** At function exit, what can be assumed is every loop invariant together with the negation of the loop condition. Compare the quantifiers in the postcondition against the invariants one by one: do the invariants cover exactly the whole range (at exit `i == len`, or after a full traversal `produced.len() == len`)?
4. **Are helper predicates transparent?** If `ensures` uses a `#[logic] fn sorted(...)` from another module, the caller sees only its specification, not the function body; either annotate it with `#[logic(open)]`, or provide a lemma showing that the current facts imply the predicate. Within the same module, it is unfoldable by default.
5. **Do all return paths satisfy it?** Check early `return`, `break`, `continue`, and `match` branches; a `break` in a loop changes the conditions that can be assumed at exit.
6. **Are error return values specified clearly?** When returning `Option`/`Result`, use `match result { ... }` to constrain each branch separately; do not specify only the success branch.
7. **Type invariants**: if the return value implements `Invariant`, Creusot automatically adds `inv(result)`. Ensure the constructed result satisfies it (add a proof before returning if necessary). If a helper constructs the type, its preconditions (not only the public caller's branch checks) must provide enough facts to prove `inv(result)`.
8. **Private fields in public specs**: if a spec needs a private field, add a `#[logic]` accessor rather than mentioning the field directly; Creusot may otherwise emit invalid Coma names such as `value.ERROR_UNBOUND_field`.
9. **Derived traits**: if a postcondition mentions `==`/hash/debug on custom types, make sure `DeepModel`/Creusot-derived comparison specs are in place; built-in `Debug`/`Hash` typically cannot be verified because core formatting/hashing methods have no contracts. Manual `#[trusted]` implementations are an explicit trust boundary, not a proof of formatting behavior.

### 3.5 Overflow, Out-of-Bounds Access, and Division by Zero

These three are all explicit proof obligations generated by ordinary Rust operations; they cannot be "bypassed" with unbounded `Int` arithmetic in specifications.

- **First determine the intent**:
  - The function should not overflow → strengthen the precondition (an exact upper bound such as `n@ * (n@ + 1) / 2 <= u32::MAX@`, rather than a guessed `n < 1000`) and the loop invariant (an upper bound on intermediate values before the operation).
  - The function allows overflow/wrapping → change the code to explicit operations such as `wrapping_add`/`wrapping_mul`, and describe the actual result in the specification using modular arithmetic or the `Wrapping` specification. **Changing only `ensures` to use modulo while the code still uses ordinary `+` cannot eliminate the overflow goal.**
  - The result may be too large → switch to a wider type (e.g. `u64 -> u128`) and re-confirm downstream contracts.
  - Fallible operation → use `checked_*` and describe `Some/None` in the specification.
- **Indexing/slicing**: write `i < v.len()` (and `0 <= i` when needed) into the precondition or invariant. For a logic sequence `v@[i]`, ensure `i` is in `0..v@.len()`; if you want to use `i == len` after the loop exits, the invariant must also provide `i <= len`.
- **Division/modulo**: add `d != 0`; if the divisor is a constant (such as `/ 2`), it is usually automatically provable, but the divisor constraint for `%` must also be satisfied. If it can be rewritten as a multiplication equality to help the solver, keep a proof of the actual semantics as well.
- **Casts in assertions/contracts**: avoid packing casts inside `@`, such as `((offset as usize) * 2)@`; this can produce confusing type errors (`expected usize, found Int`). Introduce typed locals and assert step by step:
  ```rust
  let width_i = offset * 2 + 1;
  proof_assert!(width_i@ == offset@ * 2 + 1);
  let width = width_i as usize;
  proof_assert!(width@ == width_i@);
  let states = width * 2;
  proof_assert!(states@ == width@ * 2);
  ```
  Also note loop-counter increments generate overflow goals: add `i@ <= n@` / `n@ <= usize::MAX@` invariants; `i64::abs()` requires `self@ != i64::MIN@`; `saturating_add`/`saturating_sub` have exact specs and can avoid overflow goals where semantics permit.

### 3.6 Solver Timeouts, Unknown, or "Clearly True but Unprovable"

Prioritize the following **proof engineering** instead of first changing `why3find.json` (the guide explicitly recommends keeping the configuration unchanged and improving robustness by adapting the code, such as by adding assertions):

1. **Shrink the goals**: split a large conjunctive postcondition into multiple `#[ensures]`; split loop invariants by concept as well, so the Why3 IDE can pinpoint the specific failing point.
2. **Factor large functions into private helpers**: a multi-branch parser/validator with a large conjunctive postcondition can make `split_vc` preprocessing explode (no prover even starts within timeout, even with tiny `time`). Extract helpers such as `parse_high_resolution` / `parse_standard` with narrow `requires`/`ensures` (often the same helper-level predicate), and leave the public function as a small validator/dispatcher. This is generally more effective than tuning `why3find.json`.
3. **Add intermediate facts**: in the loop body or branches, use `proof_assert!` to write equalities that the solver needs but will not instantiate on its own. The tutorial writes `proof_assert! { sum@ + x@ == sum_seq(xs@[0.._produced.len() + 1]) };` in the `map_inv` closure, linking the current element to the logic sum function via iteration progress; in an ordinary `for` loop, use `produced`. If the assertion also fails, continue splitting it into smaller assertions. In a parser, asserting derived slice indices (e.g. `index@ == temp_index(buffer@[0])`) and byte-presence facts after each branch often unlocks the final contract.
4. **Add lemmas**: write general facts about `Seq`/custom types as `#[logic]` lemmas (with `requires`/`ensures`); if necessary, give the lemma a function body that guides the proof. In the program, use `snapshot! { lemma(args) }` to introduce the postcondition. Writing a lemma without calling it does not make it known to the solver automatically.
5. **Avoid making the solver do division**: rewrite `a / b == c` as an equivalent multiplication relation (when the required bounds can be proved); see `sum@ * 2 == produced.len() * (produced.len() + 1)` in the `sum_up_to` example. For byte decoding, replacing bit shifts/ORs with helpers whose contracts expose exact arithmetic formulas (or vice versa) can also make the bridge between machine ops and logical formulas much easier; keep runtime behavior equivalent and note the rewrite.
6. **Add guards and types to quantifiers**: `forall<i: Int> 0 <= i && i < s.len() ==> ...`; avoid unbounded universal assertions. If a quantifier inside a helper logic function fails to trigger, consider unfolding with `#[logic(open)]` / `#[logic(open(crate))]` or providing a dedicated lemma.
7. **Reduce irrelevant context**: `#[logic(law)]` automatically loads laws; if a law is trivial or huge at a specific instance, check whether it causes the context to explode. The guide recommends disabling automatic loading on demand at implementation/instantiation time.
8. **Check whether invariants are written in "the shape a loop invariant should have"**: a property that holds at the start of every iteration, not one that holds only at the end. Include the facts that must be preserved across iterations (old values, prefixes, the processed `produced`).
9. **Tune search parameters only as a last resort**: `time`/`depth`/`tactics` in `why3find.json` can be used for experiments, but do not treat simply increasing the timeout as a fix; before submitting, ensure the proof passes reliably within a reasonable time. `--replay` only checks/reuses existing proofs and will not search for new proofs for you; do not misuse `--replay` when a proof fails.

### 3.7 Headless Environments and Tooling Issues

- Without a GUI, do not rely on `-i` opening a window; use the failing goal name, source location, and `proof_assert!` to narrow it down by bisection. Use `--ide-always` only when a GUI is needed and available.
- **Verify selective-proof coverage**: `cargo creusot --only=prove <PATTERN>` can match zero files and still report success (`No problems found.`). Check with `--dry-run-why3find` that the command lists actual `.coma` paths (for example prefer `config::*` over `config` when needed). Finish with a full `cargo creusot`.
- After renaming/deleting a function, there may be dangling proof files under `verif/`; inspect them with `cargo creusot clean --dry-run` and delete them with `--force`.
- `cargo creusot --only=prove` does not regenerate Coma and may be proving old code; after modifying Rust, run the full `cargo creusot` or run `--only=coma` first.
- `.why3find/` is a generated proof cache; a clean run without it is the reproducible baseline for CI. `verif/`, `.why3find/`, and proof artifact directories should be ignored, while `why3find.json` is project configuration and should be tracked.
- **`--why3session` in headless mode**: it writes one `why3session.xml` under `verif/<crate>_rlib/.../<function>/` (or equivalent path). Each `<goal name=... expl=... proved=...>` carries useful labels (`loop invariant #N`, `solve ensures #0`, `assertion`, `integer overflow`, `index requires`) and per-prover status/timing, so scripts or greps can identify which invariant/clause failed without opening the IDE. `--why3find-arg=--time=...` is useful for diagnosis but check whether failures are timeouts vs unknown vs false obligations before changing things.
- **Parallelism can cause spurious failures**: local `cargo creusot` may run many goals/provers in parallel (`-j 24`); on shared/CI machines this sometimes produces timeout failures for proofs that pass serially. Use `-j 2` or `-j 4` for reliable runs and CI; keep `--why3session` only for diagnostic XML output, not as a substitute for a fresh proof run.
- **Dangling generated proofs after logic/function removal**: deleting/renaming logic helpers leaves old Coma/proof directories under `verif/`; `cargo creusot` warns about dangling files. Run `cargo creusot clean --force` (or remove `verif/` for a totally fresh proof) before final verification.

### 3.8 Recursive Logic or Quantifier-Heavy Context Causes Global Timeouts

A distinct failure mode from "one goal is hard": **every goal in a function splits into `timeout`/`unknown` with nearly identical failure times**, including simple `loop invariant` or `ensures` goals that should be trivial. This usually means the proof context itself is exploding, not that each goal needs a longer timeout.

Typical causes:

- A recursive `#[logic(open)]` function over a symbolic-length `Seq` (e.g. a recursive sum/lookup over `options` or `chosen`) generates axioms with triggers on the recursive application. SMT solvers can keep unfolding `tail` symbolically forever. Because all goals in that function share the definitions/axioms, unrelated goals time out too.
- Loop invariants or preconditions pack large quantified formulas (nested `forall`/`exists` over `Seq` plus recursive helper calls), and every split goal inherits them.
- Large `f32`/array/sequence contexts plus many quantifier triggers overload `split_vc` preprocessing and proof search.

Recommended refactor (rather than raising the `time` setting in `why3find.json`):

1. **Replace recursive aggregate logic with non-recursive forms** where possible:
   - For a known small bound (e.g. at most 4 options per group), unroll lookup/selection as a chain of `if` checks instead of recursive `Seq` traversal.
   - For prefix sums/counts, construct a `Ghost<Seq<i64>>` witness in a small ghost/program loop and describe the result with a non-recursive predicate over the witness (e.g. `prefix_sums(options, chosen, prefix)` with a bounded `forall` over indices).
2. **Move validation out of the main algorithm**:
   - Keep the main DP/loop function's invariants minimal (bounds, index safety, per-element membership).
   - Add a small private checker/validator function (e.g. `solution_valid`) with narrow preconditions and a one-way postcondition `result ==> aggregate_predicate(...)`; call it from a small public wrapper before returning `Some`.
   - The wrapper then proves the final aggregate contract from the checker's postcondition; the heavy quantified invariants live only in the checker's small context.
   - Report any added defensive validation/early `None` path as a runtime behavior note.
3. **Avoid putting quantifier-heavy properties in loops that mutate many vectors**: split into separate obligations/functions per property; use scalar ghost accumulators for linear bookkeeping and a separate witness sequence for the final existential contract.
4. **Use `--why3session` to inspect actual goal labels** (`[loop invariant #4]`, `[solve ensures #0]`, `[assertion]`) via generated `why3session.xml`; if a proof fails only under parallel load, retry with `-j 2`/`-j 4` and `--no-cache`.
5. **Only after structural refactoring**, consider modest timeout tuning; raising timeouts does not fix recursive axiom/tactic explosion.

Debugging workflow for this mode:

- Generate fresh Coma (`cargo creusot --only=coma`) then run with `--why3session` (or `cargo creusot --no-cache --why3session -j 2 -p <pkg>`).
- Inspect the XML for goals with `expl="assertion"`/`loop invariant`/`ensures` and status `timeout` or `unknown`.
- Remove recursive logic definitions or split them out of that function's contract, rerun; compare whether *all* goals become fast.
- Keep `--dry-run-why3find` to confirm the files matched, and `cargo creusot clean --dry-run/--force` after removing old logic functions to avoid dangling proof artifacts.

## 4. Solver-Friendly Rewrites

The following are patterns adopted by the guide and official tutorial; try these first:

| Original Form | Rewrite | Reason |
| --- | --- | --- |
| `for` loop proving `sum@ == produced.len() * (produced.len() + 1) / 2` | `sum@ * 2 == produced.len() * (produced.len() + 1)` | Avoid division |
| Asserting the result only after the loop | Write the necessary property into `#[invariant]`, and use `proof_assert!` after the loop to check the synthesized result | After the loop, only the invariants and exit condition can be assumed |
| Directly using `v@` to describe modified contents | Write the old value `v@` (or snapshot) and the new value `(^v)@` separately | The two states of a mutable borrow are easy to confuse |
| Writing a sorting specification directly with `<=` for generic `T` | `T: Ord + DeepModel`, `T::DeepModelTy: OrdLogic`, compare using `.deep_model()`/`deep_model()` | Generic logic comparison requires a deep model and a logic ordering |
| One huge invariant | Separate bounds, equalities, frame conditions, and quantified properties into individual entries | Maintainable, and failing goals are more precise |
| Adding conditions temporarily at each call site | Extract shared facts into a `#[logic(open)]` predicate or a helper function with a contract | Contract reuse: call sites only need ghost/snapshot facts |
| Only writing `sorted(v@)` in the specification while the predicate is opaque by default | For cross-module use, add `#[logic(open)]` to the predicate, or provide a lemma | By default, only the logic function's specification is exposed |

## 5. Mini Case Studies

### 5.1 Loop Invariant Too Weak

```rust
#[requires(n@ * (n@ + 1) / 2 <= u32::MAX@)]
#[ensures(result@ == n@ * (n@ + 1) / 2)]
pub fn sum_first_n(n: u32) -> u32 {
    let mut sum = 0;
    let mut i = 0;
    #[invariant(i@ <= n@)] // Bounds only: cannot prove sum += i does not overflow, nor derive ensures
    while i < n {
        i += 1;
        sum += i;
    }
    sum
}
```

With `#[invariant(sum@ == i@ * (i@ + 1) / 2)]` added, the upper bound for `sum += i` follows jointly from the precondition and the equality; at exit, `i == n` yields `sum == n(n+1)/2`.

### 5.2 Old Value Not Saved

```rust
// Goal: the final array is a permutation of the initial array
#[ensures((^v)@.permutation_of(v@))]
pub fn sort<T: OrdLogic>(v: &mut [T]) {
    let old_v = snapshot! { v }; // must be saved before modification
    let mut i = 0;
    #[invariant(v@.permutation_of(old_v@))]
    while i < v.len() {
        // ... swap elements while preserving the permutation relation ...
        i += 1;
    }
}
```

Without `old_v`, the loop body sees only the changing `v@`, and there is no way to connect it to the initial contents after the loop. Note that `v@` in the outer `ensures` denotes the value on entry to the function, but in the loop body it denotes the current value; the snapshot gives the old state a name that can always be referenced in the loop body/invariants.

### 5.3 Helper Predicate Is Opaque

```rust
mod spec {
    use creusot_std::prelude::*;

    #[logic] // Outside the module, only requires/ensures are visible, not the function body
    pub fn is_sorted(s: Seq<i32>) -> bool {
        pearlite! { forall<i, j> 0 <= i && i < j && j < s.len() ==> s[i] <= s[j] }
    }
}
```

When another module writes `#[ensures(spec::is_sorted((^v)@))]`, the solver cannot unfold the function body into a quantified goal. Change it to `#[logic(open)]`, or provide a lemma of the form `#[ensures(is_sorted(s) ==> the specific property)]` and call it in the proof.

### 5.4 Logic Functions Do Not Inherit Type Invariants

If `SumTo10` has the type invariant `self.0@ + self.1@ == 10`, the following logic function **cannot** assume this invariant by default:

```rust
#[logic]
#[ensures(x.0@ + x.1@ == 10)] // Not necessarily provable: logic functions do not automatically get inv(x)
fn no_inv_in_logic(x: SumTo10) {}
```

The same specification works on an ordinary program function, because a program function's precondition automatically includes the parameter's `Invariant`. If the logic reasoning genuinely needs it, first establish the fact at the boundary of a program function with the type invariant, or explicitly write the required property into the logic function's premise.

### 5.5 Large Multi-Branch Parser and Public Specs

A parser that validates a header then decodes several packet layouts can be hard to prove as one function: the giant postcondition combined with slicing/casts and many branches makes `split_vc` preprocessing very slow, and a failure gives little localization. The durable pattern is:

1. Keep the public function small: validate buffer length/header/error branches, then dispatch to private helpers.
2. Give each helper precise preconditions (length, header byte equality, non-empty/high-resolution/accel/gyro flags) and an `ensures` using the shared `parse_spec`/predicate.
3. Keep private fields out of public contracts: define `#[logic]` accessors for them and use those in the shared predicate.
4. Add `proof_assert!` for each decoded value, derived slice index, and header/presence relation; these become separate checkable facts and also serve as debugging markers.
5. Add `#[constant(eval)]` on constants used by the spec, and `#[ensures]` on byte conversions such as `From<u8>` so callers can connect header/raw bytes.

### 5.6 External Traits Without Contracts

If a driver calls generic dependency traits such as `embedded-hal::{SpiBus, OutputPin, DelayNs}`, Creusot emits contractless-call warnings and gives calls an impossible precondition. Declare the used trait methods with `extern_spec!` (without pretending they verify hardware behavior), and replace contractless standard adapters such as `Result::map_err` with small verified match helpers. Report these exemplar specs as external assumptions; do not describe the driver as proving the actual SPI bus or pin behavior.

### 5.7 Recursive Logic Aggregate Timeout -> Bounded Lookup + Ghost Witness + Validator

In one solver (`solve`), contract postconditions needed sums over chosen option differences and boxes across a symbolic-length list of groups. Adding recursive `#[logic(open)]` helpers (`choice_diff`, `assignment_diff_from`, `prefix_sums`) caused *all* VC goals—including existing membership/loop invariants—to time out. Even after replacing recursion with a non-recursive unrolled lookup for four options per group, keeping quantifier-heavy prefix invariants inside the main DP loop remained slow; extracting validation into a helper solved it:

- Main DP function (`solve_valid`) keeps only structural invariants (bounds, lengths, per-group chosen option exists/allowed) and returns the reconstructed `Vec<ClassChoice>`.
- A small `solution_valid(options, chosen, player_on_goal)` helper scans each group's at-most-four options, uses a `Ghost<Seq<i64>>` to record prefix sums, and proves:
  `result ==> exists<prefix: Seq<Int>> prefix_sums(options, chosen, prefix) && prefix[len] == target && has_box(...)`.
- The public wrapper `solve` calls `solve_valid`, then `solution_valid`; if the checker rejects, it returns `None`; otherwise it returns `Some`. The wrapper proves both membership and aggregate postconditions from the two helper contracts. This kept the heavy proof obligations in a small context and made the full verification fast.

Additional lesson: adding defensive bounds checks around an unchecked `as usize` state index and validating the backpointer chain both fixed genuine malformed-input hazards and produced proof obligations that were easy to discharge, while preserving behavior on valid inputs.

## 6. Soundness and Anti-Patterns

- **Do not prove vacuously.** `#[requires(false)]`, unsatisfiable preconditions (for example requiring `n < 0` for an unsigned integer), and `#[ensures(true)]` all make the conclusion meaningless. Check that the precondition really has a model (run tests with at least a few inputs satisfying it).
- **Do not silently weaken the specification.** Changing "the result equals `a + b`" to "the result is nonnegative" may make the proof pass, but it does not prove that the functionality the user wants is correct. If the implementation conflicts with the requirements, stop and explain the counterexample and trade-offs to the user.
- **Do not use `#[trusted]` to hide failures.** `#[trusted]` functions generate no verification conditions and assume their contract holds; a `#[trusted] proof_assert!` becomes an axiom for subsequent code. Use it only when the user explicitly accepts that trust boundary (for example, an external unverified library or a cryptographic primitive not yet proved), and list each item in the report. For third-party macro-generated code (such as `bitflags!`), isolate it in a dedicated trusted module and never include your own business logic there; floating-point conversion functions unsupported by Creusot (`IntToFloat`) may likewise be isolated and reported.
- **Do not use `#[opaque]`/`dead` to evade properties that should be proved.** `opaque` is a legitimate abstraction tool (for example, hiding a large model as an axiomatized function), but hidden definitions/contracts likewise belong to the trust boundary, and you must be able to explain why that is reasonable.
- **Do not write `ensures` as a simple copy of a loop invariant without checking whether it expresses functional correctness.** Invariants should help prove the postcondition, not replace it.
- **Do not confuse partial correctness with total correctness.** Without `#[check(terminates)]`, you cannot tell the user "the program is proved to always terminate". `#[trusted(terminates)]` goes even further and skips termination checking.
- **Do not ignore known limitations.** `Vec` growth may panic due to capacity overflow; proofs are valid only under the current target architecture and toolchain version; `usize` width, `repr(Rust)` layout, and overflow semantics all depend on the architecture/compiler options.
- **Do not silently change code semantics to accommodate the proof.** Changing `+` to `wrapping_add`, narrowing a type, or adding an `if` branch all modify the program being verified; you must confirm that this is still the implementation the user wants and explain it in the report.

## 7. Checks Before Finishing

- [ ] `cargo creusot --only=coma` succeeds (otherwise do not start interpreting proof failures).
- [ ] The final full `cargo creusot` succeeds on all modified goals; record versions and commands. If any selective `--only=prove` pattern was used, confirm with `--dry-run-why3find` that it matched real files.
- [ ] Ordinary builds/tests still pass without Creusot installed (`cargo test`, normal `cargo build`, and cross/no_std checks if applicable); no `#[logic]` helper import breaks non-Creusot compilation.
- [ ] Public API changes made for verifier compatibility (e.g. `&dyn T` -> `R: T + ?Sized`) and new preconditions documenting previously unspecified invalid inputs are reported.
- [ ] Every `requires` is a genuine requirement constraint, not a vacuous/overly strong condition added for the proof.
- [ ] Every `ensures` can rule out incorrect implementations; `ensures(true)` is absent (unless it is only a temporary contract to make the stable version compile, and this has been explained).
- [ ] Loop invariants cover entry, preservation, and exit alike; `produced` is used correctly in `for` loops.
- [ ] Old-value/final-value semantics (`snapshot!`, `*`, `^`) are correct; overflow/out-of-bounds/division by zero are either proved impossible or have explicit semantics documented in the specification.
- [ ] All `#[trusted]`, trusted `proof_assert!`, `#[opaque]`, `#[unspecified]`, and extra axioms are listed and explained.
- [ ] If termination is claimed, the relevant functions/loops have `#[check(terminates)]` and a successfully proved `#[variant]`.
- [ ] Commands not run, goals not verified, or missing tool environments are clearly marked in the final response.
- [ ] If an erasure check is needed, `cargo creusot --erasure-check` has been run (prepare across crates as required).
