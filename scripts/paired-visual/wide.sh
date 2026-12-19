# Xcode can list several RAM variants of the same iPad Pro simulator.
# Look up the installed identifier instead of constructing a model suffix.
wide_tablet_type() {
  xcrun simctl list devicetypes -j | jq -er '
    [.devicetypes[] | select(.name | test("iPad Pro.*13-inch.*M[45]"))] |
    sort_by(.name) | first.identifier'
}
landscape_only() {
  local plist="$1/Info.plist" key
  for key in UISupportedInterfaceOrientations 'UISupportedInterfaceOrientations~ipad'; do
    plutil -replace "$key" -json '["UIInterfaceOrientationLandscapeLeft"]' "$plist"
  done
  plutil -replace UIRequiresFullScreen -bool true "$plist"
}
