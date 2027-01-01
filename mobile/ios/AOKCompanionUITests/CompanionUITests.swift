import XCTest

/// Installed native observer with a real disposable AOK TLS host and two
/// independent CLI tasks (same task ID, different projects and evidence).
final class CompanionUITests: XCTestCase {
    func testNativeObserverJourney() throws {
        continueAfterFailure = false
        let env = ProcessInfo.processInfo.environment
        let endpoint = try XCTUnwrap(env["AOK_TEST_ORIGIN"])
        let code = try XCTUnwrap(env["AOK_TEST_CODE"])
        let app = XCUIApplication()

        func launch() {
            app.launch()
            XCTAssertTrue(app.staticTexts["AOK Companion"].waitForExistence(timeout: 20))
            XCTAssertFalse(app.webViews.firstMatch.exists)
        }

        func visibleText(_ substring: String) -> XCUIElement {
            app.staticTexts.containing(NSPredicate(format: "label CONTAINS %@", substring)).firstMatch
        }

        func connect(_ origin: String) {
            let input = app.textFields["host-origin"]
            XCTAssertTrue(input.waitForExistence(timeout: 10))
            input.tap()
            if let old = input.value as? String, old.hasPrefix("https://") {
                input.typeText(String(repeating: XCUIKeyboardKey.delete.rawValue, count: old.count))
            }
            input.typeText(origin)
            app.buttons["Connect"].tap()
        }

        func pair(_ value: String) {
            let input = app.secureTextFields["pair-code"]
            XCTAssertTrue(input.waitForExistence(timeout: 30))
            input.tap()
            input.typeText(value)
            let button = app.buttons["Pair"]
            if !button.isHittable { app.swipeUp() }
            button.tap()
        }

        func openTask(_ title: String) {
            let row = app.buttons.matching(NSPredicate(format: "label CONTAINS %@", title)).firstMatch
            if row.waitForExistence(timeout: 5) { row.tap() }
            else {
                let text = visibleText(title)
                XCTAssertTrue(text.waitForExistence(timeout: 15))
                text.tap()
            }
            XCTAssertTrue(app.navigationBars["Evidence"].waitForExistence(timeout: 20))
        }

        func showText(_ value: String) {
            let element = visibleText(value)
            for _ in 0..<5 {
                if element.exists && element.isHittable { return }
                app.swipeUp()
            }
            XCTAssertTrue(element.waitForExistence(timeout: 10), value)
        }

        func screenshot(_ name: String) {
            let photo = XCTAttachment(screenshot: app.screenshot())
            photo.name = name
            photo.lifetime = .keepAlways
            add(photo)
        }

        launch()
        screenshot("ios-native-setup")
        connect("http://" + (URL(string: endpoint)?.host ?? "localhost"))
        XCTAssertTrue(visibleText("HTTPS origin only").waitForExistence(timeout: 10))
        app.terminate()

        launch()
        connect(endpoint.replacingOccurrences(of: "localhost", with: "127.0.0.1"))
        XCTAssertTrue(visibleText("Connection failed").waitForExistence(timeout: 30))
        app.terminate()

        launch()
        connect(endpoint)
        XCTAssertTrue(app.staticTexts["Pair with your host"].waitForExistence(timeout: 30))
        pair("bad-test-code")
        XCTAssertTrue(visibleText("Pairing code rejected").waitForExistence(timeout: 30))
        pair(code)
        XCTAssertTrue(app.navigationBars["Attention"].waitForExistence(timeout: 40))
        XCTAssertTrue(visibleText("Read only").waitForExistence(timeout: 15))
        XCTAssertTrue(visibleText("protected configuration change").waitForExistence(timeout: 20))
        XCTAssertFalse(app.webViews.firstMatch.exists)
        screenshot("ios-observer-workspace")

        openTask("Inspect protected configuration change")
        showText("security-project · T0001")
        showText("protected file changed: .env")
        showText("No verification checks recorded. Quality is not verified.")
        XCTAssertFalse(app.buttons["Run"].exists)
        XCTAssertFalse(app.buttons["Approve"].exists)
        app.navigationBars["Evidence"].buttons.firstMatch.tap()

        openTask("Verify companion readiness report")
        showText("readiness-project · T0001")
        showText("1 of 1 recorded checks passed")
        XCTAssertFalse(app.buttons["Run"].exists)
        XCTAssertFalse(app.buttons["Approve"].exists)
        screenshot("ios-task-detail")

        app.tabBars.buttons["Connection"].tap()
        XCTAssertTrue(visibleText("Read-only workspace").waitForExistence(timeout: 10))
        app.buttons["Disconnect"].tap()
        XCTAssertTrue(app.staticTexts["AOK Companion"].waitForExistence(timeout: 10))
        XCTAssertFalse(visibleText("readiness-project").exists)
        connect(endpoint)
        pair(code)
        XCTAssertTrue(visibleText("Pairing code rejected").waitForExistence(timeout: 15))
        app.terminate()

        launch()
        XCTAssertFalse(visibleText("readiness-project").exists)
        app.terminate()
    }
}
