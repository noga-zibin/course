import XCTest
import UIKit

// Use the same installed app, chat fixture, checkpoints and approved images
// as flow.yaml. Only the driver changes.
final class ChatTests: XCTestCase {
    private let app = XCUIApplication(bundleIdentifier: "edu.columbia.gameportal.starter")
    private var split: Bool { profile != "iphone" }
    private var transcript: XCUIElement { element("chat-transcript") }
    // The standalone fixture adds an identifier once the exact draft is present.
    private var message: XCUIElement {
        if standalone { return app.textFields.matching(NSPredicate(format: "label == %@", "Message")).firstMatch }
        return app.textFields["Message"].firstMatch
    }

    private func element(_ name: String, in root: XCUIElement? = nil) -> XCUIElement {
        let match = NSPredicate(format: "identifier == %@ OR label == %@", name, name)
        return (root ?? app).descendants(matching: .any).matching(match).firstMatch
    }

    @discardableResult
    private func require(_ item: XCUIElement, timeout: TimeInterval = 30,
                         file: StaticString = #filePath, line: UInt = #line) -> XCUIElement {
        XCTAssertTrue(item.exists || item.waitForExistence(timeout: timeout), "Missing \(item)", file: file, line: line)
        return item
    }

    private func tap(_ item: XCUIElement) {
        require(item)
        XCTAssertTrue(item.isHittable, "Covered or offscreen \(item)")
        item.tap()
    }

    private func point(_ x: CGFloat, _ y: CGFloat) -> XCUICoordinate {
        app.coordinate(withNormalizedOffset: CGVector(dx: x, dy: y))
    }

    func testInviteKeyboard() {
        continueAfterFailure = false
        let state = app.state
        XCTAssertTrue(state == .runningForeground || state == .runningBackground || state == .runningBackgroundSuspended,
                      "The paired invite fixture must already be running")
        if state != .runningForeground { app.activate() }
        let keyboard = app.keyboards.firstMatch
        require(keyboard)
        // The inventory ends with Time bank focused and its caret at the end.
        // Edit that field before switching focus within the same open dialog.
        let clocks = [
            (label: "Time bank per player in seconds", original: "600", stage: "bank"),
            (label: "Ready window in seconds", original: "300", stage: "ready"),
        ]
        for (index, clock) in clocks.enumerated() {
            let (label, original, stage) = clock
            let field = require(app.textFields[label].firstMatch)
            XCTAssertEqual(field.value as? String, original)
            XCTAssertTrue(field.isHittable, "Clock field is covered or outside the dialog viewport")
            if index > 0 {
                // Switch fields with a touch past the end of the short number.
                field.coordinate(withNormalizedOffset: CGVector(dx: 0.9, dy: 0.5)).tap()
            }
            let digit = require(keyboard.keys["1"].firstMatch)
            XCTAssertTrue(digit.isHittable, "Numeric keyboard key is covered or offscreen")
            // Send one physical press to the keyboard's screen coordinates.
            // In 52209422205 XCTest synthesized a key-relative tap, but the
            // visible number pad stayed open and the focused value stayed 600.
            let key = digit.frame
            let target = CGPoint(x: key.midX, y: key.midY)
            XCTAssertFalse(key.isEmpty, "Numeric keyboard key has no visible frame")
            XCTAssertTrue(keyboard.frame.contains(target), "Numeric key center is outside the software keyboard")
            print("INVITE_KEYBOARD \(stage) key=\(key) target=\(target)")
            pressScreen(target, duration: 0.2)
            let edited = XCTNSPredicateExpectation(predicate: NSPredicate(format: "value == %@", original + "1"),
                                                   object: field)
            if XCTWaiter.wait(for: [edited], timeout: 5) != .completed {
                saveInviteCapture(stage + "-edit-failure")
                let actual = field.value as? String ?? "unavailable"
                XCTFail("\(label) should contain \(original)1 after tapping 1, got \(actual)")
                return
            }
            XCTAssertTrue(keyboard.exists, "Software keyboard closed while editing")
        }
        XCTAssertEqual(app.textFields["Time bank per player in seconds"].firstMatch.value as? String, "6001")
        let create = require(app.buttons["Create invite"].firstMatch)
        XCTAssertLessThanOrEqual(create.frame.maxY, keyboard.frame.minY, "Create invite overlaps the keyboard")
        saveInviteCapture("edited")
        XCTAssertTrue(keyboard.exists, "Software keyboard closed before Create invite")
        XCTAssertTrue(create.isEnabled, "Create invite is disabled")
        XCTAssertTrue(create.isHittable, "Create invite is covered or offscreen")
        create.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.5)).tap()
        let notice = app.staticTexts["review-invite-error"].firstMatch
        let expected = "Not enough tokens to create a match."
        let visible = XCTNSPredicateExpectation(predicate: NSPredicate(format: "exists == YES AND label == %@", expected),
                                                  object: notice)
        let result = XCTWaiter.wait(for: [visible], timeout: 30)
        if result != .completed {
            saveInviteCapture("submit-failure")
            XCTFail("Expected invite error after tapping Create invite. Notice: \(notice.exists ? notice.label : "missing")")
            return
        }
        saveInviteCapture("submit")
        // The error grows the pinned footer. A matching accessibility
        // label alone can still be offscreen or under the number pad.
        XCTAssertTrue(keyboard.exists, "Software keyboard closed after Create invite")
        let messageFrame = notice.frame
        let buttonFrame = create.frame
        XCTAssertFalse(messageFrame.isEmpty)
        XCTAssertTrue(app.frame.contains(messageFrame), "Invite error is clipped")
        XCTAssertLessThanOrEqual(messageFrame.maxY, buttonFrame.minY, "Invite error overlaps Create invite")
        XCTAssertTrue(app.frame.contains(buttonFrame))
        XCTAssertLessThanOrEqual(buttonFrame.maxY, keyboard.frame.minY, "Updated footer overlaps the keyboard")
        XCTAssertTrue(create.isEnabled && create.isHittable, "Create invite is unavailable after the error")
        for clock in clocks {
            XCTAssertEqual(app.textFields[clock.label].firstMatch.value as? String, clock.original + "1")
        }
    }

    private func saveInviteCapture(_ stage: String) {
        let proof = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        proof.name = "invite-keyboard-" + stage
        proof.lifetime = .keepAlways
        add(proof)
    }

    // A SpringBoard notification can cover the header while all of the
    // conversation's accessibility elements remain available. Check the
    // dark safe area above the conversation before advancing.
    private func bannerCoversChat(_ shot: XCUIScreenshot, _ name: String) -> Bool {
        // Photo and video retain the dark header. Quick Look owns its
        // own toolbar, which can be bright even without a notification.
        guard name != "failure", name != "07-audio-viewer",
              let frame = shot.image.cgImage else { return false }
        return bannerInHeader(frame)
    }

    private func bannerInHeader(_ frame: CGImage) -> Bool {
        // Match the same safe-area strips as the inventory driver, allowing
        // XCTest to round a Retina dimension by one pixel. Landscape-left
        // can arrive as a portrait framebuffer with the header on the right.
        let strip: CGRect
        let mid = frame.width / 2
        switch frame.width {
        case 1178...1180:
            // A retracting banner can clear the lower safe area while its
            // blurred body still crosses the status bar, as in 51581436946.
            // The narrow center sample avoids the clock and radio glyphs.
            let retracting = CGRect(x: mid - 220, y: 42, width: 440, height: 24)
            if brightBanner(in: frame, strip: retracting) { return true }
            strip = CGRect(x: mid - 360, y: 165, width: 720, height: 21)
            // The Apple Intelligence banner in 51669328618 started below
            // the safe-area sample and covered the conversation controls.
            if brightBanner(in: frame, strip: strip.offsetBy(dx: 0, dy: 27)) { return true }
        case 1639...1641, 2751...2753:
            strip = CGRect(x: mid - 360, y: 24, width: 720, height: 16)
            // In 52720840429 the last blurred edge of a notification
            // reached the emoji capture. Its center was still visible
            // above the normal strip, well away from the status icons.
            let edge = CGRect(x: mid - 180, y: 4, width: 360, height: 12)
            if brightBanner(in: frame, strip: edge, minimum: 70) { return true }
        case 2063...2065 where abs(frame.height - 2752) <= 1:
            strip = CGRect(x: frame.width - 40, y: frame.height / 2 - 360, width: 16, height: 720)
            let edge = CGRect(x: frame.width - 16, y: frame.height / 2 - 180, width: 12, height: 360)
            if brightBanner(in: frame, strip: edge, minimum: 70) { return true }
        default:
            return false
        }
        return brightBanner(in: frame, strip: strip)
    }

    private func brightBanner(in frame: CGImage, strip: CGRect, minimum: UInt8 = 120) -> Bool {
        let vertical = strip.height > strip.width
        let width = vertical ? 1 : 32
        let height = vertical ? 32 : 1
        guard let band = frame.cropping(to: strip),
              let gray = CGContext(data: nil, width: width, height: height, bitsPerComponent: 8,
                                   bytesPerRow: width, space: CGColorSpaceCreateDeviceGray(),
                                   bitmapInfo: CGImageAlphaInfo.none.rawValue),
              let bytes = gray.data?.assumingMemoryBound(to: UInt8.self) else { return false }
        gray.draw(band, in: CGRect(x: 0, y: 0, width: width, height: height))
        return (0..<32).filter { bytes[$0] >= minimum }.count >= 16
    }

    func testHeaderBannerAtRetinaWidths() throws {
        for width in [1178, 1179, 1180, 1640, 2752, 2064] {
            // Center the sampled band so CGContext's bottom-left origin
            // and CGImage's top-left crop address the same rows.
            let sideways = width == 2064
            let phone = width < 1200
            let height = sideways ? 2752 : (phone ? 351 : 64)
            let frame = try XCTUnwrap(CGContext(data: nil, width: width, height: height, bitsPerComponent: 8,
                                                bytesPerRow: 0, space: CGColorSpaceCreateDeviceGray(),
                                                bitmapInfo: CGImageAlphaInfo.none.rawValue))
            frame.setFillColor(gray: 0, alpha: 1)
            frame.fill(CGRect(x: 0, y: 0, width: width, height: height))
            XCTAssertFalse(bannerInHeader(try XCTUnwrap(frame.makeImage())))
            frame.setFillColor(gray: 0.8, alpha: 1)
            if sideways {
                frame.fill(CGRect(x: 2024, y: 1016, width: 16, height: 720))
            } else {
                frame.fill(CGRect(x: width / 2 - 360, y: phone ? 165 : 24, width: 720, height: phone ? 21 : 16))
            }
            XCTAssertTrue(bannerInHeader(try XCTUnwrap(frame.makeImage())))
            if phone {
                frame.setFillColor(gray: 0, alpha: 1)
                frame.fill(CGRect(x: 0, y: 0, width: width, height: height))
                frame.setFillColor(gray: 1, alpha: 1)
                frame.fill(CGRect(x: 150, y: height - 100, width: 110, height: 55))
                frame.fill(CGRect(x: 845, y: height - 100, width: 230, height: 45))
                XCTAssertFalse(bannerInHeader(try XCTUnwrap(frame.makeImage())))
                frame.setFillColor(gray: 0.6, alpha: 1)
                frame.fill(CGRect(x: width / 2 - 220, y: height - 66, width: 440, height: 24))
                XCTAssertTrue(bannerInHeader(try XCTUnwrap(frame.makeImage())))

                frame.setFillColor(gray: 0, alpha: 1)
                frame.fill(CGRect(x: 0, y: 0, width: width, height: height))
                frame.setFillColor(gray: 0.7, alpha: 1)
                frame.fill(CGRect(x: width / 2 - 360, y: height - 213, width: 720, height: 21))
                XCTAssertTrue(bannerInHeader(try XCTUnwrap(frame.makeImage())))
            } else {
                frame.setFillColor(gray: 0.07, alpha: 1)
                frame.fill(CGRect(x: 0, y: 0, width: width, height: height))
                XCTAssertFalse(bannerInHeader(try XCTUnwrap(frame.makeImage())))
                frame.setFillColor(gray: 0.4, alpha: 1)
                let edge = sideways
                    ? CGRect(x: width - 16, y: height / 2 - 180, width: 12, height: 360)
                    : CGRect(x: width / 2 - 180, y: height - 16, width: 360, height: 12)
                frame.fill(edge)
                XCTAssertTrue(bannerInHeader(try XCTUnwrap(frame.makeImage())))
            }
        }
    }

    // A screenshot service timeout can terminate the test method even with
    // continueAfterFailure enabled. Arm recovery only around that RPC, never
    // around an action, assertion, image check or attachment export.
    private var requestingFrame: String?

    private func requestFrame(_ name: String) -> XCUIScreenshot {
        requestingFrame = name
        let image = XCUIScreen.main.screenshot()
        requestingFrame = nil
        return image
    }

    // Save the full screen including the keyboard, safe areas and OS players.
    // A plain PNG attachment avoids recompression by XCTest.
    private func capture(_ name: String, settle: TimeInterval = 0.65) {
        Thread.sleep(forTimeInterval: settle)
        let heldVideo = (profile == "iphone" || profile == "ipad") && name == "06-video-viewer"
        let heldPhone = profile == "iphone" && (name == "05-photo" || name == "08-long")
        // In 52759493454 the landscape iPad verified the sent tone.wav
        // but XCTest timed out taking the screenshot before history grew.
        let heldAudio = profile == "wide" && name == "07-audio"
        if !standalone && (heldVideo || heldPhone || heldAudio) {
            captureOnSimulatorHost(name)
            return
        }
        if name == "07-audio-viewer" && !standalone && profile == "ipad" {
            // Quick Look can block XCTest's screenshot service on iPad.
            // Leave the player open for run.sh to capture through simctl
            // after the final assertion and a successful test run.
            let ready = XCTAttachment(string: "Quick Look is open for the final capture")
            ready.name = "chat-proof-tablet-audio-ready"
            ready.lifetime = .keepAlways
            add(ready)
            return
        }
        // Release the full-resolution framebuffer before the next action.
        // A screenshot service timeout must fail the test and leave this
        // checkpoint missing, but it needn't discard the rest of the journey.
        autoreleasepool {
            let failures = testRun?.totalFailureCount
            let previous = continueAfterFailure
            continueAfterFailure = true
            var image = requestFrame(name)
            for attempt in 1...3 {
                guard testRun?.totalFailureCount == failures, bannerCoversChat(image, name) else { break }
                print("Waiting for iOS notification to clear at \(name), attempt \(attempt)")
                Thread.sleep(forTimeInterval: 3)
                image = requestFrame(name)
            }
            continueAfterFailure = previous
            guard testRun?.totalFailureCount == failures else {
                print("Screenshot request failed for \(name)")
                return
            }
            let proof = XCTAttachment(data: image.pngRepresentation, uniformTypeIdentifier: "public.png")
            proof.name = "chat-frame-" + name
            proof.lifetime = .keepAlways
            add(proof)
            XCTAssertFalse(bannerCoversChat(image, name), "Notification still covering \(name)")
        }
    }

    private func captureOnSimulatorHost(_ name: String) {
        // XCTest's screenshot service timed out after the assertions for
        // 08-long in 51835447374, 05-photo in 51886318306 and the ended
        // video on iPhone (52209422205) and portrait iPad (52720840429).
        // Hold the live checkpoint while CoreSimulator captures the display.
        requestingFrame = name
        do {
            let folder = FileManager.default.temporaryDirectory
            let frameURL = folder.appendingPathComponent("chat-host-\(name).png")
            let failureURL = folder.appendingPathComponent("chat-host-\(name).error")
            let readyURL = folder.appendingPathComponent("chat-host-\(name).ready")
            try Data().write(to: readyURL, options: .atomic)
            var coveredFrames = 0
            let start = ProcessInfo.processInfo.systemUptime
            // Leave time for the host to publish the PNG or timeout receipt.
            let deadline: TimeInterval = name == "08-long" ? 155 : 110
            while ProcessInfo.processInfo.systemUptime - start < deadline {
                if FileManager.default.fileExists(atPath: failureURL.path) {
                    XCTFail(try String(contentsOf: failureURL, encoding: .utf8))
                    return
                }
                if FileManager.default.fileExists(atPath: frameURL.path) {
                    let data = try Data(contentsOf: frameURL)
                    requestingFrame = nil
                    let frame = try XCTUnwrap(UIImage(data: data)?.cgImage, "Unreadable \(name) PNG")
                    let proof = XCTAttachment(data: data, uniformTypeIdentifier: "public.png")
                    proof.lifetime = .keepAlways
                    // In 52730663386 a SpringBoard banner obscured the video
                    // header. Use the same bounded wait as XCTest screenshots,
                    // on this live screen and within the original deadline.
                    let covered = bannerInHeader(frame)
                    if covered && coveredFrames < 3 {
                        coveredFrames += 1
                        proof.name = "chat-banner-\(name)-\(coveredFrames)"
                        add(proof)
                        try FileManager.default.removeItem(at: frameURL)
                        print("Waiting for iOS notification to clear at \(name), attempt \(coveredFrames)")
                        Thread.sleep(forTimeInterval: 3)
                        requestingFrame = name
                        try Data().write(to: readyURL, options: .atomic)
                        continue
                    }
                    proof.name = "chat-frame-\(name)"
                    add(proof)
                    XCTAssertFalse(covered, "Notification still covering \(name)")
                    return
                }
                Thread.sleep(forTimeInterval: 0.2)
            }
            XCTFail("CoreSimulator did not return the \(name) screenshot")
        } catch {
            XCTFail("Could not capture \(name): \(error.localizedDescription)")
        }
    }

    private func inbox(_ preview: String) {
        guard split else { return }
        let match = NSPredicate(format: "label CONTAINS %@ AND label CONTAINS %@", "Ada", preview)
        let row = require(app.buttons.matching(match).firstMatch, timeout: standalone ? 60 : 30)
        XCTAssertLessThanOrEqual(row.frame.maxX, message.frame.minX)
    }

    private func history() {
        let yesterday = require(element("Yesterday", in: element("chat-pinned-day"))).frame
        let first = require(element("Hi from yesterday", in: transcript)).frame
        let today = require(element("Today")).frame
        let morning = require(element("Good morning", in: transcript)).frame
        XCTAssertGreaterThanOrEqual(first.minY, yesterday.maxY)
        XCTAssertGreaterThanOrEqual(today.minY, first.maxY)
        XCTAssertGreaterThanOrEqual(morning.minY, today.maxY)
        XCTAssertLessThanOrEqual(morning.maxY, message.frame.minY)
    }

    private func stage() {
        XCTAssertTrue(element("Close dialog").waitForNonExistence(timeout: 30),
                      "Media dialog still open before staging the next attachment")
        pressCenter("Menu")
        let button = require(element("chat-send-attachment"), timeout: standalone ? 180 : 60)
        XCTAssertTrue(button.wait(for: \.isEnabled, toEqual: true, timeout: 15))
        XCTAssertEqual(button.label, "Send to Ada")
    }

    @discardableResult
    private func sendAttachment(_ control: String, preview: String) -> XCUIElement {
        let button = element("chat-send-attachment")
        tap(button)
        XCTAssertTrue(button.waitForNonExistence(timeout: standalone ? 60 : 15))
        let sent = require(element(control, in: transcript), timeout: standalone ? 60 : 30)
        inbox(preview)
        if standalone {
            // The draft disappears before the feed refresh completes. In
            // 51246746688 tone.wav was hittable while the picker was still
            // disabled and the transcript hadn't scrolled to its final row.
            let picker = require(app.buttons["Add attachment"].firstMatch, timeout: 60)
            XCTAssertTrue(picker.wait(for: \.isEnabled, toEqual: true, timeout: 60))
            XCTAssertTrue(picker.isHittable)
        }
        XCTAssertTrue(sent.isHittable)
        XCTAssertLessThanOrEqual(sent.frame.maxY, message.frame.minY)
        return sent
    }

    func testConversation() {
        continueAfterFailure = false
        // Each step ends with its only capture. Consume the step before
        // invoking it so an interrupted request cannot replay any gesture.
        var steps = [
            openHistory, typeReply, sendReply, previewPhoto, sendPhoto, viewPhoto,
            sendVideo, viewVideo, showVideoControls, sendAudio, extendHistory,
            scrollToStart, showEmoji, openAudio
        ].makeIterator()
        func advance() {
            while let step = steps.next() { step() }
        }
        addTeardownBlock { [self] in
            let interrupted = requestingFrame
            // hasSucceeded is still false until XCTest finishes teardown.
            if let run = testRun, run.totalFailureCount > 0 {
                capture("failure", settle: 0)
                print(app.debugDescription)
                // 50828302280 went directly from the 09-scroll timeout to
                // teardown. Preserve the failure and leave that frame absent.
                // Collect later evidence once, only in the same live session.
                if let name = interrupted, app.state == .runningForeground {
                    continueAfterFailure = false
                    print("Screenshot interrupted at \(name), continuing with later checkpoints")
                    advance()
                }
            }
        }
        advance()
    }

    private func openHistory() {
        // run.sh already launched this installation. Don't let activate()
        // silently start a replacement if the fixture crashed during setup.
        let state = app.state
        guard state == .runningForeground || state == .runningBackground ||
              state == .runningBackgroundSuspended else {
            XCTFail("Chat fixture stopped before the journey (state \(state.rawValue))")
            return
        }
        if state != .runningForeground { app.activate() }
        XCTAssertTrue(app.wait(for: .runningForeground, timeout: 60))
        // Foreground can be reported while React Native is still starting.
        // In 50946603957 the orientation request timed out at that point
        // and UIKit confirmed the rotation only after the test had failed.
        require(message, timeout: 60)
        require(element("Good morning", in: transcript), timeout: 60)
        let orientation: UIDeviceOrientation = profile == "wide" ? .landscapeLeft : .portrait
        if XCUIDevice.shared.orientation != orientation {
            XCUIDevice.shared.orientation = orientation
        }
        XCTAssertEqual(XCUIDevice.shared.orientation, orientation)
        if profile == "wide" {
            let send = require(element("chat-composer-send"))
            // UIKit can report landscape before React Native lays out both panes.
            let landscapeLayout = XCTNSPredicateExpectation(predicate: NSPredicate { _, _ in
                self.app.frame.width > self.app.frame.height && send.frame.minX > 1032
            }, object: nil)
            XCTAssertEqual(XCTWaiter.wait(for: [landscapeLayout], timeout: 15), .completed,
                           "The chat panes did not settle in landscape after rotation")
            let sendX = send.frame.minX
            XCTAssertGreaterThan(app.frame.width, app.frame.height)
            XCTAssertGreaterThan(sendX, 1032)
            // Like Maestro, XCUIScreen can save a portrait framebuffer.
            // Preserve the independent device and control geometry evidence.
            print("CHAT_LANDSCAPE_LEFT sendX=\(Int(sendX))")
        }
        if standalone { require(app.buttons["Ada"].firstMatch) }
        history()
        inbox("Good morning")
        capture("01-history")
    }

    private func typeReply() {
        if standalone {
            // The element-relative press left the iPhone unfocused in
            // 51475136510. In 51638709237 the iPad received touch-down but
            // never focused. Give the iPad text area one short physical press
            // instead of holding the middle of the wide field.
            let field = require(message)
            XCTAssertTrue(field.wait(for: \.isEnabled, toEqual: true, timeout: 15))
            XCTAssertTrue(field.isHittable)
            let frame = field.frame
            let target = CGPoint(x: split ? frame.minX + 24 : frame.midX, y: frame.midY)
            print("CHAT_COMPOSER_FOCUS frame=\(frame) target=\(target)")
            pressScreen(target, duration: split ? 0.15 : 0.35)
        } else {
            tap(message)
        }
        // On a cold simulator the first tap can be lost. Only restore
        // focus if both the app and iOS still report a closed keyboard.
        let opened = element("chat-keyboard-open")
        let focusDeadline = ProcessInfo.processInfo.systemUptime + 180
        if !opened.waitForExistence(timeout: standalone ? 12 : 4),
           element("chat-keyboard-closed").exists, !app.keyboards.firstMatch.exists {
            print("Restoring composer focus after missed tap")
            tap(message)
        }
        if standalone {
            let remaining = max(0, focusDeadline - ProcessInfo.processInfo.systemUptime)
            XCTAssertTrue(opened.exists || opened.waitForExistence(timeout: remaining),
                          "Composer keyboard did not open")
        } else {
            require(opened)
        }
        let keyboard = require(app.keyboards.firstMatch)
        message.typeText("T")
        // A cold keyboard can acknowledge the first character while the
        // keys are still shifted. Leave time for the case change before
        // entering the rest, as in the Maestro type-draft flow.
        XCTAssertEqual(message.value as? String, "T")
        Thread.sleep(forTimeInterval: 1.5)
        if standalone {
            // Bulk entry updated the field but left QuickType showing "T"
            // even after 20s. Enter the last word on the software keyboard
            // so the prediction strip receives the actual key taps.
            message.typeText("yping a ")
            XCTAssertEqual(message.value as? String, "Typing a ")
            // On both simulators the literal word appeared but both
            // alternatives stayed blank. Give QuickType time to start
            // before the key events that trigger predictions.
            Thread.sleep(forTimeInterval: 20)
            for letter in "reply" {
                tap(keyboard.keys[String(letter)].firstMatch)
            }
            require(element("chat-draft-exact"))
        } else {
            message.typeText("yping a reply")
        }
        XCTAssertEqual(message.value as? String, "Typing a reply")
        let send = require(element("chat-composer-send"))
        XCTAssertEqual(send.label, "Send")
        if standalone {
            require(opened)
            XCTAssertTrue(send.isEnabled)
        }
        capture("02-keyboard", settle: 1.5)
    }

    private func sendReply() {
        let keyboard = require(app.keyboards.firstMatch)
        let send = require(element("chat-composer-send"))
        for control in [message, send] {
            print("Composer \(control.frame) above keyboard \(keyboard.frame)")
            XCTAssertTrue(control.isHittable)
            XCTAssertTrue(app.frame.contains(control.frame))
            XCTAssertLessThanOrEqual(control.frame.maxY, keyboard.frame.minY + 1)
        }
        if standalone { XCTAssertTrue(send.isEnabled) }
        tap(send)
        point(split ? 0.60 : 0.25, 0.30).tap()
        if standalone {
            // The system keyboard disappears before keyboardDidHide reaches
            // the fixture. Require both signals before checking the reply.
            XCTAssertTrue(keyboard.waitForNonExistence(timeout: 30))
        }
        require(element("chat-keyboard-closed"))
        require(element("Typing a reply", in: transcript))
        checkReplyLayout()
        inbox("Typing a reply")
        capture("03-sent")
    }

    private func checkReplyLayout() {
        // In 51172784777 a second live query stalled between reading the
        // reply and Good morning. Measure all three frames in one snapshot.
        // The split inbox also contains the reply, so scope both bubbles.
        func find(_ root: XCUIElementSnapshot, _ name: String) -> XCUIElementSnapshot? {
            if root.identifier == name || root.label == name { return root }
            for child in root.children {
                if let match = find(child, name) { return match }
            }
            return nil
        }
        do {
            let screen = try app.snapshot()
            let chat = try XCTUnwrap(find(screen, "chat-transcript"))
            let morning = try XCTUnwrap(find(chat, "Good morning"))
            let reply = try XCTUnwrap(find(chat, "Typing a reply"))
            let composer = try XCTUnwrap(find(screen, "Message"))
            XCTAssertEqual(composer.elementType, .textField)
            if standalone && split { XCTAssertGreaterThan(reply.frame.minX, composer.frame.minX) }
            XCTAssertGreaterThan(reply.frame.minY, morning.frame.maxY)
            XCTAssertLessThanOrEqual(reply.frame.maxY, composer.frame.minY)
        } catch {
            XCTFail("Cannot measure sent reply: \(error)")
        }
    }

    private func previewPhoto() {
        stage()
        // The draft mounts while Menu can still show its pressed background.
        let menu = require(element(standalone ? "chat-menu-released" : "Menu"), timeout: standalone ? 60 : 30)
        if standalone { XCTAssertEqual(menu.label, "Menu") }
        XCTAssertTrue(menu.wait(for: \.isEnabled, toEqual: true, timeout: 15))
        capture("04-preview", settle: 2.2)
    }

    private func sendPhoto() {
        sendAttachment("Open photo", preview: "Photo")
        if standalone {
            let thumbnail = require(element("chat-thumbnail-loaded", in: transcript), timeout: 60)
            XCTAssertEqual(thumbnail.label, "Open photo")
        }
        capture("05-photo")
    }

    private func viewPhoto() {
        tap(element("Open photo", in: transcript))
        if standalone {
            // Even querying Close during image loading blocked XCTest in
            // 51263070950. Wait for the fitted image before querying chrome.
            let photo = waitForMarkerAfterSettle("chat-photo-ready", settle: 90, timeout: 180)
            let close = require(element("Close dialog"))
            XCTAssertGreaterThanOrEqual(photo.frame.minY, close.frame.maxY)
        } else {
            require(element("Close dialog"))
            require(element("chat-photo-ready"))
        }
        capture("05-photo-viewer")
    }

    private func sendVideo() {
        if !split {
            // Element-relative gestures left the fitted modal open in
            // standalone runs and in matched run 51522960559. Use the
            // measured screen position of the modal's button.
            let close = require(app.buttons["Close dialog"].firstMatch)
            XCTAssertTrue(close.isEnabled && close.isHittable)
            let frame = close.frame
            let center = CGPoint(x: frame.midX, y: frame.midY)
            print("CHAT_PHOTO_CLOSE frame=\(frame) center=\(center)")
            pressScreen(center, duration: 0.35)
            XCTAssertTrue(close.waitForNonExistence(timeout: 30), "iPhone photo viewer stayed open after Close")
        } else {
            tap(element("Close dialog"))
        }

        stage()
        let video = sendAttachment("chat-open-video", preview: "Video")
        if standalone { XCTAssertEqual(video.label, "Play video") }
        capture("06-video")
    }

    // On the standalone Intel simulators in 51237425455, one accessibility
    // snapshot blocked for 80s during AVKit startup and 45s while rendering
    // the emoji tray. XCTest aborted the test inside waitForExistence.
    // Spend part of the existing deadline without requesting snapshots.
    // These markers persist until the next gesture, so require the live
    // identifier afterwards even if the transition usually finishes early.
    private func waitForMarkerAfterSettle(_ identifier: String, settle: TimeInterval,
                                          timeout: TimeInterval) -> XCUIElement {
        print("Waiting for \(identifier) with \(settle)s before the first snapshot")
        Thread.sleep(forTimeInterval: settle)
        let marker = app.descendants(matching: .any).matching(identifier: identifier).firstMatch
        return require(marker, timeout: timeout - settle)
    }

    private func viewVideo() {
        tap(element("chat-open-video", in: transcript))
        let ended: XCUIElement
        if standalone {
            ended = waitForMarkerAfterSettle("chat-video-ended", settle: 105, timeout: 180)
        } else if profile == "ipad" || profile == "iphone" {
            // On portrait iPad (51930800689) and iPhone (52155282318),
            // an early accessibility query stalled while AVKit started.
            // Let playback settle before querying the native end marker.
            ended = waitForMarkerAfterSettle("chat-video-ended", settle: 60, timeout: 90)
        } else {
            Thread.sleep(forTimeInterval: 3)
            ended = require(element("chat-video-ended"), timeout: 90)
        }
        let close = app.buttons["Close dialog"].firstMatch
        XCTAssertTrue(close.isHittable)
        if standalone { XCTAssertGreaterThanOrEqual(ended.frame.minY, close.frame.maxY) }
        capture("06-video-viewer")
    }

    private func showVideoControls() {
        let matchedPortraitPad = !standalone && profile == "ipad"
        if standalone || profile == "ipad" || profile == "iphone" {
            // Brief taps left AVKit's controls hidden after playback ended
            // on iPad (51475136510, 52063871638) and iPhone (52315646364).
            // Press once relative to the live video frame, away from Play
            // and the seek bar.
            let frame = require(element("chat-video-ended")).frame
            XCTAssertFalse(frame.isEmpty, "Video player has no visible frame")
            let target = CGPoint(x: frame.minX + frame.width * 0.35,
                                 y: frame.minY + frame.height * 0.35)
            print("CHAT_VIDEO_TRANSPORT frame=\(frame) target=\(target)")
            // In 52892315963 the portrait iPad returned the unchanged
            // ended frame after a 0.2s press. Use the longer single press
            // used for other iPad controls. A second touch can hide them.
            pressScreen(target, duration: matchedPortraitPad ? 0.35 : 0.2)
            if matchedPortraitPad {
                // As in flow.yaml, wait for AVKit's Play, excluding the
                // transcript's "Play video". Always save the actual frame
                // for timeline validation even if AVKit omits the label.
                let play = app.buttons.matching(NSPredicate(format: "label == %@", "Play")).firstMatch
                let appeared = play.waitForExistence(timeout: 3)
                print("CHAT_VIDEO_TRANSPORT playExists=\(appeared)")
            }
        } else {
            point(0.50, 0.41).tap()
        }
        // The iPad can paint the transport buttons and the
        // timeline track in separate frames after the same touch.
        capture("06-video-controls", settle: matchedPortraitPad || profile == "wide" ? 1.35 : 0.65)
    }

    private func sendAudio() {
        tap(element("Close dialog"))

        stage()
        let audio = sendAttachment("chat-open-file", preview: "tone.wav")
        XCTAssertEqual(audio.label, "tone.wav")
        capture("07-audio")
    }

    private func extendHistory() {
        pressCenter("Menu")
        let last = require(element("Scroll message 30", in: transcript), timeout: standalone ? 60 : 30)
        inbox("Scroll message 30")
        // The accessibility tree includes the new rows before scrollToEnd
        // runs. The inline Today heading also exists before the scroll.
        let day = require(element("Today", in: element("chat-pinned-day")), timeout: standalone ? 60 : 30)
        if standalone { XCTAssertGreaterThanOrEqual(last.frame.minY, day.frame.maxY) }
        XCTAssertLessThanOrEqual(last.frame.maxY, message.frame.minY)
        XCTAssertGreaterThan(last.frame.minY, transcript.frame.minY)
        let first = element("Hi from yesterday", in: transcript)
        XCTAssertFalse(first.exists && first.frame.intersects(transcript.frame))
        capture("08-long")
    }

    private func scrollToStart() {
        let first = element("Hi from yesterday", in: transcript)
        for _ in 0..<8 {
            if first.exists && first.frame.minY >= transcript.frame.minY { break }
            transcript.swipeDown(velocity: .fast)
        }
        transcript.swipeDown()
        history()
        // History can be in place while the iOS scroll indicator is fading.
        capture("09-scroll", settle: 2.2)
    }

    private func pressCenter(_ identifier: String) {
        pressCenter(element(identifier), useScreen: standalone && !split && identifier == "Menu")
    }

    private func pressScreen(_ target: CGPoint, duration: TimeInterval) {
        XCTAssertTrue(app.frame.contains(target), "Press is outside the app: \(target)")
        let origin = point(0, 0)
        let screenOrigin = origin.screenPoint
        origin.withOffset(CGVector(dx: target.x - screenOrigin.x,
                                   dy: target.y - screenOrigin.y)).press(forDuration: duration)
    }

    private func pressCenter(_ control: XCUIElement, useScreen: Bool = false) {
        require(control)
        XCTAssertTrue(control.wait(for: \.isEnabled, toEqual: true, timeout: 15))
        XCTAssertTrue(control.isHittable)
        if useScreen {
            // In 53167744711 the element-relative press after photo dismissal
            // left the iPhone on the transcript. Target the visible button
            // once. Repeating Menu could advance past the video fixture.
            let frame = control.frame
            pressScreen(CGPoint(x: frame.midX, y: frame.midY), duration: 0.35)
            return
        }
        // On busy iPads a brief tap can complete without opening the
        // emoji tray or advancing the Menu fixture. Press once, since a
        // second gesture could undo the action or skip a checkpoint.
        control.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.5)).press(forDuration: 0.35)
    }

    private func showEmoji() {
        if !standalone && profile == "ipad" {
            // In 51628241096 the element-relative press completed but left
            // the portrait iPad tray closed. Press its visible screen center.
            let toggle = require(app.buttons["chat-emoji-closed"].firstMatch)
            XCTAssertTrue(toggle.wait(for: \.isEnabled, toEqual: true, timeout: 15))
            XCTAssertTrue(toggle.isHittable)
            let frame = toggle.frame
            let target = CGPoint(x: frame.midX, y: frame.midY)
            print("CHAT_EMOJI_OPEN frame=\(frame) target=\(target)")
            pressScreen(target, duration: 0.35)
        } else {
            pressCenter("chat-emoji-closed")
        }
        let emoji = standalone
            ? waitForMarkerAfterSettle("chat-emoji-open", settle: 65, timeout: 90)
            : require(element("chat-emoji-open"), timeout: 30)
        let dog = require(element("🐶"))
        if standalone { XCTAssertGreaterThanOrEqual(emoji.frame.minY, dog.frame.maxY) }
        // On a busy iPad the options can appear before UIKit paints
        // the release of the button. Capture only its resting state.
        XCTAssertTrue(emoji.wait(for: \.isEnabled, toEqual: true, timeout: 15))
        capture("10-emoji", settle: 2.2)
    }

    private func openAudio() {
        if standalone && !split {
            // In 51301223039 the coordinate press left the iPhone tray
            // expanded. Tap the accessible button once and verify dismissal.
            let toggle = require(app.buttons["chat-emoji-open"].firstMatch)
            XCTAssertTrue(toggle.wait(for: \.isEnabled, toEqual: true, timeout: 15))
            tap(toggle)
        } else {
            pressCenter("chat-emoji-open")
        }
        require(element("chat-emoji-closed"), timeout: standalone ? 90 : 30)
        if standalone { XCTAssertTrue(element("🐶").waitForNonExistence(timeout: 15)) }
        require(element("Yesterday", in: element("chat-pinned-day")))
        if standalone {
            // Exercise both scroll directions. The inbox also says 30,
            // so require the entire transcript row above the composer.
            let row = element("Scroll message 30", in: transcript)
            for _ in 0..<8 {
                if row.exists && transcript.frame.contains(row.frame) && row.isHittable { break }
                transcript.swipeUp(velocity: .fast)
            }
            XCTAssertTrue(require(row).isHittable)
            XCTAssertTrue(transcript.frame.contains(row.frame))
            XCTAssertLessThanOrEqual(row.frame.maxY, message.frame.minY)
        }
        // Matched runs send from history to check automatic scrolling.
        stage()
        let staged = element("chat-send-attachment")
        tap(staged)
        // A busy simulator can pause accessibility snapshots for over 15s.
        // Never repeat the send. Require the actual resulting UI below.
        XCTAssertTrue(staged.waitForNonExistence(timeout: 60))
        inbox("tone.wav")
        require(element("Today", in: element("chat-pinned-day")))
        // Both the inbox and transcript can display the filename. Only
        // open the new button at the bottom of the conversation.
        let files = transcript.buttons.matching(identifier: "chat-open-file")
        for _ in 0..<30 {
            if files.allElementsBoundByIndex.contains(where: { $0.isHittable }) { break }
            Thread.sleep(forTimeInterval: 0.4)
        }
        let visible = files.allElementsBoundByIndex.filter { $0.isHittable }
        XCTAssertEqual(visible.count, 1)
        let attachment = visible[0]
        XCTAssertTrue(attachment.wait(for: \.isEnabled, toEqual: true, timeout: 15))
        XCTAssertEqual(attachment.label, "tone.wav")
        let last = require(element("Scroll message 30", in: transcript))
        XCTAssertGreaterThanOrEqual(attachment.frame.minY, last.frame.maxY)
        XCTAssertLessThanOrEqual(attachment.frame.maxY, message.frame.minY)
        // UIKit can expose the final accessibility frame while the scroll
        // view is still settling. Require it to stay inside the transcript
        // and press the centre of this message once, away from the bubble.
        var target = attachment.frame
        var settled = false
        for _ in 0..<6 {
            Thread.sleep(forTimeInterval: 0.7)
            let next = attachment.frame
            if target == next && transcript.frame.contains(next) { settled = true; break }
            target = next
        }
        XCTAssertTrue(settled, "Audio did not settle inside the transcript")
        XCTAssertTrue(attachment.isHittable)
        attachment.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.5)).press(forDuration: 0.35)
        let handoffTimeout: TimeInterval = standalone ? 180 : 90
        // The first accessibility query stalled while Quick Look loaded on
        // the matched iPad (51380974126) and iPhone (51697019268). On iPhone
        // the preview was still blank 46 seconds after the press. On the
        // landscape iPad (51912202882), Quick Look opened but its first
        // accessibility query stalled and the audio capture was never taken.
        // Give the viewer part of the existing handoff window without queries.
        var previewStartup: TimeInterval = 0
        if !standalone {
            if profile == "iphone" { previewStartup = 60 }
            if profile == "ipad" || profile == "wide" { previewStartup = 45 }
        }
        if previewStartup > 0 { Thread.sleep(forTimeInterval: previewStartup) }
        // Quick Look presents the file title as an actions menu. Keep the
        // name anchored so the old UUID prefix cannot pass this check. In
        // 52155282318 Quick Look opened on the landscape iPad, but polling
        // the disappearing chat composer stalled the accessibility query.
        let title = app.navigationBars.buttons.matching(
            NSPredicate(format: "label MATCHES[c] %@", "^tone([.]wav)?(, Actions Menu)?$")).firstMatch
        require(title, timeout: handoffTimeout - previewStartup)
        XCTAssertTrue(app.buttons.matching(identifier: "chat-composer-send").firstMatch
            .waitForNonExistence(timeout: handoffTimeout - previewStartup),
            "Quick Look did not cover the conversation after opening the new audio message")
        if standalone { XCTAssertFalse(element("Send").exists) }
        // After 12 seconds Quick Look still showed the elapsed-time bubble
        // on iPhone (51581436946) and a flat track in place of the waveform
        // on the landscape iPad (52495878631). Give both the same quiet
        // period before the single capture. Portrait iPad uses its own handoff.
        Thread.sleep(forTimeInterval: profile == "ipad" ? 12 : 22)
        XCTAssertTrue(title.exists, "Quick Look closed before the audio capture")
        capture("07-audio-viewer", settle: 0)
    }
}
