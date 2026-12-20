The `react-native-svg` 15.16.0 Android patch repairs accessibility rectangles for
nested transforms. The original `mCTM` uses local-before-parent composition,
while drawing uses the actual Canvas stack. On a recorded 1080px device this
put Cell 1's accessibility bounds at `[118,872][358,1112]` while its artwork was
at approximately `[43,735][283,975]`.

The patch records separate Canvas-derived accessibility rectangles for paths
and images, unions those rectangles for groups, and exposes them to Android
accessibility. Layout, existing `mCTM` values and hit testing stay unchanged.

The Android image callback also posts its redraw to the UI queue. Fresco can
finish decoding during `SvgView.drawOutput()`. Invalidating synchronously at
that point clears an empty cache before `onDraw` stores the incomplete bitmap.
A stationary layer can then omit the piece until another event redraws it.
The shared-board capture in 50681163760 showed the mint plus on the target
and an empty cell on the stationary layer. Check both after rebuilding the APK.
Neither change affects iOS or web.

`npm ci` applies the dependency-free postinstall patch. It accepts only version
15.16.0 and the recorded source hashes, validates all files before writing,
and accepts an already-patched installation. Review and replace or remove it
when upgrading SVG; unknown source fails installation rather than guessing.

The portal tests cover clean installation, idempotence, version/source drift
and the recorded nested-transform regression. Native validation must also
compare accessibility XML with the physical board after compilation.
