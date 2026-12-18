"""Provision Hailo HEFs, decoder resources and tokenizer while online."""
import json
import os
from pathlib import Path

from hailo_apps.python.core.common.toolbox import resolve_arch
from hailo_apps.python.core.common.core import resolve_hef_paths
from hailo_apps.python.core.common.defines import WHISPER_H8_APP, RESOURCES_ROOT_PATH_DEFAULT, RESOURCES_NPY_DIR_NAME
from hailo_apps.python.standalone_apps.speech_recognition.speech_recognition import VARIANT_MODELS, _ensure_npy_assets
from transformers import AutoTokenizer

ROOT = Path(__file__).resolve().parents[2]
folder = Path(os.getenv("UZMAX_MODELS_DIR", ROOT / "models/offline")) / "hailo"
folder.mkdir(parents=True, exist_ok=True)
arch = resolve_arch(None)
variant = "base"
paths = resolve_hef_paths(hef_paths=list(VARIANT_MODELS[variant][arch]), app_name=WHISPER_H8_APP, arch=arch)
npy = Path(RESOURCES_ROOT_PATH_DEFAULT) / RESOURCES_NPY_DIR_NAME
_ensure_npy_assets(variant, npy, WHISPER_H8_APP, arch, RESOURCES_ROOT_PATH_DEFAULT)
AutoTokenizer.from_pretrained("openai/whisper-base")
(folder / "config.json").write_text(json.dumps({"arch": arch, "variant": variant,
    "encoder": str(paths[0].path), "decoder": str(paths[1].path), "npy": str(npy)}, indent=2))
print("Prepared Hailo Whisper resources", arch)
