"""Scripts d'installation et d'exploitation : syntaxe, ShellCheck, fonctions communes, outil de pilotage,
fichier Compose. L'installation complète est testée sur une machine Ubuntu neuve par le workflow
« Installation de bout en bout »."""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = [ROOT / "install.sh", *sorted((ROOT / "deploy/scripts").glob("*.sh")), ROOT / "deploy/scripts/opportora"]
LIB = ROOT / "deploy/scripts/lib.sh"


def bash(code: str, **env) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", "-c", code], capture_output=True, text=True, env={**os.environ, **env}, timeout=60)


@pytest.mark.parametrize("script", SCRIPTS, ids=lambda p: p.name)
def test_syntax(script):
    assert subprocess.run(["bash", "-n", str(script)], capture_output=True).returncode == 0


@pytest.mark.skipif(not shutil.which("shellcheck"), reason="shellcheck absent")
def test_shellcheck():
    r = subprocess.run(["shellcheck", "-x", "-P", str(ROOT / "deploy/scripts"), *map(str, SCRIPTS)],
                       capture_output=True, text=True, cwd=ROOT)
    assert r.returncode == 0, r.stdout


def test_env_helpers(tmp_path):
    env = tmp_path / ".env"
    env.write_text("OPP_SECRET_KEY=   # généré automatiquement\nPOSTGRES_PASSWORD=changez-moi\nKEEP=valeur\n"
                   'QUOTED="Opportora <alertes@opportora.com>"\n')
    r = bash(f'''. "{LIB}"
        set_kv_if_empty "{env}" OPP_SECRET_KEY "$(gen_secret 64)"
        set_kv_if_empty "{env}" POSTGRES_PASSWORD nouveau
        set_kv_if_empty "{env}" KEEP autre
        set_kv "{env}" ADMIN_ALLOW_IPS "0.0.0.0/0 ::/0"
        set_kv "{env}" ADMIN_ALLOW_IPS "203.0.113.4/32 2001:db8::/48"
        echo "secret=$(get_kv "{env}" OPP_SECRET_KEY | wc -c)"
        echo "pg=$(get_kv "{env}" POSTGRES_PASSWORD)"
        echo "keep=$(get_kv "{env}" KEEP)"
        echo "ips=$(get_kv "{env}" ADMIN_ALLOW_IPS)"
        echo "quoted=$(get_kv "{env}" QUOTED)"
        echo "absent=[$(get_kv "{env}" ABSENT)]"''')
    assert r.returncode == 0, r.stderr
    out = dict(line.split("=", 1) for line in r.stdout.strip().splitlines())
    assert out["secret"] == "64" and out["pg"] == "nouveau" and out["keep"] == "valeur"
    assert out["ips"] == "203.0.113.4/32 2001:db8::/48" and out["quoted"] == "Opportora <alertes@opportora.com>"
    assert out["absent"] == "[]"
    text = env.read_text()
    assert text.count("ADMIN_ALLOW_IPS=") == 1 and 'ADMIN_ALLOW_IPS="203.0.113.4/32 2001:db8::/48"' in text


def test_ghcr_image_name():
    r = bash(f'. "{LIB}"; OPP_REPO=OptimiumNexusLLC/Opportora; ghcr_image 0123456789abcdef0123')
    assert r.stdout == "ghcr.io/optimiumnexusllc/opportora:0123456789ab"


def _fake_install(tmp_path: Path) -> Path:
    d = tmp_path / "opportora"
    (d / "scripts").mkdir(parents=True)
    for f in (ROOT / "deploy/scripts").iterdir():
        shutil.copy(f, d / "scripts" / f.name)
    shutil.copy(ROOT / ".env.example", d / ".env")
    return d


def test_cli_help_config_and_deploy_settings(tmp_path):
    d = _fake_install(tmp_path)
    cli = str(d / "scripts/opportora")
    assert "update [--ref R]" in bash(f'"{cli}" help').stdout
    shown = bash(f'"{cli}" config', OPP_DIR=str(d))
    assert shown.returncode == 0 and "E-mails" in shown.stderr + shown.stdout
    assert "à configurer" in shown.stderr
    r = bash(f'"{cli}" config set OPP_SMTP_HOST smtp.exemple.com --no-restart', OPP_DIR=str(d))
    assert r.returncode == 0 and "OPP_SMTP_HOST" in r.stdout
    assert bash(f'"{cli}" config get OPP_SMTP_HOST', OPP_DIR=str(d)).stdout.strip() == "smtp.exemple.com"
    assert bash(f'"{cli}" config set "mauvaise clé" x', OPP_DIR=str(d)).returncode != 0
    r = bash(f'"{cli}" config deploy ref develop', OPP_DIR=str(d))
    assert "OPP_REF=develop" in r.stdout and "OPP_REF=develop" in (d / "deploy.conf").read_text()
    assert bash(f'"{cli}" config deploy image-source magique', OPP_DIR=str(d)).returncode != 0
    assert bash(f'"{cli}" status', OPP_DIR=str(d)).returncode != 0  # rien de déployé : message clair
    assert bash(f'"{cli}" inconnue', OPP_DIR=str(d)).returncode == 1


def test_install_help_and_required_options():
    r = bash(f'bash "{ROOT}/install.sh" --help')
    assert r.returncode == 0 and "--domain" in r.stdout and "git clone" in r.stdout
    assert bash(f'bash "{ROOT}/install.sh" --option-inconnue').returncode == 1


@pytest.mark.skipif(not shutil.which("docker"), reason="docker absent")
def test_compose_file_is_valid(tmp_path):
    env = tmp_path / ".env"
    env.write_text("POSTGRES_PASSWORD=x\nREDIS_PASSWORD=y\nOPP_DOMAIN=localhost\nACME_EMAIL=a@b.co\n")
    shutil.copy(ROOT / "deploy/docker-compose.prod.yml", tmp_path / "docker-compose.prod.yml")
    shutil.copy(ROOT / "deploy/Caddyfile", tmp_path / "Caddyfile")
    r = subprocess.run(["docker", "compose", "-f", str(tmp_path / "docker-compose.prod.yml"), "--env-file", str(env),
                        "config", "-q"], capture_output=True, text=True, env={**os.environ, "OPP_IMAGE": "opportora:test"})
    assert r.returncode == 0, r.stderr
