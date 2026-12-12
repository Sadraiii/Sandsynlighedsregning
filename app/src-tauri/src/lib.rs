//! Desktop shell: starts the local backend and shows the React UI.
//!
//! The backend listens on 127.0.0.1:8765 only. Which backend is started:
//!
//! 1. `DTU02405_NO_BACKEND` set: none (you run it yourself).
//! 2. `DTU02405_PYTHON` set: `<that python> -m dtu02405 serve --port 8765`.
//! 3. The bundled one-folder PyInstaller build at
//!    `<resource dir>/backend/dtu02405-backend(.exe)` (installed app).
//! 4. Otherwise `python -m dtu02405 serve --port 8765` (dev default).
//!
//! If something on 127.0.0.1:8765 already answers `/health` (for example a
//! backend left over after the app crashed), it is reused instead of starting a
//! second one, which could not bind the port anyway.
//!
//! The backend's stdout/stderr go to `<app log dir>/backend.log`; on Windows its
//! console window is hidden. The backend (and its child processes) is killed
//! when the app exits.

use std::fs::{self, File, OpenOptions};
use std::io::{Read, Write};
use std::net::{SocketAddr, TcpStream};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use std::time::{Duration, SystemTime, UNIX_EPOCH};

use tauri::{App, Manager, RunEvent};

const PORT: u16 = 8765;
/// Rotate backend.log to backend.log.1 when it grows past this size.
const MAX_LOG_BYTES: u64 = 5 * 1024 * 1024;
#[cfg(windows)]
const CREATE_NO_WINDOW: u32 = 0x0800_0000;

struct Backend(Mutex<Option<Child>>);

/// Raw HTTP/1.0 `GET /health` against the backend port (std only, no HTTP crate).
fn backend_healthy() -> bool {
    let addr = SocketAddr::from(([127, 0, 0, 1], PORT));
    let Ok(mut stream) = TcpStream::connect_timeout(&addr, Duration::from_millis(300)) else {
        return false;
    };
    let _ = stream.set_read_timeout(Some(Duration::from_millis(1500)));
    let _ = stream.set_write_timeout(Some(Duration::from_millis(500)));
    if stream
        .write_all(b"GET /health HTTP/1.0\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n")
        .is_err()
    {
        return false;
    }
    let mut buf = Vec::new();
    let _ = stream.take(4096).read_to_end(&mut buf);
    let text = String::from_utf8_lossy(&buf);
    let status_ok = text
        .lines()
        .next()
        .is_some_and(|l| l.starts_with("HTTP/1.") && l.split_whitespace().nth(1) == Some("200"));
    status_ok && text.contains("\"status\"") && text.contains("\"ok\"")
}

fn bundled_backend(app: &App) -> Option<PathBuf> {
    let name = if cfg!(windows) { "dtu02405-backend.exe" } else { "dtu02405-backend" };
    let exe = app.path().resource_dir().ok()?.join("backend").join(name);
    exe.is_file().then_some(exe)
}

fn backend_command(app: &App) -> Command {
    let serve = ["serve", "--port", "8765"];
    if let Ok(python) = std::env::var("DTU02405_PYTHON") {
        let mut cmd = Command::new(python);
        cmd.args(["-m", "dtu02405"]).args(serve);
        return cmd;
    }
    if let Some(exe) = bundled_backend(app) {
        let mut cmd = Command::new(&exe);
        if let Some(dir) = exe.parent() {
            cmd.current_dir(dir);
        }
        cmd.args(serve);
        return cmd;
    }
    let mut cmd = Command::new("python");
    cmd.args(["-m", "dtu02405"]).args(serve);
    cmd
}

/// Opens `<log dir>/backend.log` for appending, rotating it when it is large.
fn open_log(dir: &Path) -> std::io::Result<(File, PathBuf)> {
    fs::create_dir_all(dir)?;
    let path = dir.join("backend.log");
    if fs::metadata(&path).map(|m| m.len() > MAX_LOG_BYTES).unwrap_or(false) {
        let _ = fs::rename(&path, dir.join("backend.log.1"));
    }
    let file = OpenOptions::new().create(true).append(true).open(&path)?;
    Ok((file, path))
}

fn spawn_backend(app: &App) -> Option<Child> {
    if std::env::var_os("DTU02405_NO_BACKEND").is_some() {
        return None;
    }
    let mut cmd = backend_command(app);
    let log = app.path().app_log_dir().ok().and_then(|dir| open_log(&dir).ok());
    let mut log_file = log.as_ref().and_then(|(f, _)| f.try_clone().ok());
    let mut note = |msg: &str| {
        let secs = SystemTime::now().duration_since(UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or(0);
        if let Some(f) = log_file.as_mut() {
            let _ = writeln!(f, "[shell {secs}] {msg}");
        }
        eprintln!("{msg}");
    };

    if backend_healthy() {
        note(&format!("a backend already answers on 127.0.0.1:{PORT}; reusing it"));
        return None;
    }
    note(&format!("starting backend: {cmd:?}"));

    match &log {
        Some((file, path)) => {
            eprintln!("backend output: {}", path.display());
            let out = file.try_clone().map(Stdio::from).unwrap_or_else(|_| Stdio::null());
            let err = file.try_clone().map(Stdio::from).unwrap_or_else(|_| Stdio::null());
            cmd.stdout(out).stderr(err);
        }
        None => {
            cmd.stdout(Stdio::null()).stderr(Stdio::null());
        }
    }
    cmd.stdin(Stdio::null());
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(CREATE_NO_WINDOW);
    }

    match cmd.spawn() {
        Ok(child) => Some(child),
        Err(err) => {
            note(&format!("could not start backend: {err}"));
            None
        }
    }
}

/// Kills the backend and, on Windows, its whole process tree.
fn stop_backend(mut child: Child) {
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        let _ = Command::new("taskkill")
            .args(["/PID", &child.id().to_string(), "/T", "/F"])
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .creation_flags(CREATE_NO_WINDOW)
            .status();
    }
    let _ = child.kill();
    let _ = child.wait();
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let app = tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .setup(|app| {
            let child = spawn_backend(app);
            app.manage(Backend(Mutex::new(child)));
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("error while building the app");

    app.run(|handle, event| {
        if let RunEvent::Exit = event {
            if let Some(state) = handle.try_state::<Backend>() {
                if let Ok(mut guard) = state.0.lock() {
                    if let Some(child) = guard.take() {
                        stop_backend(child);
                    }
                }
            }
        }
    });
}
