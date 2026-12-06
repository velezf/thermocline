"""The server side of a deploy (ADR 0054): ``deploy/`` ships in the image, and the deploy
document runs its installer on the instance as root.

The scripts run here for real, against a throwaway host root (``THERMOCLINE_HOST_ROOT``) with
stand-ins for ``docker``, ``systemctl``, ``curl``, ``journalctl``, ``aws``, ``chown``,
``dnf``, ``rpm`` and ``sleep`` that log their arguments and answer as the test says. ``scripts/deploy.sh`` (GitHub's side) is
tested the same way. The first real deploy checks them on the instance itself.
"""

from __future__ import annotations

import gzip
import json
import os
import re
import runpy
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

from thermocline import DEFAULT_PORT

ROOT = Path(__file__).resolve().parents[1]
DEPLOY = ROOT / "deploy"
NAMES = runpy.run_path(str(ROOT / "infra" / "thermocline_infra" / "names.py"))
IMAGE = NAMES["IMAGE"]
DOMAIN = NAMES["DOMAIN"]

OLD = "sha256:" + "a" * 64
NEW = "sha256:" + "b" * 64
BUCKET = "thermocline-app-backups-test"

# Stand-ins. Each logs "<name> <args>" to $STUB_LOG, one line per call.
STUBS = {
    "docker": r"""
line="docker $*"
echo "${line//$'\n'/ }" >>"$STUB_LOG"  # the backup's Python spans lines: log one line
case "$1" in
  run)
    if printf '%s\n' "$@" | grep -q make_backup; then
      [ -z "${STUB_BACKUP_FAIL:-}" ] || { echo "backup failed" >&2; exit 1; }
      label="${@: -1}"
      name="thermocline-20261205-071500-$label.sqlite3"
      mkdir -p "$THERMOCLINE_HOST_ROOT/var/lib/thermocline/offsite"
      echo "copy" >"$THERMOCLINE_HOST_ROOT/var/lib/thermocline/offsite/$name"
      echo "${STUB_BACKUP_ANSWER:-/app/instance/offsite/$name}"
    elif printf '%s\n' "$@" | grep -q user_version; then
      file="${@: -1}"
      cat "$STUB_STATE/version-$(basename "$file")" 2>/dev/null || echo 4
    elif printf '%s\n' "$@" | grep -q check_restorable; then
      file="${@: -1}"
      case " ${STUB_CHECK_FAIL:-} " in
        *" $(basename "$file") "*) echo "restore: $file is not a thermocline database" >&2; exit 1 ;;
      esac
      echo "schema version 4, 212 dives, 1 accounts"
    fi ;;
esac
""",
    "systemctl": r"""
echo "systemctl $*" >>"$STUB_LOG"
if [ "$1" = is-active ]; then [ -n "${STUB_CADDY_ACTIVE:-}" ]; exit $?; fi
""",
    "curl": r"""
echo "curl $*" >>"$STUB_LOG"
current="$(sed -n 's/^IMAGE=//p' "$THERMOCLINE_HOST_ROOT/etc/thermocline/image")"
case " ${STUB_UNHEALTHY:-} " in *" $current "*) exit 7 ;; esac
# Unhealthy for as long as the database holds exactly this.
db="$THERMOCLINE_HOST_ROOT/var/lib/thermocline/thermocline.sqlite3"
if [ -n "${STUB_UNHEALTHY_DB:-}" ] && [ "$(cat "$db" 2>/dev/null)" = "$STUB_UNHEALTHY_DB" ]; then
  exit 7
fi
echo '{"ok": true}'
""",
    "journalctl": 'echo "journalctl $*" >>"$STUB_LOG"; echo "app log line"\n',
    "sleep": 'echo "sleep $*" >>"$STUB_LOG"\n',
    "chown": 'echo "chown $*" >>"$STUB_LOG"\n',
    # The installed packages are the lines of $STUB_STATE/rpm-qa; an upgrade adds one.
    "dnf": r"""
echo "dnf $*" >>"$STUB_LOG"
[ -z "${STUB_DNF_FAIL:-}" ] || { echo "Error: Failed to download metadata for repo" >&2; exit 1; }
[ -z "${STUB_DNF_UPGRADES:-}" ] || echo "kernel-6.18.99" >>"$STUB_STATE/rpm-qa"
""",
    "rpm": 'cat "$STUB_STATE/rpm-qa" 2>/dev/null || echo "kernel-6.18.1"\n',
    "aws": r"""
echo "aws $*" >>"$STUB_LOG"
case "$1 $2" in
  "s3 cp")  # a download answers with the object the test put in the bucket, if any
    src="${@: -2:1}"; dst="${@: -1}"
    case "$src" in
      s3://*)
        cp "$STUB_STATE/object" "$dst" 2>/dev/null || {
          echo "fatal error: An error occurred (404) when calling the HeadObject operation" >&2
          exit 1
        } ;;
    esac ;;
  "ssm get-parameters-by-path") cat "$STUB_STATE/parameters.json" ;;
  "ec2 describe-instances") cat "$STUB_STATE/instances.txt" ;;
  "ssm send-command") echo "cmd-123" ;;
  "ssm get-command-invocation")
    n=$(cat "$STUB_STATE/polls" 2>/dev/null || echo 0); echo $((n + 1)) >"$STUB_STATE/polls"
    if [ "$n" -lt 2 ]; then echo '{"status": "InProgress", "out": "", "err": ""}'
    else cat "$STUB_STATE/invocation.json"; fi ;;
esac
""",
}


@pytest.fixture
def host(tmp_path):
    """A host root as the instance has it after first boot, plus stand-ins on PATH."""
    root = tmp_path / "root"
    (root / "etc/thermocline").mkdir(parents=True)
    (root / "etc/thermocline/infra.env").write_text(
        f"BACKUP_BUCKET={BUCKET}\nAWS_REGION=us-east-1\nSECRETS_PATH=/thermocline/app\n"
    )
    (root / "var/lib/thermocline").mkdir(parents=True)
    release = root / "opt/thermocline/releases" / NEW
    shutil.copytree(DEPLOY, release)
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    for name, body in STUBS.items():
        path = bin_ / name
        path.write_text("#!/bin/bash\n" + body)
        path.chmod(path.stat().st_mode | stat.S_IXUSR)
    state = tmp_path / "state"
    state.mkdir()
    log = tmp_path / "calls.log"
    log.touch()
    env = {
        "PATH": f"{bin_}:{os.environ['PATH']}",
        "HOME": str(tmp_path),
        "THERMOCLINE_HOST_ROOT": str(root),
        "THERMOCLINE_HEALTH_WAIT_S": "4",
        "STUB_LOG": str(log),
        "STUB_STATE": str(state),
    }

    class Host:
        def __init__(self):
            self.root, self.release, self.state, self.env = root, release, state, env

        def run(self, script: Path, *args: str, **stub_env: str):
            return subprocess.run(
                ["bash", str(script), *args],
                env={**self.env, **stub_env},
                capture_output=True,
                text=True,
                timeout=60,
                check=False,  # the tests read the exit status themselves
            )

        def install(self, digest: str = NEW, **stub_env: str):
            return self.run(self.release / "install.sh", digest, **stub_env)

        def calls(self, prefix: str = "") -> list[str]:
            return [c for c in log.read_text().splitlines() if c.startswith(prefix)]

        def image(self) -> str | None:
            path = root / "etc/thermocline/image"
            return path.read_text().strip().removeprefix("IMAGE=") if path.exists() else None

        def deployed(self, digest: str = OLD) -> None:
            """As after an earlier deploy of ``digest``, with a database."""
            (root / "etc/thermocline/image").write_text(f"IMAGE={IMAGE}@{digest}\n")
            (root / "var/lib/thermocline/thermocline.sqlite3").write_text("database")
            first = self.install(digest, STUB_CADDY_ACTIVE="1")
            assert first.returncode == 0, first.stderr
            log.write_text("")

    return Host()


def backups_made(host) -> list[str]:
    return [c for c in host.calls("docker run") if "make_backup" in c]


# --- install.sh ----------------------------------------------------------------------------


@pytest.mark.parametrize("bad", ["", "latest", "sha256:abc", "sha256:" + "b" * 64 + ";reboot"])
def test_install_takes_only_a_digest_and_changes_nothing_otherwise(host, bad):
    result = host.install(bad)
    assert result.returncode == 2
    assert "not an image digest" in result.stderr
    assert host.calls() == []
    assert host.image() is None


def test_first_deploy_installs_the_units_and_starts_the_image_with_no_backup(host):
    result = host.install()
    assert result.returncode == 0, result.stderr
    assert host.image() == f"{IMAGE}@{NEW}"
    units = host.root / "etc/systemd/system"
    assert sorted(p.name for p in units.iterdir()) == [
        "caddy.service",
        "thermocline-backup.service",
        "thermocline-backup.timer",
        "thermocline-os-update.service",
        "thermocline-os-update.timer",
        "thermocline.service",
    ]
    assert (host.root / "etc/thermocline/Caddyfile").is_file()
    lib = host.root / "usr/local/lib/thermocline"
    assert os.access(lib / "backup.sh", os.X_OK) and os.access(lib / "load-secrets.sh", os.X_OK)
    assert os.access(lib / "os-update.sh", os.X_OK)
    assert backups_made(host) == [], "no database yet, so nothing to back up"
    systemctl = host.calls("systemctl")
    assert "systemctl daemon-reload" in systemctl
    timers = "thermocline-backup.timer thermocline-os-update.timer"
    assert f"systemctl enable thermocline.service caddy.service {timers}" in systemctl
    assert f"systemctl start {timers}" in systemctl
    assert "systemctl restart thermocline.service" in systemctl
    assert "systemctl restart caddy.service" in systemctl, "Caddy wasn't running yet"
    assert any(f"127.0.0.1:{DEFAULT_PORT}/healthz" in c for c in host.calls("curl"))


def test_an_update_backs_up_with_the_previous_image_before_switching(host):
    host.deployed(OLD)
    result = host.install(NEW, STUB_CADDY_ACTIVE="1")
    assert result.returncode == 0, result.stderr
    (backup,) = backups_made(host)
    assert f"{IMAGE}@{OLD}" in backup, "the image being replaced reads the database"
    assert "--network none" in backup
    upload = [c for c in host.calls("aws s3 cp")]
    assert len(upload) == 1
    assert (
        f"s3://{BUCKET}/backups/pre-deploy/2026/12/thermocline-20261205-071500-pre-deploy"
        in (upload[0])
    )
    calls = host.calls()
    assert calls.index(next(c for c in calls if "make_backup" in c)) < calls.index(
        "systemctl restart thermocline.service"
    )
    assert host.image() == f"{IMAGE}@{NEW}"
    assert "systemctl restart caddy.service" not in calls, "Caddy's files didn't change"


def test_caddy_restarts_when_its_caddyfile_changes(host):
    host.deployed(OLD)
    caddyfile = host.release / "Caddyfile"
    caddyfile.write_text(caddyfile.read_text() + "\n# changed\n")
    result = host.install(NEW, STUB_CADDY_ACTIVE="1")
    assert result.returncode == 0, result.stderr
    assert "systemctl restart caddy.service" in host.calls()


def test_a_failed_backup_stops_the_deploy_before_anything_switches(host):
    host.deployed(OLD)
    result = host.install(NEW, STUB_CADDY_ACTIVE="1", STUB_BACKUP_FAIL="1")
    assert result.returncode != 0
    assert host.image() == f"{IMAGE}@{OLD}"
    assert "systemctl restart thermocline.service" not in host.calls()


def test_an_unhealthy_image_goes_back_to_the_previous_one_and_keeps_the_database(host):
    host.deployed(OLD)
    result = host.install(NEW, STUB_CADDY_ACTIVE="1", STUB_UNHEALTHY=f"{IMAGE}@{NEW}")
    assert result.returncode == 1
    assert "did not answer /healthz" in result.stderr
    assert "app log line" in result.stderr, "the app's log explains the failure"
    assert f"rolled back to {IMAGE}@{OLD}" in result.stderr
    assert host.image() == f"{IMAGE}@{OLD}"
    calls = host.calls("systemctl")
    assert calls.index("systemctl stop thermocline.service") < calls.index(
        "systemctl start thermocline.service"
    )
    db = host.root / "var/lib/thermocline/thermocline.sqlite3"
    assert db.read_text() == "database", "same schema: the database stays as it is"


def test_an_unhealthy_image_that_migrated_the_database_gets_the_pre_deploy_copy_back(host):
    host.deployed(OLD)
    (host.state / "version-thermocline.sqlite3").write_text("5\n")  # the new image migrated
    (host.state / "version-thermocline-20261205-071500-pre-deploy.sqlite3").write_text("4\n")
    result = host.install(NEW, STUB_CADDY_ACTIVE="1", STUB_UNHEALTHY=f"{IMAGE}@{NEW}")
    assert result.returncode == 1
    assert "restoring the pre-deploy copy" in result.stderr
    db = host.root / "var/lib/thermocline/thermocline.sqlite3"
    assert db.read_text() == "copy\n"
    assert host.image() == f"{IMAGE}@{OLD}"


def test_an_unhealthy_first_deploy_has_nothing_to_go_back_to(host):
    result = host.install(NEW, STUB_UNHEALTHY=f"{IMAGE}@{NEW}")
    assert result.returncode == 1
    assert "no previous image" in result.stderr


def test_only_the_newest_three_releases_are_kept(host):
    releases = host.root / "opt/thermocline/releases"
    for i in range(4):
        old = releases / f"sha256:{i:064d}"
        old.mkdir()
        os.utime(old, (1_000_000 + i, 1_000_000 + i))
    result = host.install()
    assert result.returncode == 0, result.stderr
    assert sorted(p.name for p in releases.iterdir()) == sorted(
        [NEW, f"sha256:{3:064d}", f"sha256:{2:064d}"]
    )


# --- backup.sh -----------------------------------------------------------------------------


def test_backup_uploads_a_compressed_verified_copy_and_prints_where_it_is(host):
    (host.root / "etc/thermocline/image").write_text(f"IMAGE={IMAGE}@{OLD}\n")
    result = host.run(DEPLOY / "backup.sh", "nightly")
    assert result.returncode == 0, result.stderr
    copy = host.root / "var/lib/thermocline/offsite/thermocline-20261205-071500-nightly.sqlite3"
    assert result.stdout.strip() == str(copy)
    (upload,) = host.calls("aws s3 cp")
    assert f"{copy}.gz s3://{BUCKET}/backups/nightly/2026/12/{copy.name}.gz" in upload
    assert "--region us-east-1" in upload
    assert not Path(f"{copy}.gz").exists(), "the compressed file is removed after the upload"
    (made,) = backups_made(host)
    assert f"{IMAGE}@{OLD}" in made


@pytest.mark.parametrize("label", ["", "weekly", "../x"])
def test_backup_refuses_an_unknown_label(host, label):
    result = host.run(DEPLOY / "backup.sh", label)
    assert result.returncode == 2
    assert host.calls() == []


def test_backup_stops_on_an_unexpected_answer_and_uploads_nothing(host):
    (host.root / "etc/thermocline/image").write_text(f"IMAGE={IMAGE}@{OLD}\n")
    result = host.run(DEPLOY / "backup.sh", "manual", STUB_BACKUP_ANSWER="Traceback ...")
    assert result.returncode == 1
    assert host.calls("aws") == []


# --- restore.sh ----------------------------------------------------------------------------

UPLOADED = "restore/thermocline-20261205-120000-manual.sqlite3"
NIGHTLY = "backups/nightly/2026/12/thermocline-20261204-071500-nightly.sqlite3.gz"
PRE_RESTORE = "thermocline-20261205-071500-pre-restore.sqlite3"  # the stand-in backup's name
SUMMARY = "schema version 4, 212 dives, 1 accounts"  # the stand-in check's answer


def restore(host, *args: str, **stub_env: str):
    return host.run(host.root / "usr/local/lib/thermocline/restore.sh", *args, **stub_env)


def database(host) -> Path:
    return host.root / "var/lib/thermocline/thermocline.sqlite3"


def incoming(host) -> Path:
    return host.root / "var/lib/thermocline/incoming"


def offer(host, content: bytes = b"restored") -> None:
    """Put the object every download answers with into the stand-in bucket."""
    (host.state / "object").write_bytes(content)


def checks_made(host) -> list[str]:
    return [c for c in host.calls("docker run") if "check_restorable" in c]


def test_the_installer_puts_the_restore_command_on_the_server(host):
    result = host.install()
    assert result.returncode == 0, result.stderr
    assert os.access(host.root / "usr/local/lib/thermocline/restore.sh", os.X_OK)


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "thermocline.sqlite3",
        "restore/notes.txt",
        "restore/../backups/x.sqlite3",
        f"s3://{BUCKET}/{UPLOADED}",
        UPLOADED + ";reboot",
        "/etc/passwd",
        "other/x.sqlite3",
    ],
)
def test_restore_takes_only_a_database_under_restore_or_backups(host, bad):
    host.deployed(OLD)
    result = restore(host, bad, "--replace")
    assert result.returncode == 2
    assert "usage" in result.stderr
    assert host.calls() == []
    assert database(host).read_text() == "database"


def test_restore_refuses_an_option_it_does_not_know(host):
    host.deployed(OLD)
    offer(host)
    result = restore(host, UPLOADED, "--force")
    assert result.returncode == 2
    assert host.calls() == []


def test_without_replace_restore_checks_the_file_and_changes_nothing(host):
    host.deployed(OLD)
    offer(host)
    result = restore(host, UPLOADED)
    assert result.returncode == 0, result.stderr
    (download,) = host.calls("aws s3 cp")
    assert f" s3://{BUCKET}/{UPLOADED} " in download
    assert "--region us-east-1" in download
    (check,) = checks_made(host)
    assert f"{IMAGE}@{OLD}" in check, "the installed image reads it"
    assert "--network none" in check
    assert SUMMARY in result.stdout
    assert "--replace" in result.stdout, "says how to go on"
    assert host.calls("systemctl") == []
    assert backups_made(host) == []
    assert database(host).read_text() == "database"
    assert not incoming(host).exists(), "the download is removed"


def test_replace_backs_up_then_swaps_the_database_and_waits_for_healthz(host):
    host.deployed(OLD)
    offer(host)
    for suffix in ("-wal", "-shm"):
        Path(f"{database(host)}{suffix}").write_text("the old database's")
    result = restore(host, UPLOADED, "--replace")
    assert result.returncode == 0, result.stderr
    assert database(host).read_bytes() == b"restored"
    assert stat.S_IMODE(database(host).stat().st_mode) == 0o600
    for suffix in ("-wal", "-shm"):
        assert not Path(f"{database(host)}{suffix}").exists()
    (made,) = backups_made(host)
    assert made.endswith(" pre-restore")
    (upload,) = [c for c in host.calls("aws s3 cp") if f" s3://{BUCKET}/backups/" in c]
    assert f"s3://{BUCKET}/backups/pre-restore/2026/12/{PRE_RESTORE}.gz" in upload
    calls = host.calls()
    steps = [
        "check_restorable",
        "make_backup",
        "systemctl stop thermocline.service",
        f"chown {NAMES['APP_UID']}:{NAMES['APP_UID']} ",
        "systemctl start thermocline.service",
        f"127.0.0.1:{DEFAULT_PORT}/healthz",
    ]
    order = [next(i for i, c in enumerate(calls) if step in c) for step in steps]
    assert order == sorted(order), calls
    assert f"restored {UPLOADED}" in result.stdout
    assert SUMMARY in result.stdout
    assert not incoming(host).exists()


def test_replace_unpacks_a_compressed_backup(host):
    host.deployed(OLD)
    offer(host, gzip.compress(b"last night"))
    result = restore(host, NIGHTLY, "--replace")
    assert result.returncode == 0, result.stderr
    (download,) = [c for c in host.calls("aws s3 cp") if f" s3://{BUCKET}/{NIGHTLY} " in c]
    assert download
    assert database(host).read_bytes() == b"last night"


def test_a_file_that_fails_the_check_is_never_put_in_place(host):
    host.deployed(OLD)
    offer(host)
    result = restore(host, UPLOADED, "--replace", STUB_CHECK_FAIL=Path(UPLOADED).name)
    assert result.returncode == 1
    assert "not a thermocline database" in result.stderr
    assert host.calls("systemctl") == []
    assert backups_made(host) == []
    assert database(host).read_text() == "database"
    assert not incoming(host).exists()


def test_an_object_that_is_not_in_the_bucket_changes_nothing(host):
    host.deployed(OLD)
    result = restore(host, UPLOADED, "--replace")
    assert result.returncode == 1
    assert host.calls("docker") == []
    assert host.calls("systemctl") == []
    assert database(host).read_text() == "database"
    assert not incoming(host).exists()


def test_a_failed_backup_stops_the_restore_while_the_app_still_runs(host):
    host.deployed(OLD)
    offer(host)
    result = restore(host, UPLOADED, "--replace", STUB_BACKUP_FAIL="1")
    assert result.returncode != 0
    assert "backup failed" in result.stderr
    assert host.calls("systemctl") == []
    assert database(host).read_text() == "database"


def test_an_unhealthy_restore_puts_the_previous_database_back(host):
    host.deployed(OLD)
    offer(host)
    result = restore(host, UPLOADED, "--replace", STUB_UNHEALTHY_DB="restored")
    assert result.returncode == 1
    assert "did not answer /healthz" in result.stderr
    assert "app log line" in result.stderr, "the app's log explains the failure"
    assert "the previous database is back" in result.stderr
    assert database(host).read_text() == "copy\n", "the pre-restore copy"
    assert host.calls("systemctl") == [
        "systemctl stop thermocline.service",
        "systemctl start thermocline.service",
        "systemctl stop thermocline.service",
        "systemctl start thermocline.service",
    ]


def test_a_server_with_no_database_yet_is_restored_without_a_backup(host):
    host.deployed(OLD)
    database(host).unlink()
    offer(host)
    result = restore(host, UPLOADED, "--replace")
    assert result.returncode == 0, result.stderr
    assert backups_made(host) == []
    assert database(host).read_bytes() == b"restored"


def test_restore_needs_an_installed_image_to_check_the_file_with(host):
    offer(host)
    result = host.run(DEPLOY / "restore.sh", UPLOADED, "--replace")
    assert result.returncode == 1
    assert "no image is installed" in result.stderr
    assert host.calls() == []


def test_the_restore_command_names_the_port_and_user_of_their_authorities():
    text = (DEPLOY / "restore.sh").read_text()
    assert re.search(r"^APP_PORT=(\d+)", text, re.MULTILINE).group(1) == str(DEFAULT_PORT)
    assert re.search(r"^APP_UID=(\d+)", text, re.MULTILINE).group(1) == str(NAMES["APP_UID"])


def test_the_operator_may_upload_only_where_restore_reads():
    """infra/iam/operator.json: its one S3 permission puts a database under restore/ in the
    app stack's bucket. It reads nothing there and cannot touch the server's own backups."""
    policy = json.loads((ROOT / "infra/iam/operator.json").read_text())
    s3 = [s for s in policy["Statement"] if "s3:" in json.dumps(s["Action"])]
    assert len(s3) == 1, "one S3 statement: the upload for a restore"
    (stmt,) = s3
    assert (stmt["Effect"], stmt["Action"]) == ("Allow", "s3:PutObject")
    assert stmt["Resource"] == f"arn:aws:s3:::{NAMES['APP_STACK']}-*/restore/*"
    assert "Condition" not in stmt
    assert re.search(r"\^\(restore\|backups\)/", (DEPLOY / "restore.sh").read_text())


# --- os-update.sh --------------------------------------------------------------------------

UPGRADE = "dnf -y upgrade --releasever=latest"


def os_update(host, **stub_env: str):
    return host.run(DEPLOY / "os-update.sh", **stub_env)


def test_os_update_asks_for_the_latest_release_and_leaves_a_current_host_running(host):
    """Amazon Linux 2023 stays on the release it launched with until told otherwise."""
    result = os_update(host)
    assert result.returncode == 0, result.stderr
    assert host.calls("dnf") == [UPGRADE]
    assert host.calls("systemctl") == [], "nothing changed: no reboot"
    assert "nothing to update" in result.stdout


def test_os_update_reboots_when_packages_changed(host):
    """A new kernel, glibc or Docker only takes effect once what uses it restarts."""
    result = os_update(host, STUB_DNF_UPGRADES="1")
    assert result.returncode == 0, result.stderr
    calls = host.calls()
    assert calls.index(UPGRADE) < calls.index("systemctl reboot")
    assert "rebooting" in result.stdout


def test_a_failed_update_does_not_reboot(host):
    result = os_update(host, STUB_DNF_FAIL="1")
    assert result.returncode != 0
    assert "Failed to download metadata" in result.stderr
    assert host.calls("systemctl") == []


def test_the_weekly_update_runs_well_after_the_nightly_backup():
    """So the newest copy in the bucket is from before the update."""
    timer = (DEPLOY / "systemd/thermocline-os-update.timer").read_text()
    update = re.search(r"^OnCalendar=\w{3} \*-\*-\* (\d\d):(\d\d):00 UTC$", timer, re.MULTILINE)
    assert update, "one day a week, at a fixed time in UTC"
    backup = re.search(
        r"^OnCalendar=\*-\*-\* (\d\d):(\d\d):00 UTC$",
        (DEPLOY / "systemd/thermocline-backup.timer").read_text(),
        re.MULTILINE,
    )

    def minutes(found: re.Match) -> int:
        return int(found[1]) * 60 + int(found[2])

    # The backup may start up to 15 minutes late (RandomizedDelaySec).
    assert minutes(update) - minutes(backup) >= 60
    assert "Persistent=true" in timer
    service = (DEPLOY / "systemd/thermocline-os-update.service").read_text()
    assert "Type=oneshot" in service
    assert "ExecStart=/usr/local/lib/thermocline/os-update.sh" in service


# --- What the containers may do ------------------------------------------------------------


def test_the_app_container_can_gain_no_privileges():
    """It already runs as an unprivileged user; this empties what it could ever regain."""
    unit = (DEPLOY / "systemd/thermocline.service").read_text()
    assert "--cap-drop ALL" in unit
    assert "--cap-add" not in unit
    assert "--security-opt no-new-privileges" in unit


def test_caddy_keeps_only_the_capability_to_bind_its_ports():
    unit = (DEPLOY / "systemd/caddy.service").read_text()
    assert "--cap-drop ALL" in unit
    assert re.findall(r"--cap-add (\S+)", unit) == ["NET_BIND_SERVICE"]
    assert "--security-opt no-new-privileges" in unit


# --- load-secrets.sh -----------------------------------------------------------------------


def write_parameters(host, params: dict[str, str]) -> None:
    body = {
        "Parameters": [{"Name": f"/thermocline/app/{k}", "Value": v} for k, v in params.items()]
    }
    (host.state / "parameters.json").write_text(json.dumps(body))


def test_secrets_become_an_env_file_only_root_reads(host):
    write_parameters(host, {"AISSTREAM_API_KEY": "k1=x", "RAPIDAPI_KEY": "k2"})
    result = host.run(DEPLOY / "load-secrets.sh")
    assert result.returncode == 0, result.stderr
    env_file = host.root / "run/thermocline/env"
    assert env_file.read_text() == "AISSTREAM_API_KEY=k1=x\nRAPIDAPI_KEY=k2\n"
    assert stat.S_IMODE(env_file.stat().st_mode) == 0o600
    assert "k1" not in result.stdout + result.stderr, "values never reach the log"
    (call,) = host.calls("aws")
    assert "--path /thermocline/app" in call and "--with-decryption" in call


def test_a_parameter_that_is_not_an_env_name_leaves_the_old_file_in_place(host):
    env_file = host.root / "run/thermocline/env"
    env_file.parent.mkdir(parents=True)
    env_file.write_text("RAPIDAPI_KEY=old\n")
    write_parameters(host, {"lower-case": "v"})
    result = host.run(DEPLOY / "load-secrets.sh")
    assert result.returncode != 0
    assert env_file.read_text() == "RAPIDAPI_KEY=old\n"
    assert list(env_file.parent.iterdir()) == [env_file], "no temporary file left behind"


# --- scripts/deploy.sh (GitHub's side) -----------------------------------------------------


def send(host, digest=NEW, instances="i-0abc\n", status="Success", **stub_env):
    (host.state / "instances.txt").write_text(instances)
    invocation = {"status": status, "out": "install: deployed\n", "err": ""}
    (host.state / "invocation.json").write_text(json.dumps(invocation))
    return host.run(ROOT / "scripts/deploy.sh", digest, **stub_env)


def test_deploy_sends_the_document_to_the_one_instance_and_waits_for_it(host):
    result = send(host)
    assert result.returncode == 0, result.stderr
    (describe,) = host.calls("aws ec2 describe-instances")
    assert "Name=tag:aws:cloudformation:stack-name,Values=thermocline-app" in describe
    assert "Name=instance-state-name,Values=running" in describe
    (sent,) = host.calls("aws ssm send-command")
    assert "--document-name thermocline-deploy" in sent
    assert "--instance-ids i-0abc" in sent
    assert NEW in sent
    assert len(host.calls("aws ssm get-command-invocation")) == 3
    assert "install: deployed" in result.stdout


def test_a_failed_deploy_fails_the_job_and_shows_the_instance_s_output(host):
    result = send(host, status="Failed")
    assert result.returncode == 1
    assert "install: deployed" in result.stdout


@pytest.mark.parametrize("instances", ["", "i-0abc\ti-0def\n"])
def test_deploy_needs_exactly_one_running_instance(host, instances):
    result = send(host, instances=instances)
    assert result.returncode == 1
    assert host.calls("aws ssm send-command") == []


def test_deploy_takes_only_a_digest(host):
    result = send(host, digest="latest")
    assert result.returncode == 2
    assert host.calls() == []


# --- What the files say, checked against their authorities ---------------------------------


def test_every_script_parses():
    for script in [*DEPLOY.glob("*.sh"), ROOT / "scripts/deploy.sh"]:
        subprocess.run(["bash", "-n", str(script)], check=True)


def test_the_installer_names_the_image_and_port_of_their_authorities():
    text = (DEPLOY / "install.sh").read_text()
    assert re.search(r'^IMAGE_REPO="([^"]+)"', text, re.MULTILINE).group(1) == IMAGE
    assert re.search(r"^APP_PORT=(\d+)", text, re.MULTILINE).group(1) == str(DEFAULT_PORT)


def test_the_app_unit_serves_the_domain_behind_one_proxy_with_the_database_on_the_host():
    unit = (DEPLOY / "systemd/thermocline.service").read_text()
    assert f"--publish 127.0.0.1:{DEFAULT_PORT}:{DEFAULT_PORT}" in unit
    assert "--volume /var/lib/thermocline:/app/instance" in unit
    assert f"--env THERMOCLINE_ORIGIN=https://{DOMAIN}" in unit
    assert "--env THERMOCLINE_TRUST_PROXY=1" in unit
    assert "--env-file /run/thermocline/env" in unit
    assert "EnvironmentFile=/etc/thermocline/image" in unit and "${IMAGE}" in unit
    assert "ExecStartPre=/usr/local/lib/thermocline/load-secrets.sh" in unit


def test_caddy_proxies_the_domain_to_the_app_and_redirects_www():
    caddyfile = (DEPLOY / "Caddyfile").read_text()
    assert re.search(rf"^{re.escape(DOMAIN)} \{{", caddyfile, re.MULTILINE)
    assert f"reverse_proxy thermocline:{DEFAULT_PORT}" in caddyfile
    assert f"redir https://{DOMAIN}{{uri}} permanent" in caddyfile


def test_caddy_is_pinned_by_digest():
    unit = (DEPLOY / "systemd/caddy.service").read_text()
    assert re.search(r"caddy:[0-9.]+-alpine@sha256:[0-9a-f]{64}$", unit, re.MULTILINE)


def test_the_nightly_timer_runs_the_backup():
    timer = (DEPLOY / "systemd/thermocline-backup.timer").read_text()
    assert "OnCalendar=" in timer and "Persistent=true" in timer
    service = (DEPLOY / "systemd/thermocline-backup.service").read_text()
    assert "ExecStart=/usr/local/lib/thermocline/backup.sh nightly" in service


def test_the_rollback_reads_databases_by_their_path_in_the_volume():
    """The container's working directory is /app, not /app/instance: a relative path opens
    nothing (found running install.sh's reader against a real image, 2026-12-05)."""
    text = (DEPLOY / "install.sh").read_text()
    assert 'f"file:/app/instance/{sys.argv[1]}?mode=ro"' in text
