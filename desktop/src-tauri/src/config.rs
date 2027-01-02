//! Where the library lives, and how the backend is found: the shell owns both (architecture 22).
//!
//! The library root is chosen, in order, by the environment (`FACEIDENTIFY_LIBRARY_ROOT`, for
//! development and tests), the user's saved choice, then a default under the application's data
//! directory. The saved choice is one small JSON file the shell writes; nothing else is stored here.

use crate::sidecar::module_entry;
use serde::{Deserialize, Serialize};
use std::fs;
use std::io;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Mutex;

pub const LIBRARY_ROOT_ENV: &str = "FACEIDENTIFY_LIBRARY_ROOT";
pub const LOCAL_STATE_ENV: &str = "FACEIDENTIFY_LOCAL_STATE_ROOT";
pub const PYTHON_ENV: &str = "FACEIDENTIFY_PYTHON";
pub const DEVELOPMENT_PROFILE_ENV: &str = "FACEIDENTIFY_DEVELOPMENT_PROFILE";
const SETTINGS_FILE: &str = "shell.json";
/// The default library opened last, apart from the user's choice so that noting it cannot harm that.
const LAST_DEFAULT_FILE: &str = "last-default-library.json";

/// The image formats the backend can import (JPEG, PNG, BMP, WebP, AVIF, HEIC): what the picker offers.
pub const IMAGE_EXTENSIONS: &[&str] =
    &["jpg", "jpeg", "png", "bmp", "webp", "avif", "heic", "heif"];
/// The video files the backend imports by name (M6 step 3; `VIDEO_SUFFIXES` in the backend).
pub const VIDEO_EXTENSIONS: &[&str] = &["mp4", "m4v", "mov", "mkv", "webm", "avi"];

/// Pictures the backend cannot read, by name: counted, so that the person knows they were left out.
const UNSUPPORTED_PICTURES: &[&str] = &["gif", "tif", "tiff"];

/// What a folder the user picked holds for the library, its subfolders included.
#[derive(Debug, Default, Serialize, PartialEq, Eq)]
pub struct FolderMedia {
    /// Full paths, in order.
    pub files: Vec<String>,
    pub videos: usize,
    pub bytes: u64,
    /// Pictures of a kind that cannot be imported.
    pub unsupported: usize,
    /// Folders that could not be read to their end, and names that cannot be passed on.
    pub unreadable: usize,
}

/// The pictures and videos in `folder`. Left alone: links and junctions (they lead elsewhere, or
/// round in a circle; a shortcut is not a picture by its name), hidden and system entries, and any
/// FaceIdentify library, whose pictures are in the library already.
pub fn media_in(folder: &Path) -> io::Result<FolderMedia> {
    fs::read_dir(folder)?; // (the folder itself must be readable)
    let mut found = FolderMedia::default();
    let mut waiting = vec![folder.to_path_buf()];
    while let Some(current) = waiting.pop() {
        if current.join("database").join("library.db").is_file() {
            continue;
        }
        let Ok(entries) = fs::read_dir(&current) else {
            found.unreadable += 1;
            continue;
        };
        for entry in entries {
            let Ok(entry) = entry else {
                found.unreadable += 1; // (a drive that went away, for example)
                break;
            };
            let Ok(facts) = entry.metadata() else {
                continue; // (of the entry itself, never of where a link leads; gone meanwhile)
            };
            if facts.is_symlink() || is_hidden(&facts) {
                continue;
            }
            let path = entry.path();
            if facts.is_dir() {
                waiting.push(path);
                continue;
            }
            let kind = path
                .extension()
                .map(|extension| extension.to_string_lossy().to_lowercase())
                .unwrap_or_default();
            let video = VIDEO_EXTENSIONS.contains(&kind.as_str());
            if video || IMAGE_EXTENSIONS.contains(&kind.as_str()) {
                let Some(text) = path.to_str() else {
                    found.unreadable += 1; // (not Unicode: it cannot cross to the web view)
                    continue;
                };
                found.files.push(text.to_owned());
                found.videos += usize::from(video);
                found.bytes += facts.len();
            } else if UNSUPPORTED_PICTURES.contains(&kind.as_str()) {
                found.unsupported += 1;
            }
        }
    }
    found.files.sort();
    Ok(found)
}

#[cfg(windows)]
fn is_hidden(facts: &fs::Metadata) -> bool {
    use std::os::windows::fs::MetadataExt;
    const HIDDEN_OR_SYSTEM: u32 = 0x2 | 0x4;
    facts.file_attributes() & HIDDEN_OR_SYSTEM != 0
}

#[cfg(not(windows))]
fn is_hidden(_facts: &fs::Metadata) -> bool {
    false
}

#[derive(Debug, Default, Serialize, Deserialize, PartialEq, Eq)]
struct Saved {
    library_root: Option<PathBuf>,
}

fn load_root(config_dir: &Path, file: &str) -> Option<PathBuf> {
    let text = fs::read_to_string(config_dir.join(file)).ok()?;
    let saved: Saved = serde_json::from_str(&text).ok()?;
    saved.library_root.filter(|root| root.is_absolute())
}

fn save_root(config_dir: &Path, file: &str, root: &Path) -> io::Result<()> {
    fs::create_dir_all(config_dir)?;
    let text = serde_json::to_string_pretty(&Saved {
        library_root: Some(root.to_path_buf()),
    })
    .map_err(io::Error::other)?;
    // Write beside it, then replace: a crash leaves the old choice or the new one, never half.
    let temporary = config_dir.join(format!("{file}.tmp"));
    fs::write(&temporary, text)?;
    fs::rename(&temporary, config_dir.join(file))
}

/// The library root the user saved, if there is a usable record of one. A missing or unreadable
/// file is "nothing saved", never an error: the default applies.
pub fn load_saved_library_root(config_dir: &Path) -> Option<PathBuf> {
    load_root(config_dir, SETTINGS_FILE)
}

/// Remember the user's choice (the shell restarts the backend, or the app, to use it).
pub fn save_library_root(config_dir: &Path, root: &Path) -> io::Result<()> {
    save_root(config_dir, SETTINGS_FILE, root)
}

/// Where the library goes when the user picks `folder`: a `FaceIdentify` folder inside it, so its
/// files are not loose among the user's own. A folder that already holds a library is used as it is,
/// and so is an empty one already called `FaceIdentify`.
pub fn library_in(folder: &Path) -> PathBuf {
    let empty = || fs::read_dir(folder).is_ok_and(|mut entries| entries.next().is_none());
    let named = folder
        .file_name()
        .is_some_and(|name| name.eq_ignore_ascii_case("FaceIdentify"));
    if folder.join("database").join("library.db").is_file() || (named && empty()) {
        return folder.to_path_buf();
    }
    folder.join("FaceIdentify")
}

/// Make the library folder and check that files can be put in it, so that a folder that cannot be
/// used is refused when it is chosen and not at the next start.
pub fn prepare_library(root: &Path) -> io::Result<()> {
    fs::create_dir_all(root)?;
    let probe = write_probe(root);
    fs::File::create_new(&probe)?; // (never a file, or a link, that is already there)
    fs::remove_file(&probe)
}

/// What picking a folder came to: the library folder it means, and whether it was saved. A folder
/// OneDrive uploads is not: the person decides first, and until then nothing is made or saved.
pub struct Pick {
    pub root: PathBuf,
    pub saved: bool,
}

pub fn pick_library(
    config_dir: &Path,
    folder: &Path,
    onedrive_roots: &[PathBuf],
) -> io::Result<Pick> {
    let root = library_in(folder);
    if in_onedrive(&root, onedrive_roots) {
        return Ok(Pick { root, saved: false });
    }
    adopt_library(config_dir, &root)?;
    Ok(Pick { root, saved: true })
}

/// Use `root` from the next start: make it, check that it takes files, then save the choice.
pub fn adopt_library(config_dir: &Path, root: &Path) -> io::Result<()> {
    prepare_library(root)?;
    save_library_root(config_dir, root)
}

/// Held while one folder choice runs (the dialog, then the files it makes), so that two cannot be
/// saving at once. Another choice meanwhile is refused, not queued.
pub struct OneAtATime<'a>(&'a AtomicBool);

impl<'a> OneAtATime<'a> {
    pub fn take(flag: &'a AtomicBool) -> Option<Self> {
        flag.compare_exchange(false, true, Ordering::AcqRel, Ordering::Acquire)
            .is_ok()
            .then(|| Self(flag)) // (not `then_some`: a guard made and dropped would free the flag)
    }
}

impl Drop for OneAtATime<'_> {
    fn drop(&mut self) {
        self.0.store(false, Ordering::Release);
    }
}

/// Use the folder the shell is holding, if it is the one the person was shown. The held folder is
/// kept when the save fails, so that they can try again.
pub fn adopt_held_library(
    config_dir: &Path,
    held: &Mutex<Option<PathBuf>>,
    shown: &Path,
) -> io::Result<PathBuf> {
    let mut held = held.lock().expect("held lock");
    let root = match held.as_deref() {
        Some(root) if root == shown => root.to_path_buf(),
        _ => {
            return Err(io::Error::other(
                "that folder is not the one waiting to be used",
            ))
        }
    };
    adopt_library(config_dir, &root)?;
    *held = None;
    Ok(root)
}

fn write_probe(root: &Path) -> PathBuf {
    root.join(format!(".faceidentify-write-test-{}", std::process::id()))
}

/// The default library this application opened last (the user had chosen none).
pub fn load_last_default(config_dir: &Path) -> Option<PathBuf> {
    load_root(config_dir, LAST_DEFAULT_FILE)
}

pub fn save_last_default(config_dir: &Path, root: &Path) -> io::Result<()> {
    save_root(config_dir, LAST_DEFAULT_FILE, root)
}

/// The root somebody chose: the environment, then the saved choice. `None` means the default.
pub fn chosen_library_root(
    from_environment: Option<String>,
    saved: Option<PathBuf>,
) -> Option<PathBuf> {
    from_environment
        .filter(|value| !value.is_empty())
        .map(PathBuf::from)
        .or(saved)
}

/// The machine-local state root (models, policies, indexes): `FACEIDENTIFY_LOCAL_STATE_ROOT` when
/// set (installer checks and tests keep it away from the real one), else the default.
pub fn resolve_local_state_root(from_environment: Option<String>, default: PathBuf) -> PathBuf {
    from_environment
        .filter(|value| !value.is_empty())
        .map_or(default, PathBuf::from)
}

/// The Python that runs the backend. In development that is the repository's own environment; a
/// packaged build ships its own (M8). `FACEIDENTIFY_PYTHON` overrides either.
pub fn resolve_python(from_environment: Option<String>, repository: &Path) -> PathBuf {
    match from_environment.filter(|value| !value.is_empty()) {
        Some(path) => PathBuf::from(path),
        None => {
            let scripts = if cfg!(windows) { "Scripts" } else { "bin" };
            let name = if cfg!(windows) {
                "python.exe"
            } else {
                "python"
            };
            repository.join(".venv").join(scripts).join(name)
        }
    }
}

/// The folder the installer puts the frozen backend in, beside the application's other resources.
pub const PACKAGED_BACKEND_DIR: &str = "faceidentify-backend";
const PACKAGED_BACKEND_EXE: &str = "faceidentify-backend.exe";

/// What to run to start the host, and from where.
#[derive(Debug, PartialEq, Eq)]
pub struct Launch {
    pub program: PathBuf,
    pub entry: Vec<String>,
    pub working_dir: PathBuf,
}

/// How the backend is started. `FACEIDENTIFY_PYTHON` wins (development and the tests that name an
/// interpreter); otherwise the frozen backend the installer shipped, when it is there; otherwise the
/// repository's own environment. A packaged build needs no Python on the machine.
pub fn resolve_launch(
    python_from_environment: Option<String>,
    resource_dir: Option<&Path>,
    repository: &Path,
) -> Launch {
    let packaged = resource_dir
        .map(|dir| dir.join(PACKAGED_BACKEND_DIR))
        .filter(|dir| dir.join(PACKAGED_BACKEND_EXE).is_file());
    match (
        python_from_environment.filter(|value| !value.is_empty()),
        packaged,
    ) {
        (None, Some(dir)) => Launch {
            program: dir.join(PACKAGED_BACKEND_EXE),
            entry: Vec::new(),
            working_dir: dir,
        },
        (python, _) => Launch {
            program: resolve_python(python, repository),
            entry: module_entry(),
            working_dir: repository.to_path_buf(),
        },
    }
}

/// Where OneDrive says it keeps its folders (it sets these variables for the user).
pub fn onedrive_roots() -> Vec<PathBuf> {
    ["OneDrive", "OneDriveConsumer", "OneDriveCommercial"]
        .iter()
        .filter_map(std::env::var_os)
        .map(PathBuf::from)
        .collect()
}

/// Whether OneDrive uploads what is put at `path`: it is under one of OneDrive's folders, or under
/// one with the name OneDrive gives them (the variables can be missing, and a warning too many is
/// better than one too few). A link is followed, in the path and in the roots: what counts is where
/// the files really go.
pub fn in_onedrive(path: &Path, onedrive_roots: &[PathBuf]) -> bool {
    let names = |path: &Path| -> Vec<String> {
        let text = path.to_string_lossy().to_lowercase();
        let plain = text.strip_prefix(r"\\?\").unwrap_or(&text); // (Windows' long form of a path)
        Path::new(plain)
            .components()
            .map(|part| part.as_os_str().to_string_lossy().into_owned())
            .collect()
    };
    // (a folder that is not there yet: the nearest one above it that is)
    let real = path.ancestors().find_map(|at| fs::canonicalize(at).ok());
    // (a root can itself be a link: it counts as written and where it really is. The real form is
    // only looked up when the rest did not match: it is disk access, and this runs at startup)
    let written: Vec<Vec<String>> = onedrive_roots
        .iter()
        .filter(|root| root.is_absolute())
        .map(|root| names(root))
        .collect();
    let resolved = std::cell::OnceCell::new();
    let resolved = || {
        resolved.get_or_init(|| -> Vec<Vec<String>> {
            onedrive_roots
                .iter()
                .filter(|root| root.is_absolute())
                .filter_map(|root| fs::canonicalize(root).ok())
                .map(|root| names(&root))
                .collect()
        })
    };
    [Some(path.to_path_buf()), real]
        .into_iter()
        .flatten()
        .any(|path| {
            let path = names(&path);
            path.iter()
                .any(|name| name == "onedrive" || name.starts_with("onedrive - "))
                || written.iter().any(|root| path.starts_with(root))
                || resolved().iter().any(|root| path.starts_with(root))
        })
}

/// The library folder when the user has chosen none. The default library opened `last` is used while
/// it is there: Documents can move into OneDrive and back, and another library can be at the place it
/// moves to. Without that record, a library at one of the default places is used, in the order the
/// application has had them. A new one goes to `Documents\FaceIdentify`, where the user can see and
/// back it up and no uninstaller option can reach it (M8 decision R8), or to `FaceIdentify` in the
/// user's own folder when OneDrive has taken over Documents, so that no face data is uploaded.
/// `legacy`, under the application's data folder, is the oldest default and the last resort.
pub fn default_library_root(
    last: Option<PathBuf>,
    documents: Option<PathBuf>,
    home: Option<PathBuf>,
    legacy: PathBuf,
    onedrive_roots: &[PathBuf],
) -> PathBuf {
    let documents = documents.map(|folder| folder.join("FaceIdentify"));
    let home = home.map(|folder| folder.join("FaceIdentify"));
    let existing = [
        last.as_ref(),
        Some(&legacy),
        documents.as_ref(),
        home.as_ref(),
    ]
    .into_iter()
    .flatten()
    .find(|root| root.join("database").join("library.db").is_file());
    if let Some(root) = existing {
        return root.clone();
    }
    match documents {
        Some(documents) if !in_onedrive(&documents, onedrive_roots) => documents,
        Some(_) => home.unwrap_or(legacy),
        None => legacy,
    }
}

/// The origins the web view is served from, which the host must be told to answer (the web
/// view is a different origin from the loopback server). The packaged app's origin on Windows
/// (`http` or `https` by Tauri's setting) and on the other platforms; in a debug build also the
/// Vite dev server named in `tauri.conf.json`.
pub fn web_view_origins(debug_build: bool) -> Vec<String> {
    let mut origins = vec![
        "http://tauri.localhost".to_string(),
        "https://tauri.localhost".to_string(),
        "tauri://localhost".to_string(),
    ];
    if debug_build {
        origins.push("http://localhost:5173".to_string());
    }
    origins
}

/// Whether the backend runs with the fake catalog and perception. On in debug builds (so the
/// workflow can be tried before real models exist), off in release builds; the environment can
/// say either way. Never a release setting.
pub fn development_profile(from_environment: Option<String>, debug_build: bool) -> bool {
    match from_environment.as_deref() {
        Some("1") | Some("true") => true,
        Some("0") | Some("false") => false,
        _ => debug_build,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_dev_server_is_an_allowed_origin_only_in_a_debug_build() {
        let release = web_view_origins(false);
        let debug = web_view_origins(true);

        assert!(release.contains(&"http://tauri.localhost".to_string()));
        assert!(!release.iter().any(|o| o.contains("5173")));
        assert!(debug.contains(&"http://localhost:5173".to_string()));
        assert!(debug.iter().all(|o| !o.contains('*')));
    }

    #[test]
    fn the_picker_offers_exactly_the_formats_the_backend_imports() {
        assert_eq!(
            IMAGE_EXTENSIONS,
            ["jpg", "jpeg", "png", "bmp", "webp", "avif", "heic", "heif"]
        );
        assert_eq!(
            VIDEO_EXTENSIONS,
            ["mp4", "m4v", "mov", "mkv", "webm", "avi"]
        );
    }

    #[test]
    fn a_saved_library_root_round_trips() {
        let dir = tempfile::tempdir().unwrap();
        let root = dir.path().join("my library");

        save_library_root(&dir.path().join("config"), &root).unwrap();

        assert_eq!(
            load_saved_library_root(&dir.path().join("config")),
            Some(root)
        );
    }

    #[test]
    fn saving_replaces_the_old_choice_and_leaves_no_temporary_file() {
        let dir = tempfile::tempdir().unwrap();
        let first = dir.path().join("one");
        let second = dir.path().join("two");

        save_library_root(dir.path(), &first).unwrap();
        save_library_root(dir.path(), &second).unwrap();

        assert_eq!(load_saved_library_root(dir.path()), Some(second));
        let names: Vec<_> = fs::read_dir(dir.path())
            .unwrap()
            .map(|entry| entry.unwrap().file_name())
            .collect();
        assert_eq!(names, [std::ffi::OsString::from(SETTINGS_FILE)]);
    }

    #[test]
    fn nothing_saved_a_broken_file_or_a_relative_path_all_mean_use_the_default() {
        let dir = tempfile::tempdir().unwrap();
        assert_eq!(load_saved_library_root(dir.path()), None);

        fs::write(dir.path().join(SETTINGS_FILE), "{ not json").unwrap();
        assert_eq!(load_saved_library_root(dir.path()), None);

        fs::write(
            dir.path().join(SETTINGS_FILE),
            r#"{"library_root":"relative/path"}"#,
        )
        .unwrap();
        assert_eq!(load_saved_library_root(dir.path()), None);

        fs::write(dir.path().join(SETTINGS_FILE), r#"{}"#).unwrap();
        assert_eq!(load_saved_library_root(dir.path()), None);
    }

    #[test]
    fn the_environment_beats_the_saved_choice_which_beats_the_default() {
        let saved = Some(PathBuf::from("saved"));

        assert_eq!(
            chosen_library_root(Some("env".into()), saved.clone()),
            Some(PathBuf::from("env"))
        );
        assert_eq!(
            chosen_library_root(None, saved.clone()),
            Some(PathBuf::from("saved"))
        );
        assert_eq!(
            chosen_library_root(Some(String::new()), saved),
            Some(PathBuf::from("saved")),
            "an empty variable is not a choice"
        );
        assert_eq!(chosen_library_root(None, None), None);
    }

    #[test]
    fn the_local_state_root_comes_from_the_environment_unless_it_is_empty() {
        let default = PathBuf::from("default");
        assert_eq!(
            resolve_local_state_root(Some("scratch".into()), default.clone()),
            PathBuf::from("scratch")
        );
        assert_eq!(
            resolve_local_state_root(Some(String::new()), default.clone()),
            default
        );
        assert_eq!(resolve_local_state_root(None, default.clone()), default);
    }

    #[test]
    fn python_comes_from_the_environment_or_the_repository_environment() {
        let repository = Path::new("repo");

        assert_eq!(
            resolve_python(Some("C:/py/python.exe".into()), repository),
            PathBuf::from("C:/py/python.exe")
        );
        let found = resolve_python(None, repository);
        assert!(
            found.starts_with("repo/.venv") || found.starts_with("repo\\.venv"),
            "{found:?}"
        );
        assert!(found.to_string_lossy().contains("python"));
        assert_eq!(resolve_python(Some(String::new()), repository), found);
    }

    fn packaged_backend(resources: &Path) {
        let dir = resources.join(PACKAGED_BACKEND_DIR);
        fs::create_dir_all(&dir).unwrap();
        fs::write(dir.join(PACKAGED_BACKEND_EXE), "").unwrap();
    }

    #[test]
    fn a_packaged_build_runs_its_own_backend_without_python() {
        let resources = tempfile::tempdir().unwrap();
        packaged_backend(resources.path());

        let launch = resolve_launch(None, Some(resources.path()), Path::new("repo"));

        let dir = resources.path().join(PACKAGED_BACKEND_DIR);
        assert_eq!(launch.program, dir.join(PACKAGED_BACKEND_EXE));
        assert!(launch.entry.is_empty(), "the frozen host has no -m module");
        assert_eq!(launch.working_dir, dir);
    }

    #[test]
    fn python_from_the_environment_beats_a_packaged_backend() {
        let resources = tempfile::tempdir().unwrap();
        packaged_backend(resources.path());

        let launch = resolve_launch(
            Some("C:/py/python.exe".into()),
            Some(resources.path()),
            Path::new("repo"),
        );

        assert_eq!(launch.program, PathBuf::from("C:/py/python.exe"));
        assert_eq!(launch.entry, ["-m", "backend.api.host"]);
        assert_eq!(launch.working_dir, PathBuf::from("repo"));
    }

    #[test]
    fn without_a_packaged_backend_the_repository_environment_runs_the_module() {
        let empty = tempfile::tempdir().unwrap();
        let folder_only = tempfile::tempdir().unwrap();
        fs::create_dir_all(folder_only.path().join(PACKAGED_BACKEND_DIR)).unwrap();

        for resources in [None, Some(empty.path()), Some(folder_only.path())] {
            let launch = resolve_launch(None, resources, Path::new("repo"));
            assert!(
                launch.program.to_string_lossy().contains("python"),
                "{launch:?}"
            );
            assert_eq!(launch.entry, ["-m", "backend.api.host"]);
            assert_eq!(launch.working_dir, PathBuf::from("repo"));
        }
    }

    #[test]
    fn the_default_library_is_in_documents_unless_one_already_exists_at_the_old_place() {
        let dir = tempfile::tempdir().unwrap();
        let documents = dir.path().join("Documents");
        let legacy = dir.path().join("AppData").join("library");

        assert_eq!(
            default_library_root(None, Some(documents.clone()), None, legacy.clone(), &[]),
            documents.join("FaceIdentify")
        );
        assert_eq!(
            default_library_root(None, None, None, legacy.clone(), &[]),
            legacy,
            "no Documents folder known: the old place"
        );

        fs::create_dir_all(legacy.join("database")).unwrap();
        assert_eq!(
            default_library_root(None, Some(documents.clone()), None, legacy.clone(), &[]),
            documents.join("FaceIdentify"),
            "an empty folder is not a library"
        );
        fs::write(legacy.join("database").join("library.db"), "").unwrap();
        assert_eq!(
            default_library_root(None, Some(documents), None, legacy.clone(), &[]),
            legacy
        );
    }

    #[test]
    fn a_new_library_stays_out_of_onedrive_and_an_existing_one_stays_where_it_is() {
        let dir = tempfile::tempdir().unwrap();
        let home = dir.path().join("me");
        let cloud = home.join("Cloud");
        let legacy = dir.path().join("AppData").join("library");
        let synced = cloud.join("Documents");
        let default = |documents: &Path| {
            default_library_root(
                None,
                Some(documents.to_path_buf()),
                Some(home.clone()),
                legacy.clone(),
                std::slice::from_ref(&cloud),
            )
        };
        let make_library = |root: &Path| {
            fs::create_dir_all(root.join("database")).unwrap();
            fs::write(root.join("database").join("library.db"), "").unwrap();
        };

        assert_eq!(default(&synced), home.join("FaceIdentify"));
        let local = home.join("Documents");
        assert_eq!(default(&local), local.join("FaceIdentify"));

        make_library(&synced.join("FaceIdentify"));
        assert_eq!(default(&synced), synced.join("FaceIdentify"));
    }

    #[test]
    fn of_several_libraries_the_last_one_opened_is_used_wherever_documents_is_now() {
        let dir = tempfile::tempdir().unwrap();
        let home = dir.path().join("me");
        let documents = home.join("Documents");
        let legacy = dir.path().join("AppData").join("library");
        let make_library = |root: &Path| {
            fs::create_dir_all(root.join("database")).unwrap();
            fs::write(root.join("database").join("library.db"), "").unwrap();
        };
        let default = |last: Option<&PathBuf>, documents: Option<&PathBuf>| {
            default_library_root(
                last.cloned(),
                documents.cloned(),
                Some(home.clone()),
                legacy.clone(),
                &[],
            )
        };
        let (in_documents, in_home) = (documents.join("FaceIdentify"), home.join("FaceIdentify"));

        // An empty library was left in Documents, then the real one was made in the user's folder
        // while Documents was in OneDrive.
        make_library(&in_documents);
        make_library(&in_home);
        assert_eq!(default(Some(&in_home), Some(&documents)), in_home);
        assert_eq!(default(Some(&in_home), None), in_home);
        assert_eq!(
            default(None, Some(&documents)),
            in_documents,
            "no record: the older default, which earlier versions opened"
        );

        fs::remove_dir_all(&in_home).unwrap();
        assert_eq!(
            default(Some(&in_home), Some(&documents)),
            in_documents,
            "the last one is gone (Windows moved it, or the user did)"
        );
    }

    #[test]
    fn a_picked_folder_gets_a_library_folder_unless_it_is_one() {
        let dir = tempfile::tempdir().unwrap();
        let picked = dir.path().join("Pictures");
        fs::create_dir(&picked).unwrap();
        let inside = picked.join("FaceIdentify");
        assert_eq!(library_in(&picked), inside);

        fs::create_dir(&inside).unwrap();
        assert_eq!(library_in(&inside), inside, "empty and already named");
        fs::write(inside.join("notes.txt"), "mine").unwrap();
        assert_eq!(library_in(&inside), inside.join("FaceIdentify"));

        fs::create_dir(picked.join("database")).unwrap();
        fs::write(picked.join("database").join("library.db"), "").unwrap();
        assert_eq!(library_in(&picked), picked, "a library is opened as it is");
    }

    #[test]
    fn noting_the_last_default_leaves_the_users_choice_alone() {
        let dir = tempfile::tempdir().unwrap();
        let (chosen, last) = (dir.path().join("chosen"), dir.path().join("last"));
        assert_eq!(load_last_default(dir.path()), None);
        save_library_root(dir.path(), &chosen).unwrap();
        save_last_default(dir.path(), &last).unwrap();
        assert_eq!(load_saved_library_root(dir.path()), Some(chosen));
        assert_eq!(load_last_default(dir.path()), Some(last));
    }

    #[test]
    fn a_new_library_never_falls_back_to_onedrive() {
        let dir = tempfile::tempdir().unwrap();
        let documents = dir.path().join("OneDrive").join("Documents");
        let legacy = dir.path().join("AppData").join("library");
        assert_eq!(
            default_library_root(None, Some(documents), None, legacy.clone(), &[]),
            legacy
        );
    }

    #[test]
    #[cfg(windows)]
    fn a_folder_gives_its_pictures_and_videos_and_never_what_a_link_leads_to() {
        use std::os::windows::ffi::OsStringExt;
        let dir = tempfile::tempdir().unwrap();
        let folder = dir.path().join("photos");
        let put = |path: &str| {
            let path = folder.join(path);
            fs::create_dir_all(path.parent().unwrap()).unwrap();
            fs::write(&path, "1234").unwrap();
            path.display().to_string()
        };
        let first = put("a.JPG");
        let deep = put("trips\\2026\\b.png");
        let clip = put("trips\\clip.mp4");
        put("notes.txt");
        let phone = put("phone.heic");
        put("scan.gif");
        let odd = std::ffi::OsString::from_wide(&[0xD800, 0x2E, 0x6A, 0x70, 0x67]); // (".jpg")
        fs::write(folder.join(odd), "1234").unwrap();
        put("no extension");
        put("Library\\database\\library.db");
        put("Library\\originals\\already.jpg");
        put("hidden\\c.jpg");
        let outside = dir.path().join("outside");
        fs::create_dir(&outside).unwrap();
        fs::write(outside.join("d.jpg"), "1234").unwrap();
        let run = |arguments: &[&std::ffi::OsStr]| {
            let done = std::process::Command::new("cmd")
                .arg("/c")
                .args(arguments)
                .output();
            assert!(done.unwrap().status.success());
        };
        run(&[
            "attrib".as_ref(),
            "+h".as_ref(),
            folder.join("hidden").as_os_str(),
        ]);
        for (name, target) in [("elsewhere", &outside), ("round", &folder)] {
            let link = folder.join(name);
            run(&[
                "mklink".as_ref(),
                "/J".as_ref(),
                link.as_os_str(),
                target.as_os_str(),
            ]);
        }

        let found = media_in(&folder).unwrap();

        assert_eq!(found.files, [first, phone, deep, clip]);
        assert_eq!((found.videos, found.bytes), (1, 16));
        assert_eq!((found.unsupported, found.unreadable), (1, 1));
        assert!(media_in(&folder.join("absent")).is_err());
        assert_eq!(
            media_in(&folder.join("Library")).unwrap(),
            FolderMedia::default()
        );
    }

    #[test]
    fn a_library_folder_is_made_and_must_take_files() {
        let dir = tempfile::tempdir().unwrap();
        let root = dir.path().join("a").join("FaceIdentify");
        prepare_library(&root).unwrap();
        assert_eq!(fs::read_dir(&root).unwrap().count(), 0, "nothing is left");

        // the test file cannot be made: refused, and what is there is left alone
        fs::write(write_probe(&root), "the user's").unwrap();
        assert!(prepare_library(&root).is_err());
        assert_eq!(
            fs::read_to_string(write_probe(&root)).unwrap(),
            "the user's"
        );
        let file = dir.path().join("file");
        fs::write(&file, "").unwrap();
        assert!(prepare_library(&file).is_err());
    }

    #[test]
    fn a_pick_inside_onedrive_saves_and_makes_nothing_until_confirmed() {
        let dir = tempfile::tempdir().unwrap();
        let (config, cloud) = (dir.path().join("config"), dir.path().join("Cloud"));
        let before = dir.path().join("before");
        save_library_root(&config, &before).unwrap();
        let picked = cloud.join("Pictures");
        fs::create_dir_all(&picked).unwrap();

        let pick = pick_library(&config, &picked, std::slice::from_ref(&cloud)).unwrap();

        assert_eq!(pick.root, picked.join("FaceIdentify"));
        assert!(!pick.saved);
        assert!(!pick.root.exists(), "no folder is made");
        assert_eq!(load_saved_library_root(&config), Some(before.clone()));
        // leaving it there (cancelling) is leaving everything as it was; confirming keeps it
        adopt_library(&config, &pick.root).unwrap();
        assert!(pick.root.is_dir());
        assert_eq!(load_saved_library_root(&config), Some(pick.root));
    }

    #[test]
    fn only_the_folder_that_was_shown_is_used_and_a_failed_save_can_be_retried() {
        let dir = tempfile::tempdir().unwrap();
        let config = dir.path().join("config");
        let (shown, other) = (dir.path().join("a"), dir.path().join("b"));
        let held = Mutex::new(Some(shown.clone()));

        assert!(adopt_held_library(&config, &held, &other).is_err());
        assert!(!shown.exists() && load_saved_library_root(&config).is_none());
        assert_eq!(*held.lock().unwrap(), Some(shown.clone()), "still waiting");

        fs::write(&shown, "a file, so the folder cannot be made").unwrap();
        assert!(adopt_held_library(&config, &held, &shown).is_err());
        assert_eq!(
            *held.lock().unwrap(),
            Some(shown.clone()),
            "kept for another try"
        );
        fs::remove_file(&shown).unwrap();

        assert_eq!(adopt_held_library(&config, &held, &shown).unwrap(), shown);
        assert_eq!(load_saved_library_root(&config), Some(shown));
        assert!(held.lock().unwrap().is_none());
        assert!(
            adopt_held_library(&config, &held, &other).is_err(),
            "nothing is left to use"
        );
    }

    #[test]
    fn a_pick_outside_onedrive_is_saved_at_once() {
        let dir = tempfile::tempdir().unwrap();
        let config = dir.path().join("config");
        let picked = dir.path().join("Pictures");
        fs::create_dir(&picked).unwrap();

        let pick = pick_library(&config, &picked, &[dir.path().join("Cloud")]).unwrap();

        assert!(pick.saved);
        assert!(pick.root.is_dir());
        assert_eq!(load_saved_library_root(&config), Some(pick.root));
    }

    #[cfg(windows)]
    #[test]
    fn a_link_into_onedrive_is_in_onedrive() {
        let dir = tempfile::tempdir().unwrap();
        let (cloud, link) = (dir.path().join("OneDrive"), dir.path().join("link"));
        fs::create_dir(&cloud).unwrap();
        let made = std::process::Command::new("cmd")
            .args(["/c", "mklink", "/J"])
            .args([&link, &cloud])
            .output()
            .unwrap();
        assert!(made.status.success());
        assert!(in_onedrive(&link, &[]));
        assert!(in_onedrive(&link.join("FaceIdentify"), &[]), "not made yet");
        assert!(!in_onedrive(&dir.path().join("other"), &[]));
    }

    #[cfg(windows)]
    #[test]
    fn a_onedrive_root_that_is_a_link_counts_by_where_it_really_is() {
        let dir = tempfile::tempdir().unwrap();
        let (real, sync) = (dir.path().join("CloudData"), dir.path().join("Sync"));
        fs::create_dir_all(real.join("Photos")).unwrap();
        let made = std::process::Command::new("cmd")
            .args(["/c", "mklink", "/J"])
            .args([&sync, &real])
            .output()
            .unwrap();
        assert!(made.status.success());
        let roots = [sync.clone()]; // (what the OneDrive variable says: the link)

        assert!(in_onedrive(&sync.join("Photos"), &roots), "by the link");
        assert!(
            in_onedrive(&real.join("Photos"), &roots),
            "by the real folder"
        );
        assert!(!in_onedrive(&dir.path().join("Other"), &roots));
        // and a new library is not put there either
        let legacy = dir.path().join("legacy");
        assert_eq!(
            default_library_root(
                None,
                Some(real.join("Documents")),
                None,
                legacy.clone(),
                &roots
            ),
            legacy
        );
    }

    #[test]
    fn only_one_folder_choice_runs_at_a_time() {
        let flag = std::sync::atomic::AtomicBool::new(false);
        let first = OneAtATime::take(&flag).expect("free");
        assert!(
            OneAtATime::take(&flag).is_none(),
            "busy while the first is held"
        );
        assert!(
            OneAtATime::take(&flag).is_none(),
            "a refused choice does not free it for the next one"
        );
        drop(first);
        assert!(OneAtATime::take(&flag).is_some(), "free again");
    }

    #[test]
    fn a_folder_is_in_onedrive_by_its_root_or_by_its_name() {
        let base = std::env::temp_dir();
        let roots = [base.join("Cloud"), PathBuf::new()];
        let within = |path: PathBuf| in_onedrive(&path, &roots);

        assert!(within(base.join("cloud").join("Documents")));
        assert!(within(base.join("OneDrive").join("Documents")));
        assert!(within(base.join("OneDrive - Contoso").join("Documents")));
        #[cfg(windows)]
        assert!(within(PathBuf::from(format!(
            r"\\?\{}",
            base.join("Cloud").join("Documents").display()
        ))));
        assert!(!within(base.join("Cloudy").join("Documents")));
        assert!(!within(base.join("My OneDrive notes")));
        assert!(!within(base.join("Documents")));
    }

    #[test]
    fn the_development_profile_follows_the_build_unless_the_environment_decides() {
        assert!(development_profile(None, true));
        assert!(!development_profile(None, false));
        assert!(development_profile(Some("1".into()), false));
        assert!(development_profile(Some("true".into()), false));
        assert!(!development_profile(Some("0".into()), true));
        assert!(!development_profile(Some("false".into()), true));
        assert!(
            development_profile(Some("banana".into()), true),
            "anything else: the build decides"
        );
    }
}
