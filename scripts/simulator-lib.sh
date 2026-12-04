# shellcheck shell=bash
# Shared by app-sim.sh and e2e.sh, which source it. Works with macOS's bash 3.2.

# show_simulator <device id>: open that simulator's window. Fails if it can't.
#
# The app is opened by its full path inside Xcode, because `open -a Simulator` doesn't
# always find it. Xcode 27 replaced Simulator.app with DeviceHub.app, in another folder.
show_simulator() {
  local developer
  developer="$(xcode-select -p)" || return 1
  if [ -d "$developer/Applications/Simulator.app" ]; then
    open "$developer/Applications/Simulator.app" --args -CurrentDeviceUDID "$1"
  elif [ -d "${developer%/*}/Applications/DeviceHub.app" ]; then
    open -a "${developer%/*}/Applications/DeviceHub.app" "devices://device/open?id=$1"
  else
    return 1
  fi
}
