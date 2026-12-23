#!/bin/bash
# Boot at the final dimensions. Resizing a running phone can leave Quickstep's
# touch area on top of the chat composer even after the icons have moved.
set -euo pipefail
density=320
case "${DEVICE:-${SIZE:-}}" in
  pixel) width=1080; height=2400; density=420 ;;
  pixel-phone|phone) width=1179; height=2556; density=480 ;;
  pixel-tablet|tablet) width=1640; height=2360 ;;
  pixel-wide|laptop) width=2752; height=2064 ;;
  *) exit 0 ;;
esac
config="$ANDROID_AVD_HOME/chat.avd/config.ini"
sed -i -E '/^(hw.lcd.(width|height|density)|skin.(name|path|dynamic))[[:space:]]*=/d' "$config"
cat >> "$config" <<EOF

hw.lcd.width=$width
hw.lcd.height=$height
hw.lcd.density=$density
skin.name=${width}x${height}
skin.path=_no_skin
skin.dynamic=yes
EOF
