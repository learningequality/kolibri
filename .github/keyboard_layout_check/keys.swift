// keys list | select <input source id> | press <shift 0|1> <option 0|1> <keycode>... | click | trusted
//      | activate <pid> | frontmost | frontmost-bundle
import AppKit
import ApplicationServices
import Carbon
import Foundation

func keyboardLayouts() -> [TISInputSource] {
    let filter = [kTISPropertyInputSourceType as String: kTISTypeKeyboardLayout as String] as CFDictionary
    return TISCreateInputSourceList(filter, true).takeRetainedValue() as! [TISInputSource]
}

func property(_ source: TISInputSource, _ key: CFString) -> String {
    guard let value = TISGetInputSourceProperty(source, key) else { return "" }
    return Unmanaged<CFString>.fromOpaque(value).takeUnretainedValue() as String
}

let eventSource = CGEventSource(stateID: .hidSystemState)
let shiftKey: CGKeyCode = 56
let optionKey: CGKeyCode = 58
let spaceKey: CGKeyCode = 49
let escapeKey: CGKeyCode = 53

func post(_ code: CGKeyCode, _ down: Bool, _ flags: CGEventFlags) {
    let event = CGEvent(keyboardEventSource: eventSource, virtualKey: code, keyDown: down)!
    event.flags = flags
    event.post(tap: .cghidEventTap)
    usleep(10_000)
}

func tap(_ code: CGKeyCode, shift: Bool = false, option: Bool = false) {
    var flags: CGEventFlags = []
    if shift {
        flags.insert(.maskShift)
        post(shiftKey, true, flags)
    }
    if option {
        flags.insert(.maskAlternate)
        post(optionKey, true, flags)
    }
    post(code, true, flags)
    post(code, false, flags)
    if option {
        flags.remove(.maskAlternate)
        post(optionKey, false, flags)
    }
    if shift {
        flags.remove(.maskShift)
        post(shiftKey, false, flags)
    }
}

func click(_ type: CGEventType, _ point: CGPoint) {
    CGEvent(mouseEventSource: eventSource, mouseType: type, mouseCursorPosition: point, mouseButton: .left)!
        .post(tap: .cghidEventTap)
    usleep(50_000)
}

let args = CommandLine.arguments
switch args[1] {
case "list":
    for source in keyboardLayouts() {
        print("\(property(source, kTISPropertyInputSourceID))\t\(property(source, kTISPropertyLocalizedName))")
    }
case "select":
    guard let source = keyboardLayouts().first(where: { property($0, kTISPropertyInputSourceID) == args[2] }) else {
        print("missing")
        exit(1)
    }
    TISEnableInputSource(source)
    TISSelectInputSource(source)
    usleep(500_000)
    print(property(TISCopyCurrentKeyboardInputSource().takeRetainedValue(), kTISPropertyInputSourceID))
case "press":
    let shift = args[2] == "1"
    let option = args[3] == "1"
    for code in args[4...] {
        tap(CGKeyCode(code)!, shift: shift, option: option)
        tap(spaceKey)
    }
    tap(escapeKey)
case "click":
    let bounds = CGDisplayBounds(CGMainDisplayID())
    let center = CGPoint(x: bounds.midX, y: bounds.midY)
    click(.leftMouseDown, center)
    click(.leftMouseUp, center)
case "activate":
    guard let app = NSRunningApplication(processIdentifier: pid_t(args[2])!) else {
        print("missing")
        exit(1)
    }
    print(app.activate(options: [.activateIgnoringOtherApps]))
case "frontmost":
    let app = NSWorkspace.shared.frontmostApplication
    print("pid \(app?.processIdentifier ?? 0) \(app?.localizedName ?? "none")")
case "frontmost-bundle":
    print(NSWorkspace.shared.frontmostApplication?.bundleURL?.path ?? "")
case "trusted":
    print(AXIsProcessTrusted())
default:
    exit(2)
}
