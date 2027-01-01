import XCTest

/// Actual native iOS UI test; a disposable TLS AOK host supplies the task and code.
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
        }

        func connect(_ origin: String) {
            let input = app.textFields["host-origin"]
            XCTAssertTrue(input.waitForExistence(timeout: 10))
            input.tap()
            input.typeText(origin)
            app.buttons["Connect"].tap()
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
        XCTAssertTrue(app.staticTexts.containing(NSPredicate(format: "label CONTAINS %@", "HTTPS origin only")).firstMatch.waitForExistence(timeout: 10))
        app.terminate()

        launch()
        let mismatched = endpoint.replacingOccurrences(of: "localhost", with: "127.0.0.1")
        connect(mismatched)
        XCTAssertTrue(app.staticTexts.containing(NSPredicate(format: "label CONTAINS %@", "Connection failed")).firstMatch.waitForExistence(timeout: 30))
        app.terminate()

        launch()
        connect(endpoint)
        let page = app.webViews.firstMatch
        XCTAssertTrue(page.staticTexts["Connect to your workspace"].waitForExistence(timeout: 45))
        let password = page.secureTextFields.firstMatch
        XCTAssertTrue(password.waitForExistence(timeout: 10))
        password.tap()
        password.typeText("bad-test-code")
        if page.buttons["Connect"].isHittable == false { app.swipeUp() }
        page.buttons["Connect"].tap()
        XCTAssertTrue(page.staticTexts.containing(NSPredicate(format: "label CONTAINS %@", "Pairing code rejected")).firstMatch.waitForExistence(timeout: 30))
        let next = page.secureTextFields.firstMatch
        next.tap()
        next.typeText(code)
        if page.buttons["Connect"].isHittable == false { app.swipeUp() }
        page.buttons["Connect"].tap()
        let objective = page.staticTexts.containing(NSPredicate(format: "label CONTAINS %@", "Inspect companion readiness report")).firstMatch
        XCTAssertTrue(objective.waitForExistence(timeout: 45))
        XCTAssertTrue(page.staticTexts.containing(NSPredicate(format: "label CONTAINS %@", "view only")).firstMatch.waitForExistence(timeout: 10))
        screenshot("ios-observer-workspace")
        let open = page.buttons["Open next task"]
        XCTAssertTrue(open.waitForExistence(timeout: 15))
        open.tap()
        XCTAssertTrue(page.staticTexts.containing(NSPredicate(format: "label CONTAINS %@", "T0001")).firstMatch.waitForExistence(timeout: 30))
        XCTAssertTrue(objective.waitForExistence(timeout: 20))
        XCTAssertFalse(page.buttons["Run"].exists)
        XCTAssertFalse(page.buttons["Approve"].exists)
        screenshot("ios-task-detail")
        app.terminate()

        launch()
        connect(endpoint)
        XCTAssertTrue(app.webViews.staticTexts["Connect to your workspace"].waitForExistence(timeout: 30))
        app.terminate()
    }
}
