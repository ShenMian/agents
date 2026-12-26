# Verified Patterns

The code patterns below are drawn from or organized according to the upstream guide, the verified `src/solutions/` of `creusot-rs/tutorial`, and `examples/` from the `creusot` repository at `v0.16.0`, with APIs checked against the `v0.16.0` guide and source; Section 6 adds practical `no_std`/external-trait/parser integration patterns from project verification experience; the specification vocabulary in Section 5 is a consolidated summary, not the proof record of any single function. **After migrating to your project, architecture, or version, still rerun `cargo creusot`**; proofs may change with the version, solver, preconditions, or surrounding code.

## 1. Loops: Bounds + State Equality

### 1.1 Summing with a while Loop (Overflow Prevention)

```rust
use creusot_std::prelude::*;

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

- The precondition uses an **exact** triangular-number upper bound, which both guarantees that the final result does not overflow and gives the proof a sufficiently strong assumption. The tutorial's weaker `n@ < 1000` also verifies, but excludes inputs that could otherwise be supported.
- `i@ <= n@`: on entry `0 <= n`; in the loop body `i < n` gives `i + 1 <= n`, so `i += 1` does not overflow; on exit `!(i < n)` together with `i <= n` gives `i == n`.
- Equality invariant: it ties `sum` to `i`; the triangular-number upper bound from the precondition guarantees that `sum += i` does not overflow, and on exit the invariant directly becomes the `ensures`.
- If the requirement is "return the wrapped result for every `u64`", you cannot keep the plain `+` used here; change the update to an explicit `wrapping_add` and state the relation modulo `2^64` in the invariant and postcondition (see [Proof Debugging §3.5](proof-debugging.md#35-overflow-out-of-bounds-access-and-division-by-zero)). That requires a different proof; you cannot just weaken the `ensures`.

### 1.2 for Loops and produced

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

- The invariant cannot refer to `i` (it belongs to the loop body); use `produced.len()` for the number of completed iterations.
- The guide notes that `sum@ == produced.len() * (produced.len() + 1) / 2` may stall the solver because of the division; rewriting it as a multiplication equality makes it go through.

### 1.3 Iterating Over a Mutable Slice and Overwriting Every Element

```rust
#[ensures((^v)@.len() == v@.len())]
#[ensures(forall<i> 0 <= i && i < v@.len() ==> (^v)@[i]@ == 0)]
pub fn all_zero(v: &mut [u32]) {
    #[invariant(forall<i> 0 <= i && i < produced.len() ==> (^produced[i])@ == 0)]
    for x in v.iter_mut() {
        *x = 0;
    }
}
```

- For `v.iter_mut()`, `produced` holds each yielded `&mut u32`; `^produced[i]` is the **final** value of the `i`th element. At loop exit all elements have been yielded and set to zero.
- Length invariance is guaranteed by the iterator not modifying the length and is stated in `ensures`; if you have an ordinary loop that iterates by index, you usually just write `forall<i> 0 <= i && i < v@.len() ...` combined with the index bounds in the invariant.

## 2. Generic Slice Sorting: snapshot + Prefix Invariant

The full `gnome_sort` below comes from the verified solution to the tutorial's `ex1_gnome_sort`; it supports slices of any kind of `T: Ord + DeepModel` (not just integers).

```rust
use creusot_std::prelude::*;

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

#[ensures(sorted((^v).deep_model()))]
#[ensures((^v)@.permutation_of(v@))]
pub fn gnome_sort<T: Ord + DeepModel>(v: &mut [T])
where
    T::DeepModelTy: OrdLogic,
{
    let old_v = snapshot! { v };
    let mut i = 0;
    #[invariant(sorted_range(v.deep_model(), 0, i@))]
    #[invariant(v@.permutation_of(old_v@))]
    while i < v.len() {
        if i == 0 || v[i - 1] <= v[i] {
            i += 1;
        } else {
            v.swap(i - 1, i);
            i -= 1;
        }
    }
}
```

Key points:

- **Two independent postconditions**: sortedness and "is a permutation of the initial slice". The latter uses `Seq::permutation_of`, avoiding a hand-written, complicated multiset specification.
- **Old state**: `snapshot! { v }` freezes the initial slice before the loop; `old_v@` is the initial sequence and `v@` is the current sequence. The frame invariant `v@.permutation_of(old_v@)` says that the swap operation preserves the permutation relation.
- **Prefix invariant**: `sorted_range(v.deep_model(), 0, i@)` only requires the first `i` elements to be sorted. When `i == 0` the range is empty, so it holds automatically; each round either extends the sorted prefix or swaps the larger element to the right and decrements `i`, preserving the invariant in both branches; at exit `i == v.len()`, so the prefix is the whole slice.
- **Generic comparison**: `T: Ord + DeepModel` and `T::DeepModelTy: OrdLogic`; the specification uses `deep_model()` to obtain `Seq<T::DeepModelTy>`; marking `sorted`/`sorted_range` with `#[logic(open)]` lets other modules expand the predicates too.
- This version proves partial correctness of the functional specification; the guide leaves termination of `gnome_sort` as an advanced exercise. To prove termination, you need to find a decreasing measure for the outer loop (not `i`, since `i` moves back and forth) and add `#[check(terminates)]` and `#[variant]`.

## 3. Type Invariants: Construction and Usage Boundaries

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
    // Implicit postcondition: inv(result)
    pub fn new(x: i32, y: i32) -> Self {
        SumTo10(x, y)
    }

    // Implicit precondition: inv(self)
    #[ensures(result@ == 10)]
    pub fn sum(self) -> i32 {
        self.0 + self.1
    }
}
```

- `new` must prove that the value it returns satisfies the invariant, hence the `x@ + y@ == 10` precondition; if a caller cannot obtain it, the caller must prove it at the call site.
- `sum` automatically receives `inv(self)` as a precondition, so the function body can directly derive `self.0@ + self.1@ == 10`, and then use `ensures` to state externally that the result is 10.
- For a mutable borrow of a type with a type invariant, the function may temporarily break the invariant within limits, but must restore it before the borrow's lifetime ends or the value is observed by another function; see [Language and Contracts §8](language-and-contracts.md#8-type-invariants).

## 4. Ghost Code and Raw Pointer Permissions

### 4.1 Ghost Variables

```rust
let mut g = ghost!(50);
ghost! {
    *g *= 2;
};
proof_assert!(g@ == 100);
```

- `g` is `Ghost<i32>`, zero-sized at runtime; modifications inside `ghost!` are only used for the proof; `g@` yields its logical value.
- A `ghost!` block cannot call non-ghost functions (for example, `Vec::push` allocates memory and cannot be called). When you need mutable proof data, use `Ghost<Seq<_>>`/`Ghost<FMap<_, _>>`/`Ghost<FSet<_>>`: `Seq::new()` etc. return `Ghost`, and inside `ghost!` you call ghost methods such as `push_back` through auto-deref (some guide/tutorial pages write `push_ghost` etc.; see [Language and Contracts §7](language-and-contracts.md#7-snapshot-and-ghost)); write `Int` literals as `42int`.

#### Ghost sequences with runtime `i64` values and prefix-sum witnesses

For an aggregate over symbolic-length data, use a `ghost!` sequence rather than a recursive logic sum:

```rust
let mut prefix: Ghost<Seq<i64>> = Seq::new();
ghost! {
    prefix.push_back(0);          // initial prefix[0]
    // inside loop after updating a runtime i64 accumulator `diff`:
    // prefix.push_back(diff);
};
proof_assert!(prefix@.len() == i@ + 1);
proof_assert!(prefix@[i@] == diff@);
```

Practical details from real proofs:

- Do **not** write `prefix.push_front(balance@)` or pass `@`-view expressions inside `ghost!`: `ghost!` parses ordinary Rust expressions, so `@` there is a syntax error. Keep the ghost element type `i64`, pass the ordinary `Copy` runtime value (`balance`/`diff`), and use `prefix@` only in contracts/specs; `Ghost<Seq<i64>>`'s view is automatically `Seq<Int>` (elements converted through `View`).
- Do **not** call logic-only constructors (`Seq::singleton`, `Seq::create`) in ordinary or `ghost!` code (`called logic function ... in program context`). Start with `Seq::new()` and use `push_front`/`push_back`.
- Maintain loop invariants over the ghost sequence (length, endpoint value, bounded `forall` relating consecutive entries) rather than a recursive sum function. At the end, assert the non-recursive witness predicate and then the existential `ensures exists<prefix: Seq<Int>> ...` follows from the concrete ghost sequence.
- If these invariants are heavy, keep them out of large algorithm loops: put them in a dedicated checker helper (`solution_valid`) with a small context and a one-way `ensures result ==> witness_predicate(...)`; see §6.8.

### 4.2 Raw Pointer Writes

```rust
use creusot_std::{ghost::perm::Perm, prelude::*};

#[requires(ptr == *(*perm).ward())]
#[ensures(x == (^perm).val())]
#[ensures((*perm).ward() == (^perm).ward())]
pub unsafe fn write_ptr<T>(ptr: *const T, x: T, perm: Ghost<&mut Perm<*const T>>) {
    // SAFETY: the Perm permission guarantees that the pointer is valid and writable; Creusot verifies the usage condition
    let r = unsafe { Perm::as_mut(ptr as *mut T, perm) };
    *r = x;
}
```

- `Perm<*const T>` is a ghost permission: `.ward()` returns a reference to the pointer it guards (`&*const T`, so `*(*perm).ward()` is the `*const T`), and `.val()` is the currently pointed-to value. The precondition ties the raw pointer `ptr` to the permission's `ward`; after obtaining a permission-guarded `&mut T` via `Perm::as_mut(ptr as *mut T, perm)`, write `*r` as usual.
- The postconditions state both that the value in the final permission equals the written `x` and that the permission's pointer (`ward`) is unchanged.
- Complex data structures (e.g. a doubly linked list with `first`/`last`) store the permission sequence in a struct field of type `Ghost<Seq<Perm<*const Link<T>>>>`, use `Invariant` to relate the pointer chain to the permission sequence, and use `View` to map it to `Seq<T>` for the functional specification; for the full steps see the guide's [Linked list](https://guide.creusot.rs/tutorial/linked_list.html) and the tutorial's `ex2_linked_list`.

## 5. Specification Vocabulary

| Property to express | Specification form (adapt to context) | Notes |
| --- | --- | --- |
| Mutable borrow leaves the contents unchanged | `#[ensures((^v)@ == v@)]` | For `v: &mut [T]`; `v@` is the content on entry |
| Length unchanged | `#[ensures((^v)@.len() == v@.len())]` | Commonly used for slices/Vec |
| Final content is sorted | `#[ensures(sorted((^v)@))]` (concrete type) or `sorted((^v).deep_model())` (generic) | Sorting predicates are usually `#[logic(open)]` |
| Final content is a permutation of the initial content | `#[ensures((^v)@.permutation_of(v@))]` | Preserves the multiset; commonly used for swaps/sorting |
| All elements satisfy some property | `#[ensures(forall<i> 0 <= i && i < (^v)@.len() ==> (^v)@[i]@ == 0)]` | Quantifier plus range guard |
| Prefix/suffix unchanged | `forall<i> 0 <= i && i < k@ ==> (^v)@[i] == v@[i]` | Combine with the boundary condition `k <= len` |
| Some position/element exists | `exists<i> 0 <= i && i < s.len() && s[i] == x` | Do not write the existential quantifier as an outer universal |
| Relation between old and final values | `let old = snapshot! { v };` then use `old@` and `(^v)@` in `ensures`/`invariant` | The snapshot must be taken before mutation |
| Return value of success/failure branches | `match result { Ok(x) => ..., Err(e) => ... }` | Cover all branches; see the official `examples/binary_search.rs` |
| Each yielded element satisfies a property | `forall<i> 0 <= i && i < produced.len() ==> P(produced[i])` | For `for` loop invariants |
| Final value of each yielded element | `forall<i> 0 <= i && i < produced.len() ==> P(^produced[i])` | When the iterator yields mutable references |

## 6. Integration Patterns for `no_std` / External Traits / Parsers

### 6.1 Factor Multi-Branch Parsers into Helpers

When one function validates a header and decodes several layouts, split validation/dispatch from decoding helpers. Keep a shared logical postcondition predicate so the public behavior is stated in one place, and put explicit preconditions on each helper:

```rust
#[logic(open(crate))]
pub(crate) fn packet_spec(buffer: Seq<u8>, outcome: Result<Packet, Error>) -> bool {
    pearlite! { /* every successful/error-field relation */ }
}

#[ensures(packet_spec(buffer@, result))]
pub fn parse(buffer: &[u8]) -> Result<Packet, Error> {
    let header = Header::from(*buffer.first().ok_or(Error::InvalidData)?);
    if header.is_empty() { return Err(Error::InvalidData); }
    let len = header.packet_len();
    if buffer.len() < len || len == 1 { return Err(Error::InvalidData); }
    if header.is_high_resolution() {
        Ok(Self::parse_high_resolution(buffer, header))
    } else {
        Ok(Self::parse_standard(buffer, header))
    }
}

#[requires(buffer@.len() >= header_packet_len(header))]
#[requires(header_raw(header) == buffer@[0])]
#[requires(!header_is_empty(header))]
#[requires(header_is_high_resolution(header))]
#[ensures(packet_spec(buffer@, Ok(result)))]
fn parse_high_resolution(buffer: &[u8], header: Header) -> Self {
    // fixed-offset decode; proof_assert decoded formulas here
}
```

Practical rules from this pattern:

- The helper preconditions must include boundary/equality facts needed to reconstruct the result's `Invariant` (for example `!header_is_empty(header)`), not just the caller's earlier branch assumptions.
- Do not slice `buffer` before calling helpers if the public postcondition uses the original `buffer@`; extra bytes are ignored by fixed/limited indices, and this avoids slicing-view bridge obligations.
- Add `proof_assert!` for each derived slice index and decoded field; these facts also localize failures.
- If a conversion `From<u8> for Header` builds a value used by the spec, give it `#[ensures(header_raw(result) == byte)]`.

### 6.2 Private Fields via Logic Accessors

Do not mention private fields directly in `pub fn` contracts; Creusot may emit invalid `value.ERROR_UNBOUND_field` Coma names. Add opaque-by-default accessors in the defining module:

```rust
#[logic]
pub(crate) fn packet_temperature(p: Packet) -> i16 {
    p.temperature
}
```

Use `#[logic(open(crate))]` for internal predicates whose bodies must be unfoldable across crate modules, and remember that `#[logic]` items disappear in ordinary builds — do not `use` them from normal code.

### 6.3 External Hardware Traits and Contractless Adapters

Declare opaque dependency trait methods with `extern_spec!` so calls do not become `requires(false)`; then wrap common contractless adapters such as `Result::map_err` in a small verified helper:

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
        mod digital {
            trait OutputPin {
                fn set_low(&mut self) -> Result<(), Self::Error>;
                fn set_high(&mut self) -> Result<(), Self::Error>;
            }
        }
        mod delay {
            trait DelayNs {
                fn delay_ns(&mut self, ns: u32);
                fn delay_us(&mut self, us: u32);
                fn delay_ms(&mut self, ms: u32);
            }
        }
    }
}

fn spi_result<T, E>(output: Result<T, E>) -> Result<T, Error> {
    match output {
        Ok(value) => Ok(value),
        Err(_) => Err(Error::Spi),
    }
}
```

These specs establish only panic-free opaque calls, not device behavior/timing; report them as external assumptions. If an external `&mut self` call may modify unrelated fields, add frame `ensures` on intermediate helpers (e.g. bank selection preservation) instead of assuming preservation.

### 6.4 Bit-Level Operations and Constants

For byte masks and fields, define explicit logic predicates and use `#[bitwise_proof]` locally:

```rust
#[logic(open(crate))]
pub(crate) fn bit_is_set(value: u8, bit: Int) -> bool {
    pearlite! { 0 <= bit && bit < 8 && value.nth_bit(bit) }
}

#[bitwise_proof]
#[requires(offset@ < 8)]
#[ensures(forall<i: u8> i@ < 8 ==>
    (bit_is_set(result, i@) == (i@ < length@ && bit_is_set(value, i@ + offset@))))]
fn extract(value: u8, offset: u8, length: u8) -> u8 { /* ... */ }
```

- Mark spec-referenced constants with `#[constant(eval)]` (including inside nested `fields` modules where the attribute must be imported).
- Use `#[bitwise_proof]` on focused bit-manipulating functions; add `NthBitLogic` as needed. Avoid applying it blindly to large parsers, where it can make mixed array/slice/arithmetic proofs harder.

### 6.5 Third-Party Macro Code and Manual Trait Impls

- Put macro-generated implementation code (for example all `bitflags!` types) in a dedicated trusted module re-exported by the parent; never place handwritten business logic there.
- Under `cfg(creusot)`, standard `PartialEq`/`Eq` derives require `DeepModel`; use Creusot derive macros for your own types and avoid glob-importing `creusot_std::prelude::*` where third-party macros expand.
- `Debug` and `Hash` standard derives usually fail due contractless core formatting/hashing methods; manual `#[trusted]` impls are acceptable only as a documented out-of-scope boundary. Floating-point conversion methods (`IntToFloat` unsupported) likewise belong in a reported trusted boundary.

### 6.6 Specification for Standard-Library Methods (`extern_spec!`)

When verified code calls a standard method for which `creusot-std` has no contract (for example `String::push`/`push_str`/`with_capacity`), Creusot treats it as a contractless external call with an impossible precondition. Add an explicit `extern_spec!` in a small module (all erased in ordinary builds):

```rust
#[allow(unused_imports)]
use creusot_std::prelude::{View, ensures, extern_spec};

extern_spec! {
    impl String {
        #[ensures(result@ == Seq::empty())]
        fn new() -> String;

        #[ensures(result@ == Seq::empty())]
        fn with_capacity(capacity: usize) -> String;

        #[ensures((^self)@ == self@.snoc(c))]
        fn push(&mut self, c: char);

        #[ensures((^self)@ == self@.concat(s@))]
        fn push_str(&mut self, s: &str);
    }
}
```

- Use `#[ensures((^self)@ == ...)]` for `&mut self` methods; `String`'s view is `Seq<char>` (see [Language and Contracts §6](language-and-contracts.md#6-view-deepmodel-and-logical-containers)).
- These specifications are **trust assumptions about the standard library**, analogous to upstream `creusot-std` specs; list them in the trust-boundary report. They prove only what the spec states (e.g. output sequence, not memory allocation behavior).
- Under normal builds the `extern_spec!` macro expands to nothing; imports may need `#[allow(unused_imports)]` or `#[cfg(creusot)]`.
- Similar small specs are useful for formatting-free string/collection operations; avoid adding specs for behavior you cannot state faithfully (e.g. formatting methods with trait objects).

### 6.7 Mixed-Crate `cfg` Isolation Patterns

For existing crates with unverified image/IO/serde code, keep normal builds complete and isolate only the verification subset:

```rust
#[cfg(not(creusot))]
mod detect;                 // unsupported iterators/floats excluded from Creusot build
mod geometry;               // integer/verified subset compiled in both modes

#[cfg(not(creusot))]
pub use recognize::{RecognitionResult, RecognizeOptions, recognize};
```

Inside shared files:

```rust
#[derive(Clone, Copy, PartialEq, Eq)]
#[cfg_attr(not(creusot), derive(Serialize, Deserialize))]
#[cfg_attr(not(creusot), serde(rename_all = "snake_case"))]
pub enum Cell { /* ... */ }

// float-containing public type: keep normal PartialEq, omit under Creusot
#[derive(Debug, Clone, Copy)]
#[cfg_attr(not(creusot), derive(PartialEq))]
pub struct Grid { pub cell_width: f32, /* ... */ }

impl Grid {
    // private helper used by both builds instead of relying on PartialEq in Creusot
    pub(crate) fn same(self, other: Self) -> bool {
        self.cell_width == other.cell_width /* && other fields ... */
    }
}
```

- Gate both the derive and every helper attribute on fields/variants (`serde(...)`, `error(...)`), otherwise the attribute remains unknown under Creusot or normal builds lose serialization behavior.
- Do not derive `Debug`/`Hash` in the Creusot-only path if they fail due contractless formatting/hashing; gate them under `not(creusot)` and keep normal behavior unchanged.
- Gate imports used only by erased logic/specs, or use `#[allow(unused_imports)]`; use `#[cfg(creusot)]` for Creusot derive macro imports (`creusot_std::std::cmp::{Eq, PartialEq}`) where needed.
- If a type with `f32` fields needs equality inside verified code, use a field-wise helper (see `Grid::same`) rather than inventing `DeepModel`.

### 6.8 Wrapper + Validator Split for Heavy Postconditions

When a function's final specification needs an aggregate property over a large result (e.g. "sum of chosen option differences balances goals and boxes, with at least one box"):

```rust
// Main algorithm: structural invariants only (bounds, lengths, per-item membership)
fn solve_valid(options: &[ClusterOptions], player_on_goal: bool, forced: Option<...>)
    -> Option<(f32, Vec<ClassChoice>)> {
    // ... DP / reconstruction with minimal invariants ...
    Some((score, chosen))
}

// Small checker: heavy aggregate proof in its own small context
#[ensures(result ==> exists<prefix: Seq<Int>>
    prefix_sums(options@, chosen@, prefix)
    && prefix[options@.len()] == target
    && has_box(options@, chosen@))]
fn solution_valid(options: &[ClusterOptions], chosen: &[ClassChoice], player_on_goal: bool) -> bool {
    // scan at most 4 options per group, accumulate prefix witness in Ghost<Seq<i64>>
    // return false on malformed choice / imbalance / no box
}

pub(super) fn solve(...) -> Option<(f32, Vec<ClassChoice>)> {
    if !require_valid { return visual_best(options, forced); }
    let candidate = solve_valid(options, player_on_goal, forced);
    match candidate {
        Some((score, chosen)) => {
            if !solution_valid(options, &chosen, player_on_goal) { return None; }
            Some((score, chosen))
        }
        None => None,
    }
}
```

- The wrapper is trivial and gets the aggregate postcondition directly from the checker's contract; the algorithm helper only proves structural properties.
- This is an alternative to putting recursive/quantifier-heavy sums in the algorithm's loop invariants, which can make all its goals time out; see [Proof debugging §3.8](proof-debugging.md#38-recursive-logic-or-quantifier-heavy-context-causes-global-timeouts).
- Be honest: the checker adds real runtime work (small O(groups) scan) and may convert formerly malformed-internal-data behavior into `None`; test normal behavior/performance and report the change. Do not use a checker to hide a weak algorithm spec or skip validating the checker itself.

## 7. More Upstream Examples

- `examples/binary_search.rs` (v0.16.0): full branch specifications for `Result<usize, usize>` + loop invariants, demonstrating how to prove both "returns the correct index when found" and "returns the correct insertion point when not found".
- `examples/insertion_sort.rs`: nested `for`/`while` loops, `produced`, prefix sortedness, permutation preservation.
- `examples/all_zero.rs`: iterator invariants for `Vec<u32>` and `produced`.
- `guide/src/tutorial/linked_list.md` and tutorial `src/solutions/ex2_linked_list.rs`: combining `Perm`, `Ghost`, `Invariant`, and `View` to verify a linked list with raw pointers.
- Tutorial `src/solutions/ex0_examples.rs`: short verified examples of `swap`/`next_u32`/`all_zero`/`shuffle`/type invariants/`PCell`/`Perm`.
