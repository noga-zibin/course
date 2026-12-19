# Xcode can list several RAM variants of the same iPad Pro simulator.
# Look up the installed identifier instead of constructing a model suffix.
wide_tablet_type() {
  xcrun simctl list devicetypes -j | jq -er '
    [.devicetypes[] | select(.name | test("iPad Pro.*13-inch.*M[45]"))] |
    sort_by(.name) | first.identifier'
}
