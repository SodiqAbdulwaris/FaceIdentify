//! The desktop shell: it owns the library location, starts the Python backend as a sidecar, hands
//! the web view the one connection it may use, and stops the backend cleanly when it ends.

mod config;
mod sidecar;

use serde::Serialize;
use sidecar::{Connection, Sidecar, SidecarConfig};
use std::fs;
use std::path::{Path, PathBuf};
use std::sync::atomic::AtomicBool;
use std::sync::Mutex;
use std::time::Duration;
use tauri::{AppHandle, Manager, RunEvent, State};
use tauri_plugin_dialog::DialogExt;

/// How long the backend may take to report that it is serving (a cold start runs migrations).
const START_TIMEOUT: Duration = Duration::from_secs(120);
/// How long it may take to close the library after being asked to stop.
const STOP_GRACE: Duration = Duration::from_secs(10);

#[derive(Debug, Clone, Serialize)]
#[serde(tag = "state", rename_all = "snake_case")]
enum BackendStatus {
    Starting,
    Ready {
        connection: Connection,
    },
    Failed {
        error: String,
    },
    /// The folder the user chose is not there (moved, renamed, or on a drive that is not connected).
    LibraryMissing,
}

struct Backend {
    status: Mutex<BackendStatus>,
    sidecar: Mutex<Option<Sidecar>>,
    library_root: PathBuf,
    /// Nobody chose the folder: it is one of the default places.
    is_default: bool,
    /// The user chose it in the app, which made it then: it is never made again. A new, empty
    /// library in the place of one that was moved would look as if everything was lost.
    must_exist: bool,
    config_dir: PathBuf,
    /// A picked folder inside OneDrive, kept here (never taken from the web view) until the person
    /// decides.
    picked_library: Mutex<Option<PathBuf>>,
    /// A folder choice is running (see `config::OneAtATime`).
    choosing: AtomicBool,
}

#[derive(Serialize)]
struct LibraryInfo {
    library_root: String,
    in_onedrive: bool,
    /// `FACEIDENTIFY_LIBRARY_ROOT` names the folder, so a choice in the app would have no effect.
    set_by_environment: bool,
}

/// Where the backend is (or why it is not): the web view polls this until it is ready.
#[tauri::command]
fn backend_status(backend: State<'_, Backend>) -> BackendStatus {
    backend.status.lock().expect("status lock").clone()
}

#[tauri::command]
fn library_info(backend: State<'_, Backend>) -> LibraryInfo {
    LibraryInfo {
        library_root: backend.library_root.display().to_string(),
        in_onedrive: config::in_onedrive(&backend.library_root, &config::onedrive_roots()),
        set_by_environment: std::env::var(config::LIBRARY_ROOT_ENV)
            .is_ok_and(|value| !value.is_empty()),
    }
}

/// Close and start again: another library folder, or another try, takes effect at a start only.
#[tauri::command]
fn restart(app: AppHandle) {
    if let Some(window) = app.get_webview_window("main") {
        let _ = window.hide(); // (the backend takes a moment to stop: not a frozen window)
    }
    app.request_restart();
}

#[derive(Serialize)]
struct LibraryChoice {
    library_root: String,
    /// OneDrive would upload it, so it is not saved: the web view asks `use_picked_library` once the
    /// person agrees.
    in_onedrive: bool,
}

const CHOICE_BUSY: &str = "another folder choice is still running";

/// Let the user pick the library folder. A folder outside OneDrive is saved at once and takes effect
/// at the next start (changing the library under a running backend is not supported). One inside
/// OneDrive waits, here in the shell, for the answer: nothing is made or saved before it. Only one
/// choice runs at a time, and the files are made off the async threads: a slow disk must not stall them.
#[tauri::command]
async fn choose_library(app: AppHandle) -> Result<Option<LibraryChoice>, String> {
    let backend = app.state::<Backend>();
    let _only = config::OneAtATime::take(&backend.choosing).ok_or(CHOICE_BUSY)?;
    *backend.picked_library.lock().expect("picked lock") = None; // (an earlier pick is dropped)
    let picked = tauri::async_runtime::spawn_blocking({
        let app = app.clone();
        move || app.dialog().file().blocking_pick_folder()
    })
    .await
    .map_err(|error| error.to_string())?;
    let Some(folder) = picked else {
        return Ok(None);
    };
    let folder = folder.into_path().map_err(|error| error.to_string())?;
    tauri::async_runtime::spawn_blocking({
        let app = app.clone();
        move || {
            let backend = app.state::<Backend>();
            let pick =
                config::pick_library(&backend.config_dir, &folder, &config::onedrive_roots())
                    .map_err(|error| error.to_string())?;
            let library_root = pick.root.display().to_string();
            if !pick.saved {
                *backend.picked_library.lock().expect("picked lock") = Some(pick.root);
            }
            Ok(Some(LibraryChoice {
                library_root,
                in_onedrive: !pick.saved,
            }))
        }
    })
    .await
    .map_err(|error| error.to_string())?
}

/// Save the folder `choose_library` held back, once the person chose to use it anyway. The web view
/// names the folder it showed only so that a different pick cannot be saved in its place.
#[tauri::command]
async fn use_picked_library(app: AppHandle, folder: String) -> Result<String, String> {
    let backend = app.state::<Backend>();
    let _only = config::OneAtATime::take(&backend.choosing).ok_or(CHOICE_BUSY)?;
    tauri::async_runtime::spawn_blocking({
        let app = app.clone();
        move || {
            let backend = app.state::<Backend>();
            config::adopt_held_library(
                &backend.config_dir,
                &backend.picked_library,
                Path::new(&folder),
            )
            .map(|root| root.display().to_string())
            .map_err(|error| error.to_string())
        }
    })
    .await
    .map_err(|error| error.to_string())?
}

/// Let the user pick one picture to search with. Like `choose_images`, only the path crosses to the
/// web view: the backend reads the file itself, once, and saves nothing.
#[tauri::command]
async fn choose_picture(app: AppHandle) -> Result<Option<String>, String> {
    let picked = tauri::async_runtime::spawn_blocking(move || {
        app.dialog()
            .file()
            .add_filter("Images", config::IMAGE_EXTENSIONS)
            .blocking_pick_file()
    })
    .await
    .map_err(|error| error.to_string())?;
    Ok(picked
        .and_then(|file| file.into_path().ok())
        .map(|path| path.display().to_string()))
}

/// Let the user pick the face models they obtained: the downloaded zip, or the folder they unpacked
/// it into. Only the path crosses to the web view; the backend reads and checks the files itself.
#[tauri::command]
async fn choose_models(app: AppHandle, kind: String) -> Result<Option<String>, String> {
    let picked = tauri::async_runtime::spawn_blocking(move || {
        let dialog = app.dialog().file();
        if kind == "folder" {
            dialog.blocking_pick_folder()
        } else {
            dialog
                .add_filter("Zip archive", &["zip"])
                .blocking_pick_file()
        }
    })
    .await
    .map_err(|error| error.to_string())?;
    Ok(picked
        .and_then(|path| path.into_path().ok())
        .map(|path| path.display().to_string()))
}

/// Let the user pick images and videos to import. The backend reads the files itself (it is on the
/// same machine), so only their paths cross to the web view.
#[tauri::command]
async fn choose_images(app: AppHandle) -> Result<Vec<String>, String> {
    let both: Vec<&str> = [config::IMAGE_EXTENSIONS, config::VIDEO_EXTENSIONS].concat();
    let picked = tauri::async_runtime::spawn_blocking(move || {
        app.dialog()
            .file()
            .add_filter("Images and videos", &both)
            .add_filter("Images", config::IMAGE_EXTENSIONS)
            .add_filter("Videos", config::VIDEO_EXTENSIONS)
            .blocking_pick_files()
    })
    .await
    .map_err(|error| error.to_string())?;
    Ok(picked
        .unwrap_or_default()
        .into_iter()
        .filter_map(|file| file.into_path().ok())
        .map(|path| path.display().to_string())
        .collect())
}

#[derive(Serialize)]
struct FolderChoice {
    folder: String,
    #[serde(flatten)]
    media: config::FolderMedia,
}

/// Let the user pick a folder to import, and say what it holds. Nothing is read but names and
/// sizes: the web view asks first, then imports the files as if they had been picked one by one.
#[tauri::command]
async fn choose_folder(app: AppHandle) -> Result<Option<FolderChoice>, String> {
    tauri::async_runtime::spawn_blocking(move || {
        let Some(picked) = app.dialog().file().blocking_pick_folder() else {
            return Ok(None);
        };
        let folder = picked.into_path().map_err(|error| error.to_string())?;
        let media = config::media_in(&folder).map_err(|error| error.to_string())?;
        Ok(Some(FolderChoice {
            folder: folder.display().to_string(),
            media,
        }))
    })
    .await
    .map_err(|error| error.to_string())?
}

fn repository_root() -> PathBuf {
    let manifest = Path::new(env!("CARGO_MANIFEST_DIR"));
    manifest
        .join("..")
        .join("..")
        .canonicalize()
        .unwrap_or_else(|_| manifest.to_path_buf())
}

fn start_backend(app: &AppHandle) {
    let backend = app.state::<Backend>();
    if backend.must_exist && !backend.library_root.is_dir() {
        *backend.status.lock().expect("status lock") = BackendStatus::LibraryMissing;
        return;
    }
    let local_state_root = config::resolve_local_state_root(
        std::env::var(config::LOCAL_STATE_ENV).ok(),
        app.path()
            .app_local_data_dir()
            .unwrap_or_else(|_| std::env::temp_dir().join("FaceIdentify"))
            .join("state"),
    );
    let repository = repository_root();
    let launch = config::resolve_launch(
        std::env::var(config::PYTHON_ENV).ok(),
        app.path().resource_dir().ok().as_deref(),
        &repository,
    );
    let config = SidecarConfig {
        python: launch.program,
        entry: launch.entry,
        working_dir: launch.working_dir,
        library_root: backend.library_root.clone(),
        local_state_root,
        allowed_origins: config::web_view_origins(cfg!(debug_assertions)),
        development_profile: config::development_profile(
            std::env::var(config::DEVELOPMENT_PROFILE_ENV).ok(),
            cfg!(debug_assertions),
        ),
    };
    let handle = app.clone();
    std::thread::spawn(move || {
        let backend = handle.state::<Backend>();
        let outcome = fs::create_dir_all(&config.library_root)
            .map_err(|error| format!("could not create the library folder: {error}"))
            .and_then(|_| {
                sidecar::start(&config, START_TIMEOUT).map_err(|error| error.to_string())
            });
        match outcome {
            Ok(sidecar) => {
                if backend.is_default {
                    // Only now is it a library that opened. Best effort: without the note the
                    // default places are tried in order.
                    let _ = config::save_last_default(&backend.config_dir, &backend.library_root);
                }
                *backend.status.lock().expect("status lock") = BackendStatus::Ready {
                    connection: sidecar.connection().clone(),
                };
                *backend.sidecar.lock().expect("sidecar lock") = Some(sidecar);
            }
            Err(error) => {
                log::error!("the backend did not start: {error}");
                *backend.status.lock().expect("status lock") = BackendStatus::Failed { error };
            }
        }
    });
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let app = tauri::Builder::default()
        // First: a second launch must reach this instance before anything else starts.
        .plugin(tauri_plugin_single_instance::init(
            |app, _arguments, _directory| {
                if let Some(window) = app.get_webview_window("main") {
                    let _ = window.unminimize();
                    let _ = window.set_focus();
                }
            },
        ))
        .plugin(tauri_plugin_dialog::init())
        .invoke_handler(tauri::generate_handler![
            backend_status,
            library_info,
            restart,
            choose_library,
            use_picked_library,
            choose_images,
            choose_folder,
            choose_picture,
            choose_models
        ])
        .setup(|app| {
            if cfg!(debug_assertions) {
                app.handle().plugin(
                    tauri_plugin_log::Builder::default()
                        .level(log::LevelFilter::Info)
                        .build(),
                )?;
            }
            let config_dir = app.path().app_config_dir()?;
            let named = std::env::var(config::LIBRARY_ROOT_ENV).ok();
            let by_environment = config::chosen_library_root(named.clone(), None).is_some();
            let chosen =
                config::chosen_library_root(named, config::load_saved_library_root(&config_dir));
            let is_default = chosen.is_none();
            let legacy = app.path().app_data_dir()?.join("library");
            // Only looked for when needed: a default place can be on a drive that is slow to answer.
            let library_root = chosen.unwrap_or_else(|| {
                config::default_library_root(
                    config::load_last_default(&config_dir),
                    app.path().document_dir().ok(),
                    app.path().home_dir().ok(),
                    legacy,
                    &config::onedrive_roots(),
                )
            });
            app.manage(Backend {
                status: Mutex::new(BackendStatus::Starting),
                sidecar: Mutex::new(None),
                library_root,
                is_default,
                must_exist: !is_default && !by_environment,
                config_dir,
                picked_library: Mutex::new(None),
                choosing: AtomicBool::new(false),
            });
            start_backend(app.handle());
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("error while building tauri application");

    app.run(|handle, event| {
        if let RunEvent::Exit = event {
            let backend = handle.state::<Backend>();
            let sidecar = backend.sidecar.lock().expect("sidecar lock").take();
            if let Some(sidecar) = sidecar {
                sidecar.stop(STOP_GRACE);
            }
        }
    });
}
