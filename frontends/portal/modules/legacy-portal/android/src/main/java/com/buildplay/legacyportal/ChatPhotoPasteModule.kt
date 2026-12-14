package com.buildplay.legacyportal

import android.content.Context
import android.net.Uri
import android.view.View
import android.view.ViewTreeObserver
import android.webkit.MimeTypeMap
import android.widget.EditText
import androidx.core.view.ContentInfoCompat
import androidx.core.view.ViewCompat
import expo.modules.kotlin.AppContext
import expo.modules.kotlin.modules.Module
import expo.modules.kotlin.modules.ModuleDefinition
import expo.modules.kotlin.viewevent.EventDispatcher
import expo.modules.kotlin.views.ExpoView
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File
import java.io.IOException

class ChatPhotoPasteModule : Module() {
  override fun definition() = ModuleDefinition {
    Name("ChatPhotoPaste")
    View(ChatPhotoPasteView::class) {
      Events("onPhotoPaste", "onPasteError")
    }
  }
}

class ChatPhotoPasteView(context: Context, appContext: AppContext) : ExpoView(context, appContext) {
  private val onPhotoPaste by EventDispatcher()
  private val onPasteError by EventDispatcher()
  private val scope = appContext.backgroundCoroutineScope
  private var composer: EditText? = null
  private val focusListener = ViewTreeObserver.OnGlobalFocusChangeListener { _, focused ->
    if (focused is EditText && focused != composer &&
      generateSequence<View>(focused) { it.parent as? View }.any { it === this }) {
      composer?.let { ViewCompat.setOnReceiveContentListener(it, null, null) }
      composer = focused
      ViewCompat.setOnReceiveContentListener(focused, arrayOf("image/*")) { _, payload ->
        if (payload.source != ContentInfoCompat.SOURCE_CLIPBOARD &&
          payload.source != ContentInfoCompat.SOURCE_INPUT_METHOD) return@setOnReceiveContentListener payload
        if (!payload.clip.description.hasMimeType("image/*")) return@setOnReceiveContentListener payload
        val parts = payload.partition { it.uri?.scheme == "content" }
        val images = parts.first
        if (images != null) {
          for (index in 0 until images.clip.itemCount) {
            copyPhoto(images.clip.getItemAt(index).uri)
          }
        }
        parts.second
      }
    }
  }

  override fun onAttachedToWindow() {
    super.onAttachedToWindow()
    viewTreeObserver.addOnGlobalFocusChangeListener(focusListener)
  }

  override fun onDetachedFromWindow() {
    viewTreeObserver.removeOnGlobalFocusChangeListener(focusListener)
    composer?.let { ViewCompat.setOnReceiveContentListener(it, null, null) }
    composer = null
    super.onDetachedFromWindow()
  }

  private fun copyPhoto(uri: Uri) {
    scope.launch {
      val photo = withContext(Dispatchers.IO) { readPhoto(uri) }
      withContext(Dispatchers.Main) {
        if (!isAttachedToWindow) photo?.first?.delete()
        else if (photo == null) onPasteError(emptyMap<String, Any>())
        else {
          val (file, mime) = photo
          onPhotoPaste(mapOf("uri" to Uri.fromFile(file).toString(), "mime" to mime,
            "name" to "Pasted photo.${file.extension}", "size" to file.length()))
        }
      }
    }
  }

  private fun readPhoto(uri: Uri): Pair<File, String>? {
    val resolver = context.contentResolver
    var file: File? = null
    try {
      val mime = resolver.getType(uri)?.takeIf { it.startsWith("image/") } ?: return null
      val extension = MimeTypeMap.getSingleton().getExtensionFromMimeType(mime) ?: "img"
      val destination = File.createTempFile("chat-paste-", ".$extension", context.cacheDir)
      file = destination
      val input = resolver.openInputStream(uri) ?: throw IOException("Photo unavailable")
      input.use { source ->
        destination.outputStream().use { target ->
          val buffer = ByteArray(DEFAULT_BUFFER_SIZE)
          var size = 0
          while (true) {
            val count = source.read(buffer)
            if (count == -1) break
            size += count
            if (size > 32 * 1024 * 1024) throw IOException("Photo is too large")
            target.write(buffer, 0, count)
          }
          if (size == 0) throw IOException("Photo is empty")
        }
      }
      return destination to mime
    } catch (_: IOException) {
      file?.delete()
      return null
    } catch (_: SecurityException) {
      file?.delete()
      return null
    }
  }
}
