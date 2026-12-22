//! The boundary with the operating system: terminals, sockets, processes, locks, access rights. Everything else in the program
//! calls only this module, so another system is one more file with the same functions. No such file — the build says so.

#[cfg(unix)]
mod unix;
#[cfg(unix)]
pub use unix::*;

#[cfg_attr(target_os = "macos", path = "macos.rs")]
#[cfg_attr(target_os = "linux", path = "linux.rs")]
mod own;
pub use own::{processes, same_user};

#[cfg(not(any(target_os = "macos", target_os = "linux")))]
compile_error!("agent-term works on macOS and Linux only");

/// A row of the process table: number, parent, start time. The start time only has to be the same at every look at the same process.
pub type Row = (i32, i32, String);
