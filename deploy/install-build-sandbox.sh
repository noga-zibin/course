#!/bin/bash
# Run once as root on the Ubuntu 24.04 amd64 Build host. Requires /usr/bin/node.
set -euo pipefail
cd "$(dirname "$0")"
test -x /usr/bin/node
NEEDRESTART_MODE=l apt-get install -y --no-install-recommends \
  bubblewrap libseccomp2 python3-pil librsvg2-bin poppler-utils
install -m 0644 buildplay-bwrap /etc/apparmor.d/buildplay-bwrap
apparmor_parser -r /etc/apparmor.d/buildplay-bwrap
