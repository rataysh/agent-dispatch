# Third-party libraries

This repository contains no third-party code. `tools/agent-term` is built on your machine by `cargo`, which downloads these libraries from crates.io (versions: `tools/agent-term/Cargo.lock`). If you hand out the built program, keep their license notices; the texts are in each package.

| Library | License |
| --- | --- |
| arrayvec | MIT OR Apache-2.0 |
| itoa | MIT OR Apache-2.0 |
| libc | MIT OR Apache-2.0 |
| memchr | Unlicense OR MIT |
| proc-macro2 | MIT OR Apache-2.0 |
| quote | MIT OR Apache-2.0 |
| serde | MIT OR Apache-2.0 |
| serde_core | MIT OR Apache-2.0 |
| serde_derive | MIT OR Apache-2.0 |
| serde_json | MIT OR Apache-2.0 |
| syn | MIT OR Apache-2.0 |
| unicode-ident | (MIT OR Apache-2.0) AND Unicode-3.0 |
| unicode-width | MIT OR Apache-2.0 |
| vt100 | MIT |
| vte | Apache-2.0 OR MIT |
| zmij | MIT |

The Python tools use the standard library only. Orca (MIT) inspired the rules of agent states; none of its code is here.
