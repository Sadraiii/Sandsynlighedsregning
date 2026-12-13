//! Desktop shell: starts the local Python backend and shows the React UI.
//!
//! The backend listens on 127.0.0.1:8765 only. Set `DTU02405_PYTHON` to the
//! Python interpreter that has the backend installed (default: `python`), and
//! `DTU02405_NO_BACKEND=1` to skip spawning when you run it yourself.

use std::process::{Child, Command};
use std::sync::Mutex;

use tauri::{Manager, RunEvent};

struct Backend(Mutex<Option<Child>>);

fn spawn_backend() -> Option<Child> {
    if std::env::var("DTU02405_NO_BACKEND").is_ok() {
        return None;
    }
    let python = std::env::var("DTU02405_PYTHON").unwrap_or_else(|_| "python".to_string());
    match Command::new(&python)
        .args(["-m", "dtu02405", "serve", "--port", "8765"])
        .spawn()
    {
        Ok(child) => Some(child),
        Err(err) => {
            eprintln!("could not start backend with {python}: {err}");
            None
        }
    }
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let app = tauri::Builder::default()
        .setup(|app| {
            app.manage(Backend(Mutex::new(spawn_backend())));
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("error while building the app");

    app.run(|handle, event| {
        if let RunEvent::Exit = event {
            if let Some(state) = handle.try_state::<Backend>() {
                if let Ok(mut guard) = state.0.lock() {
                    if let Some(mut child) = guard.take() {
                        let _ = child.kill();
                    }
                }
            }
        }
    });
}
