"""A killed model installer leaves an absent or complete package after real startup recovery."""

import base64
import secrets
import uuid
import zipfile
from pathlib import Path

import pytest

from backend.api.real import real_processing
from backend.api.startup import create_backend_app
from backend.app.runtime.model_install import KNOWN_FILES, PACKAGE_KEY
from backend.app.runtime.package_store import RuntimePackageStore
from backend.infrastructure.storage.layout import StorageRoots
from tests.fixtures.api import library_settings, serving
from tests.fixtures.deterministic import FrozenClock, SeededUUIDs
from tests.fixtures.onnx_models import detector_model, embedder_model
from tests.fixtures.processes import acquire_soon, close_streams, kill_tree, start_until


@pytest.mark.parametrize(
    ("step", "present"),
    [
        ("download", False),
        ("extraction", False),
        ("staged", False),
        ("mid-copy", False),
        ("copied", False),
        ("marked", True),
        ("published", True),
        ("prepare", True),
    ],
)
async def test_killed_reference_model_install_recovers_on_backend_start(
    tmp_path: Path, clock: FrozenClock, new_id: SeededUUIDs, step: str, present: bool
) -> None:
    settings = library_settings(tmp_path, clock, new_id)
    roots = StorageRoots(settings.library_root, settings.local_state_root)
    roots.ensure_layout()
    models = tmp_path / "fixture-models"
    models.mkdir()
    (models / KNOWN_FILES[0].name).write_bytes(detector_model(()))
    (models / KNOWN_FILES[1].name).write_bytes(embedder_model(dimension=512))
    archive = tmp_path / "fixture-models.zip"
    with zipfile.ZipFile(archive, "w") as zipped:
        for known in KNOWN_FILES:
            zipped.write(models / known.name, known.name)
    script = "\n".join(
        [
            "import asyncio, dataclasses, hashlib, shutil, sys, uuid",
            "from pathlib import Path",
            "from backend.app.runtime import model_download, model_install",
            "from backend.app.runtime.package_store import RuntimePackageStore",
            "from backend.infrastructure.storage.layout import StorageRoots",
            "from backend.infrastructure.storage.library_lock import LibraryLock",
            "library, state, models, archive, stop_at = map(str, sys.argv[1:])",
            "roots = StorageRoots(Path(library), Path(state))",
            "def known_file(known):",
            "    data = (Path(models) / known.name).read_bytes()",
            "    digest = hashlib.sha256(data).hexdigest()",
            "    return dataclasses.replace(known, size_bytes=len(data), sha256=digest)",
            "model_install.KNOWN_FILES = tuple(known_file(k) for k in model_install.KNOWN_FILES)",
            "async def fetch(target, progress):",
            "    if stop_at == 'download':",
            "        target.write_bytes(Path(archive).read_bytes()[:32])",
            "        gate('download')",
            "    else:",
            "        shutil.copyfile(archive, target)",
            "model_download._fetch = fetch",
            "def gate(step):",
            "    if step == stop_at:",
            "        print('ready', flush=True)",
            "        sys.stdin.read(1)",
            "original_unpack = model_install._unpacked",
            "def unpack(source, target):",
            "    if stop_at == 'extraction':",
            "        target.mkdir(parents=True)",
            "        (target / 'partial').write_bytes(b'fixture')",
            "        gate('extraction')",
            "    return original_unpack(source, target)",
            "model_install._unpacked = unpack",
            "with LibraryLock(Path(library)):",
            "    store = RuntimePackageStore(roots, new_id=uuid.uuid4, checkpoint=gate)",
            "    original_copy = store._copy_verified",
            "    def copy(source, target, manifest):",
            "        if stop_at == 'mid-copy':",
            "            (target / 'partial').write_bytes(b'fixture')",
            "            gate('mid-copy')",
            "        return original_copy(source, target, manifest)",
            "    store._copy_verified = copy",
            "    manager = model_download.ModelDownloads()",
            "    asyncio.run(manager.start(store, lambda: gate('prepare')))",
        ]
    )
    child = start_until(
        script, str(settings.library_root), str(settings.local_state_root), str(models),
        str(archive), step,
        ready="ready",
    )  # fmt: skip
    try:
        kill_tree(child)
    finally:
        close_streams(child)
    acquire_soon(settings.library_root)

    secret = base64.urlsafe_b64encode(secrets.token_bytes(32)).rstrip(b"=").decode("ascii")
    app = create_backend_app(secret, settings, processing=real_processing(settings))
    async with serving(app, secret, tmp_path / "files", clock) as api:
        readiness = (await api.client.get("/readiness")).json()
        assert (readiness["capabilities"]["runtime_package"] == "READY") is present
        store = RuntimePackageStore(roots, new_id=uuid.uuid4)
        assert (store.get(PACKAGE_KEY) is not None) is present
        if present:
            assert store.verify(PACKAGE_KEY) == []
    acquire_soon(settings.library_root)
    assert not list(roots.installation.iterdir())
    leftovers = [path.name for path in (settings.local_state_root / "temp").iterdir()]
    assert any(name.startswith("model-download-") for name in leftovers)
    if step not in ("download", "prepare"):
        assert any(name.startswith("model-install-") for name in leftovers)
