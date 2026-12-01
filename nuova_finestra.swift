// Cruscotto Daily: apre una sessione di Claude Code in una NUOVA finestra, come il Cmd-clic sulla barra laterale.
// Uso: nuova_finestra "<titolo esatto della sessione>"
// Uscita: 0 aperta (verificata), 2 riga non trovata nella barra laterale, 3 titolo ambiguo, 4 permesso Accessibilità
// mancante, 5 clic fatto ma nessuna nuova finestra, 6 app Claude non aperta, 7 la riga è coperta da un'altra finestra.
import Cocoa
let target = CommandLine.arguments.count > 1 ? CommandLine.arguments[1] : ""
if target == "--version" { print("nuova_finestra 1.2"); exit(0) }
if target.isEmpty { print("uso: nuova_finestra \"titolo\""); exit(1) }
guard let a = NSRunningApplication.runningApplications(withBundleIdentifier: "com.anthropic.claudefordesktop").first else { print("app Claude non aperta"); exit(6) }
guard AXIsProcessTrusted() else { print("manca il permesso Accessibilità"); exit(4) }
let app = AXUIElementCreateApplication(a.processIdentifier)
AXUIElementSetAttributeValue(app, "AXManualAccessibility" as CFString, kCFBooleanTrue)  // espone la barra laterale (Electron)
func attr(_ e: AXUIElement, _ k: String) -> String { var v: CFTypeRef?; if AXUIElementCopyAttributeValue(e, k as CFString, &v) == .success { return v as? String ?? "" }; return "" }
func el(_ e: AXUIElement, _ k: String) -> AXUIElement? { var v: CFTypeRef?; if AXUIElementCopyAttributeValue(e, k as CFString, &v) == .success, let x = v { return (x as! AXUIElement) }; return nil }
func kids(_ e: AXUIElement) -> [AXUIElement] { var v: CFTypeRef?; if AXUIElementCopyAttributeValue(e, kAXChildrenAttribute as CFString, &v) == .success { return v as? [AXUIElement] ?? [] }; return [] }
func trova(_ e: AXUIElement, _ d: Int, _ out: inout [AXUIElement]) {
  if d > 40 { return }
  if attr(e, kAXRoleAttribute) == "AXStaticText" && attr(e, kAXValueAttribute) == target { out.append(e) }
  for x in kids(e) { trova(x, d + 1, &out) }
}
func finestre() -> [String] { var v: CFTypeRef?; AXUIElementCopyAttributeValue(app, kAXWindowsAttribute as CFString, &v); return (v as? [AXUIElement] ?? []).map { attr($0, kAXTitleAttribute) } }
var tt: [AXUIElement] = []
for _ in 0..<3 { tt = []; trova(app, 0, &tt); if !tt.isEmpty { break }; Thread.sleep(forTimeInterval: 0.7) }
// la stessa sessione compare una volta per finestra principale aperta: conta le righe in finestre diverse solo una volta
var perFinestra: [String: AXUIElement] = [:]
for t in tt { let w = el(t, kAXWindowAttribute as String); let k = w.map { attr($0, kAXTitleAttribute) } ?? "?"; if perFinestra[k] == nil { perFinestra[k] = t } }
if tt.isEmpty { print("riga non trovata nella barra laterale (gruppo chiuso o sessione archiviata?)"); exit(2) }
if tt.count > perFinestra.count { print("più sessioni con lo stesso titolo"); exit(3) }
let t = tt[0]
let prima = finestre().filter { $0 == target }.count
a.activate(options: [])
if let w = el(t, kAXWindowAttribute as String) { AXUIElementPerformAction(w, kAXRaiseAction as CFString) }
AXUIElementPerformAction(t, "AXScrollToVisible" as CFString)
var pv: CFTypeRef?, sv: CFTypeRef?; var p = CGPoint(x: -1, y: -1), s = CGSize.zero
for _ in 0..<10 {  // aspetta che la barra laterale smetta di scorrere
  Thread.sleep(forTimeInterval: 0.15)
  var q = CGPoint.zero; AXUIElementCopyAttributeValue(t, kAXPositionAttribute as CFString, &pv); AXValueGetValue(pv as! AXValue, .cgPoint, &q)
  if q == p { break }; p = q
}
AXUIElementCopyAttributeValue(t, kAXSizeAttribute as CFString, &sv); AXValueGetValue(sv as! AXValue, .cgSize, &s)
let c = CGPoint(x: p.x + min(s.width / 2, 40), y: p.y + s.height / 2)
let sistema = AXUIElementCreateSystemWide()
var sotto: AXUIElement?
AXUIElementCopyElementAtPosition(sistema, Float(c.x), Float(c.y), &sotto)
var pidSotto: pid_t = 0
if let x = sotto { AXUIElementGetPid(x, &pidSotto) }
var ok = false
if pidSotto == a.processIdentifier, let x = sotto {  // la riga o un suo discendente/antenato con lo stesso titolo
  var e: AXUIElement? = x
  for _ in 0..<6 { guard let y = e else { break }; if attr(y, kAXValueAttribute) == target || attr(y, kAXTitleAttribute) == target || attr(y, kAXDescriptionAttribute).hasPrefix(target) { ok = true; break }; e = el(y, kAXParentAttribute as String) }
}
if !ok { print("la riga della sessione è coperta da un'altra finestra"); exit(7) }
let src = CGEventSource(stateID: .hidSystemState)
let vecchio = CGEvent(source: nil)!.location
let cmdGiu = CGEvent(keyboardEventSource: src, virtualKey: 55, keyDown: true)!; cmdGiu.flags = .maskCommand; cmdGiu.post(tap: .cghidEventTap)
Thread.sleep(forTimeInterval: 0.05)
for tipo in [CGEventType.leftMouseDown, .leftMouseUp] {
  let e = CGEvent(mouseEventSource: src, mouseType: tipo, mouseCursorPosition: c, mouseButton: .left)!
  e.flags = .maskCommand; e.post(tap: .cghidEventTap); Thread.sleep(forTimeInterval: 0.08)
}
let cmdSu = CGEvent(keyboardEventSource: src, virtualKey: 55, keyDown: false)!; cmdSu.flags = []; cmdSu.post(tap: .cghidEventTap)
CGEvent(mouseEventSource: src, mouseType: .mouseMoved, mouseCursorPosition: vecchio, mouseButton: .left)!.post(tap: .cghidEventTap)
for _ in 0..<12 { Thread.sleep(forTimeInterval: 0.3); if finestre().filter({ $0 == target }).count > prima { print("aperta in una nuova finestra"); exit(0) } }
print("clic fatto ma nessuna nuova finestra"); exit(5)
