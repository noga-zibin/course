package com.buildplay.runtime

import expo.modules.kotlin.modules.Module
import expo.modules.kotlin.modules.ModuleDefinition

class BuildPlayRuntimeModule : Module() {
  companion object { init { System.loadLibrary("buildplay-runtime") } }
  private external fun evaluateNative(source: ByteArray, timeoutMs: Int): ByteArray

  private fun evaluate(source: String, timeoutMs: Int): String {
    val bytes = evaluateNative(source.toByteArray(Charsets.UTF_8), timeoutMs)
    val text = String(bytes, 1, bytes.size - 1, Charsets.UTF_8)
    require(bytes[0] == 0.toByte()) { text }
    return text
  }

  override fun definition() = ModuleDefinition {
    Name("BuildPlayRuntime")
    AsyncFunction("evaluate") { source: String ->
      evaluate(source, 1200)
    }
    AsyncFunction("evaluateWithTimeout") { source: String, timeoutMs: Int ->
      evaluate(source, timeoutMs)
    }
  }
}
