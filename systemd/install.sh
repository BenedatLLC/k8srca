#!/bin/bash
# Install the reboot-persistence units. Run from the repo root.
set -euo pipefail
HERE="$(cd "$(dirname "$0")/.." && pwd)"

echo "installing user units (no root)..."
mkdir -p ~/.config/systemd/user
for unit in k8srca-up k8srca-tunnel k8srca-poller k8srca-slack; do
  sed "s|@WORKDIR@|$HERE|g" "$HERE/systemd/$unit.service" \
    > ~/.config/systemd/user/$unit.service
done
systemctl --user daemon-reload

# The tunnel is only needed when the API server is not routable from a
# container; enabling it otherwise would fail on every restart.
if grep -qE '^K8SRCA_SSH_HOST=.+' "$HERE/.env" 2>/dev/null; then
  systemctl --user enable --now k8srca-tunnel
  echo "  k8srca-tunnel enabled (Restart=always)"
else
  echo "  k8srca-tunnel NOT enabled: K8SRCA_SSH_HOST is unset in .env."
  echo "  That is correct if your API server is reachable from a container."
fi
systemctl --user enable --now k8srca-up
systemctl --user --no-pager status k8srca-up | head -5

# The two long-running processes. `up` prepares cluster access and starts
# neither, so without these a reboot leaves every check green and a bot that
# ignores you.
#
# Enabled only when the credentials they need are present: a unit that fails on
# every start is worse than one that was never installed, because it buries the
# reason in a restart loop.
# The poller serves the production pair (issue #61): both its ID and its key.
if grep -qE '^ANTHROPIC_PROD_ENVIRONMENT_ID=.+' "$HERE/.env" 2>/dev/null \
   && grep -qE '^ANTHROPIC_PROD_ENVIRONMENT_KEY=.+' "$HERE/.env" 2>/dev/null; then
  systemctl --user enable --now k8srca-poller
  echo "  k8srca-poller enabled"
else
  echo "  k8srca-poller NOT enabled: ANTHROPIC_PROD_ENVIRONMENT_ID or"
  echo "  ANTHROPIC_PROD_ENVIRONMENT_KEY is unset in .env. Create the environment and"
  echo "  generate its key in the Console (or, for an older .env, run"
  echo "  \`uv run k8srca env migrate\`), then:"
  echo "    systemctl --user enable --now k8srca-poller"
fi

if grep -qE '^SLACK_SOCKET_MODE_TOKEN=.+' "$HERE/.env" 2>/dev/null; then
  systemctl --user enable --now k8srca-slack
  echo "  k8srca-slack enabled"
else
  echo "  k8srca-slack NOT enabled: SLACK_SOCKET_MODE_TOKEN is unset in .env."
  echo "    systemctl --user enable --now k8srca-slack"
fi

# Without linger, user units wait for a first interactive login rather than
# starting at boot -- so the supervised tunnel would be missing after a reboot,
# and the symptom is the agent reporting it cannot reach the cluster while
# kubectl works fine. Offer to fix it here rather than print an instruction.
echo
if [ "$(loginctl show-user "$USER" --property=Linger 2>/dev/null)" = "Linger=yes" ]; then
  echo "linger is already enabled: user units will start at boot."
else
  echo "User units do not start at boot unless your user lingers."
  echo "Without it, the tunnel comes back only after you log in."
  if [ -t 0 ]; then
    printf 'Run `sudo loginctl enable-linger %s` now? [y/N] ' "$USER"
    read -r reply
    case "$reply" in
      [yY]*)
        if sudo loginctl enable-linger "$USER"; then
          echo "  enabled."
        else
          echo "  failed -- run it yourself: sudo loginctl enable-linger $USER" >&2
        fi
        ;;
      *) echo "  skipped. Run later: sudo loginctl enable-linger $USER" ;;
    esac
  else
    echo "  Run: sudo loginctl enable-linger $USER"
  fi
fi

echo
echo "The egress rules need root. To install that unit too:"
# `sudo sed ... > /etc/...` looks right and fails: the redirection is performed
# by the caller's shell, which is not root, so it is denied before sudo runs.
# Piping into `sudo tee` puts the privileged process on the writing end.
echo "  sed \"s|@WORKDIR@|$HERE|g\" $HERE/systemd/k8srca-egress.service \\"
echo "    | sudo tee /etc/systemd/system/k8srca-egress.service > /dev/null"
echo "  sudo systemctl daemon-reload && sudo systemctl enable --now k8srca-egress"
echo
echo "Check with: k8srca status"
