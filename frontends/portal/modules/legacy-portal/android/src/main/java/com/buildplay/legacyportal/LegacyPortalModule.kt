package com.buildplay.legacyportal

import android.content.ActivityNotFoundException
import android.content.Intent
import android.graphics.Rect
import android.net.Uri
import android.os.Build
import android.util.Log
import android.view.View
import android.webkit.MimeTypeMap
import androidx.core.content.FileProvider
import com.facebook.react.bridge.ReactApplicationContext
import com.facebook.react.common.annotations.FrameworkAPI
import expo.modules.kotlin.functions.Queues
import expo.modules.kotlin.modules.Module
import expo.modules.kotlin.modules.ModuleDefinition
import java.io.File

/** App-owned files, launch settings and gesture handling for native builds. */
class LegacyPortalModule : Module() {
  private fun storage() = PortalPersistentStorage(appContext.reactContext
    ?: throw IllegalStateException("The application context is unavailable"))

  @OptIn(FrameworkAPI::class)
  override fun definition() = ModuleDefinition {
    Name("LegacyPortal")

    Function("readLocalUiTest") {
      appContext.currentActivity?.intent?.getBooleanExtra("buildplayLocalUiTest", false) ?: false
    }

    AsyncFunction("openChatAttachment") { uri: String, mime: String ->
      val activity = appContext.currentActivity ?: return@AsyncFunction false
      val path = Uri.parse(uri).path ?: return@AsyncFunction false
      val file = File(path).canonicalFile
      // Share one file in an app-created download folder. Check the canonical
      // parent and UUID instead of permitting arbitrary nested cache paths.
      val root = File(activity.cacheDir, "chat-attachments").canonicalFile
      val download = file.parentFile ?: return@AsyncFunction false
      if (!file.isFile || download.parentFile != root ||
          !download.name.matches(Regex("[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}", RegexOption.IGNORE_CASE))) {
        return@AsyncFunction false
      }
      val contentUri = FileProvider.getUriForFile(activity, "${activity.packageName}.FileSystemFileProvider", file)
      val type = mime.takeUnless { it == "application/octet-stream" }
        ?: MimeTypeMap.getSingleton().getMimeTypeFromExtension(file.extension.lowercase())
        ?: "application/octet-stream"
      val intent = Intent(Intent.ACTION_VIEW).setDataAndType(contentUri, type)
        .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
      try {
        activity.startActivity(intent)
        true
      } catch (_: ActivityNotFoundException) {
        false
      }
    }.runOnQueue(Queues.MAIN)

    Function("installStorageWorklet") {
      val pointer = (appContext.reactContext as? ReactApplicationContext)?.javaScriptContextHolder?.get() ?: 0L
      check(pointer != 0L) { "The JavaScript runtime is unavailable" }
      StorageWorklet(storage()).install(pointer)
    }

    AsyncFunction("protectBugControlGesture") { viewTag: Int ->
      if (Build.VERSION.SDK_INT < Build.VERSION_CODES.Q) return@AsyncFunction false
      val view = try {
        appContext.findView<View>(viewTag)
      } catch (_: Exception) {
        // A modal can disappear before its layout callback reaches this queue.
        null
      } ?: run {
        Log.d("BuildPlayBugGesture", "view missing tag=$viewTag")
        return@AsyncFunction false
      }
      // This API is deliberately restricted to the small floating control,
      // never an Activity or Modal window's entire navigation edge.
      val maximum = (64 * view.resources.displayMetrics.density).toInt()
      if (!view.isAttachedToWindow || view.width <= 0 || view.height <= 0 || view.width > maximum || view.height > maximum) {
        Log.d("BuildPlayBugGesture", "not ready tag=$viewTag size=${view.width}x${view.height} attached=${view.isAttachedToWindow}")
        return@AsyncFunction false
      }
      // Android tracks this View's movement. Avoid re-registering/logging the
      // same local rectangle on every frame while the control is dragged.
      val exclusions = listOf(Rect(0, 0, view.width, view.height))
      if (view.systemGestureExclusionRects != exclusions) {
        view.systemGestureExclusionRects = exclusions
        Log.d("BuildPlayBugGesture", "protected tag=$viewTag size=${view.width}x${view.height}")
      }
      true
    }.runOnQueue(Queues.MAIN)
  }
}
