# Language and Contracts Reference

This file corresponds to the "Basic concepts / Pearlite / Logic functions / View / Snapshots / Ghost code / Type invariants" chapters of the Creusot guide, targets `v0.16.0`, and notes differences in the dev version. In a project, start with `use creusot_std::prelude::*;`; `Int`, `Seq`, `OrdLogic`, `Invariant`, `View`, `DeepModel`, `Snapshot`, `Ghost`, and common attributes are all in the prelude.

## Table of Contents

- [1. Runtime Values and Logical Values](#1-runtime-values-and-logical-values)
- [2. requires and ensures](#2-requires-and-ensures)
- [3. Loop Invariants and Variants](#3-loop-invariants-and-variants)
- [4. Pearlite Quick Reference](#4-pearlite-quick-reference)
- [5. Logic Functions, Lemmas, and Laws](#5-logic-functions-lemmas-and-laws)
- [6. View, DeepModel, and Logical Containers](#6-view-deepmodel-and-logical-containers)
- [7. Snapshot and Ghost](#7-snapshot-and-ghost)
- [8. Type Invariants](#8-type-invariants)
- [9. Trait Contracts (dev Guide)](#9-trait-contracts-dev-guide)
- [10. Trust, Erasure, and Limitations](#10-trust-erasure-and-limitations)

## 1. Runtime Values and Logical Values

Values in a Rust program (machine integers, slices, `&mut T`) and mathematical values in specifications are connected by the **view operator `@`**:

| Rust value | Logical value after `@` | Notes |
| --- | --- | --- |
| `i32`, `u64`, `usize`, ... | `Int` | Unbounded integers whose operations do not overflow; suitable for writing specifications |
| `[T]`, `&[T]`, `Vec<T>`, `&mut [T]` | `Seq<T>` | Finite sequence; `len()` returns `Int`, indexed with `Int` |
| `&mut T` | The current value and final value are obtained with `*x` and `^x` respectively | `^x` is the prophecy, see below |
| `Snapshot<T>` | Model of `T` | Remembers past values; exists only in logic |
| `Ghost<T>` | Model of `T` | A "zero-runtime-size" value used only for proofs |
| `bool`, structs, enums, tuples | Themselves / the corresponding logical structure | Use `View` for custom models; `DeepModel` for deep comparison |

Key differences:

- `x@ + 1` in a specification is `Int` addition and does not overflow; `x + 1` in code is machine integer addition and generates overflow proof obligations. Writing `x@ < i64::MAX@` in the precondition is precisely to keep `x + 1` in code from overflowing.
- In general, specifications about mutable references involve two values: `*x` is the current value on entry to the function, and `^x` is the final value when the function returns. For a slice parameter `v: &mut [T]`, `v@` is the initial contents and `(^v)@` is the final contents; writing `(*v)@` also denotes the initial contents. Keep to one notation within a function.
- For a shared reference `&T`, because Rust's "shared means immutable" rule applies, its model is the same as that of `T`. When analyzing a function, the bodies of other functions are invisible by default and only their contracts can be seen; logic functions are the exception: function bodies are visible within the same module, while across modules `#[logic(open)]` is needed to unfold the body.

### Mutable Borrows and Prophecy (Final Reborrow)

In logic, `&mut T` is not just a "current value": it also has a final value (prophecy). When a mutable borrow is created, the final value is first treated as an arbitrary value yet to be determined; when the borrow ends (resolves), the constraint "current value == final value" is added. This is where `^x` comes from.

In logic, each reborrow also receives an identity (id), but in a **final reborrow** (final reborrow, i.e. the original borrow's final value depends only on this reborrow), the new borrow can inherit the original borrow's id. Therefore the identity function and field reborrows can prove that "the returned borrow is the original borrow":

```rust
#[ensures(result == x)]
fn identity<T>(x: &mut T) -> &mut T {
    x
}
```

```rust
let mut pair = (1, 2);
let mut borrow = &mut pair;
let borrow_0 = &mut borrow.0;
proof_assert!(borrow_0 == &mut borrow.0); // provable: borrow is not used afterwards
```

Conversely, if the original borrow is used again after a reborrow, or a sub-borrow is taken via a runtime index, it is not a final reborrow and the two borrows cannot be asserted equal:

```rust
let mut i = 0;
let borrow = &mut i;
let reborrow = &mut *borrow;
*borrow = 1;
proof_assert!(borrow == reborrow); // not provable: borrow's final value is already 1 and unrelated to reborrow
```

When writing a function that returns `&mut`, if the implementation returns the parameter as-is (including returning a field reborrow), use `#[ensures(result == x)]` / the corresponding reborrow expression; if more complex ownership-transfer reasoning is needed, consult the Mutable borrows chapter of the guide first, and do not invent assertions about borrow provenance out of thin air.

## 2. requires and ensures

Multiple `#[requires]` / `#[ensures]` are equivalent to a conjunction. The caller is responsible for proving the callee's `requires`; the callee is responsible for proving its own `ensures`.

```rust
use creusot_std::prelude::*;

#[requires(x@ < i64::MAX@)]
#[ensures(result@ == x@ + 1)]
pub fn add_one(x: i64) -> i64 {
    x + 1
}
```

- The return value is called `result` by default. It can also be renamed using a closure form, or destructured with an irrefutable pattern:

```rust
#[ensures(|resultat| v@[0] == resultat)]
#[ensures(|(fst, snd)| fst <= snd)]
```

- Specifications with a `&mut` parameter must describe both the old value and the final value:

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

- When modifying a slice/Vec, give both the length or frame condition (the parts that did not change) and the relation on the final contents:

```rust
#[ensures((^v)@.len() == v@.len())]
#[ensures(forall<i> 0 <= i && i < v@.len() ==> (^v)@[i]@ == 0)]
pub fn all_zero(v: &mut [u32]) { /* ... */ }
```

- Specifications must be "strong enough": `#[requires(false)]` makes any postcondition hold vacuously; `#[ensures(true)]` says nothing; stuffing the result directly into the precondition (e.g. `requires(n == 0)` merely to make some special case easy to prove) excludes inputs the user actually cares about. After writing, ask: can an obviously incorrect implementation still satisfy this contract? If so, the contract is not strong enough.
- Constants can also carry specifications of the form `#[ensures(C@ > 24)]`, in which case the constant's own name is used instead of `result` (from the `creusot-std` macro documentation).

## 3. Loop Invariants and Variants

Loops (`while`, `for`, `loop`) have the default invariant `true`, so you usually cannot see the loop body's effects or the state after exit. Use `#[invariant(...)]` to split the proof into multiple assertions, reducing verification to three things:

1. Establish the invariant before entering the loop (assuming only `requires`);
2. Assuming "invariant and loop condition true", the invariant is preserved after executing the loop body (while also proving that there is no overflow/out-of-bounds access/division by zero inside);
3. On exit, assuming "invariant and loop condition false", combine with the code after the loop to prove `ensures`.

The full example from the guide tutorial:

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

Checklist for writing invariants:

- **Bounds**: lower and upper bounds of index variables, overflow bounds for accumulation/multiplication, non-zero conditions.
- **State equalities**: the relationship between the accumulator and the loop variable (`sum@ == i@ * (i@ + 1) / 2`).
- **Frame conditions**: unchanged lengths, permutation relation of old contents, unchanged prefixes/suffixes.
- **Quantified properties**: the processed prefix is sorted, all elements produced so far satisfy some property.
- **Initialization**: every invariant actually holds at loop entry from the initialization code.
- **Exit**: the invariant + `!condition` suffices to derive the later assertions and the final `ensures`.

### for Loops and produced

The invariant of a `for` loop cannot reference the loop variable before it is bound; Creusot provides a special variable `produced` denoting the sequence of elements produced by the iterator so far. The `for` version in the guide:

```rust
#[requires(n@ * (n@ + 1) / 2 <= u64::MAX@)]
#[ensures(result@ == n@ * (n@ + 1) / 2)]
pub fn sum_up_to(n: u64) -> u64 {
    let mut sum = 0;
    #[invariant(sum@ * 2 == produced.len() * (produced.len() + 1))]
    for i in 1..=n {
        sum += i;
    }
    sum
}
```

Here the multiplication form avoids the solver having to handle division (the guide explicitly mentions that division may make the proof get stuck). `produced.len()` is the number of elements produced so far; for iterators that yield mutable references such as `v.iter_mut()`, `produced[i]` is the `i`-th produced reference and `^produced[i]` is its final value (see the `all_zero` and `Shuffle` examples in the tutorial).

### Loop Attributes and Stable Compilation

- Whenever a function has `#[invariant]`, it should also have `#[requires]` or `#[ensures]`. Otherwise, when compiling normally with stable Rust, attributes on loops may trigger `error[E0658]: attributes on expressions are experimental`. When there are no other requirements, adding `#[ensures(true)]` is enough for the macro to strip the loop attributes during normal compilation.
- **Termination**: `#[variant(EXPR)]` can annotate a loop or a recursive function, denoting a well-founded quantity that strictly decreases on each iteration/recursion (the type must implement `WellFounded`). Ordinary functions prove partial correctness by default; `#[check(terminates)]` is needed to prove termination. A function marked `#[check(terminates)]` can only call functions that also terminate, loops must carry `#[variant]`, direct recursion must carry `#[variant]`, and mutual recursion is currently unsupported. `#[trusted(terminates)]` skips the termination check but enters the trust boundary.

## 4. Pearlite Quick Reference

Pearlite is the pure, immutable logic language appearing in `requires`, `ensures`, `invariant`, `variant`, `proof_assert!`, and `pearlite!{}`. Common syntax:

| Syntax | Meaning |
| --- | --- |
| `forall<i: Int> 0 <= i && i < s.len() ==> s[i] == 0` | Universal quantifier; `==>` is implication (`=>` is already used by Rust) |
| `forall<i, j> ...` / `forall(|i: Int| ...)` | Multiple bindings / closure-style bindings |
| `exists<i: Int> ...` | Existential quantifier |
| `==`, `!=`, `&&`, `\|\|`, `!` | Logical equality, inequality, and connectives; in logic functions `==` is logical equality, not `PartialEq::eq` |
| `@` | Takes the view, e.g. `x@`, `v@` |
| `*x`, `^x` | Current/final value of a mutable borrow; ordinary `#[logic]` functions cannot use `^`, see `#[logic(prophetic)]` |
| `match`, `if`, `let`, tuple/struct/enum construction, projection, casts | Pure functional fragment, usable for writing readable specifications |
| `pearlite! { ... }` | Enables Pearlite syntax such as `forall` and `==>` inside a `#[logic]` function body |

Quantifier details:

```rust
#[requires(forall<i: Int> i >= 0 && i < list@.len() ==> list@[i] == 0)]
fn requires_all_zeros(list: &[i32]) { }
```

- When binding an index in a quantifier with `Int`, write `s[i]` directly; if bound as `usize` (e.g. `forall<i: usize>`), write the logical sequence index as `i@`, e.g. `arr[i@]`. When unsure, write the type annotation explicitly.
- Quantifiers must guard the variable range with `==>`, e.g. `0 <= i && i < s.len() ==> ...`; otherwise they claim the property for all integers.
- Stability note: `==` in `#[logic]` functions is logical equality and does not require `PartialEq`; only `==` in program code is Rust's `PartialEq`.
- `proof_assert!(expr)` inserts a proof-only assertion anywhere in code, useful for debugging or giving the solver an intermediate fact; it must be a Pearlite expression returning `bool`.

## 5. Logic Functions, Lemmas, and Laws

`#[logic]` functions can only be used by other logic functions, specifications, `snapshot!`, and `proof_assert!`, and cannot be called at ordinary runtime; conversely, logic functions cannot call program functions. They are written in ordinary Rust syntax, but operations are interpreted with logical semantics; add `pearlite!{}` when quantifiers are needed.

```rust
#[logic(open)]
pub fn sorted_range<T: OrdLogic>(s: Seq<T>, l: Int, u: Int) -> bool {
    pearlite! {
        forall<i, j> l <= i && i < j && j < u ==> s[i] <= s[j]
    }
}

#[logic(open)]
pub fn sorted<T: OrdLogic>(s: Seq<T>) -> bool {
    sorted_range(s, 0, s.len())
}
```

### Attributes

- **`open`**: By default a logic function is only "open" (body visible) within the module where it is defined; outside the module only its specification is visible. When using its return value in a specification across modules, write `#[logic(open)]` if you want the solver to unfold the body (visibility can also be controlled with `open(super)` and `open(crate)`). The body of an `open` function can only reference symbols/fields visible at the corresponding location; for internal helpers, use `#[logic(open(crate))]` or ensure helpers/fields have visibility at least as high as the open function (including recursive self-calls) to avoid "cannot make transparent ... less-visible item" errors. In a private module, internal `pub(crate)` struct fields referenced from an open logic function may need `pub(super)`/`pub` or a logic accessor.
- **Normal-build erasure of logic items**: `#[logic]` functions are removed in ordinary non-Creusot builds. Never `use crate::some_logic_fn` from ordinary code/spec-free modules; refer to them by qualified path inside specs/logic functions or gate imports with `#[cfg(creusot)]`. `#[constant(eval)]` on constants referenced by specs (and importing the `constant` attribute inside nested modules) exposes their values; unit conversions such as `From<u8>` may also need `ensures` to expose raw-byte relations.
- **Private fields in specs**: public function contracts cannot name private fields directly (Creusot can emit invalid `ERROR_UNBOUND_field` Coma). Define `#[logic]` accessor functions in the defining module and use those in specs/type invariants.
- **`opaque` / `dead`**: `#[logic(opaque)]` makes a logic function completely non-unfoldable, even within the same module; it cannot then have specifications that depend on the body, and the body uses the special keyword `dead` to indicate no implementation. `#[opaque]` can also be used on type declarations to make them abstract types.
- **`prophetic`**: By default logic functions cannot observe `^` (the prophecy of a mutable borrow's final value), or soundness could be broken. Mark them `#[logic(prophetic)]` when needed; such functions cannot be used in `snapshot!` and cannot be called by ordinary logic functions.
- **`inline`**: `#[logic(inline)]` is an inlining hint to the solver, commonly used for short definitions such as type invariants; the guide's Linked List example uses it.
- **Recursion**: Logic functions must terminate. Structural recursion (recursing only on substructures after `match`) is accepted automatically; otherwise add `#[variant(EXPR)]` and prove that it strictly decreases on each recursive call. Mutual recursion is currently unsupported. **Practical warning**: a recursive `#[logic(open)]` function over a symbolic-length `Seq` (e.g. sum/lookup over `options`) can make SMT proof search unfold forever and time out *all* goals in the calling function, even unrelated invariants. Prefer non-recursive bounded unrollings (small fixed bounds), ghost `Seq` witnesses for prefix sums, or a separate validator function when designing specifications.

### Lemmas

Lemmas are logic functions where "the value does not matter, the specification does"; their bodies are usually empty or contain only proof hints:

```rust
#[logic]
#[requires(x + y > 0)]
#[ensures(x > 0 || y > 0)]
fn add_gt_zero(x: Int, y: Int) {}

#[logic]
#[requires(x + y > 0)]
#[ensures(x > 0 || y > 0)]
fn add_gt_zero_guided(x: Int, y: Int) {
    if x > 0 {} else {
        proof_assert!(y >= x + y);
    }
}
```

- Call lemmas in logic functions/proofs when needed to bring them into context: `let _ = add_gt_zero(x, y);`.
- In program functions, you can use `let _ = snapshot! { lemma(args) };` to introduce a logic function's postcondition (the snapshot behavior in creusot-std 0.14+; the tutorial's `sum_slice_lemma` uses it this way). More complex proofs are often packaged as ordinary helper functions with contracts (such as `sum_slice_lemma`) for callers to use.
- It is fine that lemmas are opaque by default outside their module, since users only need their `requires`/`ensures`; but if a specification directly unfolds a predicate returning `bool`, change it to `#[logic(open)]`.

### Laws (law)

A trait's logic functions can be marked `#[logic(law)]`: as soon as some function of the same trait is used, the law is automatically imported into the proof context.

```rust
trait Commutative: Sized {
    #[logic]
    fn op(self, other: Self) -> Self;

    #[logic(law)]
    #[ensures(self.op(other) == other.op(self))]
    fn commutative(self, other: Self);
}

#[logic]
fn foo<T: Commutative>(x: T, y: T) {
    let z = x.op(y);
    proof_assert!(z == y.op(x)); // law is automatically available
}
```

The guide warns: if the law in a concrete implementation is trivial, automatically loading it may pollute the context rather than help the proof. The guide's workaround is to omit `law` when implementing the trait: when Creusot can resolve a trait reference to this concrete implementation, the automatic loading mechanism is turned off.

## 6. View, DeepModel, and Logical Containers

### View: Mapping Types to Logical Models

`View` maps Rust types to the logical models used in specifications; `@` is syntactic sugar for `.view()`.

```rust
pub struct MyPair<T, U> {
    pub fst: T,
    pub snd: U,
}

impl<T, U> View for MyPair<T, U> {
    type ViewTy = (T, U);

    #[logic(open)]
    fn view(self) -> Self::ViewTy {
        (self.fst, self.snd)
    }
}

#[ensures(result@ == (a, b))]
pub fn my_pair<T, U>(a: T, b: U) -> MyPair<T, U> {
    MyPair { fst: a, snd: b }
}
```

(In the guide's example code `MyPair(a, b)` does not match the named-field declaration; here it has been changed to a struct literal.)

### DeepModel and OrdLogic

When proving generic containers, sorting, and `Eq`/`Ord`-related properties, the logical layer compares **deep models** of values:

- `DeepModel`: `deep_model(self) -> Self::DeepModelTy`, recursively reaching the models of fields (e.g. the model of `Vec<T>` is `Seq<T::DeepModelTy>`).
- `OrdLogic` / `PartialOrdLogic`: total/partial order comparison at the logical layer; symbols such as `<=` are interpreted by it in `#[logic]`/Pearlite.
- Typical bounds for generic sorting:

```rust
#[ensures(sorted((^v).deep_model()))]
#[ensures((^v)@.permutation_of(v@))]
pub fn gnome_sort<T: Ord + DeepModel>(v: &mut [T])
where
    T::DeepModelTy: OrdLogic,
{ /* ... */ }
```

- Custom structs can use derive to generate the deep model and logical comparisons:

```rust
use creusot_std::{
    prelude::*,
    std::cmp::{PartialEq, Ord, PartialOrd},
};

#[derive(Copy, Clone, Eq, PartialEq, Ord, PartialOrd, DeepModel)]
#[DeepModelTy(derive(OrdLogic, PartialOrdLogic))]
pub struct Point {
    pub x: i32,
    pub y: i32,
}
```

(From the `DeepModel` documentation of `creusot-std`; if fields/visibility are complex, hand-write `DeepModel` per the documentation.)

Practical `cfg(creusot)` notes:

- Under Creusot mode, core `PartialEq` specifications require `DeepModel`; every type deriving `PartialEq`/`Eq` also needs `DeepModel` (or a manual impl), otherwise compilation/proofs fail with `T: DeepModel is not satisfied`.
- Prefer Creusot's derive macros for your own `Clone`, `Default`, `PartialEq`/`Eq`, `PartialOrd`/`Ord` types (import from `creusot_std::std::{clone::Clone, cmp::{Eq, PartialEq}, default::Default}`) so specs are generated instead of producing `__refines` failures. Avoid glob-importing the full prelude in modules containing third-party macro-generated structs such as `bitflags!`, because it shadows standard derives and can break macro hygiene.
- `Debug`/`Hash` standard derives call contractless core formatting/hashing methods and usually fail in Creusot mode. Manual `#[trusted]` impls are appropriate only as an explicit, reported boundary when formatting/hashing are not part of the correctness claim.
- `DeepModel` derive may create public helper model types; combine with `#![cfg_attr(creusot, allow(missing_docs, dead_code))]` if the crate denies those lints.

### Logical Containers

Common logical types are in `creusot_std::logic` (most of them brought in via the prelude):

- `Seq<T>`: sequence, with `len()`, indexing `s[i]` (`i: Int`), slicing `s[l..u]`, `push_back`, `pop_front`, `concat`, `map`, `subsequence`/`permutation_of`, etc. `permutation_of` is the common specification for expressing "sorting does not change the multiset"; for the methods actually available, refer to the current version's `doc.creusot.rs`.
- `FMap<K, V>`, `FSet<T>`: maps and sets, used for ghost state or abstract models; in `v0.16.0`, `FMap::new()`/`FSet::new()` likewise return `Ghost<...>` and are operated on via ghost methods inside `ghost!` (see below for the naming differences).
- `Int`: mathematical integers; literal suffixes such as `42int` are used to explicitly construct `Int` in `ghost!` code.

## 7. Snapshot and Ghost

### Snapshot: Zero-Sized, Read-Only, Remembers Old Values

`snapshot!` exists only in logic and does not take ownership; at runtime it is equivalent to `()`; `Snapshot<T>` is a zero-sized type whose view equals the view of `T`.

```rust
let s = snapshot!(x);
x = 2;
proof_assert!(*s == 1i32); // read the snapshot's old value in logic
```

The most common way to save the old slice in a loop:

```rust
pub fn gnome_sort<T: Ord + DeepModel>(v: &mut [T])
where
    T::DeepModelTy: OrdLogic,
{
    let old_v = snapshot! { v };
    let mut i = 0;
    #[invariant(v@.permutation_of(old_v@))]
    while i < v.len() { /* ... */ }
}
```

`old_v@` is the saved old sequence. In upstream `v0.16.0`, both `examples/gnome_sort.rs` and `examples/insertion_sort.rs` use `old_v@`/`original@` directly with `permutation_of` against the current slice; the guide's gnome sort page writes `(**old_v)@` (dereference `Snapshot`, then dereference `&mut`, then take the view), which also denotes the old sequence. Both forms appear in upstream examples; just keep the style consistent within the project, and if `--only=coma` reports a type mismatch for `old_v@`, change it to `(**old_v)@` or use `snapshot!(*array)` followed by `original@`. Do not mix multiple snapshot shapes within one proof.

### Ghost: Executable Proof Code

`ghost!` blocks and `Ghost<T>` are the "owning version" of `snapshot!` / `Snapshot<T>`. In ordinary execution `Ghost<T>` is an empty type; `ghost!` blocks are type-checked like Rust code but erased.

```rust
let mut g = ghost!(50);
ghost! {
    *g *= 2;
};
proof_assert!(g@ == 100);
```

Constraints on `ghost!` (guide):

- Ghost code must terminate, and called functions must be marked `#[check(ghost)]` (they also must not panic).
- Reading an outer variable: the variable must be `Ghost<T>` or implement `Copy`.
- Writing an outer variable: the variable must be `Ghost<T>` or `Snapshot<T>`.
- The value of the block is automatically wrapped with `Ghost::new`.
- `Ghost<T>` cannot be dereferenced in ordinary (non-ghost) code; its view is the same as `T`, so `g@` can be used directly. Create ghost values with `ghost!(...)`, `ghost!`, or constructors marked `#[check(ghost)]` (such as `Seq::new()`), and put actual operations inside a `ghost!` block.
- `ghost!` parses ordinary Rust expressions: the `@` view operator is **not** accepted inside it (e.g. `seq.push_front(balance@)` is a syntax error), and logic-only constructors such as `Seq::singleton`/`Seq::create` cannot be called there (`called logic function ... in program context`). For runtime values, use `Ghost<Seq<i64>> = Seq::new()` and pass ordinary `i64` values to `push_front`/`push_back`; in specs `prefix@` on `Ghost<Seq<i64>>` yields `Seq<Int>` via `View`.

Use `Seq`, `FMap`, `FSet` rather than `Vec`/`HashMap`/`HashSet` for ghost containers (their growth and finite memory would lead to unsound reasoning):

```rust
use creusot_std::prelude::*;

let mut s: Ghost<Seq<Int>> = Seq::new();
ghost! {
    s.push_back(42int);
    s.push_back(58int);
    let x = 42int + 58int;
    assert!(x == 100int);
    proof_assert!(s.len() == 2 && s[0] == 42int);
}
```

In `v0.16.0` and the master sources/tests checked at the time of review, `Seq::new()`, `FMap::new()`, and `FSet::new()` return `Ghost<...>`; methods such as `push_back`, `len`, `get`, `get_mut` marked `#[check(ghost)]` are called inside `ghost!` blocks through `Ghost`'s auto-deref (these methods cannot be called in ordinary programs). Note: the guide's Ghost structures page and some tutorial code use names with a `_ghost` suffix (e.g. `push_ghost`, `len_ghost`, `get_mut_ghost`); whether those names are provided in the local version is subject to `cargo creusot --only=coma` and the installed version's API documentation. `Int` operations in `ghost!` blocks use `int`-suffixed literals; `len()` on ghost containers returns `Int`.

### Ghost Permissions and unsafe Raw Pointers

When verifying raw pointers (e.g. a linked list with `first`/`last`), Creusot uses ghost permissions such as `Perm<*const T>` / `Perm<*mut T>` to represent "this pointer points to some valid memory, and the current thread has permission to access it". Typical approach (the guide's Linked List tutorial):

1. Add a `Ghost<Seq<Perm<*const Link<T>>>>` field to the data type to store the permission for each link.
2. Use `Perm::from_box(boxed)` to obtain both the pointer and the permission at allocation time; `Perm::as_mut(ptr, perm)` turns a raw pointer into a permission-protected `&mut`; `Perm::to_box(ptr, perm)` restores the `Box` when taking back ownership.
3. Use `Invariant` to write a type invariant relating the `first`/`last` pointers, each `Link.next`, and the permission sequence: `ward()` returns a reference to the protected pointer (`&*const T`), and `val()` returns the currently pointed-to value.
4. Use `View` to map the linked list to `Seq<T>` (e.g. `.map(|p| p.val().value)` over the permission sequence), after which contracts are written as for an ordinary sequence.
5. Operate on the permission sequence in `ghost!`. In the `v0.16.0` source, `Ghost<Seq<_>>` auto-derefs to ghost methods such as `len`, `get_mut`, `push_back`, `pop_front` (the guide's Linked List page writes `len_ghost`, `get_mut_ghost`, etc.; the naming difference is subject to the local version).

This is not a topic that can be covered in a few lines; when encountering `unsafe`/raw pointers/interior mutability, first read the guide's Linked List tutorial and the API documentation for `Perm` and `PCell`, and do not use `#[trusted]` to hide unproven safety conditions.

## 8. Type Invariants

The `Invariant` trait attaches the logical predicate `fn invariant(self) -> bool` to a type:

```rust
use creusot_std::prelude::*;

pub struct SumTo10(i32, i32);

impl Invariant for SumTo10 {
    #[logic]
    fn invariant(self) -> bool {
        pearlite! { self.0@ + self.1@ == 10 }
    }
}

impl SumTo10 {
    #[requires(x@ + y@ == 10)]
    // Creusot automatically adds: #[ensures(invariant(result))]
    pub fn new(x: i32, y: i32) -> Self {
        SumTo10(x, y)
    }

    // Creusot automatically adds: #[requires(invariant(self))]
    #[ensures(result@ == 10)]
    pub fn sum(self) -> i32 {
        self.0 + self.1
    }
}
```

- **Function boundaries**: a parameter's `inv(arg)` is an extra precondition and the return value's `inv(result)` is an extra postcondition, so the caller must prove that inputs are well-formed, and the callee must prove that the return value is well-formed.
- **Helper constructors**: when a private helper constructs a type with an invariant, its own preconditions must carry every fact needed to establish the invariant (e.g. header byte equality and non-empty/flag facts); callers' earlier branches are not visible inside the helper proof.
- **Mutable borrows**: a function may temporarily break the invariant within certain limits, as long as it is restored before each value is observed by another function and at the end of the mutable borrow's lifetime. When creating a `&mut`, Creusot may prophetically assume `inv(^r)`, and at the end of the borrow's lifetime it requires proving `inv(*r)` (at which point `*r == ^r`), which makes reasoning about final values easier.
- **Private fields**: type invariants may refer to private fields, but public function contracts should access them through `#[logic]` accessors to avoid invalid Coma names in public contracts.
- **Structural invariants**: without an explicit `Invariant`, composite types automatically get a structural invariant: `true` for primitive types, `inv(*x) && inv(^x)` for `&mut Foo`, `inv(*x)` for `&Foo`/`Box<Foo>`, field-wise conjunction for tuples/structs, per-branch for enums, and for all elements for `Vec<Foo>`. The default invariant for raw pointers `*const Foo`/`*mut Foo` is `true`.
- **Logic functions do not get type invariants**: `#[logic]` functions' pre/postconditions do not automatically get `inv` for parameters/return values. Therefore do not treat "the type is always well-formed" as a default assumption for logic functions; when needed, state the relevant properties explicitly in the logic function's preconditions, or first establish the facts through a program function with an `Invariant` bound.

## 9. Trait Contracts (dev Guide)

> The `v0.16.0` guide does not include this section; the dev/master guide adds refinement and inheritance rules for trait contracts. Before writing trait contracts on a `v0.16.0` project, first run `cargo creusot --only=coma` on the target version to verify support.

- **Refinement**: when a trait method declaration has contract `PRE_DECL`/`POST_DECL` and the implementation has `PRE_IMPL`/`POST_IMPL`, Creusot generates a refinement proof obligation (file `${METHOD_NAME}__refines.coma`):

```text
PRE_DECL ==> PRE_IMPL && (POST_IMPL ==> POST_DECL)
```

That is, the implementation may only accept more inputs than the declaration allows (weaker precondition), and its output must satisfy the declaration's postcondition (stronger postcondition). If the declaration's precondition is `true`, the implementation cannot add arbitrary stronger preconditions; conversely, when the declaration's precondition is `false`, the implementation may set any precondition.

- **Inheritance**: if an implementation method has no explicit contract at all (no `requires`, `ensures`, `variant`), it inherits the declaration's contract; no refinement obligation is generated, since it is trivially satisfied.
- **`#[unspecified]`**: placed on a declaration, it indicates there is no contract to inherit and no refinement is required. This is also useful for methods in external crates that have no specification.

## 10. Trust, Erasure, and Limitations

- `#[trusted]` makes Creusot generate no verification conditions for that declaration and simply assume its contract holds; it also skips `#[erasure]` checks. `#[trusted]` can also be placed on `proof_assert!`, turning it into an axiomatic assumption. These all belong to the trusted computing base (TCB); use them as little as possible and document them.
- For third-party macro-generated code (notably `bitflags!`), a dedicated `#[trusted] mod generated { ... }` re-exported by the parent can contain expansion noise and keep proof scope focused on your own logic. Never place business logic in that module; vendoring a dependency with minimal `cfg(creusot)` patches is another option, but record the diff and maintenance cost. Floating-point conversion helpers (`IntToFloat` unsupported by Creusot 0.16) and `dyn Trait` APIs may also require isolated trusted boundaries or source-compatible genericization (`R: Trait + ?Sized`).
- External trait calls without specs are treated as having an impossible precondition (`requires(false)` contractless warning). Use `extern_spec!` to declare the dependency trait methods as opaque panic-free operations, and explicitly state in the report that this does not prove hardware/device behavior; common contractless adapters such as `Result::map_err` can be wrapped in small verified match helpers.
- `#[erasure(f)]` is a bridge in the other direction: annotate a verified function `f2` with `#[erasure(f)]`, and Creusot erases `ghost!`, `snapshot!`, `Ghost`/`Snapshot` variables, `proof_assert!`, and contract attributes, replaces calls with the callees' erasure, and then compares under A-normal form whether the residual behavior of `f2` matches `f`. For detailed command-line usage, see [Tooling and Versions](tooling-and-versions.md#7-erasure-check).
- Pointer-related erasure rules: `Perm::as_ref(ptr)` erases to `&*ptr`, `Perm::as_mut(ptr)` erases to `&mut *ptr`, `Perm::from_ref(r)` erases to `r as *const T`, and `Perm::from_mut(r)` erases to `r as *mut T`.
- The default proof is partial correctness; `Vec` growth methods (`push`, `insert`, `extend`, etc.) may panic on capacity overflow, which current specifications do not rule out (zero-sized element `Vec` is a particularly easy blind spot to trigger); proofs target a specific architecture, and `usize::MAX` and `repr(Rust)` layout depend on the architecture. For the full list, see the guide's Known limitations and [Tooling and Versions](tooling-and-versions.md#8-known-limitations).
