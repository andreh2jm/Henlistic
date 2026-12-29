//! solus-control: bind 127.0.0.1, print READY <port> <token>, serve JSON lines.

use solus_control::server::{bind_local, random_token, serve};
use std::io::{self, Write};

fn main() {
    let (listener, port) = bind_local().expect("bind 127.0.0.1");
    let token = random_token();
    println!("READY {port} {token}");
    let _ = io::stdout().flush();
    #[cfg(windows)]
    {
        solus_control::hook::spawn_kill_switch();
    }
    if let Err(err) = serve(listener, token) {
        eprintln!("control server stopped: {err}");
        std::process::exit(1);
    }
}
