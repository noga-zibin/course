import ExpoModulesCore
import Foundation
import QuickLook

/// App-owned files and launch settings for native builds.
public final class LegacyPortalModule: Module {
  private let persistentStorage = PortalPersistentStorage()

  public func definition() -> ModuleDefinition {
    Name("LegacyPortal")

    Function("readLocalUiTest") {
      ProcessInfo.processInfo.environment["BUILDPLAY_LOCAL_UI_TEST"] == "1"
    }

    AsyncFunction("openChatAttachment") { (uri: String, _: String) -> Bool in
      guard let url = URL(string: uri), url.isFileURL,
            QLPreviewController.canPreview(url as NSURL),
            let presenter = self.appContext?.utilities?.currentViewController() else { return false }
      let preview = ChatFilePreview(url: url)
      presenter.present(preview, animated: true)
      return true
    }.runOnQueue(.main)

    Function("installAnalyticsWorklet") {
      guard let appContext = self.appContext else { throw Exceptions.RuntimeLost() }
      let runtime = try appContext.runtime
      let analytics = PortalAnalytics()
      runtime.withUnsafePointee { pointer in
        BPInstallAnalyticsWorklet(pointer) { _, id, screen, _ in
          return analytics.view(id: id, name: screen)
        }
      }
    }

    Function("installStorageWorklet") {
      guard let appContext = self.appContext else { throw Exceptions.RuntimeLost() }
      let runtime = try appContext.runtime
      runtime.withUnsafePointee { pointer in
        BPInstallStorageWorklet(pointer) { [storage = self.persistentStorage] operation, key, value, error in
          do {
            switch operation {
            case "get": return try storage.get(key)
            case "set": try storage.set(key, value)
            case "remove": try storage.remove(key)
            case "keys": return String(decoding: try JSONEncoder().encode(storage.keys()), as: UTF8.self)
            default: throw NSError(domain: "BuildPlayStorage", code: 1, userInfo: [NSLocalizedDescriptionKey: "Unknown storage operation"])
            }
            return nil
          } catch let failure {
            error?.pointee = failure as NSError
            return nil
          }
        }
      }
    }
  }
}

private final class ChatFilePreview: QLPreviewController, QLPreviewControllerDataSource {
  private let url: URL

  init(url: URL) {
    self.url = url
    super.init(nibName: nil, bundle: nil)
    dataSource = self
  }

  required init?(coder: NSCoder) { return nil }

  func numberOfPreviewItems(in controller: QLPreviewController) -> Int { 1 }

  func previewController(_ controller: QLPreviewController, previewItemAt index: Int) -> any QLPreviewItem {
    url as NSURL
  }
}
