import AppKit
import Foundation
import UserNotifications

let protocolVersion = 1
func finish(_ value: [String: Any], code: Int32 = 0) -> Never {
    if let data = try? JSONSerialization.data(withJSONObject: value, options: [.sortedKeys]) {
        FileHandle.standardOutput.write(data); FileHandle.standardOutput.write(Data([10]))
    }
    exit(code)
}
func permission(_ status: UNAuthorizationStatus) -> String {
    switch status {
    case .authorized, .provisional: return "granted"
    case .denied: return "denied"
    default: return "default"
    }
}
final class Notifications: NSObject, UNUserNotificationCenterDelegate {
    func userNotificationCenter(_ center: UNUserNotificationCenter, willPresent notification: UNNotification, withCompletionHandler handler: @escaping (UNNotificationPresentationOptions) -> Void) {
        handler([.banner, .list, .sound])
    }
    func userNotificationCenter(_ center: UNUserNotificationCenter, didReceive response: UNNotificationResponse, withCompletionHandler handler: @escaping () -> Void) {
        if let raw = response.notification.request.content.userInfo["url"] as? String,
           let url = URL(string: raw), ["127.0.0.1", "localhost"].contains(url.host ?? ""),
           url.scheme == "http", url.port == 8000 {
            NSWorkspace.shared.open(url)
        }
        handler()
        DispatchQueue.main.asyncAfter(deadline: .now() + 1) { exit(0) }
    }
}
let application = NSApplication.shared
application.setActivationPolicy(.accessory)
let center = UNUserNotificationCenter.current()
let delegate = Notifications()
center.delegate = delegate
let mode = CommandLine.arguments.dropFirst().first ?? "--listen"
if mode == "--status" {
    center.getNotificationSettings { settings in
        finish(["protocol": protocolVersion, "permission": permission(settings.authorizationStatus)])
    }
} else if mode == "--request" {
    application.activate(ignoringOtherApps: true)
    center.requestAuthorization(options: [.alert, .sound, .badge]) { allowed, error in
        if error != nil { finish(["error": "macOS notification permission request failed"], code: 1) }
        center.getNotificationSettings { settings in
            finish(["protocol": protocolVersion, "permission": permission(settings.authorizationStatus)])
        }
    }
} else if mode == "--deliver" {
    let bytes = FileHandle.standardInput.readDataToEndOfFile()
    guard bytes.count <= 16384, let data = try? JSONSerialization.jsonObject(with: bytes) as? [String: Any],
          let id = data["id"] as? String, !id.isEmpty,
          let title = data["title"] as? String, let body = data["body"] as? String else {
        finish(["error": "Invalid local notification payload"], code: 1)
    }
    center.getNotificationSettings { settings in
        guard permission(settings.authorizationStatus) == "granted" else {
            finish(["error": "Allow Trading Indicator notifications in macOS System Settings", "permission": permission(settings.authorizationStatus)], code: 1)
        }
        let content = UNMutableNotificationContent()
        content.title = String(title.prefix(200)); content.body = String(body.prefix(3000))
        if data["sound"] as? Bool == true { content.sound = .default }
        if let url = data["url"] as? String { content.userInfo = ["url": url] }
        let request = UNNotificationRequest(identifier: id, content: content, trigger: nil)
        center.add(request) { error in
            if error != nil { finish(["error": "macOS did not accept the notification"], code: 1) }
            finish(["accepted": true, "protocol": protocolVersion])
        }
    }
} else if mode != "--listen" {
    finish(["error": "Unsupported notification helper command"], code: 1)
} else {
    // LaunchServices restarts this app when a delivered notification is clicked.
    DispatchQueue.main.asyncAfter(deadline: .now() + 20) { exit(0) }
}
application.run()
