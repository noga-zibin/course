import ExpoModulesCore
import Foundation

public class BuildPlayRuntimeModule: Module {
  private let queue = DispatchQueue(label: "fun.buildplay.game-runtime", qos: .userInitiated)

  public func definition() -> ModuleDefinition {
    Name("BuildPlayRuntime")
    AsyncFunction("evaluate") { (source: String) throws -> String in
      try self.evaluate(source, timeoutMs: 1200)
    }.runOnQueue(queue)
    AsyncFunction("evaluateWithTimeout") { (source: String, timeoutMs: Int) throws -> String in
      try self.evaluate(source, timeoutMs: Int32(clamping: timeoutMs))
    }.runOnQueue(queue)
  }

  private func evaluate(_ source: String, timeoutMs: Int32) throws -> String {
    var failed: Int32 = 0
    guard let result = source.withCString({ bp_runtime_evaluate_with_timeout($0, &failed, timeoutMs) }) else {
      throw NSError(domain: "BuildPlayRuntime", code: 1, userInfo: [NSLocalizedDescriptionKey: "Game runtime allocation failed"])
    }
    defer { bp_runtime_free(result) }
    let text = String(cString: result)
    if failed != 0 {
      throw NSError(domain: "BuildPlayRuntime", code: 2, userInfo: [NSLocalizedDescriptionKey: text])
    }
    return text
  }
}
