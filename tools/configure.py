from pathlib import Path

import os
import shutil

project_root = Path(__file__).parent.parent.resolve()
assets_dir = project_root / "assets"


def configure_ocr_model():
    ocr_dir = assets_dir / "resource" / "model" / "ocr"
    if not ocr_dir.exists():
        print("OCR directory not found at assets/resource/model/ocr.")
        print("Please place your OCR model (e.g. ppocr_v6) under assets/resource/model/ocr.")
    else:
        print("Found existing OCR directory.")


def configure_dep():
    dep_dir = project_root / "deps"
    dep_target = Path(__file__).parent / "deps"
    if not dep_target.exists() and dep_dir.exists():
        try:
            rel_src = os.path.relpath(dep_dir, dep_target.parent)
            os.symlink(rel_src, dep_target, target_is_directory=True)
            print("tools/deps symlink configured.")
        except OSError as e:
            print(f"Failed to create symlink for deps: {e}")


def configure_agent():
    agent_dir = project_root / "agent"
    agent_target = assets_dir / "agent"
    if not agent_target.exists() and agent_dir.exists():
        try:
            rel_src = os.path.relpath(agent_dir, agent_target.parent)
            os.symlink(rel_src, agent_target, target_is_directory=True)
            print("assets/agent symlink configured.")
        except OSError as e:
            print(f"Failed to create symlink for agent: {e}")


def configure_config():
    config_dir = project_root / "config"
    config_target = config_dir / "maa_option.json"
    template_config = assets_dir / "config" / "maa_option.json"
    if not config_target.exists() and template_config.exists():
        try:
            config_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(template_config, config_target)
            print("config/maa_option.json configured.")
        except OSError as e:
            print(f"Failed to copy default config: {e}")


if __name__ == "__main__":
    configure_dep()
    configure_agent()
    configure_config()
    configure_ocr_model()

    print("Configuration finished.")
