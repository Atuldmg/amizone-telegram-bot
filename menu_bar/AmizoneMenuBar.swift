import AppKit
import Foundation
import SwiftUI

// MARK: - Study Cockpit Design System Tokens (Adaptive Dark Default + System Light)

enum CockpitTheme {
    private static func adaptive(dark: NSColor, light: NSColor) -> Color {
        Color(nsColor: NSColor(name: nil) { appearance in
            let match = appearance.bestMatch(from: [.darkAqua, .aqua])
            return match == .aqua ? light : dark
        })
    }

    // Surfaces (Canvas -> Surface -> Elevated -> Hairline Border)
    static let bgCanvas = adaptive(
        dark: NSColor(red: 0.043, green: 0.055, blue: 0.078, alpha: 1.0),   // #0B0E14
        light: NSColor(red: 0.957, green: 0.965, blue: 0.980, alpha: 1.0)   // #F4F6FA
    )
    static let bgSurface = adaptive(
        dark: NSColor(red: 0.075, green: 0.094, blue: 0.137, alpha: 1.0),   // #131823
        light: NSColor(red: 1.000, green: 1.000, blue: 1.000, alpha: 1.0)   // #FFFFFF
    )
    static let bgElevated = adaptive(
        dark: NSColor(red: 0.106, green: 0.133, blue: 0.196, alpha: 1.0),   // #1B2232
        light: NSColor(red: 0.933, green: 0.949, blue: 0.973, alpha: 1.0)   // #EEF2F8
    )

    static func cardSurface(reduceTransparency: Bool) -> Color {
        reduceTransparency ? bgSurface : bgSurface.opacity(0.84)
    }

    static func cardElevated(reduceTransparency: Bool) -> Color {
        reduceTransparency ? bgElevated : bgElevated.opacity(0.82)
    }
    static let borderSubtle = adaptive(
        dark: NSColor.white.withAlphaComponent(0.08),
        light: NSColor(red: 0.059, green: 0.090, blue: 0.165, alpha: 0.09)
    )
    static let borderStrong = adaptive(
        dark: NSColor.white.withAlphaComponent(0.15),
        light: NSColor(red: 0.059, green: 0.090, blue: 0.165, alpha: 0.16)
    )

    // Typography Colors (WCAG AA Verified)
    static let textPrimary = adaptive(
        dark: NSColor(red: 0.953, green: 0.965, blue: 0.988, alpha: 1.0),   // #F3F6FC
        light: NSColor(red: 0.059, green: 0.090, blue: 0.165, alpha: 1.0)   // #0F172A
    )
    static let textSecondary = adaptive(
        dark: NSColor(red: 0.608, green: 0.651, blue: 0.741, alpha: 1.0),   // #9BA6BD
        light: NSColor(red: 0.278, green: 0.333, blue: 0.412, alpha: 1.0)   // #475569
    )
    static let textMuted = adaptive(
        dark: NSColor(red: 0.486, green: 0.533, blue: 0.631, alpha: 1.0),   // #7C88A1
        light: NSColor(red: 0.322, green: 0.376, blue: 0.459, alpha: 1.0)   // #526075
    )

    // Semantic Accents & Pill Surfaces
    static let safe = adaptive(
        dark: NSColor(red: 0.204, green: 0.827, blue: 0.600, alpha: 1.0),   // #34D399
        light: NSColor(red: 0.086, green: 0.639, blue: 0.290, alpha: 1.0)   // #16A34A
    )
    static let safeText = adaptive(
        dark: NSColor(red: 0.431, green: 0.906, blue: 0.718, alpha: 1.0),   // #6EE7B7
        light: NSColor(red: 0.086, green: 0.396, blue: 0.204, alpha: 1.0)   // #166534
    )
    static let safeBg = adaptive(
        dark: NSColor(red: 0.204, green: 0.827, blue: 0.600, alpha: 0.14),
        light: NSColor(red: 0.086, green: 0.639, blue: 0.290, alpha: 0.12)
    )

    static let warning = adaptive(
        dark: NSColor(red: 0.984, green: 0.749, blue: 0.141, alpha: 1.0),   // #FBBF24
        light: NSColor(red: 0.851, green: 0.467, blue: 0.024, alpha: 1.0)   // #D97706
    )
    static let warningText = adaptive(
        dark: NSColor(red: 0.988, green: 0.827, blue: 0.302, alpha: 1.0),   // #FCD34D
        light: NSColor(red: 0.573, green: 0.251, blue: 0.055, alpha: 1.0)   // #92400E
    )
    static let warningBg = adaptive(
        dark: NSColor(red: 0.984, green: 0.749, blue: 0.141, alpha: 0.14),
        light: NSColor(red: 0.851, green: 0.467, blue: 0.024, alpha: 0.12)
    )

    static let danger = adaptive(
        dark: NSColor(red: 0.973, green: 0.443, blue: 0.443, alpha: 1.0),   // #F87171
        light: NSColor(red: 0.863, green: 0.149, blue: 0.149, alpha: 1.0)   // #DC2626
    )
    static let dangerText = adaptive(
        dark: NSColor(red: 0.988, green: 0.647, blue: 0.647, alpha: 1.0),   // #FCA5A5
        light: NSColor(red: 0.725, green: 0.110, blue: 0.110, alpha: 1.0)   // #B91C1C
    )
    static let dangerBg = adaptive(
        dark: NSColor(red: 0.973, green: 0.443, blue: 0.443, alpha: 0.15),
        light: NSColor(red: 0.863, green: 0.149, blue: 0.149, alpha: 0.11)
    )

    static let info = adaptive(
        dark: NSColor(red: 0.220, green: 0.741, blue: 0.973, alpha: 1.0),   // #38BDF8
        light: NSColor(red: 0.008, green: 0.518, blue: 0.780, alpha: 1.0)   // #0284C7
    )
    static let infoText = adaptive(
        dark: NSColor(red: 0.490, green: 0.827, blue: 0.988, alpha: 1.0),   // #7DD3FC
        light: NSColor(red: 0.012, green: 0.412, blue: 0.631, alpha: 1.0)   // #0369A1
    )
    static let infoBg = adaptive(
        dark: NSColor(red: 0.220, green: 0.741, blue: 0.973, alpha: 0.14),
        light: NSColor(red: 0.008, green: 0.518, blue: 0.780, alpha: 0.11)
    )

    static let pending = adaptive(
        dark: NSColor(red: 0.580, green: 0.639, blue: 0.722, alpha: 1.0),   // #94A3B8
        light: NSColor(red: 0.392, green: 0.455, blue: 0.545, alpha: 1.0)   // #64748B
    )
    static let pendingBg = adaptive(
        dark: NSColor(red: 0.580, green: 0.639, blue: 0.722, alpha: 0.13),
        light: NSColor(red: 0.392, green: 0.455, blue: 0.545, alpha: 0.12)
    )

    // Spacing Scale (4 / 8 / 12 / 16 / 24)
    static let sp1: CGFloat = 4
    static let sp2: CGFloat = 8
    static let sp3: CGFloat = 12
    static let sp4: CGFloat = 16
    static let sp6: CGFloat = 24

    // Corner Radii
    static let rSm: CGFloat = 8
    static let rMd: CGFloat = 12
    static let rLg: CGFloat = 16

    // Type Scale (System Font + Tabular Numerals)
    static let textXs: CGFloat = 11
    static let textSm: CGFloat = 12.5
    static let textBase: CGFloat = 14
    static let textLg: CGFloat = 16
    static let textHero: CGFloat = 24
}

// MARK: - Data Models matching sync_snapshot.json

struct ThresholdInfo: Codable, Sendable {
    let attendance: Double?
    let green: Double?
}

struct HolidayItem: Codable, Identifiable, Sendable {
    var id: String { "\(name)-\(date)" }
    let name: String
    let date: String
    let isCurrentMonth: Bool?

    enum CodingKeys: String, CodingKey {
        case name, date
        case isCurrentMonth = "is_current_month"
    }
}

struct RecentChangesInfo: Codable, Sendable {
    let timestamp: String?
    let items: [String]?
}

struct ChangeEventItem: Codable, Identifiable, Sendable {
    let id: String
    let tab: String
    let kind: String
    let severity: String
    let change: String
    let title: String
    let detail: String
    let before: String?
    let after: String?
    let courseCode: String?
    let targetTab: String?
    let detectedAt: String?

    enum CodingKeys: String, CodingKey {
        case id, tab, kind, severity, change, title, detail, before, after
        case courseCode = "course_code"
        case targetTab = "target_tab"
        case detectedAt = "detected_at"
    }
}

struct SyncSnapshot: Codable, Sendable {
    let timestamp: String?
    let status: String?
    let coursesCount: Int?
    let lowAttendanceCount: Int?
    let thresholds: ThresholdInfo?
    let courses: [CourseItem]?
    let schedule: ScheduleContainer?
    let holidays: [HolidayItem]?
    let exams: [ExamItem]?
    let nextExam: ExamItem?
    let fees: FeeInfo?
    let recentChanges: RecentChangesInfo?
    let changeEvents: [ChangeEventItem]?
    let courseAliases: [String: String]?

    enum CodingKeys: String, CodingKey {
        case timestamp, status, thresholds, courses, schedule, holidays, exams, fees
        case coursesCount = "courses_count"
        case lowAttendanceCount = "low_attendance_count"
        case nextExam = "next_exam"
        case recentChanges = "recent_changes"
        case changeEvents = "change_events"
        case courseAliases = "course_aliases"
    }
}

struct CourseItem: Codable, Identifiable, Sendable {
    var id: String { courseCode }
    let courseCode: String
    let courseName: String
    let attended: Int
    let total: Int
    let percentage: Double
    let internalMarks: Double?
    let internalMax: Double?

    enum CodingKeys: String, CodingKey {
        case attended, total, percentage
        case courseCode = "course_code"
        case courseName = "course_name"
        case internalMarks = "internal_marks"
        case internalMax = "internal_max"
    }
}

struct GroupedClassSlot: Codable, Identifiable, Sendable {
    var id: String { "\(start ?? "")-\(courseCode ?? "")-\(title)-\(group ?? "")-\(room ?? "")" }
    let start: String?
    let end: String?
    let courseCode: String?
    let title: String
    let alias: String?
    let facultyName: String?
    let facultyId: String?
    let group: String?
    let room: String?
    let extra: [String]
    let rawLines: [String]

    enum CodingKeys: String, CodingKey {
        case start, end, title, alias, group, room, extra
        case courseCode = "course_code"
        case facultyName = "faculty_name"
        case facultyId = "faculty_id"
        case rawLines = "raw_lines"
    }

    init(
        start: String? = nil,
        end: String? = nil,
        courseCode: String? = nil,
        title: String,
        alias: String? = nil,
        facultyName: String? = nil,
        facultyId: String? = nil,
        group: String? = nil,
        room: String? = nil,
        extra: [String] = [],
        rawLines: [String] = []
    ) {
        self.start = start
        self.end = end
        self.courseCode = courseCode
        self.title = title
        self.alias = alias
        self.facultyName = facultyName
        self.facultyId = facultyId
        self.group = group
        self.room = room
        self.extra = extra
        self.rawLines = rawLines
    }

    var timeRangeDisplay: String? {
        if let s = start, !s.isEmpty {
            if let e = end, !e.isEmpty { return "\(s) - \(e)" }
            return s
        }
        return nil
    }

    func displayTitle(aliases: [String: String]) -> String {
        if let code = courseCode, let custom = aliases[code], !custom.isEmpty {
            return custom
        }
        if let al = alias, !al.isEmpty { return al }
        return title.isEmpty ? (courseCode ?? "Class") : title
    }

    func asLegacySlot(aliases: [String: String]) -> ClassSlot {
        let label = displayTitle(aliases: aliases)
        let fullCourse = (courseCode != nil && !label.localizedCaseInsensitiveContains(courseCode!))
            ? "\(courseCode!) - \(label)"
            : label
        return ClassSlot(time: timeRangeDisplay, course: fullCourse, room: room, faculty: facultyName, rawLine: rawLines.first)
    }

    @MainActor
    func periodRange(on referenceDate: Date = Date()) -> (start: Date, end: Date)? {
        guard let sStr = start?.trimmingCharacters(in: .whitespaces), !sStr.isEmpty,
              let startParsed = ClassSlot.parseClock(sStr, on: referenceDate) else { return nil }
        let endParsed: Date
        if let eStr = end?.trimmingCharacters(in: .whitespaces), !eStr.isEmpty,
           let explicitEnd = ClassSlot.parseClock(eStr, on: referenceDate) {
            endParsed = explicitEnd
        } else {
            endParsed = startParsed.addingTimeInterval(55 * 60)
        }
        return (startParsed, endParsed)
    }

    static func groupRawLines(_ rawEntries: [ClassSlot], aliases: [String: String]) -> [GroupedClassSlot] {
        var result: [GroupedClassSlot] = []
        var curStart: String? = nil
        var curEnd: String? = nil
        var curCode: String? = nil
        var curTitle: String = ""
        var curFacName: String? = nil
        var curFacId: String? = nil
        var curGroup: String? = nil
        var curRoom: String? = nil
        var curExtra: [String] = []
        var curRaw: [String] = []
        var hasCurrent = false

        func flush() {
            guard hasCurrent else { return }
            let al = curCode.flatMap { aliases[$0] }
            result.append(GroupedClassSlot(
                start: curStart,
                end: curEnd,
                courseCode: curCode,
                title: curTitle.isEmpty ? (curCode ?? "Class") : curTitle,
                alias: al,
                facultyName: curFacName,
                facultyId: curFacId,
                group: curGroup,
                room: curRoom,
                extra: curExtra,
                rawLines: curRaw
            ))
            curStart = nil; curEnd = nil; curCode = nil; curTitle = ""
            curFacName = nil; curFacId = nil; curGroup = nil; curRoom = nil
            curExtra = []; curRaw = []; hasCurrent = false
        }

        let trPat = #"^\s*(\d{1,2}:\d{2}(?:\s*(?:AM|PM))?)\s*[-–to]+\s*(\d{1,2}:\d{2}(?:\s*(?:AM|PM))?)(?:\s+(.*))?$"#
        let stPat = #"^\s*(\d{1,2}:\d{2}(?:\s*(?:AM|PM))?)\s+(.*)$"#
        let grpPat = #"^\s*(?:Group\s*/\s*Sec|Group)\s*[-:]\s*(.+)$"#
        let facIdPat = #"^\s*(?:Faculty\s*[:\-]\s*)?(.+?)\s*\((\d{3,})\)\s*$"#
        let facPrefPat = #"^\s*(?:Faculty\s*[:\-]\s*|((?:Dr|Prof|Mr|Ms|Mrs)\.?\s+.+))$"#
        let roomPat = #"^\s*(?:Room(?:\s*No)?\s*[:\-]?\s*[A-Za-z0-9\-]+|[A-Z]{1,3}\d{0,2}\s*-\s*[A-Za-z0-9\-]+|(?:Lab|LT|Hall|Block)\s*[-:]?\s*[A-Za-z0-9\-]+)\s*$"#
        let codeSplitPat = #"^\s*([A-Z]{2,6}\d{2,4}[A-Z]?)\s*[-–:]\s*(.+)$"#
        let codeAnyPat = #"\b([A-Z]{2,6}\d{2,4}[A-Z]?)\b"#

        func extractCodeTitle(_ s: String) -> (String?, String) {
            let clean = s.replacingOccurrences(of: #"\s+"#, with: " ", options: .regularExpression)
                .trimmingCharacters(in: CharacterSet(charactersIn: " -–:\t"))
            if let r = try? NSRegularExpression(pattern: codeSplitPat),
               let m = r.firstMatch(in: clean, range: NSRange(clean.startIndex..., in: clean)),
               let cr = Range(m.range(at: 1), in: clean),
               let tr = Range(m.range(at: 2), in: clean) {
                return (String(clean[cr]).uppercased(), String(clean[tr]).trimmingCharacters(in: .whitespaces))
            }
            if let r = try? NSRegularExpression(pattern: codeAnyPat),
               let m = r.firstMatch(in: clean, range: NSRange(clean.startIndex..., in: clean)),
               let cr = Range(m.range(at: 1), in: clean) {
                return (String(clean[cr]).uppercased(), clean)
            }
            return (nil, clean)
        }

        func firstCapture(_ pattern: String, in s: String, options: NSRegularExpression.Options = [.caseInsensitive]) -> [String]? {
            guard let r = try? NSRegularExpression(pattern: pattern, options: options),
                  let m = r.firstMatch(in: s, range: NSRange(s.startIndex..., in: s)) else { return nil }
            var caps: [String] = []
            for idx in 0..<m.numberOfRanges {
                if let rng = Range(m.range(at: idx), in: s) {
                    caps.append(String(s[rng]))
                } else {
                    caps.append("")
                }
            }
            return caps
        }

        for slot in rawEntries {
            let line = (slot.rawLine ?? slot.course ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
            if line.isEmpty && slot.time == nil { continue }

            // If pre-structured dict slot has explicit time + course
            if slot.rawLine == nil, let t = slot.time, !t.isEmpty {
                flush()
                hasCurrent = true
                let parts = t.components(separatedBy: CharacterSet(charactersIn: "-–")).map { $0.trimmingCharacters(in: .whitespaces) }
                curStart = parts.first
                curEnd = parts.count > 1 ? parts[1] : nil
                let ct = extractCodeTitle(slot.course ?? "")
                curCode = ct.0; curTitle = ct.1
                curRoom = slot.room; curFacName = slot.faculty
                continue
            }

            if let caps = firstCapture(trPat, in: line) {
                flush()
                hasCurrent = true
                curStart = caps[1].trimmingCharacters(in: .whitespaces)
                curEnd = caps[2].trimmingCharacters(in: .whitespaces)
                let ct = extractCodeTitle(caps[3])
                curCode = ct.0; curTitle = ct.1
                curRaw.append(line)
                continue
            }

            if let caps = firstCapture(stPat, in: line) {
                flush()
                hasCurrent = true
                curStart = caps[1].trimmingCharacters(in: .whitespaces)
                let ct = extractCodeTitle(caps[2])
                curCode = ct.0; curTitle = ct.1
                curRaw.append(line)
                continue
            }

            if hasCurrent {
                curRaw.append(line)
                if curGroup == nil, let caps = firstCapture(grpPat, in: line) {
                    curGroup = caps[1].trimmingCharacters(in: .whitespaces)
                    continue
                }
                if curFacName == nil, let caps = firstCapture(facIdPat, in: line) {
                    curFacName = caps[1].trimmingCharacters(in: .whitespaces)
                    curFacId = caps[2].trimmingCharacters(in: .whitespaces)
                    continue
                }
                if curRoom == nil, firstCapture(roomPat, in: line) != nil {
                    curRoom = line.replacingOccurrences(of: #"\s+"#, with: " ", options: .regularExpression)
                    continue
                }
                if curFacName == nil, firstCapture(codeAnyPat, in: line) == nil, let caps = firstCapture(facPrefPat, in: line) {
                    let f = (caps[1].isEmpty ? line : caps[1])
                        .replacingOccurrences(of: #"^\s*Faculty\s*[:\-]\s*"#, with: "", options: [.regularExpression, .caseInsensitive])
                        .trimmingCharacters(in: .whitespaces)
                    curFacName = f
                    continue
                }
                curExtra.append(line)
            } else {
                hasCurrent = true
                let ct = extractCodeTitle(line)
                curCode = ct.0; curTitle = ct.1
                curRoom = slot.room; curFacName = slot.faculty
                curRaw.append(line)
            }
        }
        flush()
        return result
    }
}

struct ScheduleContainer: Codable, Sendable {
    let today: DaySchedule?
    let tomorrow: DaySchedule?
}

struct DaySchedule: Codable, Sendable {
    let date: String?
    let classes: [ClassSlot]?
    let groupedClasses: [GroupedClassSlot]?

    enum CodingKeys: String, CodingKey {
        case date, classes
        case groupedClasses = "grouped_classes"
    }

    func resolvedGroupedClasses(aliases: [String: String]) -> [GroupedClassSlot] {
        if let gc = groupedClasses, !gc.isEmpty {
            return gc
        }
        return GroupedClassSlot.groupRawLines(classes ?? [], aliases: aliases)
    }
}

// MARK: - CLI Flag Helpers & Single Source of Truth Schedule Clock

enum CLIArgs {
    static func hasFlag(_ name: String, in args: [String] = CommandLine.arguments) -> Bool {
        let bare = name.trimmingCharacters(in: CharacterSet(charactersIn: "-"))
        return args.contains("-\(bare)") || args.contains("--\(bare)")
    }

    static func value(for name: String, in args: [String] = CommandLine.arguments) -> String? {
        let bare = name.trimmingCharacters(in: CharacterSet(charactersIn: "-"))
        for candidate in ["-\(bare)", "--\(bare)"] {
            if let idx = args.firstIndex(of: candidate), idx + 1 < args.count {
                return args[idx + 1]
            }
        }
        return nil
    }

    static func parseISO8601Local(_ raw: String, timeZone: TimeZone = .current) -> Date? {
        let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        let isoFrac = ISO8601DateFormatter()
        isoFrac.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        if let d = isoFrac.date(from: trimmed) { return d }
        let isoPlain = ISO8601DateFormatter()
        isoPlain.formatOptions = [.withInternetDateTime]
        if let d = isoPlain.date(from: trimmed) { return d }

        let localFmts = [
            "yyyy-MM-dd'T'HH:mm:ss",
            "yyyy-MM-dd'T'HH:mm",
            "yyyy-MM-dd HH:mm:ss",
            "yyyy-MM-dd HH:mm"
        ]
        for fmt in localFmts {
            let df = DateFormatter()
            df.locale = Locale(identifier: "en_US_POSIX")
            df.timeZone = timeZone
            df.dateFormat = fmt
            if let d = df.date(from: trimmed) { return d }
        }
        return nil
    }
}

struct ScheduledClassInstance: Sendable {
    let slot: GroupedClassSlot
    let dayKey: String       // "today" or "tomorrow" for UI matching
    let indexInDay: Int
    let dayDate: Date        // start of day in calendar
    let start: Date?         // nil if time unparsable (listed in UI, ignored by clock)
    let end: Date?           // nil if start unparsable

    var scrollID: String { "class-\(dayKey)-\(indexInDay)-\(slot.id)" }
}

enum ScheduleClockState: Sendable {
    case inProgress(instance: ScheduledClassInstance, endsIn: TimeInterval, progress: Double)
    case upcoming(instance: ScheduledClassInstance, startsIn: TimeInterval, dayOffset: Int)
    case none(reason: String)

    var selectionID: String {
        switch self {
        case .inProgress(let inst, _, _): return "now-\(inst.scrollID)"
        case .upcoming(let inst, _, _): return "next-\(inst.scrollID)"
        case .none(let r): return "none-\(r)"
        }
    }
}

enum ScheduleClock {
    private static let dayFormats = [
        "EEEE, d MMM yyyy",
        "EEEE, dd MMM yyyy",
        "EEE, d MMM yyyy",
        "E, d MMM yyyy",
        "yyyy-MM-dd",
        "dd/MM/yyyy",
        "MMMM d, yyyy",
        "E d MMM yyyy",
        "d MMM yyyy"
    ]

    private static let shortDayFormats = [
        "E d MMM",
        "EEE, d MMM",
        "EEEE, d MMM",
        "d MMM"
    ]

    private static let clockFormats = [
        "HH:mm", "H:mm", "hh:mm a", "h:mm a", "hh:mma", "h:mma"
    ]

    static func parseSnapshotDayDate(
        _ raw: String?,
        calendar: Calendar,
        referenceDate: Date
    ) -> Date? {
        guard let trimmed = raw?.trimmingCharacters(in: .whitespacesAndNewlines), !trimmed.isEmpty else {
            return nil
        }
        for fmt in dayFormats {
            let df = DateFormatter()
            df.locale = Locale(identifier: "en_US_POSIX")
            df.timeZone = calendar.timeZone
            df.dateFormat = fmt
            if let dt = df.date(from: trimmed) {
                return calendar.startOfDay(for: dt)
            }
        }
        let refYear = calendar.component(.year, from: referenceDate)
        for fmt in shortDayFormats {
            let df = DateFormatter()
            df.locale = Locale(identifier: "en_US_POSIX")
            df.timeZone = calendar.timeZone
            df.dateFormat = fmt
            df.defaultDate = referenceDate
            if let dt = df.date(from: trimmed) {
                var comps = calendar.dateComponents([.month, .day], from: dt)
                comps.year = refYear
                if let resolved = calendar.date(from: comps) {
                    return calendar.startOfDay(for: resolved)
                }
            }
        }
        return nil
    }

    static func parseClock(
        _ raw: String?,
        on dayStart: Date,
        calendar: Calendar
    ) -> Date? {
        guard let cleaned = raw?.trimmingCharacters(in: .whitespacesAndNewlines), !cleaned.isEmpty else {
            return nil
        }
        for fmt in clockFormats {
            let df = DateFormatter()
            df.locale = Locale(identifier: "en_US_POSIX")
            df.timeZone = calendar.timeZone
            df.dateFormat = fmt
            if let t = df.date(from: cleaned) {
                let tc = calendar.dateComponents([.hour, .minute], from: t)
                return calendar.date(bySettingHour: tc.hour ?? 9, minute: tc.minute ?? 0, second: 0, of: dayStart)
            }
        }
        return nil
    }

    static func buildInstance(
        slot: GroupedClassSlot,
        dayKey: String,
        indexInDay: Int,
        dayDate: Date,
        calendar: Calendar
    ) -> ScheduledClassInstance {
        let dayStart = calendar.startOfDay(for: dayDate)
        let startDt = parseClock(slot.start, on: dayStart, calendar: calendar)
        let endDt: Date? = {
            guard let s = startDt else { return nil }
            if let explicit = parseClock(slot.end, on: dayStart, calendar: calendar) {
                if explicit <= s {
                    return calendar.date(byAdding: .day, value: 1, to: explicit) ?? explicit
                }
                return explicit
            }
            return s.addingTimeInterval(55 * 60)
        }()
        return ScheduledClassInstance(
            slot: slot,
            dayKey: dayKey,
            indexInDay: indexInDay,
            dayDate: dayStart,
            start: startDt,
            end: endDt
        )
    }

    static func buildInstances(
        from schedule: ScheduleContainer?,
        aliases: [String: String],
        calendar: Calendar,
        referenceDate: Date
    ) -> [ScheduledClassInstance] {
        guard let schedule else { return [] }
        var out: [ScheduledClassInstance] = []
        let todayStart = parseSnapshotDayDate(schedule.today?.date, calendar: calendar, referenceDate: referenceDate)
            ?? calendar.startOfDay(for: referenceDate)
        let todaySlots = schedule.today?.resolvedGroupedClasses(aliases: aliases) ?? []
        for (idx, s) in todaySlots.enumerated() {
            out.append(buildInstance(slot: s, dayKey: "today", indexInDay: idx, dayDate: todayStart, calendar: calendar))
        }

        let tomDefault = calendar.date(byAdding: .day, value: 1, to: todayStart) ?? todayStart
        let tomStart = parseSnapshotDayDate(schedule.tomorrow?.date, calendar: calendar, referenceDate: referenceDate)
            ?? tomDefault
        let tomSlots = schedule.tomorrow?.resolvedGroupedClasses(aliases: aliases) ?? []
        for (idx, s) in tomSlots.enumerated() {
            out.append(buildInstance(slot: s, dayKey: "tomorrow", indexInDay: idx, dayDate: tomStart, calendar: calendar))
        }
        return out
    }

    static func currentOrNextClass(
        classes: [ScheduledClassInstance],
        now: Date,
        calendar: Calendar = .current,
        snapshotDate: Date? = nil,
        lastSyncLabel: String? = nil
    ) -> ScheduleClockState {
        struct TimedEntry {
            let order: Int
            let instance: ScheduledClassInstance
            let start: Date
            let end: Date
        }

        let timed: [TimedEntry] = classes.enumerated().compactMap { idx, inst in
            guard let s = inst.start, let e = inst.end, e > s else { return nil }
            return TimedEntry(order: idx, instance: inst, start: s, end: e)
        }.sorted {
            if $0.start != $1.start { return $0.start < $1.start }
            return $0.order < $1.order
        }

        // 1. Overlapping/active classes: earliest start among those with start <= now < end
        if let active = timed.first(where: { $0.start <= now && now < $0.end }) {
            let total = max(1.0, active.end.timeIntervalSince(active.start))
            let progress = max(0.0, min(1.0, now.timeIntervalSince(active.start) / total))
            let endsIn = max(0.0, active.end.timeIntervalSince(now))
            return .inProgress(instance: active.instance, endsIn: endsIn, progress: progress)
        }

        // 2. First upcoming class whose end is after now (already guaranteed not in progress -> start > now)
        if let next = timed.first(where: { $0.end > now }) {
            let nowDay = calendar.startOfDay(for: now)
            let clsDay = calendar.startOfDay(for: next.instance.dayDate)
            let dayOffset = calendar.dateComponents([.day], from: nowDay, to: clsDay).day ?? 0
            let startsIn = max(0.0, next.start.timeIntervalSince(now))
            return .upcoming(instance: next.instance, startsIn: startsIn, dayOffset: dayOffset)
        }

        // 3. No remaining classes -> distinguish stale snapshot vs clear schedule
        let syncStr: String = {
            if let lbl = lastSyncLabel, !lbl.isEmpty { return lbl }
            if let sd = snapshotDate {
                let df = DateFormatter()
                df.locale = Locale(identifier: "en_US_POSIX")
                df.timeZone = calendar.timeZone
                df.dateFormat = "d MMM, h:mm a"
                return df.string(from: sd)
            }
            return "unknown time"
        }()

        let nowDay = calendar.startOfDay(for: now)
        let latestKnownDay = classes.map { calendar.startOfDay(for: $0.dayDate) }.max()
        let isAgeStale = snapshotDate.map { now.timeIntervalSince($0) > 86_400 } ?? false
        let isDayStale = latestKnownDay.map {
            (calendar.dateComponents([.day], from: $0, to: nowDay).day ?? 0) >= 1
        } ?? false

        if isAgeStale || (isDayStale && snapshotDate != nil) {
            return .none(reason: "Snapshot is stale (last sync \(syncStr)) — press Quick to refresh.")
        }
        return .none(reason: "No more classes in the last sync (\(syncStr)) — press Quick to refresh.")
    }

    static func weekdayLabel(for dayDate: Date, dayOffset: Int, startTime: String?, calendar: Calendar = .current) -> String {
        let timeSuffix = (startTime != nil && !(startTime?.isEmpty ?? true)) ? ", \(startTime!)" : ""
        if dayOffset == 0 { return "Today\(timeSuffix)" }
        if dayOffset == 1 { return "Tomorrow\(timeSuffix)" }
        let df = DateFormatter()
        df.locale = Locale(identifier: "en_US_POSIX")
        df.timeZone = calendar.timeZone
        df.dateFormat = "EEEE"
        return "\(df.string(from: dayDate))\(timeSuffix)"
    }

    static func runSelfTests() -> Int32 {
        var cal = Calendar(identifier: .gregorian)
        cal.timeZone = TimeZone(identifier: "Asia/Kolkata") ?? .current

        func dt(_ iso: String) -> Date {
            CLIArgs.parseISO8601Local(iso, timeZone: cal.timeZone)!
        }

        func mkSlot(
            _ code: String,
            start: String?,
            end: String?
        ) -> GroupedClassSlot {
            GroupedClassSlot(start: start, end: end, courseCode: code, title: "Subject \(code)", facultyName: "Prof Test", room: "R1")
        }

        func mkInst(_ code: String, day: String, idx: Int, start: String?, end: String?) -> ScheduledClassInstance {
            let dayDt = ScheduleClock.parseSnapshotDayDate(day, calendar: cal, referenceDate: dt("2026-12-14T10:00:00"))!
            return ScheduleClock.buildInstance(slot: mkSlot(code, start: start, end: end), dayKey: day, indexInDay: idx, dayDate: dayDt, calendar: cal)
        }

        var passed = 0
        var failed = 0

        func check(_ name: String, _ cond: Bool, _ detail: String = "") {
            if cond {
                print("PASS: \(name)")
                passed += 1
            } else {
                print("FAIL: \(name) \(detail)")
                failed += 1
            }
        }

        let day1 = "Monday, 14 Dec 2026"
        let day2 = "Tuesday, 15 Dec 2026"
        let snapSameDay = dt("2026-12-14T08:00:00")

        let twoClasses = [
            mkInst("C1", day: day1, idx: 0, start: "11:15", end: "12:10"),
            mkInst("C2", day: day1, idx: 1, start: "12:10", end: "13:05"),
        ]

        // 1. Before first class
        if case .upcoming(let inst, let sIn, let off) = ScheduleClock.currentOrNextClass(classes: twoClasses, now: dt("2026-12-14T08:00:00"), calendar: cal, snapshotDate: snapSameDay) {
            check("1. Before first class", inst.slot.courseCode == "C1" && abs(sIn - 11700) < 1 && off == 0)
        } else { check("1. Before first class", false) }

        // 2. Exactly at start
        if case .inProgress(let inst, let eIn, let prog) = ScheduleClock.currentOrNextClass(classes: twoClasses, now: dt("2026-12-14T11:15:00"), calendar: cal, snapshotDate: snapSameDay) {
            check("2. Exactly at start", inst.slot.courseCode == "C1" && abs(eIn - 3300) < 1 && abs(prog - 0.0) < 0.001)
        } else { check("2. Exactly at start", false) }

        // 3. Mid class
        if case .inProgress(let inst, let eIn, let prog) = ScheduleClock.currentOrNextClass(classes: twoClasses, now: dt("2026-12-14T11:42:30"), calendar: cal, snapshotDate: snapSameDay) {
            check("3. Mid class", inst.slot.courseCode == "C1" && abs(eIn - 1650) < 1 && abs(prog - 0.5) < 0.01)
        } else { check("3. Mid class", false) }

        // 4. One second before end
        if case .inProgress(let inst, let eIn, _) = ScheduleClock.currentOrNextClass(classes: twoClasses, now: dt("2026-12-14T12:09:59"), calendar: cal, snapshotDate: snapSameDay) {
            check("4. One second before end", inst.slot.courseCode == "C1" && abs(eIn - 1) < 0.5)
        } else { check("4. One second before end", false) }

        // 5. Exactly at end (advances to back-to-back C2)
        if case .inProgress(let inst, let eIn, let prog) = ScheduleClock.currentOrNextClass(classes: twoClasses, now: dt("2026-12-14T12:10:00"), calendar: cal, snapshotDate: snapSameDay) {
            check("5. Exactly at end advances to next class", inst.slot.courseCode == "C2" && abs(eIn - 3300) < 1 && abs(prog - 0.0) < 0.001)
        } else { check("5. Exactly at end advances to next class", false) }

        // 6. Between back-to-back classes (e.g., tiny 2-min transition gap)
        let tightGap = [
            mkInst("C1", day: day1, idx: 0, start: "11:15", end: "12:10"),
            mkInst("C2", day: day1, idx: 1, start: "12:12", end: "13:05"),
        ]
        if case .upcoming(let inst, let sIn, let off) = ScheduleClock.currentOrNextClass(classes: tightGap, now: dt("2026-12-14T12:10:30"), calendar: cal, snapshotDate: snapSameDay) {
            check("6. Between back-to-back classes", inst.slot.courseCode == "C2" && abs(sIn - 90) < 1 && off == 0)
        } else { check("6. Between back-to-back classes", false) }

        // 7. Gap between classes
        let wideGap = [
            mkInst("C1", day: day1, idx: 0, start: "11:15", end: "12:10"),
            mkInst("C2", day: day1, idx: 1, start: "15:15", end: "16:10"),
        ]
        if case .upcoming(let inst, let sIn, let off) = ScheduleClock.currentOrNextClass(classes: wideGap, now: dt("2026-12-14T13:00:00"), calendar: cal, snapshotDate: snapSameDay) {
            check("7. Gap between classes", inst.slot.courseCode == "C2" && abs(sIn - 8100) < 1 && off == 0)
        } else { check("7. Gap between classes", false) }

        // 8. After last class today with classes tomorrow
        let withTom = [
            mkInst("C1", day: day1, idx: 0, start: "11:15", end: "12:10"),
            mkInst("C2", day: day2, idx: 0, start: "09:15", end: "10:10"),
        ]
        if case .upcoming(let inst, let sIn, let off) = ScheduleClock.currentOrNextClass(classes: withTom, now: dt("2026-12-14T17:00:00"), calendar: cal, snapshotDate: snapSameDay) {
            check("8. After last class today -> upcoming tomorrow", inst.slot.courseCode == "C2" && off == 1 && abs(sIn - 58500) < 1)
        } else { check("8. After last class today -> upcoming tomorrow", false) }

        // 9. After last class with empty tomorrow (none)
        let onlyToday = [mkInst("C1", day: day1, idx: 0, start: "11:15", end: "12:10")]
        if case .none(let reason) = ScheduleClock.currentOrNextClass(classes: onlyToday, now: dt("2026-12-14T17:00:00"), calendar: cal, snapshotDate: snapSameDay) {
            check("9. After last class with empty tomorrow", reason.lowercased().contains("no more classes"))
        } else { check("9. After last class with empty tomorrow", false) }

        // 10. Midnight crossing where snapshot was written previous day
        let prevDaySnap = dt("2026-12-13T23:50:00")
        let midnightRoll = [
            mkInst("Y1", day: "Sunday, 13 Dec 2026", idx: 0, start: "14:00", end: "15:00"),
            mkInst("T1", day: day1, idx: 0, start: "11:15", end: "12:10"),
        ]
        if case .upcoming(let inst, let sIn, let off) = ScheduleClock.currentOrNextClass(classes: midnightRoll, now: dt("2026-12-14T00:05:00"), calendar: cal, snapshotDate: prevDaySnap) {
            check("10. Midnight crossing from previous-day snapshot", inst.slot.courseCode == "T1" && off == 0 && abs(sIn - 40200) < 1)
        } else { check("10. Midnight crossing from previous-day snapshot", false) }

        // 11. Overlapping classes pick earliest start among those in progress
        let overlapping = [
            mkInst("O2", day: day1, idx: 0, start: "11:30", end: "12:30"),
            mkInst("O1", day: day1, idx: 1, start: "11:00", end: "12:00"),
        ]
        if case .inProgress(let inst, _, _) = ScheduleClock.currentOrNextClass(classes: overlapping, now: dt("2026-12-14T11:45:00"), calendar: cal, snapshotDate: snapSameDay) {
            check("11. Overlapping classes pick earliest start", inst.slot.courseCode == "O1")
        } else { check("11. Overlapping classes pick earliest start", false) }

        // 12. Class with no time ignored by clock
        let noTime = [
            mkInst("NT", day: day1, idx: 0, start: nil, end: nil),
            mkInst("T2", day: day1, idx: 1, start: "15:00", end: "16:00"),
        ]
        let onlyNoTime = [mkInst("NT", day: day1, idx: 0, start: nil, end: nil)]
        let c12a: Bool = {
            if case .upcoming(let inst, _, _) = ScheduleClock.currentOrNextClass(classes: noTime, now: dt("2026-12-14T10:00:00"), calendar: cal, snapshotDate: snapSameDay) {
                return inst.slot.courseCode == "T2"
            }
            return false
        }()
        let c12b: Bool = {
            if case .none = ScheduleClock.currentOrNextClass(classes: onlyNoTime, now: dt("2026-12-14T10:00:00"), calendar: cal, snapshotDate: snapSameDay) {
                return true
            }
            return false
        }()
        check("12. Class with no time ignored by clock", c12a && c12b)

        // 13. Snapshot two days old (none, stale)
        let twoDaysAgoSnap = dt("2026-12-12T10:00:00")
        let oldClasses = [
            mkInst("OLD1", day: "Saturday, 12 Dec 2026", idx: 0, start: "11:15", end: "12:10"),
            mkInst("OLD2", day: "Sunday, 13 Dec 2026", idx: 0, start: "09:15", end: "10:10"),
        ]
        if case .none(let reason) = ScheduleClock.currentOrNextClass(classes: oldClasses, now: dt("2026-12-14T09:00:00"), calendar: cal, snapshotDate: twoDaysAgoSnap) {
            check("13. Snapshot two days old returns stale none", reason.lowercased().contains("stale"))
        } else { check("13. Snapshot two days old returns stale none", false) }

        print("Self-test summary: \(passed) passed, \(failed) failed")
        return failed == 0 ? 0 : 1
    }
}

struct ClassSlot: Codable, Identifiable, Sendable {
    var id: String { "\(time ?? "")-\(course ?? "")-\(room ?? "")" }
    let time: String?
    let course: String?
    let room: String?
    let faculty: String?
    let rawLine: String?

    enum CodingKeys: String, CodingKey {
        case time, course, room, faculty
    }

    init(time: String?, course: String?, room: String?, faculty: String?, rawLine: String? = nil) {
        self.time = time
        self.course = course
        self.room = room
        self.faculty = faculty
        self.rawLine = rawLine
    }

    init(from decoder: Decoder) throws {
        if let single = try? decoder.singleValueContainer(),
           let rawString = try? single.decode(String.self) {
            let parsed = ClassSlot.parseRawLine(rawString)
            self.time = parsed.time
            self.course = parsed.course
            self.room = parsed.room
            self.faculty = parsed.faculty
            self.rawLine = rawString
            return
        }
        let container = try decoder.container(keyedBy: CodingKeys.self)
        self.time = try container.decodeIfPresent(String.self, forKey: .time)
        self.course = try container.decodeIfPresent(String.self, forKey: .course)
        self.room = try container.decodeIfPresent(String.self, forKey: .room)
        self.faculty = try container.decodeIfPresent(String.self, forKey: .faculty)
        self.rawLine = nil
    }

    /// Parses raw Amizone timetable line strings like "09:15 AM - 10:10 AM CSIT247 OOP (Room 302)".
    static func parseRawLine(_ raw: String) -> (time: String?, course: String?, room: String?, faculty: String?) {
        var remaining = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        var foundTime: String? = nil
        var foundRoom: String? = nil

        // Match time range or single time (e.g. "09:15 AM - 10:10 AM", "14:00 - 15:00", "10:15 AM")
        let timePattern = #"(?:[01]?\d|2[0-3]):[0-5]\d(?:\s*(?:AM|PM|am|pm))?(?:\s*[-–to]+\s*(?:[01]?\d|2[0-3]):[0-5]\d(?:\s*(?:AM|PM|am|pm))?)?"#
        if let regex = try? NSRegularExpression(pattern: timePattern),
           let match = regex.firstMatch(in: remaining, range: NSRange(remaining.startIndex..., in: remaining)),
           let range = Range(match.range, in: remaining) {
            foundTime = String(remaining[range]).trimmingCharacters(in: .whitespaces)
            remaining.removeSubrange(range)
        }

        // Match room tags like "(Room 302)", "Room No - 405", "(I2-304)", "Block I2-302"
        let roomPattern = #"\((?:Room[^)]*|Lab[^)]*|[A-Z]\d[\-\s]\d{2,4}[^)]*)\)|(?:Room(?:\s*No)?\s*[:\-]?\s*[A-Za-z0-9\-]+)"#
        if let regex = try? NSRegularExpression(pattern: roomPattern, options: .caseInsensitive),
           let match = regex.firstMatch(in: remaining, range: NSRange(remaining.startIndex..., in: remaining)),
           let range = Range(match.range, in: remaining) {
            let rStr = String(remaining[range])
                .trimmingCharacters(in: CharacterSet(charactersIn: "() "))
            foundRoom = rStr
            remaining.removeSubrange(range)
        }

        let cleanCourse = remaining
            .replacingOccurrences(of: "|", with: " ")
            .trimmingCharacters(in: CharacterSet(charactersIn: " -–:•\t"))
            .replacingOccurrences(of: #"\s{2,}"#, with: " ", options: .regularExpression)

        return (foundTime, cleanCourse.isEmpty ? raw : cleanCourse, foundRoom, nil)
    }

    @MainActor private static let periodTimeFmts: [DateFormatter] = {
        ["HH:mm", "H:mm", "hh:mm a", "h:mm a", "hh:mma", "h:mma"].map { fmt in
            let f = DateFormatter()
            f.locale = Locale(identifier: "en_US_POSIX")
            f.dateFormat = fmt
            return f
        }
    }()

    @MainActor
    func periodRange(on referenceDate: Date = Date()) -> (start: Date, end: Date)? {
        guard let t = time?.trimmingCharacters(in: .whitespaces), !t.isEmpty else { return nil }
        let parts = t.components(separatedBy: CharacterSet(charactersIn: "-–"))
            .map { $0.trimmingCharacters(in: .whitespaces) }
            .filter { !$0.isEmpty }
        guard let startStr = parts.first,
              let startParsed = Self.parseClock(startStr, on: referenceDate) else { return nil }

        let endParsed: Date
        if parts.count > 1, let explicitEnd = Self.parseClock(parts[1], on: referenceDate) {
            endParsed = explicitEnd
        } else {
            endParsed = startParsed.addingTimeInterval(55 * 60) // Standard 55-min lecture
        }
        return (startParsed, endParsed)
    }

    @MainActor
    static func parseClock(_ text: String, on dayDate: Date) -> Date? {
        let cal = Calendar.current
        let cleaned = text.trimmingCharacters(in: .whitespaces)
        for df in periodTimeFmts {
            if let timeOnly = df.date(from: cleaned) {
                let comps = cal.dateComponents([.hour, .minute], from: timeOnly)
                return cal.date(bySettingHour: comps.hour ?? 9, minute: comps.minute ?? 0, second: 0, of: dayDate)
            }
        }
        return nil
    }

    func shortName(aliases: [String: String]) -> String {
        let raw = (course ?? "Class").trimmingCharacters(in: .whitespaces)
        for (code, alias) in aliases {
            if raw.localizedCaseInsensitiveContains(code) {
                return alias
            }
        }
        let words = raw.split(separator: " ")
        return words.prefix(2).joined(separator: " ")
    }
}

struct ExamItem: Codable, Identifiable, Sendable {
    var id: String { "\(code)-\(date)-\(time ?? "")" }
    let code: String
    let title: String
    let date: String
    let time: String?
    let seating: String?
    let status: String?
    let daysUntil: Int?
    let mode: String?

    enum CodingKeys: String, CodingKey {
        case code, title, date, time, seating, status, mode
        case daysUntil = "days_until"
    }

    @MainActor private static let dayFormatter: DateFormatter = {
        let df = DateFormatter()
        df.locale = Locale(identifier: "en_US_POSIX")
        df.dateFormat = "dd/MM/yyyy"
        return df
    }()

    @MainActor private static let dateTimeFormatters: [DateFormatter] = {
        ["dd/MM/yyyy HH:mm", "dd/MM/yyyy h:mm a", "dd/MM/yyyy H:mm"].map { fmt in
            let df = DateFormatter()
            df.locale = Locale(identifier: "en_US_POSIX")
            df.dateFormat = fmt
            return df
        }
    }()

    /// Recomputes live calendar days remaining relative to today so stale snapshots never show wrong countdowns.
    @MainActor
    func liveDaysUntil(referenceDate: Date = Date()) -> Int? {
        guard let examDay = Self.dayFormatter.date(from: date.trimmingCharacters(in: .whitespaces)) else {
            return daysUntil
        }
        let cal = Calendar.current
        let startToday = cal.startOfDay(for: referenceDate)
        let startExam = cal.startOfDay(for: examDay)
        return cal.dateComponents([.day], from: startToday, to: startExam).day
    }

    /// Parses exact exam start timestamp combining `date` and `time` for second-by-second countdowns.
    @MainActor
    func examStartDate() -> Date? {
        let cleanDate = date.trimmingCharacters(in: .whitespaces)
        let cleanTime = (time ?? "").trimmingCharacters(in: .whitespaces)

        if !cleanTime.isEmpty {
            let combined = "\(cleanDate) \(cleanTime)"
            for df in Self.dateTimeFormatters {
                if let parsed = df.date(from: combined) {
                    return parsed
                }
            }
        }
        return Self.dayFormatter.date(from: cleanDate)
    }

    @MainActor
    func isCompleted(referenceDate: Date = Date()) -> Bool {
        guard let d = liveDaysUntil(referenceDate: referenceDate) else { return false }
        if d < 0 { return true }
        if d == 0, let start = examStartDate() {
            // Treat exam as completed 3 hours after its scheduled start time
            return referenceDate >= start.addingTimeInterval(3 * 3600)
        }
        return false
    }
}

struct FeeInfo: Codable, Sendable {
    let status: String?
    let balance: String?
    let registration: String?
    let hasAlert: Bool?
    let alerts: [String]?
    let lastChanged: String?

    enum CodingKeys: String, CodingKey {
        case status, balance, registration, alerts
        case hasAlert = "has_alert"
        case lastChanged = "last_changed"
    }
}

enum WidgetTab: String, CaseIterable, Identifiable, Sendable {
    case overview = "Overview"
    case timetable = "Timetable"
    case marks = "Marks"
    case exams = "Exams"
    case fees = "Fees"

    var id: String { rawValue }

    var icon: String {
        switch self {
        case .overview: return "square.grid.2x2"
        case .timetable: return "calendar"
        case .marks: return "chart.bar.doc.horizontal"
        case .exams: return "doc.text"
        case .fees: return "creditcard"
        }
    }
}

// MARK: - ViewModel & Data Controller

struct NumericTextModifier: ViewModifier {
    func body(content: Content) -> some View {
        if #available(macOS 14.0, *) {
            content.contentTransition(.numericText())
        } else {
            content
        }
    }
}

struct AnimatedNumberText: View, Animatable {
    var value: Double
    var decimals: Int = 1
    var prefix: String = ""
    var suffix: String = ""

    var animatableData: Double {
        get { value }
        set { value = newValue }
    }

    var body: some View {
        let formatted: String = {
            if decimals == 0 {
                return String(Int(value.rounded()))
            }
            return String(format: "%.\(decimals)f", value)
        }()
        return Text("\(prefix)\(formatted)\(suffix)")
            .monospacedDigit()
            .modifier(NumericTextModifier())
    }
}

struct AnimatedCountdownText: View {
    let text: String
    var reduceMotion: Bool = false

    var body: some View {
        let chars = Array(text)
        let slots = chars.enumerated().map { (chars.count - 1 - $0.offset, $0.element) }
        HStack(spacing: 0) {
            ForEach(slots, id: \.0) { slotId, ch in
                Text(String(ch))
                    .monospacedDigit()
                    .modifier(NumericTextModifier())
                    .id(slotId)
                    .animation(reduceMotion ? nil : .easeOut(duration: 0.18), value: ch)
            }
        }
        .accessibilityLabel(text)
    }
}

struct CardHoverLiftModifier: ViewModifier {
    let id: String
    @ObservedObject var model: AuditorWidgetModel
    let isStaticPreview: Bool
    let reduceMotion: Bool

    func body(content: Content) -> some View {
        let active = !isStaticPreview && !reduceMotion && model.hoveredCardId == id
        content
            .scaleEffect(active ? 1.008 : 1.0)
            .offset(y: active ? -1.5 : 0)
            .animation(reduceMotion ? nil : .easeOut(duration: 0.16), value: active)
            .onHover { inside in
                guard !isStaticPreview, !reduceMotion else { return }
                if inside {
                    model.hoveredCardId = id
                } else if model.hoveredCardId == id {
                    model.hoveredCardId = nil
                }
            }
    }
}

struct SkeletonShimmerCard: View {
    var reduceMotion: Bool = false
    var sweepOffset: CGFloat
    @Environment(\.accessibilityReduceTransparency) private var reduceTransparency

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            shimmerBar(width: 140, height: 11)
            shimmerBar(width: 210, height: 22)
            HStack(spacing: 10) {
                Circle()
                    .fill(CockpitTheme.cardElevated(reduceTransparency: reduceTransparency))
                    .frame(width: 38, height: 38)
                    .overlay(shimmerOverlay(width: 38))
                    .clipShape(Circle())
                VStack(alignment: .leading, spacing: 6) {
                    shimmerBar(width: 170, height: 12)
                    shimmerBar(width: 120, height: 10)
                }
            }
        }
        .padding(CockpitTheme.sp3)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(CockpitTheme.cardSurface(reduceTransparency: reduceTransparency))
        .clipShape(RoundedRectangle(cornerRadius: CockpitTheme.rLg, style: .continuous))
        .overlay(
            RoundedRectangle(cornerRadius: CockpitTheme.rLg, style: .continuous)
                .stroke(CockpitTheme.borderSubtle, lineWidth: 1)
        )
    }

    private func shimmerBar(width: CGFloat, height: CGFloat) -> some View {
        RoundedRectangle(cornerRadius: 6, style: .continuous)
            .fill(CockpitTheme.cardElevated(reduceTransparency: reduceTransparency))
            .frame(width: width, height: height)
            .overlay(shimmerOverlay(width: width))
            .clipShape(RoundedRectangle(cornerRadius: 6, style: .continuous))
    }

    @ViewBuilder
    private func shimmerOverlay(width: CGFloat) -> some View {
        if !reduceMotion {
            LinearGradient(
                colors: [.clear, Color.white.opacity(0.11), .clear],
                startPoint: .leading,
                endPoint: .trailing
            )
            .frame(width: max(48, width * 0.55))
            .offset(x: (sweepOffset - 0.5) * (width + 90))
        }
    }
}

@MainActor
final class AuditorWidgetModel: ObservableObject {
    enum SyncVisualState: Equatable {
        case idle
        case loading(homeOnly: Bool)
        case success(homeOnly: Bool)
        case error(homeOnly: Bool, message: String)
    }

    @Published var snapshot: SyncSnapshot?
    @Published var isScanning: Bool = false
    @Published var scanModeText: String = ""
    @Published var lastActionNote: String? = nil
    @Published var now: Date = Date()
    @Published var simOffsets: [String: Int] = [:] // negative = simulated misses, positive = extra attended
    @Published var selectedTab: WidgetTab = .overview
    @Published var dismissedAlertHash: String = UserDefaults.standard.string(forKey: "amizone_dismissed_changes_hash") ?? ""
    @Published var isTomorrowExpanded: Bool = false
    @Published var expandedClassDetails: Set<String> = []
    @Published var expandedAlertTabs: Set<String> = []
    @Published var showAllChangeEvents: Bool = false
    @Published var showMinorChangeEvents: Bool = false
    @Published var showExemptCourses: Bool = false
    @Published var showCompletedExams: Bool = false
    @Published var showFeeDetails: Bool = false
    @Published var overviewReveal: Double = 1.0
    @Published var marksReveal: Double = 1.0
    @Published var tabDirection: Int = 1
    @Published var isTabStaggerPre: Bool = false
    @Published var urgentGlowPhase: Bool = false
    @Published var syncVisual: SyncVisualState = .idle
    @Published var badgeClearGlow: Bool = false
    @Published var isSpinnerRotating: Bool = false
    @Published var shimmerPhase: CGFloat = 0.0
    @Published var syncErrorMessage: String? = nil
    @Published var syncErrorHomeOnly: Bool = false
    @Published var hoveredCardId: String? = nil
    @Published var nowPulsePhase: Bool = false
    @Published var ttContentHeight: CGFloat = 0
    @Published var ttChromeHeight: CGFloat = 172
    @Published var ttClipTop: Bool = false
    @Published var ttClipBottom: Bool = false
    @Published var ttActiveOffscreen: Bool = false
    @Published var tabContentHeights: [WidgetTab: CGFloat] = [:]
    @Published var tabClipTop: Bool = false
    @Published var tabClipBottom: Bool = false
    let demoUrgentPulse: Bool = CLIArgs.hasFlag("demo-urgent")
    let demoNowMarker: Bool = CLIArgs.hasFlag("demo-now")
    let demoManyClasses: Bool = CLIArgs.hasFlag("demo-many-classes")
    let demoScrollMode: String? = CLIArgs.value(for: "demo-scroll")?.lowercased()
    let simulatedNow: Date? = CLIArgs.value(for: "now").flatMap { CLIArgs.parseISO8601Local($0) }
    let demoSyncMode: String? = CLIArgs.value(for: "demo-sync")?.lowercased()
    private var lastOverviewAttSig: String = ""
    private var lastMarksSig: String = ""
    private var overviewHasEntered: Bool = false
    private var marksHasEntered: Bool = false
    private var staggerHasEntered: Bool = false
    private var urgentPulseStarted: Bool = false
    private var demoSyncStarted: Bool = false
    private var nowPulseStarted: Bool = false
    private var syncResetTask: DispatchWorkItem? = nil

    func syncNowPulse(active: Bool, reduceMotion: Bool) {
        if !active || reduceMotion {
            nowPulseStarted = false
            if nowPulsePhase { nowPulsePhase = false }
            return
        }
        guard !nowPulseStarted else { return }
        nowPulseStarted = true
        DispatchQueue.main.async {
            withAnimation(.easeOut(duration: 1.8).repeatForever(autoreverses: false)) {
                self.nowPulsePhase = true
            }
        }
    }

    func syncUrgentPulse(isUrgent: Bool, reduceMotion: Bool) {
        if !isUrgent || reduceMotion {
            urgentPulseStarted = false
            if urgentGlowPhase { urgentGlowPhase = false }
            return
        }
        guard !urgentPulseStarted else { return }
        urgentPulseStarted = true
        DispatchQueue.main.async {
            withAnimation(.easeInOut(duration: 2.5).repeatForever(autoreverses: true)) {
                self.urgentGlowPhase = true
            }
        }
    }

    func applyDemoSyncIfNeeded(reduceMotion: Bool, immediateStatic: Bool = false) {
        guard let mode = demoSyncMode, !demoSyncStarted else { return }
        demoSyncStarted = true
        syncResetTask?.cancel()
        if mode == "loading" {
            isScanning = true
            scanModeText = "Quick Scan..."
            syncVisual = .loading(homeOnly: true)
            syncErrorMessage = nil
            lastActionNote = nil
            shimmerPhase = immediateStatic ? 0.55 : 0.0
            if !immediateStatic { startSpinAndShimmer(reduceMotion: reduceMotion) }
        } else if mode == "error" {
            isScanning = false
            scanModeText = ""
            let msg = "Simulated sync error — unable to reach Amizone."
            syncVisual = .error(homeOnly: true, message: msg)
            syncErrorMessage = msg
            syncErrorHomeOnly = true
            lastActionNote = "Sync failed"
        } else if mode == "success" {
            if immediateStatic {
                finishSyncSuccess(homeOnly: true, reduceMotion: reduceMotion, isStatic: true)
                return
            }
            isScanning = true
            scanModeText = "Quick Scan..."
            syncVisual = .loading(homeOnly: true)
            syncErrorMessage = nil
            startSpinAndShimmer(reduceMotion: reduceMotion)
            let work = DispatchWorkItem { [weak self] in
                guard let self else { return }
                self.finishSyncSuccess(homeOnly: true, reduceMotion: reduceMotion)
            }
            syncResetTask = work
            DispatchQueue.main.asyncAfter(deadline: .now() + (reduceMotion ? 0.08 : 0.30), execute: work)
        }
    }

    private func startSpinAndShimmer(reduceMotion: Bool) {
        guard !reduceMotion else {
            isSpinnerRotating = false
            shimmerPhase = 0.5
            return
        }
        isSpinnerRotating = false
        shimmerPhase = 0.0
        DispatchQueue.main.async {
            withAnimation(.linear(duration: 0.8).repeatForever(autoreverses: false)) {
                self.isSpinnerRotating = true
            }
            withAnimation(.easeInOut(duration: 1.25).repeatForever(autoreverses: false)) {
                self.shimmerPhase = 1.0
            }
        }
    }

    fileprivate func finishSyncSuccess(homeOnly: Bool, reduceMotion: Bool, isStatic: Bool = false) {
        syncResetTask?.cancel()
        isScanning = false
        scanModeText = ""
        isSpinnerRotating = false
        syncErrorMessage = nil
        syncVisual = .success(homeOnly: homeOnly)
        badgeClearGlow = !reduceMotion
        lastActionNote = homeOnly ? "Quick scan synced" : "Full audit synced"
        guard !isStatic else { return }
        let reset = DispatchWorkItem { [weak self] in
            guard let self else { return }
            if case .success = self.syncVisual {
                self.syncVisual = .idle
            }
            self.badgeClearGlow = false
        }
        syncResetTask = reset
        DispatchQueue.main.asyncAfter(deadline: .now() + 2.4, execute: reset)
    }

    fileprivate func finishSyncError(homeOnly: Bool, message: String) {
        syncResetTask?.cancel()
        isScanning = false
        scanModeText = ""
        isSpinnerRotating = false
        badgeClearGlow = false
        syncVisual = .error(homeOnly: homeOnly, message: message)
        syncErrorMessage = message
        syncErrorHomeOnly = homeOnly
        lastActionNote = message
    }

    func triggerTabStaggerIfNeeded(reduceMotion: Bool, forceTabSwitch: Bool = false) {
        guard !staggerHasEntered || forceTabSwitch else { return }
        staggerHasEntered = true
        if reduceMotion {
            isTabStaggerPre = false
            return
        }
        isTabStaggerPre = true
        DispatchQueue.main.async {
            self.isTabStaggerPre = false
        }
    }

    func triggerOverviewEntranceIfNeeded(reduceMotion: Bool, forceTabSwitch: Bool = false) {
        let sig = (snapshot?.courses ?? []).filter { $0.total > 0 }
            .map { c in "\(c.courseCode):\(String(format: "%.2f", effectiveStats(for: c).percentage))" }
            .joined(separator: "|")
        let changed = sig != lastOverviewAttSig
        guard !overviewHasEntered || forceTabSwitch || changed else { return }
        lastOverviewAttSig = sig
        overviewHasEntered = true
        if reduceMotion {
            overviewReveal = 1.0
            return
        }
        overviewReveal = 0.0
        DispatchQueue.main.async {
            withAnimation(.easeOut(duration: 0.72)) {
                self.overviewReveal = 1.0
            }
        }
    }

    func triggerMarksEntranceIfNeeded(reduceMotion: Bool, forceTabSwitch: Bool = false) {
        let sig = (snapshot?.courses ?? [])
            .map { "\($0.courseCode):\($0.internalMarks ?? -1)/\($0.internalMax ?? 0)" }
            .joined(separator: "|")
        let changed = sig != lastMarksSig
        guard !marksHasEntered || forceTabSwitch || changed else { return }
        lastMarksSig = sig
        marksHasEntered = true
        if reduceMotion {
            marksReveal = 1.0
            return
        }
        marksReveal = 0.0
        DispatchQueue.main.async {
            withAnimation(.easeOut(duration: 0.70)) {
                self.marksReveal = 1.0
            }
        }
    }

    var hasFeeAlert: Bool {
        if snapshot?.fees?.hasAlert == true { return true }
        if let alerts = snapshot?.fees?.alerts, !alerts.isEmpty { return true }
        let st = (snapshot?.fees?.status ?? "").lowercased()
        return st.contains("alert") || (st.contains("due") && !st.contains("no fee due"))
    }

    private static func stableChangesHash(timestamp: String?, items: [String]) -> String {
        let payload = "\(timestamp ?? "")|\(items.joined(separator: "||"))"
        var hash: UInt64 = 14695981039346656037
        for b in payload.utf8 {
            hash ^= UInt64(b)
            hash = hash &* 1099511628211
        }
        return String(hash)
    }

    private static func stableChangeEventsHash(_ events: [ChangeEventItem]) -> String {
        let payload = events.map { $0.id }.joined(separator: "|")
        var hash: UInt64 = 14695981039346656037
        for b in payload.utf8 {
            hash ^= UInt64(b)
            hash = hash &* 1099511628211
        }
        return "ev_\(hash)"
    }

    func activeChangeEvents() -> (attention: [ChangeEventItem], info: [ChangeEventItem], minor: [ChangeEventItem]) {
        guard let all = snapshot?.changeEvents else { return ([], [], []) }
        let fresh = all.filter { ev in
            guard let ts = ev.detectedAt ?? snapshot?.timestamp,
                  let dt = Self.isoFracFmt.date(from: ts) ?? Self.isoPlainFmt.date(from: ts) else {
                return true
            }
            return now.timeIntervalSince(dt) <= 86400
        }
        let attention = fresh.filter { $0.severity == "attention" }
        let info = fresh.filter { $0.severity == "info" }
        let minor = fresh.filter { $0.severity == "minor" }
        let primary = attention + info
        if !primary.isEmpty && Self.stableChangeEventsHash(primary) == dismissedAlertHash {
            return ([], [], [])
        }
        return (attention, info, minor)
    }

    func activeRecentChanges() -> [String] {
        guard let rc = snapshot?.recentChanges,
              let items = rc.items, !items.isEmpty else { return [] }
        let h = Self.stableChangesHash(timestamp: rc.timestamp, items: items)
        if h == dismissedAlertHash { return [] }
        if let ts = rc.timestamp,
           let dt = Self.isoFracFmt.date(from: ts) ?? Self.isoPlainFmt.date(from: ts) {
            if now.timeIntervalSince(dt) > 86400 { return [] }
        }
        return items
    }

    func dismissRecentChanges() {
        let h: String
        if snapshot?.changeEvents != nil {
            let grouped = activeChangeEvents()
            let primary = grouped.attention + grouped.info
            h = Self.stableChangeEventsHash(primary)
        } else {
            let rc = snapshot?.recentChanges
            h = Self.stableChangesHash(timestamp: rc?.timestamp, items: rc?.items ?? [])
        }
        dismissedAlertHash = h
        UserDefaults.standard.set(h, forKey: "amizone_dismissed_changes_hash")
    }

    let projectDir: URL
    let snapshotURL: URL
    let dashboardURL: URL
    var thresholdPct: Double { snapshot?.thresholds?.attendance ?? 78.0 }
    var greenThresholdPct: Double { snapshot?.thresholds?.green ?? max(85.0, thresholdPct + 7.0) }

    private var timer: Timer?
    private var lastModifiedDate: Date?
    private var tickCount: Int = 0
    var isPopoverOpen: Bool = false

    static let isoFracFmt: ISO8601DateFormatter = {
        let f = ISO8601DateFormatter()
        f.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        return f
    }()

    static let isoPlainFmt: ISO8601DateFormatter = {
        let f = ISO8601DateFormatter()
        f.formatOptions = [.withInternetDateTime]
        return f
    }()

    private static let clockTimeFmt: DateFormatter = {
        let f = DateFormatter()
        f.dateFormat = "h:mm a"
        return f
    }()

    init(projectDir: URL, snapshotOverrideURL: URL? = nil) {
        self.projectDir = projectDir
        self.snapshotURL = snapshotOverrideURL ?? projectDir.appendingPathComponent("sync_snapshot.json")
        self.dashboardURL = projectDir.appendingPathComponent("dashboard.html")
        if let sim = self.simulatedNow {
            self.now = sim
        }
        reloadSnapshot(force: true)
    }

    func startAutoRefresh() {
        timer?.invalidate()
        timer = Timer.scheduledTimer(withTimeInterval: 1.0, repeats: true) { [weak self] _ in
            Task { @MainActor in
                guard let self else { return }
                self.tickCount += 1
                // Update @Published `now` every second while popover is open (unless pinned by -now)
                if self.simulatedNow == nil, (self.isPopoverOpen || self.tickCount % 15 == 0) {
                    self.now = Date()
                }
                if self.tickCount % 5 == 0 {
                    self.reloadSnapshot(force: false)
                }
            }
        }
    }

    var isSimulating: Bool {
        !simOffsets.isEmpty
    }

    func adjustSim(for courseCode: String, delta: Int) {
        let current = simOffsets[courseCode] ?? 0
        let updated = max(-25, min(25, current + delta))
        if updated == 0 {
            simOffsets.removeValue(forKey: courseCode)
        } else {
            simOffsets[courseCode] = updated
        }
    }

    func resetSimulations() {
        simOffsets.removeAll()
    }

    func effectiveStats(for course: CourseItem) -> (attended: Int, total: Int, percentage: Double, offset: Int) {
        let offset = simOffsets[course.courseCode] ?? 0
        if offset == 0 {
            return (course.attended, course.total, course.percentage, 0)
        }
        let att: Int
        let tot: Int
        if offset < 0 {
            // Simulating missed classes
            att = course.attended
            tot = course.total + abs(offset)
        } else {
            // Simulating extra attended classes
            att = course.attended + offset
            tot = course.total + offset
        }
        let pct = tot > 0 ? (Double(att) / Double(tot)) * 100.0 : 0.0
        return (att, tot, pct, offset)
    }

    func reloadSnapshot(force: Bool = false) {
        guard FileManager.default.fileExists(atPath: snapshotURL.path) else { return }
        if !force,
           let attrs = try? FileManager.default.attributesOfItem(atPath: snapshotURL.path),
           let modDate = attrs[.modificationDate] as? Date,
           modDate == lastModifiedDate {
            return
        }
        do {
            let data = try Data(contentsOf: snapshotURL)
            let decoded = try JSONDecoder().decode(SyncSnapshot.self, from: data)
            self.snapshot = decoded
            if let attrs = try? FileManager.default.attributesOfItem(atPath: snapshotURL.path),
               let modDate = attrs[.modificationDate] as? Date {
                self.lastModifiedDate = modDate
            }
        } catch {
            self.lastActionNote = "Snapshot parse error"
        }
    }

    struct GradeTargetChip: Identifiable {
        let id: String
        let grade: String
        let text: String
        let isSecured: Bool
        let isNearest: Bool
    }

    var isSnapshotStale: Bool {
        guard let date = freshnessDate() else { return snapshot != nil }
        return now.timeIntervalSince(date) >= 86400
    }

    var hasScanError: Bool {
        guard let note = lastActionNote?.lowercased() else { return false }
        return note.contains("error") || note.contains("exited")
    }

    func alias(for code: String, fallbackName: String) -> String {
        if let mapped = snapshot?.courseAliases?[code], !mapped.isEmpty {
            return mapped
        }
        let cleaned = fallbackName.trimmingCharacters(in: .whitespacesAndNewlines)
        return cleaned.isEmpty ? code : cleaned
    }

    func compactMenuBarLabel(for code: String, fallbackName: String) -> String {
        if let mapped = snapshot?.courseAliases?[code], !mapped.isEmpty {
            return mapped
        }
        let cleanCode = code.trimmingCharacters(in: .whitespacesAndNewlines)
        if !cleanCode.isEmpty {
            return cleanCode
        }
        return String(fallbackName.trimmingCharacters(in: .whitespacesAndNewlines).prefix(12))
    }

    func activeCourses() -> [CourseItem] {
        (snapshot?.courses ?? [])
            .filter { $0.total > 0 }
            .sorted { $0.percentage < $1.percentage }
    }

    func activeCoursesByMargin() -> [CourseItem] {
        (snapshot?.courses ?? [])
            .filter { $0.total > 0 }
            .sorted { a, b in
                let s1 = safeSkipsValue(attended: a.attended, total: a.total)
                let s2 = safeSkipsValue(attended: b.attended, total: b.total)
                if s1 != s2 { return s1 < s2 }
                return a.percentage < b.percentage
            }
    }

    func gradeTargets(forCourseCode code: String) -> (scoreStr: String, pctStr: String, chips: [GradeTargetChip])? {
        guard let course = (snapshot?.courses ?? []).first(where: { $0.courseCode.caseInsensitiveCompare(code) == .orderedSame }),
              let obt = course.internalMarks,
              let maxVal = course.internalMax,
              maxVal > 0, maxVal < 100.0 else {
            return nil
        }
        let extMax = 100.0 - maxVal
        let pct = (obt / maxVal) * 100.0
        let fmt: (Double) -> String = { v in
            v.truncatingRemainder(dividingBy: 1) == 0 ? String(Int(v)) : String(format: "%.1f", v)
        }
        var raw: [(grade: String, text: String, isSecured: Bool, need: Double)] = []
        for (g, th) in [("A+", 90.0), ("A", 80.0), ("B+", 70.0)] {
            let need = th - obt
            if need <= 0 {
                raw.append((g, "Secured", true, 0.0))
            } else if need <= extMax {
                raw.append((g, "\(fmt(need))/\(fmt(extMax))", false, need))
            }
        }
        guard !raw.isEmpty else { return nil }
        let minNeed = raw.filter { !$0.isSecured }.map { $0.need }.min()
        let chips = raw.map { item in
            GradeTargetChip(
                id: item.grade,
                grade: item.grade,
                text: item.text,
                isSecured: item.isSecured,
                isNearest: !item.isSecured && minNeed == item.need
            )
        }
        return ("\(fmt(obt))/\(fmt(maxVal))", String(format: "%.1f%%", pct), chips)
    }

    func exemptCourses() -> [CourseItem] {
        (snapshot?.courses ?? []).filter { $0.total == 0 }
    }

    func lowAttendanceCourses() -> [CourseItem] {
        activeCourses().filter { $0.percentage < thresholdPct }
    }

    func upcomingExams() -> [(exam: ExamItem, days: Int)] {
        let all = snapshot?.exams ?? []
        return all.compactMap { exam -> (ExamItem, Int)? in
            guard !exam.isCompleted(referenceDate: now),
                  let d = exam.liveDaysUntil(referenceDate: now),
                  d >= 0 else { return nil }
            return (exam, d)
        }
        .sorted { $0.1 < $1.1 }
    }

    func nextExamInfo() -> (exam: ExamItem, days: Int)? {
        if let first = upcomingExams().first {
            return first
        }
        if let nx = snapshot?.nextExam,
           !nx.isCompleted(referenceDate: now),
           let d = nx.liveDaysUntil(referenceDate: now),
           d >= 0 {
            return (nx, d)
        }
        return nil
    }

    private static let todayMatchFmt: DateFormatter = {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.dateFormat = "EEEE, d MMM yyyy"
        return f
    }()

    func resolvedScheduleContainer(referenceDate: Date = Date()) -> ScheduleContainer? {
        if demoManyClasses {
            let todayLabel = Self.todayMatchFmt.string(from: referenceDate)
            let tomDate = Calendar.current.date(byAdding: .day, value: 1, to: referenceDate) ?? referenceDate
            let tomLabel = Self.todayMatchFmt.string(from: tomDate)
            let syntheticToday: [GroupedClassSlot] = [
                GroupedClassSlot(start: "09:15", end: "10:10", courseCode: "FAKE101", title: "Algorithms & Complexity", facultyName: "Dr Jane Doe", group: "GRP-A", room: "B1 - 101"),
                GroupedClassSlot(start: "10:15", end: "11:10", courseCode: "FAKE102", title: "Computer Architecture", facultyName: "Prof John Smith", group: "GRP-A", room: "B1 - 102"),
                GroupedClassSlot(start: "11:15", end: "12:10", courseCode: "FAKE201", title: "Operating Systems Lab", facultyName: "Dr Ada Test", group: "GRP-B", room: "LAB - 204"),
                GroupedClassSlot(start: "12:15", end: "13:10", courseCode: "FAKE202", title: "Database Management Systems", facultyName: "Prof Alan Ray", group: "GRP-A", room: "C2 - 301"),
                GroupedClassSlot(start: "14:15", end: "15:10", courseCode: "FAKE301", title: "Computer Networks & Protocols", facultyName: "Dr Grace Lin", group: "GRP-A", room: "I1 - 305"),
                GroupedClassSlot(start: "15:15", end: "16:10", courseCode: "FAKE302", title: "Software Engineering Workshop", facultyName: "Prof Bob Ward", group: "GRP-C", room: "I1 - 210"),
                GroupedClassSlot(start: "16:15", end: "17:10", courseCode: "FAKE303", title: "Artificial Intelligence Seminar", facultyName: "Dr Claire Bell", group: "GRP-A", room: "D1 - 402"),
            ]
            let syntheticTomorrow: [GroupedClassSlot] = [
                GroupedClassSlot(start: "10:15", end: "11:10", courseCode: "FAKE401", title: "Distributed Systems", facultyName: "Prof Evan Shaw", group: "GRP-A", room: "C1 - 108"),
                GroupedClassSlot(start: "14:15", end: "15:10", courseCode: "FAKE402", title: "Compiler Design", facultyName: "Dr Mona Park", group: "GRP-B", room: "C1 - 202"),
            ]
            return ScheduleContainer(
                today: DaySchedule(date: todayLabel, classes: nil, groupedClasses: syntheticToday),
                tomorrow: DaySchedule(date: tomLabel, classes: nil, groupedClasses: syntheticTomorrow)
            )
        }
        return snapshot?.schedule
    }

    func todayScheduleInstances(referenceDate: Date = Date()) -> [ScheduledClassInstance] {
        let cal = Calendar.current
        let aliases = snapshot?.courseAliases ?? [:]
        let sched = resolvedScheduleContainer(referenceDate: referenceDate)
        let instances = ScheduleClock.buildInstances(from: sched, aliases: aliases, calendar: cal, referenceDate: referenceDate)
        let matchingToday = instances.filter { cal.isDate($0.dayDate, inSameDayAs: referenceDate) }
        if !matchingToday.isEmpty { return matchingToday }
        // Only fall back to snap.today when its date string is nil/unparsable (legacy snapshots without dates)
        if let st = sched?.today,
           ScheduleClock.parseSnapshotDayDate(st.date, calendar: cal, referenceDate: referenceDate) == nil {
            return instances.filter { $0.dayKey == "today" }
        }
        return []
    }

    func tomorrowScheduleInstances(referenceDate: Date = Date()) -> [ScheduledClassInstance] {
        let cal = Calendar.current
        let tomDate = cal.date(byAdding: .day, value: 1, to: referenceDate) ?? referenceDate
        let aliases = snapshot?.courseAliases ?? [:]
        let sched = resolvedScheduleContainer(referenceDate: referenceDate)
        let instances = ScheduleClock.buildInstances(from: sched, aliases: aliases, calendar: cal, referenceDate: referenceDate)
        return instances.filter { cal.isDate($0.dayDate, inSameDayAs: tomDate) }
    }

    func todayScheduleGrouped(referenceDate: Date = Date()) -> [GroupedClassSlot] {
        todayScheduleInstances(referenceDate: referenceDate).map { $0.slot }
    }

    func tomorrowScheduleGrouped(referenceDate: Date = Date()) -> [GroupedClassSlot] {
        tomorrowScheduleInstances(referenceDate: referenceDate).map { $0.slot }
    }

    func todayScheduleClasses(referenceDate: Date = Date()) -> [ClassSlot] {
        let aliases = snapshot?.courseAliases ?? [:]
        return todayScheduleGrouped(referenceDate: referenceDate).map { $0.asLegacySlot(aliases: aliases) }
    }

    func scheduleClockState(referenceDate: Date? = nil) -> ScheduleClockState {
        let refNow = referenceDate ?? now
        let cal = Calendar.current
        let aliases = snapshot?.courseAliases ?? [:]
        let sched = resolvedScheduleContainer(referenceDate: refNow)
        let allClasses = ScheduleClock.buildInstances(from: sched, aliases: aliases, calendar: cal, referenceDate: refNow)
        let snapDt = demoManyClasses ? refNow : freshnessDate()
        let syncLbl = demoManyClasses ? "Just now" : freshnessString()
        return ScheduleClock.currentOrNextClass(
            classes: allClasses,
            now: refNow,
            calendar: cal,
            snapshotDate: snapDt,
            lastSyncLabel: syncLbl
        )
    }

    func formatLivePeriodTicker(_ seconds: TimeInterval, isInProgress: Bool) -> String {
        let diff = max(1, Int(seconds.rounded(.up)))
        let days = diff / 86400
        let hrs = (diff % 86400) / 3600
        let mins = (diff % 3600) / 60
        let secs = diff % 60
        let suffix = isInProgress ? " left" : ""
        if days > 0 {
            return String(format: "%dd %02dh %02dm %02ds%@", days, hrs, mins, secs, suffix)
        }
        if hrs > 0 {
            return String(format: "%dh %02dm %02ds%@", hrs, mins, secs, suffix)
        }
        return String(format: "%02dm %02ds%@", mins, secs, suffix)
    }

    func formatCompactPeriodTicker(_ seconds: TimeInterval, isInProgress: Bool) -> String {
        let diff = max(1, Int(seconds.rounded(.up)))
        let days = diff / 86400
        let hrs = (diff % 86400) / 3600
        let mins = (diff % 3600) / 60
        let base: String
        if days > 0 {
            base = "\(days)d \(hrs)h"
        } else if hrs > 0 {
            base = "\(hrs)h \(mins)m"
        } else {
            base = "\(max(1, mins))m"
        }
        return isInProgress ? "\(base) left" : base
    }

    func safeSkipsValue(attended: Int, total: Int) -> Int {
        guard total > 0 else { return 0 }
        let target = thresholdPct / 100.0
        let pct = (Double(attended) / Double(total)) * 100.0
        if pct >= thresholdPct {
            return Int((Double(attended) - target * Double(total)) / target)
        } else {
            return -Int((target * Double(total) - Double(attended)) / (1.0 - target) + 0.9999)
        }
    }

    func safeSkipsLabel(attended: Int, total: Int) -> String {
        guard total > 0 else { return "Exempt" }
        let v = safeSkipsValue(attended: attended, total: total)
        return v >= 0 ? "+\(v) safe" : "Need \(-v)"
    }

    func minAttendanceCourse() -> CourseItem? {
        activeCourses().first
    }

    func freshnessDate() -> Date? {
        guard let ts = snapshot?.timestamp else { return nil }
        return Self.isoFracFmt.date(from: ts) ?? Self.isoPlainFmt.date(from: ts)
    }

    func shouldRunLidOpenCatchup(referenceDate: Date = Date()) -> Bool {
        let cal = Calendar.current
        let scheduledHours = [0, 6, 12, 18]
        let candidates = scheduledHours.compactMap { h in
            cal.date(bySettingHour: h, minute: 0, second: 0, of: referenceDate)
        }.filter { $0 <= referenceDate }

        guard let latestSlot = candidates.max() else { return false }
        if referenceDate.timeIntervalSince(latestSlot) < 60 { return false }

        guard let lastSync = freshnessDate() else { return true }
        return lastSync < latestSlot
    }

    func freshnessString() -> String {
        guard let date = freshnessDate() else {
            return snapshot?.timestamp == nil ? "Not synced yet" : "Cached"
        }

        let diff = max(0, Int(now.timeIntervalSince(date)))
        let clockStr = Self.clockTimeFmt.string(from: date)

        if diff < 60 { return "\(clockStr) (Just now)" }
        if diff < 3600 { return "\(clockStr) (\(diff / 60)m ago)" }
        let hrs = diff / 3600
        let mins = (diff % 3600) / 60
        return mins > 0 ? "\(clockStr) (\(hrs)h \(mins)m ago)" : "\(clockStr) (\(hrs)h ago)"
    }

    func liveCountdownText(for exam: ExamItem, compact: Bool = false) -> String? {
        guard let target = exam.examStartDate() else { return nil }
        let diff = Int(target.timeIntervalSince(now))
        if diff <= 0 {
            return diff > -10800 ? "LIVE NOW" : "COMPLETED"
        }
        let days = diff / 86400
        let hrs = (diff % 86400) / 3600
        let mins = (diff % 3600) / 60
        let secs = diff % 60
        if compact {
            if days > 0 {
                return "\(days)d \(hrs)h"
            }
            return hrs > 0 ? "\(hrs)h \(mins)m" : "\(mins)m"
        }
        if days > 0 {
            return String(format: "%dd %02dh %02dm %02ds", days, hrs, mins, secs)
        }
        return String(format: "%02dh %02dm %02ds", hrs, mins, secs)
    }

    func menuBarTitle() -> String {
        if isScanning {
            return scanModeText.isEmpty ? "Syncing..." : scanModeText
        }
        let low = lowAttendanceCourses()
        if let critical = low.first {
            let al = compactMenuBarLabel(for: critical.courseCode, fallbackName: critical.courseName)
            return String(format: "%@ %.1f%%", al, critical.percentage)
        }
        let minPctStr: String
        if let lowest = minAttendanceCourse() {
            minPctStr = String(format: "%.1f%%", lowest.percentage)
        } else {
            minPctStr = "Clear"
        }

        let aliases = snapshot?.courseAliases ?? [:]
        // 1. Exam TODAY takes highest priority
        if let nx = nextExamInfo(), nx.days == 0 {
            let al = compactMenuBarLabel(for: nx.exam.code, fallbackName: nx.exam.title)
            if let cd = liveCountdownText(for: nx.exam, compact: true) {
                return "\(al) in \(cd) • \(minPctStr)"
            }
            return "\(al) \(nx.exam.time ?? "Today") • \(minPctStr)"
        }

        // 2. Active or Upcoming Period (driven by single source of truth scheduleClockState)
        let clock = scheduleClockState(referenceDate: now)
        switch clock {
        case .inProgress(let inst, _, _):
            let name = inst.slot.asLegacySlot(aliases: aliases).shortName(aliases: aliases)
            return "\(name) Now • \(minPctStr)"
        case .upcoming(let inst, let startsIn, let dayOffset) where dayOffset == 0:
            let name = inst.slot.asLegacySlot(aliases: aliases).shortName(aliases: aliases)
            let cd = formatCompactPeriodTicker(startsIn, isInProgress: false)
            return "\(name) in \(cd) • \(minPctStr)"
        default:
            break
        }

        // 3. Upcoming Exam within 7 days
        if let nx = nextExamInfo(), nx.days <= 7 {
            let al = compactMenuBarLabel(for: nx.exam.code, fallbackName: nx.exam.title)
            if let cd = liveCountdownText(for: nx.exam, compact: true) {
                return "\(al) \(cd) • \(minPctStr)"
            }
            return "\(al) \(nx.days)d • \(minPctStr)"
        }

        // 4. Tomorrow's upcoming period if no near-term exam
        if case .upcoming(let inst, let startsIn, let dayOffset) = clock, dayOffset >= 1 {
            let name = inst.slot.asLegacySlot(aliases: aliases).shortName(aliases: aliases)
            let cd = formatCompactPeriodTicker(startsIn, isInProgress: false)
            return "\(name) in \(cd) • \(minPctStr)"
        }

        // 5. Clean minimal state when neither exam nor period is active
        return minPctStr
    }

    func menuBarSymbol() -> String {
        if isScanning { return "arrow.triangle.2.circlepath" }
        if !lowAttendanceCourses().isEmpty { return "exclamationmark.triangle.fill" }
        if let nx = nextExamInfo(), nx.days == 0 { return "flame.fill" }
        switch scheduleClockState(referenceDate: now) {
        case .inProgress, .upcoming:
            return "clock.fill"
        case .none:
            return "graduationcap.fill"
        }
    }

    func triggerAudit(homeOnly: Bool) {
        guard !isScanning else { return }
        let rm = NSWorkspace.shared.accessibilityDisplayShouldReduceMotion
        syncResetTask?.cancel()
        isScanning = true
        scanModeText = homeOnly ? "Quick Scan..." : "Full Audit..."
        syncVisual = .loading(homeOnly: homeOnly)
        syncErrorMessage = nil
        badgeClearGlow = false
        lastActionNote = nil
        startSpinAndShimmer(reduceMotion: rm)

        if let demo = demoSyncMode {
            if demo == "loading" { return }
            let work = DispatchWorkItem { [weak self] in
                guard let self else { return }
                if demo == "error" {
                    self.finishSyncError(homeOnly: homeOnly, message: "Simulated sync error — unable to reach Amizone.")
                } else {
                    self.finishSyncSuccess(homeOnly: homeOnly, reduceMotion: rm)
                }
            }
            syncResetTask = work
            DispatchQueue.main.asyncAfter(deadline: .now() + (rm ? 0.08 : 0.35), execute: work)
            return
        }

        let pythonBin = FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent(".amizone-venv/bin/python3").path
        let execPython = FileManager.default.fileExists(atPath: pythonBin) ? pythonBin : "/usr/bin/python3"
        let mainPy = projectDir.appendingPathComponent("main.py").path
        let args = homeOnly ? [mainPy, "--home-only"] : [mainPy]
        let cwd = projectDir

        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            let proc = Process()
            proc.executableURL = URL(fileURLWithPath: execPython)
            proc.arguments = args
            proc.currentDirectoryURL = cwd
            let pipe = Pipe()
            proc.standardOutput = pipe
            proc.standardError = pipe

            var exitStatus: Int32 = -1
            do {
                try proc.run()
                proc.waitUntilExit()
                exitStatus = proc.terminationStatus
            } catch {
                exitStatus = -1
            }

            Task { @MainActor [weak self] in
                guard let self else { return }
                let reduceM = NSWorkspace.shared.accessibilityDisplayShouldReduceMotion
                self.reloadSnapshot(force: true)
                if exitStatus == 0 {
                    self.finishSyncSuccess(homeOnly: homeOnly, reduceMotion: reduceM)
                } else {
                    self.finishSyncError(
                        homeOnly: homeOnly,
                        message: "Sync exited (\(exitStatus)). Check Amizone session and retry."
                    )
                }
            }
        }
    }

    func openDashboard() {
        if FileManager.default.fileExists(atPath: dashboardURL.path) {
            NSWorkspace.shared.open(dashboardURL)
        }
    }

    func openPortal() {
        if let url = URL(string: "https://s.amizone.net/") {
            NSWorkspace.shared.open(url)
        }
    }
}

// MARK: - SwiftUI Popover Widget View

struct StaggerCardModifier: ViewModifier {
    let index: Int
    let isPre: Bool
    let isStaticPreview: Bool
    let reduceMotion: Bool

    func body(content: Content) -> some View {
        let hide = !isStaticPreview && isPre
        let yOff: CGFloat = (hide && !reduceMotion) ? 8 : 0
        content
            .opacity(hide ? 0 : 1)
            .offset(y: yOff)
            .animation(
                reduceMotion ? nil : .easeOut(duration: 0.22).delay(Double(min(index, 8)) * 0.04),
                value: isPre
            )
    }
}

struct TimetableContentHeightKey: PreferenceKey {
    nonisolated(unsafe) static var defaultValue: CGFloat = 0
    static func reduce(value: inout CGFloat, nextValue: () -> CGFloat) {
        value = max(value, nextValue())
    }
}

struct TabContentHeightKey: PreferenceKey {
    nonisolated(unsafe) static var defaultValue: CGFloat = 0
    static func reduce(value: inout CGFloat, nextValue: () -> CGFloat) {
        value = max(value, nextValue())
    }
}

struct TabScrollMetricsKey: PreferenceKey {
    nonisolated(unsafe) static var defaultValue = TimetableScrollMetrics()
    static func reduce(value: inout TimetableScrollMetrics, nextValue: () -> TimetableScrollMetrics) {
        let nxt = nextValue()
        if nxt.contentMaxY > 0 || nxt.contentMinY != 0 {
            value = nxt
        }
    }
}

struct TimetableChromeHeightKey: PreferenceKey {
    nonisolated(unsafe) static var defaultValue: CGFloat = 0
    static func reduce(value: inout CGFloat, nextValue: () -> CGFloat) {
        value = max(value, nextValue())
    }
}

struct TimetableScrollMetrics: Equatable {
    var contentMinY: CGFloat = 0
    var contentMaxY: CGFloat = 0
}

struct TimetableScrollMetricsKey: PreferenceKey {
    nonisolated(unsafe) static var defaultValue = TimetableScrollMetrics()
    static func reduce(value: inout TimetableScrollMetrics, nextValue: () -> TimetableScrollMetrics) {
        let nxt = nextValue()
        if nxt.contentMaxY > 0 || nxt.contentMinY != 0 {
            value = nxt
        }
    }
}

struct ActiveClassOffscreenKey: PreferenceKey {
    nonisolated(unsafe) static var defaultValue: Bool = false
    static func reduce(value: inout Bool, nextValue: () -> Bool) {
        value = value || nextValue()
    }
}

struct PopoverWidgetView: View {
    @ObservedObject var model: AuditorWidgetModel
    var isStaticPreview: Bool = false
    var forceReduceTransparency: Bool? = nil
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.accessibilityReduceTransparency) private var envReduceTransparency
    @Namespace private var tabPillNS

    private var reduceTransparency: Bool { forceReduceTransparency ?? envReduceTransparency }
    private var cardSurfaceBg: Color { CockpitTheme.cardSurface(reduceTransparency: reduceTransparency) }
    private var cardElevatedBg: Color { CockpitTheme.cardElevated(reduceTransparency: reduceTransparency) }

    var body: some View {
        let screenVisibleH = (NSApp.keyWindow?.screen ?? NSScreen.main)?.visibleFrame.height ?? 900
        let tabPopoverCap = min(screenVisibleH * 0.78, 660.0)
        let maxTabScrollH = max(180.0, tabPopoverCap - model.ttChromeHeight)
        let measuredTabH = model.tabContentHeights[model.selectedTab] ?? 0
        let resolvedTabScrollH = measuredTabH > 0 ? min(measuredTabH, maxTabScrollH) : min(460.0, maxTabScrollH)
        let isTabOverflowing = measuredTabH > maxTabScrollH + 2

        VStack(spacing: CockpitTheme.sp3) {
            headerSection
                .background {
                    GeometryReader { geo in
                        Color.clear.preference(key: TimetableChromeHeightKey.self, value: geo.size.height)
                    }
                }
            segmentedTabBar
            Group {
                if model.selectedTab == .timetable {
                    timetableTabSection
                } else {
                    let scrollableContent = VStack(spacing: CockpitTheme.sp3) {
                        if model.selectedTab == .overview {
                            overviewStatusBanners
                            if model.demoSyncMode == "loading" || (model.snapshot == nil && model.isScanning) {
                                SkeletonShimmerCard(reduceMotion: reduceMotion, sweepOffset: model.shimmerPhase)
                                SkeletonShimmerCard(reduceMotion: reduceMotion, sweepOffset: model.shimmerPhase)
                            } else if model.snapshot == nil {
                                emptySnapshotCard
                            } else {
                                changesAlertBanner
                                heroExamAndScheduleSection
                                    .modifier(StaggerCardModifier(index: 0, isPre: model.isTabStaggerPre, isStaticPreview: isStaticPreview, reduceMotion: reduceMotion))
                                attendanceSection
                                upcomingExamsFooterSection
                                    .modifier(StaggerCardModifier(index: model.activeCoursesByMargin().count + 1, isPre: model.isTabStaggerPre, isStaticPreview: isStaticPreview, reduceMotion: reduceMotion))
                            }
                        } else if model.selectedTab == .marks {
                            marksTabSection
                        } else if model.selectedTab == .exams {
                            examsTabSection
                        } else {
                            feesTabSection
                        }
                    }
                    .padding(.bottom, 2)
                    .background(GeometryReader { geo in
                        let frame = geo.frame(in: .named("tabScroll"))
                        Color.clear
                            .preference(key: TabContentHeightKey.self, value: geo.size.height)
                            .preference(
                                key: TabScrollMetricsKey.self,
                                value: TimetableScrollMetrics(contentMinY: frame.minY, contentMaxY: frame.maxY)
                            )
                    })

                    Group {
                        if isStaticPreview {
                            scrollableContent
                                .fixedSize(horizontal: false, vertical: true)
                                .frame(maxHeight: maxTabScrollH, alignment: .top)
                                .clipped()
                        } else {
                            ScrollView(.vertical) {
                                scrollableContent
                            }
                            .coordinateSpace(name: "tabScroll")
                            .scrollIndicators(.visible)
                            .frame(height: resolvedTabScrollH)
                        }
                    }
                    .overlay(alignment: .top) {
                        if !isStaticPreview && model.tabClipTop {
                            LinearGradient(
                                colors: [CockpitTheme.bgCanvas.opacity(0.82), .clear],
                                startPoint: .top,
                                endPoint: .bottom
                            )
                            .frame(height: 12)
                            .allowsHitTesting(false)
                        }
                    }
                    .overlay(alignment: .bottom) {
                        if !isStaticPreview && model.tabClipBottom && isTabOverflowing {
                            LinearGradient(
                                colors: [.clear, CockpitTheme.bgCanvas.opacity(0.82)],
                                startPoint: .top,
                                endPoint: .bottom
                            )
                            .frame(height: 12)
                            .allowsHitTesting(false)
                        }
                    }
                    .onPreferenceChange(TabContentHeightKey.self) { h in
                        let cur = model.tabContentHeights[model.selectedTab] ?? 0
                        if h > 0, abs(cur - h) > 1 {
                            model.tabContentHeights[model.selectedTab] = h
                        }
                    }
                    .onPreferenceChange(TabScrollMetricsKey.self) { m in
                        let topClip = m.contentMinY < -4
                        let bottomClip = m.contentMaxY > resolvedTabScrollH + 4
                        if model.tabClipTop != topClip { model.tabClipTop = topClip }
                        if model.tabClipBottom != bottomClip { model.tabClipBottom = bottomClip }
                    }
                }
            }
            .id(model.selectedTab)
            .transition(
                reduceMotion
                    ? .opacity
                    : .asymmetric(
                        insertion: .move(edge: model.tabDirection >= 0 ? .trailing : .leading).combined(with: .opacity),
                        removal: .opacity
                    )
            )
            bottomActionBar
        }
        .padding(CockpitTheme.sp4)
        .frame(width: 460)
        .fixedSize(horizontal: false, vertical: true)
        .clipped()
        .onChange(of: model.selectedTab) {
            model.tabClipTop = false
            model.tabClipBottom = false
        }
        .onPreferenceChange(TimetableChromeHeightKey.self) { headerH in
            // Chrome = header + segmentedTabBar(30) + bottomActionBar(30) + 3*sp3(36) + 2*sp4(32)
            if headerH > 0 {
                model.ttChromeHeight = headerH + 128
            }
        }
        .background(
            Group {
                let shape = RoundedRectangle(cornerRadius: isStaticPreview ? CockpitTheme.rLg : CockpitTheme.rMd, style: .continuous)
                if reduceTransparency {
                    shape.fill(CockpitTheme.bgCanvas)
                } else {
                    shape.fill(.regularMaterial)
                }
            }
        )
        .overlay(
            RoundedRectangle(cornerRadius: isStaticPreview ? CockpitTheme.rLg : CockpitTheme.rMd, style: .continuous)
                .stroke(CockpitTheme.borderStrong, lineWidth: 1)
        )
        .onAppear {
            guard !isStaticPreview else { return }
            let isUrg = (model.nextExamInfo().map { $0.days <= 1 } ?? false) || model.demoUrgentPulse
            model.syncUrgentPulse(isUrgent: isUrg, reduceMotion: reduceMotion)
            let hasClockItem: Bool = {
                switch model.scheduleClockState(referenceDate: model.now) {
                case .inProgress, .upcoming: return true
                case .none: return false
                }
            }()
            model.syncNowPulse(active: model.demoNowMarker || hasClockItem, reduceMotion: reduceMotion)
            model.applyDemoSyncIfNeeded(reduceMotion: reduceMotion)
            model.triggerTabStaggerIfNeeded(reduceMotion: reduceMotion)
            if model.selectedTab == .overview {
                model.triggerOverviewEntranceIfNeeded(reduceMotion: reduceMotion)
            } else if model.selectedTab == .marks {
                model.triggerMarksEntranceIfNeeded(reduceMotion: reduceMotion)
            }
        }
        .onChange(of: model.snapshot?.timestamp) {
            guard !isStaticPreview else { return }
            let isUrg = (model.nextExamInfo().map { $0.days <= 1 } ?? false) || model.demoUrgentPulse
            model.syncUrgentPulse(isUrgent: isUrg, reduceMotion: reduceMotion)
            if model.selectedTab == .overview {
                model.triggerOverviewEntranceIfNeeded(reduceMotion: reduceMotion)
            } else if model.selectedTab == .marks {
                model.triggerMarksEntranceIfNeeded(reduceMotion: reduceMotion)
            }
        }
    }

    // MARK: Header
    private var headerSection: some View {
        HStack(alignment: .center, spacing: CockpitTheme.sp3) {
            ZStack {
                RoundedRectangle(cornerRadius: CockpitTheme.rSm, style: .continuous)
                    .fill(
                        LinearGradient(
                            colors: [CockpitTheme.info, Color.indigo],
                            startPoint: .topLeading,
                            endPoint: .bottomTrailing
                        )
                    )
                    .frame(width: 34, height: 34)
                Image(systemName: "graduationcap.fill")
                    .font(.system(size: 16, weight: .semibold))
                    .foregroundColor(.white)
            }
            .accessibilityHidden(true)

            VStack(alignment: .leading, spacing: 2) {
                HStack(spacing: 6) {
                    Text("AmizoneAuditor")
                        .font(.system(size: CockpitTheme.textBase, weight: .bold))
                        .foregroundColor(CockpitTheme.textPrimary)
                    statusBadge
                }
                HStack(spacing: 5) {
                    Circle()
                        .fill(model.isSnapshotStale ? CockpitTheme.warning : CockpitTheme.safe)
                        .frame(width: 6, height: 6)
                    Text("Synced \(model.freshnessString())")
                        .font(.system(size: CockpitTheme.textXs, weight: .medium).monospacedDigit())
                        .foregroundColor(CockpitTheme.textSecondary)
                        .lineLimit(1)
                }
            }

            Spacer(minLength: 4)

            HStack(spacing: 6) {
                syncHeaderButton(homeOnly: true, defaultTitle: "Quick", defaultIcon: "bolt.fill", isPrimary: false)
                syncHeaderButton(homeOnly: false, defaultTitle: "Full", defaultIcon: "arrow.clockwise", isPrimary: true)
            }
        }
    }

    @ViewBuilder
    private func syncHeaderButton(homeOnly: Bool, defaultTitle: String, defaultIcon: String, isPrimary: Bool) -> some View {
        let isLoad: Bool = {
            if case .loading(let h) = model.syncVisual { return h == homeOnly }
            return model.isScanning && model.scanModeText.contains(homeOnly ? "Quick" : "Full")
        }()
        let isOk: Bool = {
            if case .success(let h) = model.syncVisual { return h == homeOnly }
            return false
        }()
        let isErr: Bool = {
            if case .error(let h, _) = model.syncVisual { return h == homeOnly }
            return false
        }()
        let title = isLoad ? "Sync..." : (isOk ? "Synced" : (isErr ? "Retry" : defaultTitle))
        let bgCol = isOk ? CockpitTheme.safeBg : (isErr ? CockpitTheme.dangerBg : (isPrimary ? CockpitTheme.infoBg : cardElevatedBg))
        let fgCol = isOk ? CockpitTheme.safeText : (isErr ? CockpitTheme.dangerText : (isPrimary ? CockpitTheme.infoText : CockpitTheme.textPrimary))
        let strokeCol = isOk ? CockpitTheme.safe.opacity(0.42) : (isErr ? CockpitTheme.danger.opacity(0.45) : (isPrimary ? CockpitTheme.info.opacity(0.32) : CockpitTheme.borderSubtle))

        Button(action: { model.triggerAudit(homeOnly: homeOnly) }) {
            HStack(spacing: 4) {
                if isLoad {
                    Image(systemName: "arrow.triangle.2.circlepath")
                        .font(.system(size: 10.5, weight: .bold))
                        .rotationEffect(.degrees(model.isSpinnerRotating && !reduceMotion && !isStaticPreview ? 360 : 0))
                } else if isOk {
                    Image(systemName: "checkmark.circle.fill")
                        .font(.system(size: 10.5, weight: .bold))
                        .transition(reduceMotion ? .opacity : .scale.combined(with: .opacity))
                } else if isErr {
                    Image(systemName: "arrow.clockwise")
                        .font(.system(size: 10.5, weight: .bold))
                } else {
                    Image(systemName: defaultIcon)
                        .font(.system(size: 10.5, weight: .bold))
                }
                Text(title)
                    .font(.system(size: CockpitTheme.textXs, weight: .semibold))
            }
            .padding(.horizontal, 10)
            .frame(minHeight: 30)
            .background(bgCol)
            .foregroundColor(fgCol)
            .clipShape(RoundedRectangle(cornerRadius: CockpitTheme.rSm, style: .continuous))
            .overlay(
                RoundedRectangle(cornerRadius: CockpitTheme.rSm, style: .continuous)
                    .stroke(strokeCol, lineWidth: 1)
            )
            .animation(reduceMotion ? nil : .easeOut(duration: 0.18), value: model.syncVisual)
        }
        .buttonStyle(.plain)
        .disabled(model.isScanning)
        .help(homeOnly ? "Quick Home Scan (~4s)" : "Deep 10-Tab Audit (~15s)")
        .accessibilityLabel(homeOnly ? "Run Quick Home Scan" : "Run Full Portal Audit")
    }

    private var statusBadge: some View {
        let hasLow = !model.lowAttendanceCourses().isEmpty
        let hasFee = model.hasFeeAlert
        let hasTyped = model.snapshot?.changeEvents != nil
        let evGroups = hasTyped ? model.activeChangeEvents() : (attention: [ChangeEventItem](), info: [ChangeEventItem](), minor: [ChangeEventItem]())
        let hasChanges = hasTyped ? !(evGroups.attention.isEmpty && evGroups.info.isEmpty) : !model.activeRecentChanges().isEmpty
        let isDanger = hasLow || hasFee
        let isWarn = !isDanger && (model.isSnapshotStale || (hasChanges && (!hasTyped || !evGroups.attention.isEmpty)))
        let label = hasFee ? "FEE ALERT" : (hasLow ? "ACTION" : (hasChanges ? "UPDATED" : (model.isSnapshotStale ? "STALE" : "ALL CLEAR")))
        let icon = isDanger ? "exclamationmark.triangle.fill" : (isWarn ? "clock.fill" : "checkmark.circle.fill")
        let bg = isDanger ? CockpitTheme.dangerBg : (isWarn ? CockpitTheme.warningBg : CockpitTheme.safeBg)
        let fg = isDanger ? CockpitTheme.dangerText : (isWarn ? CockpitTheme.warningText : CockpitTheme.safeText)
        let showClearGlow = model.badgeClearGlow && label == "ALL CLEAR" && !reduceMotion
        return HStack(spacing: 3) {
            Image(systemName: icon)
                .font(.system(size: 8.5, weight: .bold))
            Text(label)
                .font(.system(size: 9.5, weight: .heavy))
        }
        .padding(.horizontal, 7)
        .padding(.vertical, 3)
        .background(bg)
        .foregroundColor(fg)
        .clipShape(Capsule())
        .overlay(
            Capsule()
                .stroke(CockpitTheme.safe, lineWidth: 1.5)
                .scaleEffect(showClearGlow ? 1.12 : 0.96)
                .opacity(showClearGlow ? 0.72 : 0.0)
                .animation(reduceMotion ? nil : .easeOut(duration: 0.45), value: showClearGlow)
                .allowsHitTesting(false)
        )
    }

    private func tabIndex(_ tab: WidgetTab) -> Int {
        WidgetTab.allCases.firstIndex(of: tab) ?? 0
    }

    // MARK: Segmented Mini-Tabs
    private var segmentedTabBar: some View {
        HStack(spacing: 3) {
            ForEach(WidgetTab.allCases) { tab in
                let isSelected = model.selectedTab == tab
                Button(action: {
                    let wasSelected = model.selectedTab == tab
                    if !wasSelected {
                        model.tabDirection = tabIndex(tab) >= tabIndex(model.selectedTab) ? 1 : -1
                    }
                    let anim: Animation? = reduceMotion ? nil : .spring(response: 0.24, dampingFraction: 0.84)
                    withAnimation(anim) {
                        model.selectedTab = tab
                    }
                    if !wasSelected && !isStaticPreview {
                        model.triggerTabStaggerIfNeeded(reduceMotion: reduceMotion, forceTabSwitch: true)
                        if tab == .overview {
                            model.triggerOverviewEntranceIfNeeded(reduceMotion: reduceMotion, forceTabSwitch: true)
                        } else if tab == .marks {
                            model.triggerMarksEntranceIfNeeded(reduceMotion: reduceMotion, forceTabSwitch: true)
                        }
                    }
                }) {
                    HStack(spacing: 4) {
                        Image(systemName: tab.icon)
                            .font(.system(size: 10, weight: .semibold))
                        Text(tab.rawValue)
                            .font(.system(size: CockpitTheme.textXs, weight: isSelected ? .bold : .medium))
                            .lineLimit(1)
                        if tab == .fees && model.hasFeeAlert {
                            Circle()
                                .fill(CockpitTheme.danger)
                                .frame(width: 5, height: 5)
                        }
                    }
                    .frame(maxWidth: .infinity)
                    .frame(height: 30)
                    .background(
                        Group {
                            if isSelected {
                                RoundedRectangle(cornerRadius: CockpitTheme.rSm, style: .continuous)
                                    .fill(cardSurfaceBg)
                                    .overlay(
                                        RoundedRectangle(cornerRadius: CockpitTheme.rSm, style: .continuous)
                                            .stroke(CockpitTheme.borderStrong, lineWidth: 1)
                                    )
                                    .matchedGeometryEffect(id: "ActiveTabPill", in: tabPillNS)
                            }
                        }
                    )
                    .foregroundColor(isSelected ? CockpitTheme.textPrimary : CockpitTheme.textSecondary)
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityLabel("\(tab.rawValue) tab")
            }
        }
        .padding(3)
        .background(cardElevatedBg)
        .clipShape(RoundedRectangle(cornerRadius: CockpitTheme.rMd, style: .continuous))
        .overlay(
            RoundedRectangle(cornerRadius: CockpitTheme.rMd, style: .continuous)
                .stroke(CockpitTheme.borderSubtle, lineWidth: 1)
        )
    }

    // MARK: Overview Loading / Stale / Error Banners
    @ViewBuilder
    private var overviewStatusBanners: some View {
        if let errText = model.syncErrorMessage ?? (model.hasScanError ? (model.lastActionNote ?? "Portal sync failed") : nil) {
            HStack(spacing: CockpitTheme.sp2) {
                Image(systemName: "exclamationmark.triangle.fill")
                    .font(.system(size: 12, weight: .bold))
                    .foregroundColor(CockpitTheme.dangerText)
                VStack(alignment: .leading, spacing: 1) {
                    Text(errText)
                        .font(.system(size: CockpitTheme.textXs, weight: .bold))
                        .foregroundColor(CockpitTheme.dangerText)
                    Text("Cached data age: \(model.freshnessString())")
                        .font(.system(size: 10.5, weight: .medium))
                        .foregroundColor(CockpitTheme.textSecondary)
                }
                Spacer()
                Button("Retry") { model.triggerAudit(homeOnly: model.syncErrorHomeOnly) }
                    .font(.system(size: CockpitTheme.textXs, weight: .bold))
                    .padding(.horizontal, 10)
                    .frame(height: 26)
                    .background(cardSurfaceBg)
                    .foregroundColor(CockpitTheme.textPrimary)
                    .clipShape(RoundedRectangle(cornerRadius: 6, style: .continuous))
                    .buttonStyle(.plain)
            }
            .padding(CockpitTheme.sp3)
            .background(CockpitTheme.dangerBg)
            .clipShape(RoundedRectangle(cornerRadius: CockpitTheme.rMd, style: .continuous))
            .overlay(
                RoundedRectangle(cornerRadius: CockpitTheme.rMd, style: .continuous)
                    .stroke(CockpitTheme.danger.opacity(0.38), lineWidth: 1)
            )
        } else if model.isSnapshotStale {
            HStack(spacing: CockpitTheme.sp2) {
                Image(systemName: "clock.badge.exclamationmark")
                    .font(.system(size: 12, weight: .bold))
                    .foregroundColor(CockpitTheme.warningText)
                Text("Snapshot synced \(model.freshnessString()). Sync for live updates.")
                    .font(.system(size: CockpitTheme.textXs, weight: .medium))
                    .foregroundColor(CockpitTheme.textPrimary)
                    .fixedSize(horizontal: false, vertical: true)
                Spacer()
                Button("Sync") { model.triggerAudit(homeOnly: true) }
                    .font(.system(size: CockpitTheme.textXs, weight: .bold))
                    .padding(.horizontal, 10)
                    .frame(height: 26)
                    .background(cardSurfaceBg)
                    .foregroundColor(CockpitTheme.textPrimary)
                    .clipShape(RoundedRectangle(cornerRadius: 6, style: .continuous))
                    .buttonStyle(.plain)
            }
            .padding(CockpitTheme.sp3)
            .background(CockpitTheme.warningBg)
            .clipShape(RoundedRectangle(cornerRadius: CockpitTheme.rMd, style: .continuous))
            .overlay(
                RoundedRectangle(cornerRadius: CockpitTheme.rMd, style: .continuous)
                    .stroke(CockpitTheme.warning.opacity(0.35), lineWidth: 1)
            )
        }
    }

    private var emptySnapshotCard: some View {
        VStack(spacing: CockpitTheme.sp2) {
            Image(systemName: "tray.and.arrow.down")
                .font(.system(size: 22))
                .foregroundColor(CockpitTheme.textSecondary)
            Text("No portal snapshot available yet")
                .font(.system(size: CockpitTheme.textBase, weight: .semibold))
                .foregroundColor(CockpitTheme.textPrimary)
            Text("Run Full Audit to pull attendance, marks, timetable and exam targets from Amizone.")
                .font(.system(size: CockpitTheme.textXs))
                .foregroundColor(CockpitTheme.textSecondary)
                .multilineTextAlignment(.center)
            Button(action: { model.triggerAudit(homeOnly: false) }) {
                Label("Run Full Audit", systemImage: "arrow.clockwise")
                    .font(.system(size: CockpitTheme.textSm, weight: .semibold))
                    .padding(.horizontal, 14)
                    .frame(height: 32)
                    .background(CockpitTheme.infoBg)
                    .foregroundColor(CockpitTheme.infoText)
                    .clipShape(RoundedRectangle(cornerRadius: CockpitTheme.rSm, style: .continuous))
            }
            .buttonStyle(.plain)
        }
        .frame(maxWidth: .infinity)
        .padding(CockpitTheme.sp4)
        .background(cardSurfaceBg)
        .clipShape(RoundedRectangle(cornerRadius: CockpitTheme.rLg, style: .continuous))
        .overlay(
            RoundedRectangle(cornerRadius: CockpitTheme.rLg, style: .continuous)
                .stroke(CockpitTheme.borderSubtle, lineWidth: 1)
        )
    }

    // MARK: Next Exam Hero Card (+ Next Class Strip driven by ScheduleClock)
    @ViewBuilder
    private var heroExamAndScheduleSection: some View {
        let nx = model.nextExamInfo()
        let clockState = model.scheduleClockState(referenceDate: model.now)
        let aliases = model.snapshot?.courseAliases ?? [:]

        VStack(alignment: .leading, spacing: CockpitTheme.sp2) {
            if let examInfo = nx {
                examHeroCard(examInfo)
                switch clockState {
                case .inProgress(let inst, let endsIn, _):
                    let pName = inst.slot.displayTitle(aliases: aliases)
                    let pTime = inst.slot.timeRangeDisplay ?? ""
                    let pRoom = inst.slot.room.map { " (\($0))" } ?? ""
                    let cd = model.formatCompactPeriodTicker(endsIn, isInProgress: true)
                    compactPeriodStrip(icon: "dot.radiowaves.left.and.right", label: "NOW: \(pName) • \(pTime)\(pRoom)", countdown: cd, isInProgress: true)
                case .upcoming(let inst, let startsIn, let dayOffset):
                    let pName = inst.slot.displayTitle(aliases: aliases)
                    let whenStr = ScheduleClock.weekdayLabel(for: inst.dayDate, dayOffset: dayOffset, startTime: inst.slot.start)
                    let pRoom = inst.slot.room.map { " (\($0))" } ?? ""
                    let cd = model.formatCompactPeriodTicker(startsIn, isInProgress: false)
                    compactPeriodStrip(icon: "clock.fill", label: "NEXT (\(whenStr)): \(pName)\(pRoom)", countdown: cd, isInProgress: false)
                case .none:
                    EmptyView()
                }
            } else {
                Group {
                    switch clockState {
                    case .inProgress(let inst, let endsIn, let progress):
                        periodHeroCard(
                            inst: inst,
                            isInProgress: true,
                            remaining: endsIn,
                            progress: progress,
                            dayOffset: 0,
                            aliases: aliases
                        )
                    case .upcoming(let inst, let startsIn, let dayOffset):
                        periodHeroCard(
                            inst: inst,
                            isInProgress: false,
                            remaining: startsIn,
                            progress: 0.0,
                            dayOffset: dayOffset,
                            aliases: aliases
                        )
                    case .none(let reason):
                        HStack(spacing: CockpitTheme.sp3) {
                            Image(systemName: reason.lowercased().contains("stale") ? "clock.badge.exclamationmark" : "checkmark.seal.fill")
                                .font(.system(size: 18))
                                .foregroundColor(reason.lowercased().contains("stale") ? CockpitTheme.warningText : CockpitTheme.safeText)
                            VStack(alignment: .leading, spacing: 2) {
                                Text("All Clear Ahead")
                                    .font(.system(size: CockpitTheme.textBase, weight: .bold))
                                    .foregroundColor(CockpitTheme.textPrimary)
                                Text(reason)
                                    .font(.system(size: CockpitTheme.textXs, weight: .medium))
                                    .foregroundColor(CockpitTheme.textSecondary)
                                    .fixedSize(horizontal: false, vertical: true)
                            }
                            Spacer()
                        }
                        .padding(CockpitTheme.sp3)
                        .background(cardSurfaceBg)
                        .clipShape(RoundedRectangle(cornerRadius: CockpitTheme.rLg, style: .continuous))
                        .overlay(
                            RoundedRectangle(cornerRadius: CockpitTheme.rLg, style: .continuous)
                                .stroke(CockpitTheme.borderSubtle, lineWidth: 1)
                        )
                    }
                }
                .id(clockState.selectionID)
                .transition(.opacity)
                .animation(reduceMotion || isStaticPreview ? nil : .easeInOut(duration: 0.25), value: clockState.selectionID)
            }
        }
    }

    private func compactPeriodStrip(icon: String, label: String, countdown: String, isInProgress: Bool) -> some View {
        HStack(spacing: 6) {
            Image(systemName: icon)
                .font(.system(size: 11))
                .foregroundColor(isInProgress ? CockpitTheme.safeText : CockpitTheme.infoText)
            Text(label)
                .font(.system(size: CockpitTheme.textXs, weight: .medium))
                .foregroundColor(CockpitTheme.textPrimary)
                .lineLimit(1)
            Spacer(minLength: 4)
            Text(countdown)
                .font(.system(size: 10.5, weight: .bold).monospacedDigit())
                .padding(.horizontal, 7)
                .padding(.vertical, 2)
                .background(isInProgress ? CockpitTheme.safeBg : CockpitTheme.infoBg)
                .foregroundColor(isInProgress ? CockpitTheme.safeText : CockpitTheme.infoText)
                .clipShape(Capsule())
        }
        .padding(.horizontal, CockpitTheme.sp3)
        .padding(.vertical, CockpitTheme.sp2)
        .background(cardSurfaceBg)
        .clipShape(RoundedRectangle(cornerRadius: CockpitTheme.rMd, style: .continuous))
        .overlay(
            RoundedRectangle(cornerRadius: CockpitTheme.rMd, style: .continuous)
                .stroke(CockpitTheme.borderSubtle, lineWidth: 1)
        )
    }

    private func examHeroCard(_ nx: (exam: ExamItem, days: Int)) -> some View {
        let isUrgent = nx.days <= 1 || model.demoUrgentPulse
        let isSoon = nx.days > 1 && nx.days <= 7
        let accentBg = isUrgent ? CockpitTheme.dangerBg : (isSoon ? CockpitTheme.warningBg : CockpitTheme.infoBg)
        let accentFg = isUrgent ? CockpitTheme.dangerText : (isSoon ? CockpitTheme.warningText : CockpitTheme.infoText)
        let borderCol = isUrgent ? CockpitTheme.danger.opacity(0.42) : (isSoon ? CockpitTheme.warning.opacity(0.38) : CockpitTheme.info.opacity(0.30))
        let urgencyText = nx.days == 0 ? "EXAM TODAY" : (nx.days == 1 ? "EXAM TOMORROW" : "NEXT EXAM IN \(nx.days) DAYS")
        let targets = model.gradeTargets(forCourseCode: nx.exam.code)

        return VStack(alignment: .leading, spacing: CockpitTheme.sp2) {
            HStack(spacing: 6) {
                HStack(spacing: 5) {
                    Image(systemName: isUrgent ? "exclamationmark.triangle.fill" : "calendar.badge.clock")
                        .font(.system(size: 10.5, weight: .bold))
                    Text(urgencyText)
                        .font(.system(size: 10, weight: .heavy))
                        .tracking(0.3)
                }
                .padding(.horizontal, 8)
                .padding(.vertical, 3)
                .background(accentBg)
                .foregroundColor(accentFg)
                .clipShape(Capsule())

                Spacer()

                if let mode = nx.exam.mode {
                    Text(mode.uppercased())
                        .font(.system(size: 9.5, weight: .bold))
                        .padding(.horizontal, 7)
                        .padding(.vertical, 3)
                        .background(CockpitTheme.pendingBg)
                        .foregroundColor(CockpitTheme.textSecondary)
                        .clipShape(Capsule())
                }
            }

            if let ticker = model.liveCountdownText(for: nx.exam, compact: false) {
                AnimatedCountdownText(text: ticker, reduceMotion: reduceMotion || isStaticPreview)
                    .font(.system(size: CockpitTheme.textHero, weight: .bold).monospacedDigit())
                    .foregroundColor(CockpitTheme.textPrimary)
            }

            Text("\(nx.exam.code) — \(nx.exam.title)")
                .font(.system(size: CockpitTheme.textBase, weight: .semibold))
                .foregroundColor(CockpitTheme.textPrimary)
                .fixedSize(horizontal: false, vertical: true)

            HStack(spacing: CockpitTheme.sp3) {
                HStack(spacing: 4) {
                    Image(systemName: "calendar")
                        .font(.system(size: 10.5))
                    Text("\(nx.exam.date)\(nx.exam.time.map { " • \($0)" } ?? "")")
                        .font(.system(size: CockpitTheme.textXs, weight: .medium).monospacedDigit())
                }
                .foregroundColor(CockpitTheme.textSecondary)

                if let seating = nx.exam.seating, !seating.isEmpty {
                    HStack(spacing: 4) {
                        Image(systemName: "mappin.and.ellipse")
                            .font(.system(size: 10.5))
                        Text(seating.replacingOccurrences(of: "Location :- ", with: "").replacingOccurrences(of: "Campus Entry :- ", with: ""))
                            .font(.system(size: CockpitTheme.textXs, weight: .medium))
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    .foregroundColor(CockpitTheme.textSecondary)
                }
            }

            if let tgt = targets {
                Divider()
                    .background(CockpitTheme.borderSubtle)
                    .padding(.vertical, 2)

                VStack(alignment: .leading, spacing: 6) {
                    HStack {
                        Text("What you need in final theory")
                            .font(.system(size: CockpitTheme.textXs, weight: .semibold))
                            .foregroundColor(CockpitTheme.textSecondary)
                        Spacer()
                        Text("Internal \(tgt.scoreStr) (\(tgt.pctStr))")
                            .font(.system(size: CockpitTheme.textXs, weight: .bold).monospacedDigit())
                            .foregroundColor(CockpitTheme.textSecondary)
                    }

                    HStack(spacing: 6) {
                        ForEach(tgt.chips) { chip in
                            HStack(spacing: 4) {
                                if chip.isSecured {
                                    Image(systemName: "checkmark.circle.fill")
                                        .font(.system(size: 10))
                                }
                                Text("\(chip.grade) \(chip.text)")
                                    .font(.system(size: CockpitTheme.textXs, weight: .bold).monospacedDigit())
                            }
                            .padding(.horizontal, 8)
                            .padding(.vertical, 4)
                            .background(chip.isSecured ? CockpitTheme.safeBg : (chip.isNearest ? CockpitTheme.infoBg : cardElevatedBg))
                            .foregroundColor(chip.isSecured ? CockpitTheme.safeText : (chip.isNearest ? CockpitTheme.infoText : CockpitTheme.textSecondary))
                            .clipShape(RoundedRectangle(cornerRadius: CockpitTheme.rSm, style: .continuous))
                            .overlay(
                                RoundedRectangle(cornerRadius: CockpitTheme.rSm, style: .continuous)
                                    .stroke(chip.isNearest ? CockpitTheme.info.opacity(0.40) : CockpitTheme.borderSubtle, lineWidth: 1)
                            )
                        }
                        Spacer(minLength: 0)
                    }
                }
            }
        }
        .padding(CockpitTheme.sp3)
        .background(
            RoundedRectangle(cornerRadius: CockpitTheme.rLg, style: .continuous)
                .fill(cardSurfaceBg)
                .overlay(
                    RoundedRectangle(cornerRadius: CockpitTheme.rLg, style: .continuous)
                        .fill(accentBg.opacity(0.45))
                )
        )
        .overlay(
            ZStack {
                RoundedRectangle(cornerRadius: CockpitTheme.rLg, style: .continuous)
                    .stroke(borderCol, lineWidth: 1)
                if isUrgent && !reduceMotion && !isStaticPreview {
                    RoundedRectangle(cornerRadius: CockpitTheme.rLg, style: .continuous)
                        .stroke(CockpitTheme.danger, lineWidth: 1.5)
                        .opacity(model.urgentGlowPhase ? 0.78 : 0.24)
                        .scaleEffect(model.urgentGlowPhase ? 1.008 : 0.994)
                        .allowsHitTesting(false)
                }
            }
        )
        .modifier(CardHoverLiftModifier(id: "exam-hero", model: model, isStaticPreview: isStaticPreview, reduceMotion: reduceMotion))
    }

    private func periodHeroCard(
        inst: ScheduledClassInstance,
        isInProgress: Bool,
        remaining: TimeInterval,
        progress: Double,
        dayOffset: Int,
        aliases: [String: String]
    ) -> some View {
        let badgeBg = isInProgress ? CockpitTheme.safeBg : CockpitTheme.infoBg
        let badgeFg = isInProgress ? CockpitTheme.safeText : CockpitTheme.infoText
        let borderCol = isInProgress ? CockpitTheme.safe.opacity(0.42) : CockpitTheme.info.opacity(0.30)
        let badgeText: String = {
            if isInProgress {
                return "NOW • \(inst.slot.timeRangeDisplay ?? "LIVE")"
            }
            let whenStr = ScheduleClock.weekdayLabel(for: inst.dayDate, dayOffset: dayOffset, startTime: inst.slot.start)
            return "NEXT • \(whenStr)"
        }()
        let liveTicker = model.formatLivePeriodTicker(remaining, isInProgress: isInProgress)
        let titleText = inst.slot.displayTitle(aliases: aliases)
        // Minute-granularity VoiceOver string so accessibility label never churns every second
        let minsRounded = max(1, Int(remaining.rounded(.up)) / 60)
        let voTime = minsRounded >= 60 ? "\(minsRounded / 60) hours \(minsRounded % 60) minutes" : "\(minsRounded) minutes"
        let voAction = isInProgress ? "ends in \(voTime)" : "starts in \(voTime)"
        let voLabel = "\(isInProgress ? "Current class" : "Next class"), \(titleText), \(voAction)"

        return VStack(alignment: .leading, spacing: CockpitTheme.sp2) {
            HStack {
                HStack(spacing: 5) {
                    Image(systemName: isInProgress ? "dot.radiowaves.left.and.right" : "clock.fill")
                        .font(.system(size: 10.5, weight: .bold))
                    Text(badgeText)
                        .font(.system(size: 10, weight: .heavy))
                }
                .padding(.horizontal, 8)
                .padding(.vertical, 3)
                .background(badgeBg)
                .foregroundColor(badgeFg)
                .clipShape(Capsule())

                Spacer()
                if let room = inst.slot.room, !room.isEmpty {
                    Text(room.uppercased())
                        .font(.system(size: 9.5, weight: .bold))
                        .padding(.horizontal, 7)
                        .padding(.vertical, 3)
                        .background(cardElevatedBg)
                        .foregroundColor(CockpitTheme.textSecondary)
                        .clipShape(Capsule())
                }
            }

            Text(liveTicker)
                .font(.system(size: CockpitTheme.textHero, weight: .bold).monospacedDigit())
                .foregroundColor(CockpitTheme.textPrimary)

            Text(titleText)
                .font(.system(size: CockpitTheme.textBase, weight: .semibold))
                .foregroundColor(CockpitTheme.textPrimary)
                .fixedSize(horizontal: false, vertical: true)

            if let faculty = inst.slot.facultyName, !faculty.isEmpty {
                HStack(spacing: 5) {
                    Image(systemName: "person.fill")
                        .font(.system(size: 10))
                    Text(faculty)
                        .font(.system(size: CockpitTheme.textXs, weight: .medium))
                        .lineLimit(1)
                }
                .foregroundColor(CockpitTheme.textSecondary)
            }

            // Progress bar shown ONLY for a class actively in progress (NOW)
            if isInProgress {
                let frac = min(1.0, max(0.08, progress))
                RoundedRectangle(cornerRadius: 2, style: .continuous)
                    .fill(CockpitTheme.borderStrong)
                    .frame(height: 4)
                    .overlay(
                        RoundedRectangle(cornerRadius: 2, style: .continuous)
                            .fill(CockpitTheme.safe)
                            .scaleEffect(x: CGFloat(frac), y: 1.0, anchor: .leading)
                            .animation(reduceMotion || isStaticPreview ? nil : .easeOut(duration: 0.30), value: frac)
                    )
                    .padding(.top, 2)
            }
        }
        .padding(CockpitTheme.sp3)
        .background(cardSurfaceBg)
        .clipShape(RoundedRectangle(cornerRadius: CockpitTheme.rLg, style: .continuous))
        .overlay(
            RoundedRectangle(cornerRadius: CockpitTheme.rLg, style: .continuous)
                .stroke(borderCol, lineWidth: 1)
        )
        .accessibilityElement(children: .combine)
        .accessibilityLabel(voLabel)
    }

    // MARK: Attendance & Safe Skips Card (Sorted Lowest Margin First + Collapsible Exempt)
    private var attendanceSection: some View {
        let active = model.activeCoursesByMargin()
        let exempt = model.exemptCourses()
        let okCount = active.filter { $0.percentage >= model.thresholdPct }.count

        return VStack(alignment: .leading, spacing: CockpitTheme.sp2) {
            HStack(spacing: 6) {
                Text("ATTENDANCE • LOWEST MARGIN FIRST")
                    .font(.system(size: 10.5, weight: .bold))
                    .tracking(0.5)
                    .foregroundColor(CockpitTheme.textMuted)
                Spacer()
                if model.isSimulating {
                    Button(action: {
                        let anim: Animation? = reduceMotion ? nil : .spring(response: 0.25, dampingFraction: 0.82)
                        withAnimation(anim) {
                            model.resetSimulations()
                        }
                    }) {
                        HStack(spacing: 3) {
                            Image(systemName: "arrow.uturn.backward")
                                .font(.system(size: 9.5, weight: .bold))
                            Text("Reset")
                                .font(.system(size: CockpitTheme.textXs, weight: .bold))
                        }
                        .padding(.horizontal, 8)
                        .padding(.vertical, 3)
                        .background(CockpitTheme.warningBg)
                        .foregroundColor(CockpitTheme.warningText)
                        .clipShape(Capsule())
                    }
                    .buttonStyle(.plain)
                } else {
                    Text("\(okCount)/\(active.count) ≥ \(Int(model.thresholdPct))%")
                        .font(.system(size: CockpitTheme.textXs, weight: .semibold).monospacedDigit())
                        .foregroundColor(CockpitTheme.textSecondary)
                }
            }

            if active.isEmpty {
                Text("No active attendance courses recorded.")
                    .font(.system(size: CockpitTheme.textSm))
                    .foregroundColor(CockpitTheme.textSecondary)
                    .padding(.vertical, CockpitTheme.sp2)
            } else {
                VStack(spacing: 6) {
                    ForEach(Array(active.enumerated()), id: \.element.id) { idx, course in
                        courseRow(course)
                            .modifier(StaggerCardModifier(index: idx + 1, isPre: model.isTabStaggerPre, isStaticPreview: isStaticPreview, reduceMotion: reduceMotion))
                    }
                }
            }

            if !exempt.isEmpty {
                let exemptText = exempt.map { c -> String in
                    let al = model.alias(for: c.courseCode, fallbackName: c.courseName)
                    if let im = c.internalMarks, let ix = c.internalMax, ix > 0 {
                        return "\(al) (\(formatNum(im))/\(formatNum(ix)) int)"
                    }
                    return "\(al) (0/0)"
                }.joined(separator: " • ")

                VStack(alignment: .leading, spacing: 4) {
                    Button(action: {
                        let anim: Animation? = reduceMotion ? nil : .spring(response: 0.28, dampingFraction: 0.86)
                        withAnimation(anim) {
                            model.showExemptCourses.toggle()
                        }
                    }) {
                        HStack(spacing: 5) {
                            Image(systemName: "info.circle")
                                .font(.system(size: 10.5))
                            Text("Exempt subjects (\(exempt.count))")
                                .font(.system(size: CockpitTheme.textXs, weight: .semibold))
                            Spacer()
                            Image(systemName: "chevron.down")
                                .font(.system(size: 10, weight: .semibold))
                                .rotationEffect(.degrees(model.showExemptCourses ? 180 : 0))
                        }
                        .foregroundColor(CockpitTheme.textSecondary)
                        .padding(.vertical, 4)
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)

                    if model.showExemptCourses {
                        Text(exemptText)
                            .font(.system(size: CockpitTheme.textXs))
                            .foregroundColor(CockpitTheme.textMuted)
                            .fixedSize(horizontal: false, vertical: true)
                            .transition(reduceMotion ? .opacity : .opacity.combined(with: .move(edge: .top)))
                    }
                }
                .clipped()
                .padding(.top, 4)
                .overlay(
                    Rectangle().fill(CockpitTheme.borderSubtle).frame(height: 1),
                    alignment: .top
                )
            }
        }
        .padding(CockpitTheme.sp3)
        .background(cardSurfaceBg)
        .clipShape(RoundedRectangle(cornerRadius: CockpitTheme.rLg, style: .continuous))
        .overlay(
            RoundedRectangle(cornerRadius: CockpitTheme.rLg, style: .continuous)
                .stroke(CockpitTheme.borderSubtle, lineWidth: 1)
        )
    }

    private func courseRow(_ course: CourseItem) -> some View {
        let alias = model.alias(for: course.courseCode, fallbackName: course.courseName)
        let eff = model.effectiveStats(for: course)
        let pct = eff.percentage
        let skipsLabel = model.safeSkipsLabel(attended: eff.attended, total: eff.total)
        let isDanger = pct < model.thresholdPct
        let isWarn = !isDanger && pct < model.greenThresholdPct

        let ringColor: Color = isDanger ? CockpitTheme.danger : (isWarn ? CockpitTheme.warning : CockpitTheme.safe)
        let pillBg: Color = isDanger ? CockpitTheme.dangerBg : (isWarn ? CockpitTheme.warningBg : CockpitTheme.safeBg)
        let pillFg: Color = isDanger ? CockpitTheme.dangerText : (isWarn ? CockpitTheme.warningText : CockpitTheme.safeText)
        let borderCol: Color = isDanger ? CockpitTheme.danger.opacity(0.38) : (isWarn ? CockpitTheme.warning.opacity(0.32) : CockpitTheme.borderSubtle)

        let simLabel: String = {
            if eff.offset < 0 { return "Miss \(-eff.offset)" }
            if eff.offset > 0 { return "+\(eff.offset) Att" }
            return "What-If"
        }()

        return HStack(spacing: CockpitTheme.sp3) {
            ZStack {
                let reveal = isStaticPreview ? 1.0 : model.overviewReveal
                Circle()
                    .stroke(CockpitTheme.borderStrong, style: StrokeStyle(lineWidth: 4.5, lineCap: .butt))
                Circle()
                    .trim(from: 0.0, to: CGFloat(min(1.0, max(0.0, (pct * reveal) / 100.0))))
                    .stroke(ringColor, style: StrokeStyle(lineWidth: 4.5, lineCap: .round))
                    .rotationEffect(.degrees(-90))
                    .animation(reduceMotion ? nil : .easeOut(duration: 0.22), value: pct)
                AnimatedNumberText(value: pct * reveal, decimals: 2, suffix: "%")
                    .font(.system(size: 9.2, weight: .bold))
                    .foregroundColor(CockpitTheme.textPrimary)
                    .minimumScaleFactor(0.72)
                    .lineLimit(1)
                    .padding(.horizontal, 4)
            }
            .frame(width: 50, height: 50)
            .accessibilityLabel("\(alias) \(String(format: "%.2f", pct)) percent")

            VStack(alignment: .leading, spacing: 2) {
                HStack(alignment: .top, spacing: 5) {
                    Text(alias)
                        .font(.system(size: CockpitTheme.textBase, weight: .semibold))
                        .foregroundColor(CockpitTheme.textPrimary)
                        .lineLimit(nil)
                        .fixedSize(horizontal: false, vertical: true)
                    if eff.offset != 0 {
                        Text("SIM")
                            .font(.system(size: 9, weight: .heavy))
                            .padding(.horizontal, 5)
                            .padding(.vertical, 1)
                            .background(CockpitTheme.warningBg)
                            .foregroundColor(CockpitTheme.warningText)
                            .clipShape(Capsule())
                            .transition(.scale(scale: 0.85).combined(with: .opacity))
                    }
                }
                Text("\(course.courseCode) • \(eff.attended)/\(eff.total)")
                    .font(.system(size: CockpitTheme.textXs, weight: .medium).monospacedDigit())
                    .modifier(NumericTextModifier())
                    .foregroundColor(eff.offset != 0 ? CockpitTheme.warningText : CockpitTheme.textSecondary)
                    .lineLimit(1)
            }
            .frame(maxWidth: .infinity, alignment: .leading)

            VStack(alignment: .trailing, spacing: 5) {
                HStack(spacing: 4) {
                    Image(systemName: (isDanger || isWarn) ? "exclamationmark.triangle.fill" : "checkmark.circle.fill")
                        .font(.system(size: 9.5))
                    Text(skipsLabel)
                        .font(.system(size: 10.5, weight: .bold).monospacedDigit())
                        .modifier(NumericTextModifier())
                }
                .padding(.horizontal, 8)
                .frame(height: 22)
                .background(pillBg)
                .foregroundColor(pillFg)
                .clipShape(Capsule())
                .animation(reduceMotion ? nil : .easeInOut(duration: 0.22), value: pillBg)

                HStack(spacing: 0) {
                    Button(action: {
                        let anim: Animation? = reduceMotion ? nil : .spring(response: 0.25, dampingFraction: 0.82)
                        withAnimation(anim) {
                            model.adjustSim(for: course.courseCode, delta: -1)
                        }
                    }) {
                        Image(systemName: "minus")
                            .font(.system(size: 10.5, weight: .bold))
                            .frame(width: 30, height: 26)
                            .foregroundColor(CockpitTheme.dangerText)
                            .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .help("Simulate missing 1 class")
                    .accessibilityLabel("Simulate missing 1 class in \(alias)")

                    Text(simLabel)
                        .font(.system(size: 10, weight: .bold).monospacedDigit())
                        .modifier(NumericTextModifier())
                        .frame(width: 46, height: 26)
                        .foregroundColor(eff.offset == 0 ? CockpitTheme.textSecondary : (eff.offset < 0 ? CockpitTheme.warningText : CockpitTheme.safeText))

                    Button(action: {
                        let anim: Animation? = reduceMotion ? nil : .spring(response: 0.25, dampingFraction: 0.82)
                        withAnimation(anim) {
                            model.adjustSim(for: course.courseCode, delta: +1)
                        }
                    }) {
                        Image(systemName: "plus")
                            .font(.system(size: 10.5, weight: .bold))
                            .frame(width: 30, height: 26)
                            .foregroundColor(CockpitTheme.safeText)
                            .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .help("Simulate attending 1 class")
                    .accessibilityLabel("Simulate attending 1 class in \(alias)")
                }
                .background(cardSurfaceBg)
                .clipShape(RoundedRectangle(cornerRadius: CockpitTheme.rSm, style: .continuous))
                .overlay(
                    RoundedRectangle(cornerRadius: CockpitTheme.rSm, style: .continuous)
                        .stroke(eff.offset != 0 ? CockpitTheme.warning.opacity(0.45) : CockpitTheme.borderStrong, lineWidth: 1)
                )
            }
            .frame(width: 108, alignment: .trailing)
        }
        .padding(.horizontal, 10)
        .padding(.vertical, 8)
        .background(cardElevatedBg)
        .clipShape(RoundedRectangle(cornerRadius: CockpitTheme.rMd, style: .continuous))
        .overlay(
            RoundedRectangle(cornerRadius: CockpitTheme.rMd, style: .continuous)
                .stroke(borderCol, lineWidth: 1)
        )
        .animation(reduceMotion ? nil : .easeInOut(duration: 0.22), value: borderCol)
        .modifier(CardHoverLiftModifier(id: "course-\(course.courseCode)", model: model, isStaticPreview: isStaticPreview, reduceMotion: reduceMotion))
    }

    // MARK: Upcoming Exams Secondary Pill
    @ViewBuilder
    private var upcomingExamsFooterSection: some View {
        let upcoming = model.upcomingExams()
        if upcoming.count > 1 {
            let second = upcoming[1]
            let al = model.alias(for: second.exam.code, fallbackName: second.exam.title)
            HStack(spacing: 6) {
                Image(systemName: "doc.text")
                    .font(.system(size: 10.5))
                    .foregroundColor(CockpitTheme.infoText)
                Text("Up next: \(al) • \(second.exam.date) (in \(second.days)d)")
                    .font(.system(size: CockpitTheme.textXs, weight: .medium))
                    .foregroundColor(CockpitTheme.textSecondary)
                    .lineLimit(1)
                Spacer(minLength: 0)
            }
            .padding(.horizontal, CockpitTheme.sp3)
            .frame(maxWidth: .infinity, minHeight: 30, maxHeight: 30)
            .background(cardSurfaceBg)
            .clipShape(RoundedRectangle(cornerRadius: CockpitTheme.rSm, style: .continuous))
            .overlay(
                RoundedRectangle(cornerRadius: CockpitTheme.rSm, style: .continuous)
                    .stroke(CockpitTheme.borderSubtle, lineWidth: 1)
            )
        }
    }

    private static let scheduleDateFmt: DateFormatter = {
        let f = DateFormatter()
        f.dateFormat = "EEEE, d MMM yyyy"
        return f
    }()

    private static let shortDayHeaderFmt: DateFormatter = {
        let f = DateFormatter()
        f.dateFormat = "E d MMM"
        return f
    }()

    private static let detectedClockFmt: DateFormatter = {
        let f = DateFormatter()
        f.dateFormat = "h:mm a"
        return f
    }()

    // MARK: Timetable Mini-Tab (Single ScrollView, Sticky Headers, Unified Clock, Done Dimming & Jump-to-Now)
    private var timetableTabSection: some View {
        let cal = Calendar.current
        let todayHeaderDate = Self.shortDayHeaderFmt.string(from: model.now)
        let tomorrowDate = cal.date(byAdding: .day, value: 1, to: model.now) ?? model.now
        let tomorrowHeaderDate = Self.shortDayHeaderFmt.string(from: tomorrowDate)

        let todayInstances = model.todayScheduleInstances(referenceDate: model.now)
        let tomorrowInstances = model.tomorrowScheduleInstances(referenceDate: model.now)
        let todayClasses = todayInstances.map { $0.slot }
        let tomorrowClasses = tomorrowInstances.map { $0.slot }

        let allExams = model.snapshot?.exams ?? []
        let todayExams = allExams.filter {
            $0.liveDaysUntil(referenceDate: model.now) == 0 && !$0.isCompleted(referenceDate: model.now)
        }
        let tomorrowExams = allExams.filter { $0.liveDaysUntil(referenceDate: model.now) == 1 }
        let monthTitle = Self.monthYearFmt.string(from: model.now)
        let currentHolidays = (model.snapshot?.holidays ?? []).filter { $0.isCurrentMonth ?? true }

        let useDemoEmptyFallback = todayClasses.isEmpty && todayExams.isEmpty && model.demoNowMarker && !model.demoManyClasses
        let displayTodayInstances: [ScheduledClassInstance] = useDemoEmptyFallback ? [
            ScheduleClock.buildInstance(
                slot: GroupedClassSlot(start: "11:00", end: "11:55", courseCode: "DEMO101", title: "Object Oriented Programming (Demo)", facultyName: "Demo Faculty", group: "DEMO-GRP-A", room: "DEMO"),
                dayKey: "today", indexInDay: 0, dayDate: cal.startOfDay(for: model.now), calendar: cal
            ),
            ScheduleClock.buildInstance(
                slot: GroupedClassSlot(start: "12:00", end: "12:55", courseCode: "DEMO102", title: "Next Scheduled Slot (Preview)", facultyName: "Preview Instructor", room: "I1 - 302"),
                dayKey: "today", indexInDay: 1, dayDate: cal.startOfDay(for: model.now), calendar: cal
            ),
        ] : todayInstances

        let clockState = model.scheduleClockState(referenceDate: model.now)
        let activeMarker: (scrollID: String, isNow: Bool, label: String, progress: Double)? = {
            if useDemoEmptyFallback, let first = displayTodayInstances.first {
                return (first.scrollID, true, "ends in 32 m", 0.58)
            }
            switch clockState {
            case .inProgress(let inst, let endsIn, let progress):
                return (inst.scrollID, true, "ends in \(formatDurationShort(endsIn))", progress)
            case .upcoming(let inst, let startsIn, _):
                return (inst.scrollID, false, "in \(formatDurationShort(startsIn))", 0.0)
            case .none:
                return nil
            }
        }()

        // Cap total popover height at min(80% screen visible height, 720pt)
        let screenVisibleH = NSScreen.main?.visibleFrame.height ?? 900
        let popoverCap = min(screenVisibleH * 0.80, 720.0)
        let maxScrollH = max(160.0, popoverCap - model.ttChromeHeight)

        // Static preview fallback height when ImageRenderer does not run a second PreferenceKey pass
        let staticEstimatedH: CGFloat = {
            if model.demoManyClasses { return maxScrollH + 200 }
            var h: CGFloat = 46 // today sticky header
            if displayTodayInstances.isEmpty && todayExams.isEmpty {
                h += currentHolidays.isEmpty ? 92 : 68
            } else {
                h += CGFloat(displayTodayInstances.count) * 84 + CGFloat(max(0, displayTodayInstances.count - 1)) * 8 + 20
                if !todayExams.isEmpty { h += CGFloat(todayExams.count) * 44 }
            }
            h += 12 + (model.isTomorrowExpanded ? (44 + CGFloat(max(1, tomorrowClasses.count)) * 84) : 44)
            h += currentHolidays.isEmpty ? 28 : (48 + CGFloat(currentHolidays.count) * 28)
            return h
        }()
        let effectiveContentH = model.ttContentHeight > 0 ? model.ttContentHeight : staticEstimatedH
        let resolvedScrollH = min(effectiveContentH, maxScrollH)
        let isOverflowing = effectiveContentH > maxScrollH + 2

        let isMiddleDemo = isStaticPreview && model.demoScrollMode == "middle"
        let showTopFade = isMiddleDemo || model.ttClipTop
        let showBottomFade = isMiddleDemo || (model.ttClipBottom && isOverflowing)
        let targetVisibleInCollapsedTomorrow = activeMarker.map { $0.scrollID.hasPrefix("class-tomorrow-") && !model.isTomorrowExpanded } ?? false
        let showJumpToNow = isOverflowing && activeMarker != nil && !targetVisibleInCollapsedTomorrow && (isMiddleDemo || model.ttActiveOffscreen)

        let todayBadge: String = {
            if useDemoEmptyFallback { return "TODAY · \(todayHeaderDate) · DEMO" }
            return "TODAY · \(todayHeaderDate)"
        }()

        let scrollBody = LazyVStack(alignment: .leading, spacing: CockpitTheme.sp3, pinnedViews: [.sectionHeaders]) {
            Section(header: stickyTodayHeader(
                badge: todayBadge,
                classCount: displayTodayInstances.count,
                isExamDay: !todayExams.isEmpty,
                isEmptyClear: displayTodayInstances.isEmpty && todayExams.isEmpty
            )) {
                if displayTodayInstances.isEmpty && todayExams.isEmpty {
                    VStack(alignment: .leading, spacing: CockpitTheme.sp2) {
                        Text("Your lecture timetable is clear today.")
                            .font(.system(size: CockpitTheme.textBase, weight: .semibold))
                            .foregroundColor(CockpitTheme.textPrimary)
                        if currentHolidays.isEmpty {
                            Text("Campus calendar: no holidays listed for \(monthTitle).")
                                .font(.system(size: 10.5))
                                .foregroundColor(CockpitTheme.textMuted)
                        }
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(CockpitTheme.sp3)
                    .background(cardSurfaceBg)
                    .clipShape(RoundedRectangle(cornerRadius: CockpitTheme.rLg, style: .continuous))
                    .overlay(
                        RoundedRectangle(cornerRadius: CockpitTheme.rLg, style: .continuous)
                            .stroke(CockpitTheme.borderSubtle, lineWidth: 1)
                    )
                } else {
                    VStack(alignment: .leading, spacing: CockpitTheme.sp2) {
                        examDayPills(todayExams)
                        if !displayTodayInstances.isEmpty {
                            groupedInstancesList(
                                displayTodayInstances,
                                isToday: true,
                                activeMarker: activeMarker,
                                scrollViewportH: resolvedScrollH
                            )
                        }
                    }
                    .padding(CockpitTheme.sp3)
                    .background(cardSurfaceBg)
                    .clipShape(RoundedRectangle(cornerRadius: CockpitTheme.rLg, style: .continuous))
                    .overlay(
                        RoundedRectangle(cornerRadius: CockpitTheme.rLg, style: .continuous)
                            .stroke(!todayExams.isEmpty ? CockpitTheme.warning.opacity(0.35) : CockpitTheme.borderSubtle, lineWidth: 1)
                    )
                }
            }

            if !tomorrowClasses.isEmpty || !tomorrowExams.isEmpty {
                Section(header: stickyTomorrowHeader(
                    headerText: "TOMORROW · \(tomorrowHeaderDate)",
                    classes: tomorrowClasses,
                    dayExams: tomorrowExams
                )) {
                    if model.isTomorrowExpanded {
                        VStack(alignment: .leading, spacing: CockpitTheme.sp2) {
                            examDayPills(tomorrowExams)
                            if !tomorrowInstances.isEmpty {
                                groupedInstancesList(
                                    tomorrowInstances,
                                    isToday: false,
                                    activeMarker: activeMarker,
                                    scrollViewportH: resolvedScrollH
                                )
                            }
                        }
                        .padding(CockpitTheme.sp3)
                        .background(cardSurfaceBg)
                        .clipShape(RoundedRectangle(cornerRadius: CockpitTheme.rLg, style: .continuous))
                        .overlay(
                            RoundedRectangle(cornerRadius: CockpitTheme.rLg, style: .continuous)
                                .stroke(!tomorrowExams.isEmpty ? CockpitTheme.warning.opacity(0.35) : CockpitTheme.borderSubtle, lineWidth: 1)
                        )
                    }
                }
            } else {
                HStack(spacing: 6) {
                    Image(systemName: "calendar")
                        .font(.system(size: 10.5))
                        .foregroundColor(CockpitTheme.textSecondary)
                    Text("TOMORROW · \(tomorrowHeaderDate): No classes")
                        .font(.system(size: CockpitTheme.textXs, weight: .medium))
                        .foregroundColor(CockpitTheme.textSecondary)
                    Spacer()
                }
                .padding(.horizontal, CockpitTheme.sp3)
                .padding(.vertical, CockpitTheme.sp2)
                .background(cardSurfaceBg)
                .clipShape(RoundedRectangle(cornerRadius: CockpitTheme.rMd, style: .continuous))
                .overlay(
                    RoundedRectangle(cornerRadius: CockpitTheme.rMd, style: .continuous)
                        .stroke(CockpitTheme.borderSubtle, lineWidth: 1)
                )
            }

            if !currentHolidays.isEmpty {
                monthHolidaysCard(monthTitle: monthTitle, currentHolidays: currentHolidays)
            } else if !displayTodayInstances.isEmpty || !todayExams.isEmpty {
                HStack {
                    Text("Campus calendar: no holidays listed for \(monthTitle).")
                        .font(.system(size: 10.5))
                        .foregroundColor(CockpitTheme.textMuted)
                    Spacer()
                }
                .padding(.horizontal, 4)
            }
        }
        .background(GeometryReader { geo in
            let frame = geo.frame(in: .named("ttScroll"))
            Color.clear
                .preference(key: TimetableContentHeightKey.self, value: geo.size.height)
                .preference(
                    key: TimetableScrollMetricsKey.self,
                    value: TimetableScrollMetrics(contentMinY: frame.minY, contentMaxY: frame.maxY)
                )
        })

        return ScrollViewReader { scrollProxy in
            ZStack(alignment: .bottomTrailing) {
                Group {
                    if isStaticPreview {
                        // ImageRenderer does not rasterize NSScrollView-backed ScrollView; render clipped viewport identically
                        ZStack(alignment: .topTrailing) {
                            scrollBody
                                .offset(y: isMiddleDemo ? -215 : 0)
                                .frame(height: isOverflowing ? resolvedScrollH : nil, alignment: .top)
                                .clipped()

                            if isOverflowing {
                                RoundedRectangle(cornerRadius: 2, style: .continuous)
                                    .fill(CockpitTheme.textMuted.opacity(0.55))
                                    .frame(width: 3, height: 140)
                                    .padding(.trailing, 2)
                                    .padding(.top, isMiddleDemo ? 160 : 8)
                            }
                        }
                    } else {
                        ScrollView(.vertical) {
                            scrollBody
                        }
                        .coordinateSpace(name: "ttScroll")
                        .scrollIndicators(.visible)
                        .frame(height: resolvedScrollH)
                    }
                }
                .overlay(alignment: .top) {
                    if showTopFade {
                        LinearGradient(
                            colors: [CockpitTheme.bgCanvas.opacity(0.82), .clear],
                            startPoint: .top,
                            endPoint: .bottom
                        )
                        .frame(height: 12)
                        .allowsHitTesting(false)
                    }
                }
                .overlay(alignment: .bottom) {
                    if showBottomFade || (isStaticPreview && isOverflowing) {
                        LinearGradient(
                            colors: [.clear, CockpitTheme.bgCanvas.opacity(0.82)],
                            startPoint: .top,
                            endPoint: .bottom
                        )
                        .frame(height: 12)
                        .allowsHitTesting(false)
                    }
                }
                .onPreferenceChange(TimetableContentHeightKey.self) { h in
                    if h > 0, abs(model.ttContentHeight - h) > 1 {
                        model.ttContentHeight = h
                    }
                }
                .onPreferenceChange(TimetableScrollMetricsKey.self) { m in
                    let topClip = m.contentMinY < -4
                    let bottomClip = m.contentMaxY > resolvedScrollH + 4
                    if model.ttClipTop != topClip { model.ttClipTop = topClip }
                    if model.ttClipBottom != bottomClip { model.ttClipBottom = bottomClip }
                }
                .onPreferenceChange(ActiveClassOffscreenKey.self) { offscreen in
                    if model.ttActiveOffscreen != offscreen { model.ttActiveOffscreen = offscreen }
                }
                .onAppear {
                    guard !isStaticPreview, let target = activeMarker, !targetVisibleInCollapsedTomorrow else { return }
                    DispatchQueue.main.async {
                        if reduceMotion {
                            scrollProxy.scrollTo(target.scrollID, anchor: .center)
                        } else {
                            withAnimation(.easeOut(duration: 0.25)) {
                                scrollProxy.scrollTo(target.scrollID, anchor: .center)
                            }
                        }
                    }
                }

                if showJumpToNow, let target = activeMarker {
                    Button(action: {
                        if reduceMotion {
                            scrollProxy.scrollTo(target.scrollID, anchor: .center)
                        } else {
                            withAnimation(.easeOut(duration: 0.25)) {
                                scrollProxy.scrollTo(target.scrollID, anchor: .center)
                            }
                        }
                    }) {
                        HStack(spacing: 5) {
                            Image(systemName: target.isNow ? "dot.radiowaves.left.and.right" : "arrow.down.to.line")
                                .font(.system(size: 10, weight: .bold))
                            Text("Jump to now")
                                .font(.system(size: 10.5, weight: .bold))
                        }
                        .padding(.horizontal, 10)
                        .padding(.vertical, 6)
                        .background(cardSurfaceBg)
                        .foregroundColor(target.isNow ? CockpitTheme.safeText : CockpitTheme.infoText)
                        .clipShape(Capsule())
                        .overlay(Capsule().stroke(CockpitTheme.borderStrong, lineWidth: 1))
                        .shadow(color: Color.black.opacity(0.25), radius: 6, x: 0, y: 2)
                    }
                    .buttonStyle(.plain)
                    .padding(.trailing, 8)
                    .padding(.bottom, 10)
                    .accessibilityLabel("Jump to current or next class")
                }
            }
        }
    }

    private func stickyTodayHeader(badge: String, classCount: Int, isExamDay: Bool, isEmptyClear: Bool) -> some View {
        HStack {
            HStack(spacing: 5) {
                if isEmptyClear {
                    Image(systemName: "checkmark.circle.fill")
                        .font(.system(size: 10.5))
                }
                Text(badge)
                    .font(.system(size: 10.5, weight: .heavy))
            }
            .padding(.horizontal, 8)
            .padding(.vertical, 3)
            .background(isEmptyClear ? CockpitTheme.safeBg : (isExamDay ? CockpitTheme.warningBg : CockpitTheme.infoBg))
            .foregroundColor(isEmptyClear ? CockpitTheme.safeText : (isExamDay ? CockpitTheme.warningText : CockpitTheme.infoText))
            .clipShape(Capsule())
            Spacer()
            Text(isExamDay ? "EXAM DAY" : pluralizedClassCount(classCount))
                .font(.system(size: CockpitTheme.textXs, weight: .bold).monospacedDigit())
                .foregroundColor(CockpitTheme.textMuted)
        }
        .padding(.horizontal, CockpitTheme.sp2)
        .padding(.vertical, 6)
        .background(cardSurfaceBg)
        .clipShape(RoundedRectangle(cornerRadius: CockpitTheme.rMd, style: .continuous))
        .overlay(
            RoundedRectangle(cornerRadius: CockpitTheme.rMd, style: .continuous)
                .stroke(CockpitTheme.borderSubtle, lineWidth: 1)
        )
    }

    private func stickyTomorrowHeader(headerText: String, classes: [GroupedClassSlot], dayExams: [ExamItem]) -> some View {
        let isExamDay = !dayExams.isEmpty
        let firstTime = classes.first?.start
        let summarySuffix: String = {
            if isExamDay && classes.isEmpty { return "Exam day" }
            let cnt = pluralizedClassCount(classes.count)
            if let ft = firstTime, !ft.isEmpty {
                return "\(cnt) · first at \(ft)"
            }
            return cnt
        }()
        return Button(action: {
            let anim: Animation? = reduceMotion ? nil : .spring(response: 0.28, dampingFraction: 0.86)
            withAnimation(anim) {
                model.isTomorrowExpanded.toggle()
            }
        }) {
            HStack(spacing: 8) {
                Text(headerText)
                    .font(.system(size: 10.5, weight: .heavy))
                    .padding(.horizontal, 8)
                    .padding(.vertical, 3)
                    .background(CockpitTheme.pendingBg)
                    .foregroundColor(CockpitTheme.textSecondary)
                    .clipShape(Capsule())
                Text(summarySuffix)
                    .font(.system(size: CockpitTheme.textXs, weight: .semibold).monospacedDigit())
                    .foregroundColor(CockpitTheme.textSecondary)
                    .lineLimit(1)
                Spacer()
                Image(systemName: "chevron.down")
                    .font(.system(size: 10.5, weight: .bold))
                    .foregroundColor(CockpitTheme.textMuted)
                    .rotationEffect(.degrees(model.isTomorrowExpanded ? 180 : 0))
            }
            .padding(.horizontal, CockpitTheme.sp2)
            .padding(.vertical, 6)
            .background(cardSurfaceBg)
            .clipShape(RoundedRectangle(cornerRadius: CockpitTheme.rMd, style: .continuous))
            .overlay(
                RoundedRectangle(cornerRadius: CockpitTheme.rMd, style: .continuous)
                    .stroke(CockpitTheme.borderSubtle, lineWidth: 1)
            )
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
    }

    private static let monthYearFmt: DateFormatter = {
        let f = DateFormatter()
        f.dateFormat = "MMMM yyyy"
        return f
    }()

    private static let holInputFmt: DateFormatter = {
        let f = DateFormatter()
        f.dateFormat = "dd/MM/yyyy"
        return f
    }()

    private static let holDisplayFmt: DateFormatter = {
        let f = DateFormatter()
        f.dateFormat = "E, d MMM"
        return f
    }()

    private func formattedHolidayDate(_ raw: String) -> String {
        let trimmed = raw.trimmingCharacters(in: .whitespaces)
        if let dt = Self.holInputFmt.date(from: trimmed) {
            return Self.holDisplayFmt.string(from: dt)
        }
        return trimmed
    }

    @ViewBuilder
    private func alertChangeRow(_ raw: String) -> some View {
        let cleaned = raw.trimmingCharacters(in: .whitespaces)
        if let colonIdx = cleaned.firstIndex(of: ":"),
           cleaned.distance(from: cleaned.startIndex, to: colonIdx) <= 28 {
            let tabName = String(cleaned[..<colonIdx]).trimmingCharacters(in: .whitespaces)
            let detail = String(cleaned[cleaned.index(after: colonIdx)...]).trimmingCharacters(in: .whitespaces)
            HStack(alignment: .top, spacing: 8) {
                Text(tabName)
                    .font(.system(size: 10, weight: .bold))
                    .foregroundColor(CockpitTheme.textSecondary)
                    .padding(.horizontal, 7)
                    .padding(.vertical, 3)
                    .background(cardElevatedBg)
                    .clipShape(Capsule())
                    .overlay(Capsule().stroke(CockpitTheme.borderSubtle, lineWidth: 1))
                Text(detail)
                    .font(.system(size: CockpitTheme.textXs, weight: .medium))
                    .foregroundColor(CockpitTheme.textPrimary)
                    .fixedSize(horizontal: false, vertical: true)
                    .frame(maxWidth: .infinity, alignment: .leading)
            }
            .padding(.horizontal, 8)
            .padding(.vertical, 6)
            .background(cardSurfaceBg.opacity(0.65))
            .clipShape(RoundedRectangle(cornerRadius: CockpitTheme.rSm, style: .continuous))
        } else {
            HStack(alignment: .top, spacing: 6) {
                Image(systemName: "bell.fill")
                    .font(.system(size: 9.5))
                    .foregroundColor(CockpitTheme.infoText)
                    .padding(.top, 2)
                Text(cleaned)
                    .font(.system(size: CockpitTheme.textXs, weight: .medium))
                    .foregroundColor(CockpitTheme.textPrimary)
                    .fixedSize(horizontal: false, vertical: true)
                    .frame(maxWidth: .infinity, alignment: .leading)
            }
            .padding(.horizontal, 8)
            .padding(.vertical, 6)
            .background(cardSurfaceBg.opacity(0.65))
            .clipShape(RoundedRectangle(cornerRadius: CockpitTheme.rSm, style: .continuous))
        }
    }

    private func monthHolidaysCard(monthTitle: String, currentHolidays: [HolidayItem]) -> some View {
        VStack(alignment: .leading, spacing: CockpitTheme.sp2) {
            HStack {
                Text("CAMPUS HOLIDAYS • \(monthTitle.uppercased())")
                    .font(.system(size: 10.5, weight: .bold))
                    .foregroundColor(CockpitTheme.textMuted)
                Spacer()
                Text("\(currentHolidays.count)")
                    .font(.system(size: 10, weight: .bold).monospacedDigit())
                    .padding(.horizontal, 7)
                    .padding(.vertical, 2)
                    .background(CockpitTheme.safeBg)
                    .foregroundColor(CockpitTheme.safeText)
                    .clipShape(Capsule())
            }

            VStack(spacing: 5) {
                ForEach(currentHolidays) { hol in
                    HStack {
                        Text(hol.name)
                            .font(.system(size: CockpitTheme.textSm, weight: .semibold))
                            .foregroundColor(CockpitTheme.textPrimary)
                            .lineLimit(1)
                        Spacer()
                        Text(formattedHolidayDate(hol.date))
                            .font(.system(size: CockpitTheme.textXs, weight: .semibold).monospacedDigit())
                            .padding(.horizontal, 7)
                            .padding(.vertical, 2)
                            .background(CockpitTheme.safeBg)
                            .foregroundColor(CockpitTheme.safeText)
                            .clipShape(Capsule())
                    }
                    .padding(.horizontal, 10)
                    .padding(.vertical, 6)
                    .background(cardElevatedBg)
                    .clipShape(RoundedRectangle(cornerRadius: CockpitTheme.rSm, style: .continuous))
                }
            }
        }
        .padding(CockpitTheme.sp3)
        .background(cardSurfaceBg)
        .clipShape(RoundedRectangle(cornerRadius: CockpitTheme.rLg, style: .continuous))
        .overlay(
            RoundedRectangle(cornerRadius: CockpitTheme.rLg, style: .continuous)
                .stroke(CockpitTheme.borderSubtle, lineWidth: 1)
        )
        .modifier(CardHoverLiftModifier(id: "tt-hol", model: model, isStaticPreview: isStaticPreview, reduceMotion: reduceMotion))
    }

    @ViewBuilder
    private func examDayPills(_ dayExams: [ExamItem]) -> some View {
        ForEach(dayExams) { ex in
            HStack(spacing: 8) {
                Image(systemName: "doc.text.fill")
                    .font(.system(size: 11.5))
                    .foregroundColor(CockpitTheme.warningText)
                VStack(alignment: .leading, spacing: 2) {
                    Text("\(ex.time ?? "TBA") • \(ex.code) — \(ex.title)")
                        .font(.system(size: CockpitTheme.textSm, weight: .semibold))
                        .foregroundColor(CockpitTheme.textPrimary)
                        .fixedSize(horizontal: false, vertical: true)
                    if let seating = ex.seating, !seating.isEmpty {
                        Text(seating.replacingOccurrences(of: "Location :- ", with: "").replacingOccurrences(of: "Campus Entry :- ", with: ""))
                            .font(.system(size: CockpitTheme.textXs, weight: .medium))
                            .foregroundColor(CockpitTheme.textSecondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
                Spacer()
            }
            .padding(CockpitTheme.sp2)
            .background(CockpitTheme.warningBg)
            .clipShape(RoundedRectangle(cornerRadius: CockpitTheme.rSm, style: .continuous))
        }
    }

    private func pluralizedClassCount(_ n: Int) -> String {
        if n == 0 { return "No classes" }
        return n == 1 ? "1 class" : "\(n) classes"
    }

    private func formatDurationShort(_ seconds: TimeInterval) -> String {
        let totalMins = max(1, Int(ceil(seconds / 60.0)))
        let hrs = totalMins / 60
        let mins = totalMins % 60
        if hrs > 0 {
            return mins > 0 ? "\(hrs) h \(mins) m" : "\(hrs) h"
        }
        return "\(mins) m"
    }

    private func groupedInstancesList(
        _ instances: [ScheduledClassInstance],
        isToday: Bool = false,
        activeMarker: (scrollID: String, isNow: Bool, label: String, progress: Double)? = nil,
        scrollViewportH: CGFloat = 500
    ) -> some View {
        let aliases = model.snapshot?.courseAliases ?? [:]

        return VStack(spacing: 8) {
            ForEach(Array(instances.enumerated()), id: \.offset) { _, inst in
                let slot = inst.slot
                let isMarker = activeMarker?.scrollID == inst.scrollID
                let isNow = isMarker && (activeMarker?.isNow ?? false)
                let isDone = isToday && !isMarker && (inst.end.map { $0 <= model.now } ?? false)
                let cardKey = inst.scrollID
                let hasDetails = (slot.group != nil && !(slot.group?.isEmpty ?? true)) || !slot.extra.isEmpty
                let isExpanded = model.expandedClassDetails.contains(cardKey)
                let titleText = slot.displayTitle(aliases: aliases)
                let borderCol: Color = isNow
                    ? CockpitTheme.safe.opacity(0.45)
                    : (isMarker ? CockpitTheme.info.opacity(0.40) : CockpitTheme.borderSubtle)

                VStack(alignment: .leading, spacing: 6) {
                    HStack(alignment: .top, spacing: CockpitTheme.sp2) {
                        if let st = slot.start, !st.isEmpty {
                            VStack(alignment: .leading, spacing: 1) {
                                Text(st)
                                    .font(.system(size: CockpitTheme.textXs, weight: .bold).monospacedDigit())
                                    .foregroundColor(isNow ? CockpitTheme.safeText : (isDone ? CockpitTheme.textMuted : CockpitTheme.infoText))
                                if let en = slot.end, !en.isEmpty {
                                    Text(en)
                                        .font(.system(size: 10.5, weight: .medium).monospacedDigit())
                                        .foregroundColor(CockpitTheme.textMuted)
                                }
                            }
                            .frame(width: 44, alignment: .leading)
                            .padding(.top, 1)
                        }

                        VStack(alignment: .leading, spacing: 4) {
                            HStack(spacing: 6) {
                                if let code = slot.courseCode, !code.isEmpty {
                                    Text(code)
                                        .font(.system(size: 10, weight: .bold))
                                        .padding(.horizontal, 6)
                                        .padding(.vertical, 2)
                                        .background(cardSurfaceBg)
                                        .foregroundColor(CockpitTheme.textSecondary)
                                        .clipShape(Capsule())
                                        .overlay(Capsule().stroke(CockpitTheme.borderSubtle, lineWidth: 1))
                                }
                                if isMarker, let cdLbl = activeMarker?.label {
                                    Text(isNow ? "NOW · \(cdLbl)" : "NEXT · \(cdLbl)")
                                        .font(.system(size: 9.5, weight: .heavy).monospacedDigit())
                                        .padding(.horizontal, 7)
                                        .padding(.vertical, 2)
                                        .background(isNow ? CockpitTheme.safeBg : CockpitTheme.infoBg)
                                        .foregroundColor(isNow ? CockpitTheme.safeText : CockpitTheme.infoText)
                                        .clipShape(Capsule())
                                } else if isDone {
                                    Text("Done")
                                        .font(.system(size: 9.5, weight: .bold))
                                        .padding(.horizontal, 6)
                                        .padding(.vertical, 2)
                                        .background(CockpitTheme.pendingBg)
                                        .foregroundColor(CockpitTheme.textMuted)
                                        .clipShape(Capsule())
                                }
                                Spacer(minLength: 0)
                            }

                            Text(titleText)
                                .font(.system(size: CockpitTheme.textSm, weight: .semibold))
                                .foregroundColor(CockpitTheme.textPrimary)
                                .lineLimit(2)
                                .fixedSize(horizontal: false, vertical: true)

                            if (slot.facultyName != nil && !(slot.facultyName?.isEmpty ?? true)) || (slot.room != nil && !(slot.room?.isEmpty ?? true)) {
                                HStack(spacing: 6) {
                                    if let fac = slot.facultyName, !fac.isEmpty {
                                        Text(fac)
                                            .font(.system(size: CockpitTheme.textXs, weight: .medium))
                                            .foregroundColor(CockpitTheme.textSecondary)
                                            .lineLimit(1)
                                    }
                                    if let room = slot.room, !room.isEmpty {
                                        Text(room)
                                            .font(.system(size: 10, weight: .bold))
                                            .padding(.horizontal, 6)
                                            .padding(.vertical, 2)
                                            .background(cardSurfaceBg)
                                            .foregroundColor(CockpitTheme.textSecondary)
                                            .clipShape(Capsule())
                                            .overlay(Capsule().stroke(CockpitTheme.borderSubtle, lineWidth: 1))
                                    }
                                    Spacer(minLength: 0)
                                }
                            }

                            // Progress bar ONLY for a class actively in progress (NOW)
                            if isNow, let rawFrac = activeMarker?.progress {
                                let frac = min(1.0, max(0.08, rawFrac))
                                RoundedRectangle(cornerRadius: 2, style: .continuous)
                                    .fill(CockpitTheme.borderStrong)
                                    .frame(height: 3)
                                    .overlay(
                                        RoundedRectangle(cornerRadius: 2, style: .continuous)
                                            .fill(CockpitTheme.safe)
                                            .scaleEffect(x: CGFloat(frac), y: 1.0, anchor: .leading)
                                            .animation(reduceMotion ? nil : .easeOut(duration: 0.30), value: frac)
                                    )
                                    .padding(.top, 2)
                            }

                            if hasDetails {
                                Button(action: {
                                    let anim: Animation? = reduceMotion ? nil : .spring(response: 0.28, dampingFraction: 0.86)
                                    withAnimation(anim) {
                                        if isExpanded {
                                            model.expandedClassDetails.remove(cardKey)
                                        } else {
                                            model.expandedClassDetails.insert(cardKey)
                                        }
                                    }
                                }) {
                                    HStack(spacing: 4) {
                                        Text(isExpanded ? "Hide section" : "Section & notes")
                                            .font(.system(size: 10.5, weight: .semibold))
                                        Image(systemName: "chevron.down")
                                            .font(.system(size: 9, weight: .bold))
                                            .rotationEffect(.degrees(isExpanded ? 180 : 0))
                                    }
                                    .foregroundColor(CockpitTheme.textMuted)
                                    .contentShape(Rectangle())
                                }
                                .buttonStyle(.plain)
                                .padding(.top, 1)

                                if isExpanded {
                                    VStack(alignment: .leading, spacing: 3) {
                                        if let grp = slot.group, !grp.isEmpty {
                                            Text("Group/Sec: \(grp)")
                                                .font(.system(size: CockpitTheme.textXs, weight: .medium))
                                                .foregroundColor(CockpitTheme.textSecondary)
                                        }
                                        ForEach(Array(slot.extra.enumerated()), id: \.offset) { _, line in
                                            Text(line)
                                                .font(.system(size: CockpitTheme.textXs))
                                                .foregroundColor(CockpitTheme.textMuted)
                                                .fixedSize(horizontal: false, vertical: true)
                                        }
                                    }
                                    .padding(.top, 2)
                                    .transition(reduceMotion ? .opacity : .opacity.combined(with: .move(edge: .top)))
                                }
                            }
                        }
                    }
                }
                .padding(CockpitTheme.sp2 + 2)
                .background(cardElevatedBg)
                .opacity(isDone ? 0.60 : 1.0)
                .clipShape(RoundedRectangle(cornerRadius: CockpitTheme.rMd, style: .continuous))
                .overlay(
                    RoundedRectangle(cornerRadius: CockpitTheme.rMd, style: .continuous)
                        .stroke(borderCol, lineWidth: 1)
                )
                .background(GeometryReader { geo in
                    let frame = geo.frame(in: .named("ttScroll"))
                    let offscreen = isMarker && (frame.maxY < 20 || frame.minY > scrollViewportH - 16)
                    Color.clear.preference(key: ActiveClassOffscreenKey.self, value: offscreen)
                })
                .id(cardKey)
            }
        }
    }

    private func detectedTimeLabel() -> String? {
        guard let ts = model.snapshot?.recentChanges?.timestamp,
              let dt = AuditorWidgetModel.isoFracFmt.date(from: ts) ?? AuditorWidgetModel.isoPlainFmt.date(from: ts) else {
            return nil
        }
        return "detected \(Self.detectedClockFmt.string(from: dt))"
    }

    private func groupedAlertsByTab(_ items: [String]) -> [(tab: String, entries: [String])] {
        var order: [String] = []
        var map: [String: [String]] = [:]
        for raw in items {
            let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
            guard !trimmed.isEmpty else { continue }
            var tabName = "Portal"
            var detail = trimmed
            if let colonIdx = trimmed.firstIndex(of: ":"),
               trimmed.distance(from: trimmed.startIndex, to: colonIdx) <= 28 {
                tabName = String(trimmed[..<colonIdx]).trimmingCharacters(in: .whitespaces)
                if tabName.caseInsensitiveCompare("Home / Dashboard") == .orderedSame {
                    tabName = "Home"
                }
                detail = String(trimmed[trimmed.index(after: colonIdx)...]).trimmingCharacters(in: .whitespaces)
            }
            if map[tabName] == nil {
                order.append(tabName)
                map[tabName] = []
            }
            if !(map[tabName]?.contains(detail) ?? false) {
                map[tabName]?.append(detail)
            }
        }
        return order.compactMap { t in
            guard let list = map[t], !list.isEmpty else { return nil }
            return (t, list)
        }
    }

    private func changeBadgeInfo(_ detail: String) -> (tag: String, bg: Color, fg: Color) {
        let low = detail.lowercased()
        if low.contains("removed") || low.contains("cancelled") || low.contains("dropped") {
            return ("REMOVED", CockpitTheme.dangerBg, CockpitTheme.dangerText)
        }
        if low.contains("added") || low.contains("new ") || low.contains("selected") {
            return ("NEW", CockpitTheme.safeBg, CockpitTheme.safeText)
        }
        return ("UPDATED", CockpitTheme.warningBg, CockpitTheme.warningText)
    }

    private func plainChangeSentence(_ detail: String) -> String {
        let s = detail.trimmingCharacters(in: .whitespaces)
        let pat = #"^([A-Z]{2,6}\d{2,4}[A-Z]?)\s*-\s*(.+)$"#
        if let r = try? NSRegularExpression(pattern: pat),
           let m = r.firstMatch(in: s, range: NSRange(s.startIndex..., in: s)),
           let cr = Range(m.range(at: 1), in: s),
           let tr = Range(m.range(at: 2), in: s) {
            return "Updated \(s[cr]) — \(s[tr])"
        }
        return s
    }

    @ViewBuilder
    private func groupedAlertsView(items: [String], keyPrefix: String) -> some View {
        let groups = groupedAlertsByTab(items)
        let det = detectedTimeLabel()
        VStack(alignment: .leading, spacing: 6) {
            ForEach(groups, id: \.tab) { group in
                let expKey = "\(keyPrefix)-\(group.tab)"
                let isOpen = model.expandedAlertTabs.contains(expKey)
                let cntStr = group.entries.count == 1 ? "1 update" : "\(group.entries.count) updates"
                VStack(alignment: .leading, spacing: 5) {
                    Button(action: {
                        let anim: Animation? = reduceMotion ? nil : .spring(response: 0.28, dampingFraction: 0.86)
                        withAnimation(anim) {
                            if isOpen {
                                model.expandedAlertTabs.remove(expKey)
                            } else {
                                model.expandedAlertTabs.insert(expKey)
                            }
                        }
                    }) {
                        HStack(spacing: 6) {
                            Text("\(group.tab) · \(cntStr)")
                                .font(.system(size: CockpitTheme.textXs, weight: .bold))
                                .foregroundColor(CockpitTheme.textPrimary)
                            if let det = det {
                                Text(det)
                                    .font(.system(size: 10.5, weight: .medium))
                                    .foregroundColor(CockpitTheme.textMuted)
                            }
                            Spacer()
                            Image(systemName: "chevron.down")
                                .font(.system(size: 9.5, weight: .bold))
                                .foregroundColor(CockpitTheme.textSecondary)
                                .rotationEffect(.degrees(isOpen ? 180 : 0))
                        }
                        .padding(.horizontal, 9)
                        .padding(.vertical, 6)
                        .background(cardSurfaceBg.opacity(0.75))
                        .clipShape(RoundedRectangle(cornerRadius: CockpitTheme.rSm, style: .continuous))
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)

                    if isOpen {
                        VStack(alignment: .leading, spacing: 4) {
                            ForEach(Array(group.entries.enumerated()), id: \.offset) { _, entry in
                                let badge = changeBadgeInfo(entry)
                                HStack(alignment: .top, spacing: 6) {
                                    Text(badge.tag)
                                        .font(.system(size: 9, weight: .heavy))
                                        .padding(.horizontal, 6)
                                        .padding(.vertical, 2)
                                        .background(badge.bg)
                                        .foregroundColor(badge.fg)
                                        .clipShape(Capsule())
                                    Text(plainChangeSentence(entry))
                                        .font(.system(size: CockpitTheme.textXs, weight: .medium))
                                        .foregroundColor(CockpitTheme.textPrimary)
                                        .fixedSize(horizontal: false, vertical: true)
                                        .frame(maxWidth: .infinity, alignment: .leading)
                                }
                                .padding(.horizontal, 8)
                                .padding(.vertical, 5)
                                .background(cardSurfaceBg.opacity(0.60))
                                .clipShape(RoundedRectangle(cornerRadius: CockpitTheme.rSm, style: .continuous))
                            }
                        }
                        .transition(reduceMotion ? .opacity : .opacity.combined(with: .move(edge: .top)))
                    }
                }
            }
        }
    }

    // MARK: Changes & Fee Alert Banner
    private func targetTab(for raw: String?) -> WidgetTab {
        switch (raw ?? "").lowercased() {
        case "timetable": return .timetable
        case "marks": return .marks
        case "exams": return .exams
        case "fees": return .fees
        default: return .overview
        }
    }

    private func kindBadgeInfo(_ kind: String) -> (icon: String, fg: Color, bg: Color) {
        switch kind.lowercased() {
        case "attendance": return ("chart.bar.fill", CockpitTheme.infoText, CockpitTheme.infoBg)
        case "marks": return ("rosette", CockpitTheme.safeText, CockpitTheme.safeBg)
        case "exam", "result": return ("doc.text.fill", CockpitTheme.warningText, CockpitTheme.warningBg)
        case "fee": return ("exclamationmark.triangle.fill", CockpitTheme.dangerText, CockpitTheme.dangerBg)
        case "timetable", "holiday": return ("calendar", CockpitTheme.infoText, CockpitTheme.infoBg)
        default: return ("bell.fill", CockpitTheme.textSecondary, CockpitTheme.pendingBg)
        }
    }

    private func formatEventClock(_ iso: String?) -> String? {
        guard let ts = iso,
              let dt = AuditorWidgetModel.isoFracFmt.date(from: ts) ?? AuditorWidgetModel.isoPlainFmt.date(from: ts) else {
            return nil
        }
        return Self.detectedClockFmt.string(from: dt)
    }

    @ViewBuilder
    private func changeEventRow(_ ev: ChangeEventItem) -> some View {
        let kindInfo = kindBadgeInfo(ev.kind)
        let chgTag = ev.change.uppercased()
        let tagColors: (fg: Color, bg: Color) = {
            if chgTag == "REMOVED" { return (CockpitTheme.dangerText, CockpitTheme.dangerBg) }
            if chgTag == "NEW" { return (CockpitTheme.safeText, CockpitTheme.safeBg) }
            return (CockpitTheme.warningText, CockpitTheme.warningBg)
        }()
        let clockStr = formatEventClock(ev.detectedAt)
        let beforeAfter: String? = (ev.before != nil || ev.after != nil)
            ? "\(ev.before ?? "—") → \(ev.after ?? "—")"
            : nil
        let dest = targetTab(for: ev.targetTab)
        let voSentence: String = {
            var parts = [ev.severity == "attention" ? "Needs attention" : "Update", ev.title, ev.detail]
            if let ba = beforeAfter { parts.append(ba) }
            if let cl = clockStr { parts.append("at \(cl)") }
            return parts.joined(separator: ", ")
        }()

        HStack(alignment: .top, spacing: 8) {
            Image(systemName: kindInfo.icon)
                .font(.system(size: 10.5, weight: .bold))
                .foregroundColor(kindInfo.fg)
                .frame(width: 22, height: 22)
                .background(kindInfo.bg)
                .clipShape(RoundedRectangle(cornerRadius: 6, style: .continuous))
                .padding(.top, 1)

            VStack(alignment: .leading, spacing: 3) {
                HStack(spacing: 6) {
                    Text(ev.title)
                        .font(.system(size: CockpitTheme.textSm, weight: .bold))
                        .foregroundColor(CockpitTheme.textPrimary)
                        .lineLimit(1)
                    Spacer(minLength: 4)
                    Text(chgTag)
                        .font(.system(size: 9, weight: .heavy))
                        .padding(.horizontal, 6)
                        .padding(.vertical, 2)
                        .background(tagColors.bg)
                        .foregroundColor(tagColors.fg)
                        .clipShape(Capsule())
                }

                Text(ev.detail)
                    .font(.system(size: CockpitTheme.textXs))
                    .foregroundColor(CockpitTheme.textSecondary)
                    .lineLimit(2)
                    .fixedSize(horizontal: false, vertical: true)

                HStack(spacing: 6) {
                    if let ba = beforeAfter {
                        Text(ba)
                            .font(.system(size: 10, weight: .bold).monospacedDigit())
                            .padding(.horizontal, 6)
                            .padding(.vertical, 2)
                            .background(cardSurfaceBg)
                            .foregroundColor(CockpitTheme.textPrimary)
                            .clipShape(Capsule())
                            .overlay(Capsule().stroke(CockpitTheme.borderSubtle, lineWidth: 1))
                    }
                    if let cl = clockStr {
                        Text(cl)
                            .font(.system(size: 10, weight: .medium).monospacedDigit())
                            .foregroundColor(CockpitTheme.textMuted)
                    }
                    Spacer(minLength: 4)
                    Button(action: {
                        let anim: Animation? = reduceMotion ? nil : .spring(response: 0.24, dampingFraction: 0.84)
                        withAnimation(anim) {
                            model.tabDirection = tabIndex(dest) >= tabIndex(model.selectedTab) ? 1 : -1
                            model.selectedTab = dest
                        }
                    }) {
                        HStack(spacing: 2) {
                            Text("View")
                            Image(systemName: "chevron.right")
                                .font(.system(size: 8.5, weight: .bold))
                        }
                        .font(.system(size: 10, weight: .bold))
                        .padding(.horizontal, 7)
                        .padding(.vertical, 3)
                        .background(cardSurfaceBg)
                        .foregroundColor(CockpitTheme.infoText)
                        .clipShape(Capsule())
                        .overlay(Capsule().stroke(CockpitTheme.borderSubtle, lineWidth: 1))
                    }
                    .buttonStyle(.plain)
                }
                .padding(.top, 1)
            }
        }
        .padding(.horizontal, 9)
        .padding(.vertical, 8)
        .background(cardElevatedBg)
        .clipShape(RoundedRectangle(cornerRadius: CockpitTheme.rMd, style: .continuous))
        .overlay(
            RoundedRectangle(cornerRadius: CockpitTheme.rMd, style: .continuous)
                .stroke(ev.severity == "attention" ? CockpitTheme.warning.opacity(0.32) : CockpitTheme.borderSubtle, lineWidth: 1)
        )
        .accessibilityElement(children: .combine)
        .accessibilityLabel(voSentence)
    }

    @ViewBuilder
    private var changesAlertBanner: some View {
        let hasTyped = model.snapshot?.changeEvents != nil
        let feeAlert = model.hasFeeAlert
        let feeAlerts = model.snapshot?.fees?.alerts ?? []

        if hasTyped {
            let grouped = model.activeChangeEvents()
            let primary = grouped.attention + grouped.info
            let minor = grouped.minor
            let hasAttn = !grouped.attention.isEmpty

            if feeAlert || !primary.isEmpty {
                let isNeutral = !feeAlert && !hasAttn
                let summaryText: String = hasAttn
                    ? "\(grouped.attention.count) need attention"
                    : "\(primary.count) update\(primary.count == 1 ? "" : "s")"
                let hdrColor: Color = feeAlert ? CockpitTheme.dangerText : (hasAttn ? CockpitTheme.warningText : CockpitTheme.textPrimary)
                let bgFill: Color = feeAlert ? CockpitTheme.dangerBg : (hasAttn ? CockpitTheme.warningBg : cardSurfaceBg)
                let strokeCol: Color = feeAlert ? CockpitTheme.danger.opacity(0.40) : (hasAttn ? CockpitTheme.warning.opacity(0.40) : CockpitTheme.borderSubtle)
                let visibleRows = model.showAllChangeEvents ? primary : Array(primary.prefix(3))
                let extraCount = max(0, primary.count - 3)

                VStack(alignment: .leading, spacing: 7) {
                    HStack(spacing: 6) {
                        HStack(spacing: 5) {
                            Image(systemName: feeAlert ? "exclamationmark.triangle.fill" : "bell.badge.fill")
                                .font(.system(size: 11, weight: .bold))
                                .foregroundColor(hdrColor)
                            Text(feeAlert ? "PORTAL & FEE ALERT" : "Changes detected")
                                .font(.system(size: CockpitTheme.textXs, weight: .heavy))
                                .foregroundColor(hdrColor)
                            if !primary.isEmpty {
                                Text("· \(summaryText)")
                                    .font(.system(size: CockpitTheme.textXs, weight: .semibold).monospacedDigit())
                                    .foregroundColor(isNeutral ? CockpitTheme.textSecondary : hdrColor.opacity(0.90))
                            }
                        }
                        .accessibilityElement(children: .combine)
                        .accessibilityLabel("\(primary.count) changes, \(grouped.attention.count) need attention")

                        Spacer()
                        if !primary.isEmpty {
                            Button(action: { model.dismissRecentChanges() }) {
                                Text("Dismiss")
                                    .font(.system(size: 10, weight: .bold))
                                    .padding(.horizontal, 8)
                                    .frame(height: 22)
                                    .background(cardElevatedBg)
                                    .foregroundColor(CockpitTheme.textPrimary)
                                    .clipShape(Capsule())
                            }
                            .buttonStyle(.plain)
                        }
                    }

                    if feeAlert && !feeAlerts.isEmpty {
                        VStack(alignment: .leading, spacing: 5) {
                            ForEach(Array(feeAlerts.prefix(4).enumerated()), id: \.offset) { _, line in
                                alertChangeRow(line)
                            }
                        }
                    } else {
                        VStack(spacing: 6) {
                            ForEach(visibleRows) { ev in
                                changeEventRow(ev)
                            }
                        }
                        if extraCount > 0 {
                            Button(action: {
                                let anim: Animation? = reduceMotion ? nil : .spring(response: 0.28, dampingFraction: 0.86)
                                withAnimation(anim) { model.showAllChangeEvents.toggle() }
                            }) {
                                HStack(spacing: 4) {
                                    Text(model.showAllChangeEvents ? "Show fewer" : "Show \(extraCount) more")
                                    Image(systemName: "chevron.down")
                                        .font(.system(size: 9, weight: .bold))
                                        .rotationEffect(.degrees(model.showAllChangeEvents ? 180 : 0))
                                }
                                .font(.system(size: 10.5, weight: .bold))
                                .foregroundColor(CockpitTheme.infoText)
                                .padding(.horizontal, 8)
                                .padding(.vertical, 4)
                                .background(cardElevatedBg)
                                .clipShape(Capsule())
                            }
                            .buttonStyle(.plain)
                        }
                        if !minor.isEmpty {
                            Button(action: {
                                let anim: Animation? = reduceMotion ? nil : .spring(response: 0.28, dampingFraction: 0.86)
                                withAnimation(anim) { model.showMinorChangeEvents.toggle() }
                            }) {
                                HStack(spacing: 5) {
                                    Text("Minor page changes (\(minor.count))")
                                        .font(.system(size: 10.5, weight: .semibold))
                                    Image(systemName: "chevron.down")
                                        .font(.system(size: 9, weight: .bold))
                                        .rotationEffect(.degrees(model.showMinorChangeEvents ? 180 : 0))
                                    Spacer()
                                }
                                .foregroundColor(CockpitTheme.textMuted)
                                .padding(.top, 2)
                                .contentShape(Rectangle())
                            }
                            .buttonStyle(.plain)

                            if model.showMinorChangeEvents {
                                VStack(alignment: .leading, spacing: 3) {
                                    ForEach(minor) { m in
                                        Text("\(m.tab): \(m.detail)")
                                            .font(.system(size: 10.5))
                                            .foregroundColor(CockpitTheme.textSecondary)
                                            .fixedSize(horizontal: false, vertical: true)
                                    }
                                }
                                .padding(.top, 2)
                                .transition(reduceMotion ? .opacity : .opacity.combined(with: .move(edge: .top)))
                            }
                        }
                    }
                }
                .padding(CockpitTheme.sp3)
                .background(bgFill)
                .clipShape(RoundedRectangle(cornerRadius: CockpitTheme.rMd, style: .continuous))
                .overlay(
                    RoundedRectangle(cornerRadius: CockpitTheme.rMd, style: .continuous)
                        .stroke(strokeCol, lineWidth: 1)
                )
            }
        } else {
            let changes = model.activeRecentChanges()
            if feeAlert || !changes.isEmpty {
                let displayItems = (feeAlert && !feeAlerts.isEmpty) ? feeAlerts : changes
                VStack(alignment: .leading, spacing: 6) {
                    HStack {
                        HStack(spacing: 5) {
                            Image(systemName: feeAlert ? "exclamationmark.triangle.fill" : "bell.badge.fill")
                                .font(.system(size: 11, weight: .bold))
                                .foregroundColor(feeAlert ? CockpitTheme.dangerText : CockpitTheme.warningText)
                            Text(feeAlert ? "PORTAL & FEE ALERT" : "CHANGES DETECTED")
                                .font(.system(size: CockpitTheme.textXs, weight: .heavy))
                                .foregroundColor(feeAlert ? CockpitTheme.dangerText : CockpitTheme.warningText)
                        }
                        Spacer()
                        if !changes.isEmpty {
                            Button(action: { model.dismissRecentChanges() }) {
                                Text("Dismiss")
                                    .font(.system(size: 10, weight: .bold))
                                    .padding(.horizontal, 8)
                                    .frame(height: 22)
                                    .background(cardSurfaceBg)
                                    .foregroundColor(CockpitTheme.textPrimary)
                                    .clipShape(Capsule())
                            }
                            .buttonStyle(.plain)
                        }
                    }
                    if feeAlert && !feeAlerts.isEmpty {
                        VStack(alignment: .leading, spacing: 5) {
                            ForEach(Array(displayItems.prefix(4).enumerated()), id: \.offset) { _, line in
                                alertChangeRow(line)
                            }
                        }
                    } else {
                        groupedAlertsView(items: displayItems, keyPrefix: "banner")
                    }
                }
                .padding(CockpitTheme.sp3)
                .background(feeAlert ? CockpitTheme.dangerBg : CockpitTheme.warningBg)
                .clipShape(RoundedRectangle(cornerRadius: CockpitTheme.rMd, style: .continuous))
                .overlay(
                    RoundedRectangle(cornerRadius: CockpitTheme.rMd, style: .continuous)
                        .stroke((feeAlert ? CockpitTheme.danger : CockpitTheme.warning).opacity(0.40), lineWidth: 1)
                )
            }
        }
    }

    // MARK: Internal Marks Mini-Tab
    private var marksTabSection: some View {
        let allCourses = model.snapshot?.courses ?? []
        let scored = allCourses.filter { ($0.internalMax ?? 0) > 0 && $0.internalMarks != nil }
        let totalObt = scored.reduce(0.0) { $0 + ($1.internalMarks ?? 0.0) }
        let totalMax = scored.reduce(0.0) { $0 + ($1.internalMax ?? 0.0) }
        let avgPct = totalMax > 0 ? (totalObt / totalMax) * 100.0 : 0.0
        let sorted = allCourses.sorted {
            let p1 = ($0.internalMax ?? 0) > 0 && $0.internalMarks != nil ? ($0.internalMarks! / $0.internalMax!) : -1
            let p2 = ($1.internalMax ?? 0) > 0 && $1.internalMarks != nil ? ($1.internalMarks! / $1.internalMax!) : -1
            return p1 > p2
        }

        let safeN = scored.filter { (($0.internalMarks! / $0.internalMax!) * 100.0) >= 85.0 }.count
        let warnN = scored.filter { let p = ($0.internalMarks! / $0.internalMax!) * 100.0; return p >= 70.0 && p < 85.0 }.count
        let dangerN = scored.filter { (($0.internalMarks! / $0.internalMax!) * 100.0) < 70.0 }.count
        let pendN = allCourses.count - scored.count
        let totalCount = max(1, allCourses.count)

        return VStack(alignment: .leading, spacing: CockpitTheme.sp3) {
            // Summary + Distribution Bar Header Card
            VStack(alignment: .leading, spacing: CockpitTheme.sp2) {
                HStack {
                    Text("INTERNAL ASSESSMENT SUMMARY")
                        .font(.system(size: 10.5, weight: .bold))
                        .tracking(0.4)
                        .foregroundColor(CockpitTheme.textMuted)
                    Spacer()
                    Text("\(allCourses.count) subjects")
                        .font(.system(size: CockpitTheme.textXs, weight: .semibold).monospacedDigit())
                        .foregroundColor(CockpitTheme.textSecondary)
                }

                HStack(alignment: .firstTextBaseline) {
                    if totalMax > 0 {
                        let obtDec = totalObt.truncatingRemainder(dividingBy: 1) == 0 ? 0 : 1
                        AnimatedNumberText(
                            value: totalObt * (isStaticPreview ? 1.0 : model.marksReveal),
                            decimals: obtDec,
                            suffix: "/\(formatNum(totalMax))"
                        )
                        .font(.system(size: CockpitTheme.textHero, weight: .bold))
                        .foregroundColor(CockpitTheme.textPrimary)
                    } else {
                        Text("--")
                            .font(.system(size: CockpitTheme.textHero, weight: .bold).monospacedDigit())
                            .foregroundColor(CockpitTheme.textPrimary)
                    }
                    Spacer()
                    Group {
                        if totalMax > 0 {
                            AnimatedNumberText(
                                value: avgPct * (isStaticPreview ? 1.0 : model.marksReveal),
                                decimals: 1,
                                prefix: "Average ",
                                suffix: "%"
                            )
                        } else {
                            Text("Pending")
                        }
                    }
                    .font(.system(size: CockpitTheme.textXs, weight: .bold))
                    .padding(.horizontal, 9)
                    .padding(.vertical, 3.5)
                    .background(totalMax > 0 ? CockpitTheme.safeBg : CockpitTheme.pendingBg)
                    .foregroundColor(totalMax > 0 ? CockpitTheme.safeText : CockpitTheme.textSecondary)
                    .clipShape(Capsule())
                }

                if !allCourses.isEmpty {
                    GeometryReader { geo in
                        HStack(spacing: 2) {
                            if safeN > 0 {
                                Capsule().fill(CockpitTheme.safe)
                                    .frame(width: max(6, geo.size.width * CGFloat(safeN) / CGFloat(totalCount) - 2))
                            }
                            if warnN > 0 {
                                Capsule().fill(CockpitTheme.warning)
                                    .frame(width: max(6, geo.size.width * CGFloat(warnN) / CGFloat(totalCount) - 2))
                            }
                            if dangerN > 0 {
                                Capsule().fill(CockpitTheme.danger)
                                    .frame(width: max(6, geo.size.width * CGFloat(dangerN) / CGFloat(totalCount) - 2))
                            }
                            if pendN > 0 {
                                Capsule().fill(CockpitTheme.pending)
                                    .frame(width: max(6, geo.size.width * CGFloat(pendN) / CGFloat(totalCount) - 2))
                            }
                        }
                    }
                    .frame(height: 6)

                    HStack(spacing: CockpitTheme.sp3) {
                        if safeN > 0 { distLegendItem(color: CockpitTheme.safe, text: "\(safeN) ≥85%") }
                        if warnN > 0 { distLegendItem(color: CockpitTheme.warning, text: "\(warnN) 70–84%") }
                        if dangerN > 0 { distLegendItem(color: CockpitTheme.danger, text: "\(dangerN) <70%") }
                        if pendN > 0 { distLegendItem(color: CockpitTheme.pending, text: "\(pendN) Pending") }
                        Spacer()
                    }
                }
            }
            .padding(CockpitTheme.sp3)
            .background(cardSurfaceBg)
            .clipShape(RoundedRectangle(cornerRadius: CockpitTheme.rLg, style: .continuous))
            .overlay(
                RoundedRectangle(cornerRadius: CockpitTheme.rLg, style: .continuous)
                    .stroke(CockpitTheme.borderSubtle, lineWidth: 1)
            )
            .modifier(StaggerCardModifier(index: 0, isPre: model.isTabStaggerPre, isStaticPreview: isStaticPreview, reduceMotion: reduceMotion))

            if sorted.isEmpty {
                Text("No internal assessment records available yet.")
                    .font(.system(size: CockpitTheme.textSm))
                    .foregroundColor(CockpitTheme.textSecondary)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(CockpitTheme.sp3)
                    .background(cardSurfaceBg)
                    .clipShape(RoundedRectangle(cornerRadius: CockpitTheme.rLg, style: .continuous))
            } else {
                VStack(spacing: 6) {
                    ForEach(Array(sorted.enumerated()), id: \.element.id) { idx, course in
                        markCourseRow(course)
                            .modifier(StaggerCardModifier(index: idx + 1, isPre: model.isTabStaggerPre, isStaticPreview: isStaticPreview, reduceMotion: reduceMotion))
                    }
                }
            }
        }
    }

    private func distLegendItem(color: Color, text: String) -> some View {
        HStack(spacing: 4) {
            Circle().fill(color).frame(width: 7, height: 7)
            Text(text)
                .font(.system(size: 10.5, weight: .medium).monospacedDigit())
                .foregroundColor(CockpitTheme.textSecondary)
        }
    }

    private func markCourseRow(_ course: CourseItem) -> some View {
        let al = model.alias(for: course.courseCode, fallbackName: course.courseName)
        let hasScore = course.internalMarks != nil && (course.internalMax ?? 0) > 0
        let obt = course.internalMarks ?? 0.0
        let maxVal = course.internalMax ?? 0.0
        let pct = hasScore ? (obt / maxVal) * 100.0 : 0.0
        let isSafe = pct >= 85.0
        let isWarn = pct >= 70.0 && pct < 85.0

        let barColor: Color = isSafe ? CockpitTheme.safe : (isWarn ? CockpitTheme.warning : CockpitTheme.danger)
        let pillBg: Color = isSafe ? CockpitTheme.safeBg : (isWarn ? CockpitTheme.warningBg : CockpitTheme.dangerBg)
        let pillFg: Color = isSafe ? CockpitTheme.safeText : (isWarn ? CockpitTheme.warningText : CockpitTheme.dangerText)
        let targets = model.gradeTargets(forCourseCode: course.courseCode)

        if !hasScore {
            return AnyView(
                HStack(alignment: .top, spacing: 8) {
                    VStack(alignment: .leading, spacing: 2) {
                        Text(al)
                            .font(.system(size: CockpitTheme.textBase, weight: .semibold))
                            .foregroundColor(CockpitTheme.textPrimary)
                            .lineLimit(nil)
                            .fixedSize(horizontal: false, vertical: true)
                        Text("\(course.courseCode) • Awaiting portal release")
                            .font(.system(size: CockpitTheme.textXs))
                            .foregroundColor(CockpitTheme.textMuted)
                    }
                    Spacer()
                    HStack(spacing: 4) {
                        Image(systemName: "clock")
                            .font(.system(size: 9.5))
                        Text("Pending")
                            .font(.system(size: 10.5, weight: .bold))
                    }
                    .padding(.horizontal, 8)
                    .padding(.vertical, 3.5)
                    .background(CockpitTheme.pendingBg)
                    .foregroundColor(CockpitTheme.textSecondary)
                    .clipShape(Capsule())
                }
                .padding(.horizontal, CockpitTheme.sp3)
                .padding(.vertical, 9)
                .background(cardElevatedBg)
                .clipShape(RoundedRectangle(cornerRadius: CockpitTheme.rMd, style: .continuous))
                .overlay(
                    RoundedRectangle(cornerRadius: CockpitTheme.rMd, style: .continuous)
                        .strokeBorder(style: StrokeStyle(lineWidth: 1, dash: [4, 3]))
                        .foregroundColor(CockpitTheme.borderStrong)
                )
            )
        }

        return AnyView(
            VStack(alignment: .leading, spacing: 7) {
                HStack(alignment: .top) {
                    VStack(alignment: .leading, spacing: 2) {
                        Text(al)
                            .font(.system(size: CockpitTheme.textBase, weight: .semibold))
                            .foregroundColor(CockpitTheme.textPrimary)
                            .lineLimit(nil)
                            .fixedSize(horizontal: false, vertical: true)
                        Text(course.courseCode)
                            .font(.system(size: 10.5, weight: .medium).monospaced())
                            .foregroundColor(CockpitTheme.textMuted)
                    }
                    Spacer()
                    HStack(spacing: 6) {
                        Text("\(formatNum(obt))/\(formatNum(maxVal))")
                            .font(.system(size: CockpitTheme.textSm, weight: .bold).monospacedDigit())
                            .foregroundColor(CockpitTheme.textPrimary)
                        Text(String(format: "%.1f%%", pct))
                            .font(.system(size: 10.5, weight: .bold).monospacedDigit())
                            .padding(.horizontal, 8)
                            .padding(.vertical, 3)
                            .background(pillBg)
                            .foregroundColor(pillFg)
                            .clipShape(Capsule())
                    }
                }

                GeometryReader { geo in
                    ZStack(alignment: .leading) {
                        Capsule().fill(CockpitTheme.borderStrong)
                        Capsule()
                            .fill(barColor)
                            .frame(width: geo.size.width * CGFloat(min(1.0, max(0.0, pct / 100.0))))
                            .scaleEffect(x: isStaticPreview ? 1.0 : CGFloat(model.marksReveal), y: 1.0, anchor: .leading)
                    }
                }
                .frame(height: 5)

                if let tgt = targets {
                    HStack(spacing: 5) {
                        ForEach(tgt.chips) { chip in
                            HStack(spacing: 3) {
                                if chip.isSecured {
                                    Image(systemName: "checkmark.circle.fill")
                                        .font(.system(size: 9))
                                }
                                Text("\(chip.grade) \(chip.text)")
                                    .font(.system(size: 10.5, weight: .bold).monospacedDigit())
                            }
                            .padding(.horizontal, 7)
                            .padding(.vertical, 3)
                            .background(chip.isSecured ? CockpitTheme.safeBg : (chip.isNearest ? CockpitTheme.infoBg : cardElevatedBg))
                            .foregroundColor(chip.isSecured ? CockpitTheme.safeText : (chip.isNearest ? CockpitTheme.infoText : CockpitTheme.textSecondary))
                            .clipShape(RoundedRectangle(cornerRadius: 6, style: .continuous))
                            .overlay(
                                RoundedRectangle(cornerRadius: 6, style: .continuous)
                                    .stroke(chip.isNearest ? CockpitTheme.info.opacity(0.38) : CockpitTheme.borderSubtle, lineWidth: 1)
                            )
                        }
                        Spacer(minLength: 0)
                    }
                }
            }
            .padding(CockpitTheme.sp3)
            .background(cardSurfaceBg)
            .clipShape(RoundedRectangle(cornerRadius: CockpitTheme.rMd, style: .continuous))
            .overlay(
                RoundedRectangle(cornerRadius: CockpitTheme.rMd, style: .continuous)
                    .stroke(CockpitTheme.borderSubtle, lineWidth: 1)
            )
            .modifier(CardHoverLiftModifier(id: "mark-\(course.courseCode)", model: model, isStaticPreview: isStaticPreview, reduceMotion: reduceMotion))
        )
    }

    // MARK: Exams Mini-Tab (Upcoming Prominent + Completed Collapsed & Dimmed)
    private var examsTabSection: some View {
        let allExams = model.snapshot?.exams ?? []
        let upcoming = allExams
            .filter { !$0.isCompleted(referenceDate: model.now) }
            .sorted { ($0.liveDaysUntil(referenceDate: model.now) ?? 0) < ($1.liveDaysUntil(referenceDate: model.now) ?? 0) }

        return VStack(alignment: .leading, spacing: CockpitTheme.sp3) {
            if allExams.isEmpty {
                VStack(spacing: 6) {
                    Image(systemName: "doc.text")
                        .font(.system(size: 20))
                        .foregroundColor(CockpitTheme.textMuted)
                    Text("No examination dates published yet.")
                        .font(.system(size: CockpitTheme.textSm, weight: .medium))
                        .foregroundColor(CockpitTheme.textSecondary)
                }
                .frame(maxWidth: .infinity)
                .padding(CockpitTheme.sp4)
                .background(cardSurfaceBg)
                .clipShape(RoundedRectangle(cornerRadius: CockpitTheme.rLg, style: .continuous))
            } else {
                if upcoming.isEmpty {
                    HStack(spacing: 8) {
                        Image(systemName: "checkmark.seal.fill")
                            .font(.system(size: 16))
                            .foregroundColor(CockpitTheme.safeText)
                        Text("All scheduled examinations completed.")
                            .font(.system(size: CockpitTheme.textSm, weight: .semibold))
                            .foregroundColor(CockpitTheme.textPrimary)
                        Spacer()
                    }
                    .padding(CockpitTheme.sp3)
                    .background(cardSurfaceBg)
                    .clipShape(RoundedRectangle(cornerRadius: CockpitTheme.rMd, style: .continuous))
                    .overlay(
                        RoundedRectangle(cornerRadius: CockpitTheme.rMd, style: .continuous)
                            .stroke(CockpitTheme.borderSubtle, lineWidth: 1)
                    )
                } else {
                    VStack(alignment: .leading, spacing: CockpitTheme.sp2) {
                        HStack {
                            Text("UPCOMING EXAMINATIONS")
                                .font(.system(size: 10.5, weight: .bold))
                                .tracking(0.4)
                                .foregroundColor(CockpitTheme.textMuted)
                            Spacer()
                            Text("\(upcoming.count) remaining")
                                .font(.system(size: CockpitTheme.textXs, weight: .semibold).monospacedDigit())
                                .foregroundColor(CockpitTheme.textSecondary)
                        }

                        VStack(spacing: 6) {
                            ForEach(Array(upcoming.enumerated()), id: \.element.id) { idx, exam in
                                examTimelineRow(exam, isFirstUpcoming: idx == 0)
                                    .modifier(StaggerCardModifier(index: idx, isPre: model.isTabStaggerPre, isStaticPreview: isStaticPreview, reduceMotion: reduceMotion))
                            }
                        }
                    }
                }
            }
        }
    }

    // MARK: Fees & Portal Alerts Mini-Tab (Compact when clear, Expanded when due)
    private var feesTabSection: some View {
        let rawStatus = (model.snapshot?.fees?.status ?? "No Fee Due").trimmingCharacters(in: .whitespaces)
        let feeStatus = rawStatus.replacingOccurrences(of: "✅", with: "").replacingOccurrences(of: "⚠️", with: "").trimmingCharacters(in: .whitespaces)
        let balance = model.snapshot?.fees?.balance ?? "₹0.00 (All Dues Cleared)"
        let reg = model.snapshot?.fees?.registration ?? "Semester 3 (Paid & Approved)"
        let feeAlert = model.hasFeeAlert
        let feeAlerts = model.snapshot?.fees?.alerts ?? []
        let recentChanges = model.activeRecentChanges()

        return VStack(spacing: CockpitTheme.sp3) {
            if feeAlert || !feeAlerts.isEmpty {
                VStack(alignment: .leading, spacing: CockpitTheme.sp2) {
                    HStack(spacing: 6) {
                        Image(systemName: "exclamationmark.triangle.fill")
                            .font(.system(size: 12))
                            .foregroundColor(CockpitTheme.dangerText)
                        Text("FEE DUE / PORTAL ALERT")
                            .font(.system(size: CockpitTheme.textXs, weight: .heavy))
                            .foregroundColor(CockpitTheme.dangerText)
                    }
                    if feeAlerts.isEmpty {
                        Text("Status: \(feeStatus)")
                            .font(.system(size: CockpitTheme.textSm, weight: .medium))
                            .foregroundColor(CockpitTheme.textPrimary)
                    } else {
                        ForEach(Array(feeAlerts.enumerated()), id: \.offset) { _, alert in
                            Text("• \(alert)")
                                .font(.system(size: CockpitTheme.textXs, weight: .medium))
                                .foregroundColor(CockpitTheme.textPrimary)
                        }
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(CockpitTheme.sp3)
                .background(CockpitTheme.dangerBg)
                .clipShape(RoundedRectangle(cornerRadius: CockpitTheme.rMd, style: .continuous))
                .overlay(
                    RoundedRectangle(cornerRadius: CockpitTheme.rMd, style: .continuous)
                        .stroke(CockpitTheme.danger.opacity(0.42), lineWidth: 1)
                )

                VStack(alignment: .leading, spacing: CockpitTheme.sp2) {
                    HStack {
                        Text("FEES & REGISTRATION")
                            .font(.system(size: 10.5, weight: .bold))
                            .foregroundColor(CockpitTheme.textMuted)
                        Spacer()
                        Text(feeStatus)
                            .font(.system(size: CockpitTheme.textXs, weight: .bold))
                            .foregroundColor(CockpitTheme.dangerText)
                    }
                    feeDetailRow(label: "Outstanding Balance", value: balance)
                    feeDetailRow(label: "Registration Status", value: reg)
                    feeDetailRow(label: "Action Required", value: "Review Fee Bill on Amizone")
                }
                .padding(CockpitTheme.sp3)
                .background(cardSurfaceBg)
                .clipShape(RoundedRectangle(cornerRadius: CockpitTheme.rLg, style: .continuous))
                .overlay(
                    RoundedRectangle(cornerRadius: CockpitTheme.rLg, style: .continuous)
                        .stroke(CockpitTheme.danger.opacity(0.35), lineWidth: 1)
                )
            } else {
                // Compact Clear Row with optional expandable breakdown
                VStack(alignment: .leading, spacing: CockpitTheme.sp2) {
                    HStack(spacing: CockpitTheme.sp2) {
                        Image(systemName: "checkmark.seal.fill")
                            .font(.system(size: 18))
                            .foregroundColor(CockpitTheme.safeText)
                        VStack(alignment: .leading, spacing: 2) {
                            Text(feeStatus.isEmpty ? "No Fee Due" : feeStatus)
                                .font(.system(size: CockpitTheme.textBase, weight: .bold))
                                .foregroundColor(CockpitTheme.textPrimary)
                            Text("\(balance) • Registration Active")
                                .font(.system(size: CockpitTheme.textXs))
                                .foregroundColor(CockpitTheme.textSecondary)
                                .lineLimit(1)
                        }
                        Spacer()
                        Button(action: {
                            let anim: Animation? = reduceMotion ? nil : .spring(response: 0.28, dampingFraction: 0.86)
                            withAnimation(anim) {
                                model.showFeeDetails.toggle()
                            }
                        }) {
                            HStack(spacing: 4) {
                                Text(model.showFeeDetails ? "Less" : "Details")
                                    .font(.system(size: CockpitTheme.textXs, weight: .semibold))
                                Image(systemName: "chevron.down")
                                    .font(.system(size: 9.5, weight: .bold))
                                    .rotationEffect(.degrees(model.showFeeDetails ? 180 : 0))
                            }
                            .padding(.horizontal, 8)
                            .frame(height: 26)
                            .background(cardElevatedBg)
                            .foregroundColor(CockpitTheme.textSecondary)
                            .clipShape(Capsule())
                        }
                        .buttonStyle(.plain)
                    }

                    if model.showFeeDetails {
                        VStack(spacing: 5) {
                            feeDetailRow(label: "Outstanding Balance", value: balance)
                            feeDetailRow(label: "Registration Status", value: reg)
                            feeDetailRow(label: "Portal Verification", value: "Verified on last audit")
                        }
                        .padding(.top, 4)
                        .transition(reduceMotion ? .opacity : .opacity.combined(with: .move(edge: .top)))
                    }
                }
                .clipped()
                .padding(CockpitTheme.sp3)
                .background(cardSurfaceBg)
                .clipShape(RoundedRectangle(cornerRadius: CockpitTheme.rLg, style: .continuous))
                .overlay(
                    RoundedRectangle(cornerRadius: CockpitTheme.rLg, style: .continuous)
                        .stroke(CockpitTheme.borderSubtle, lineWidth: 1)
                )
                .modifier(StaggerCardModifier(index: 0, isPre: model.isTabStaggerPre, isStaticPreview: isStaticPreview, reduceMotion: reduceMotion))
            }

            if !recentChanges.isEmpty {
                VStack(alignment: .leading, spacing: 8) {
                    HStack {
                        Text("RECENT PORTAL ACTIVITY")
                            .font(.system(size: 10.5, weight: .bold))
                            .foregroundColor(CockpitTheme.textMuted)
                        Spacer()
                        Text("\(recentChanges.count)")
                            .font(.system(size: 10, weight: .bold).monospacedDigit())
                            .padding(.horizontal, 7)
                            .padding(.vertical, 2)
                            .background(cardElevatedBg)
                            .foregroundColor(CockpitTheme.textSecondary)
                            .clipShape(Capsule())
                    }
                    groupedAlertsView(items: recentChanges, keyPrefix: "fees")
                }
                .padding(CockpitTheme.sp3)
                .background(cardSurfaceBg)
                .clipShape(RoundedRectangle(cornerRadius: CockpitTheme.rLg, style: .continuous))
                .overlay(
                    RoundedRectangle(cornerRadius: CockpitTheme.rLg, style: .continuous)
                        .stroke(CockpitTheme.borderSubtle, lineWidth: 1)
                )
                .modifier(StaggerCardModifier(index: 1, isPre: model.isTabStaggerPre, isStaticPreview: isStaticPreview, reduceMotion: reduceMotion))
            }
        }
    }

    private func feeDetailRow(label: String, value: String) -> some View {
        HStack {
            Text(label)
                .font(.system(size: CockpitTheme.textXs, weight: .medium))
                .foregroundColor(CockpitTheme.textSecondary)
            Spacer()
            Text(value)
                .font(.system(size: CockpitTheme.textXs, weight: .semibold))
                .foregroundColor(CockpitTheme.textPrimary)
                .lineLimit(1)
        }
        .padding(.horizontal, 9)
        .padding(.vertical, 6)
        .background(cardElevatedBg)
        .clipShape(RoundedRectangle(cornerRadius: CockpitTheme.rSm, style: .continuous))
    }

    private func examTimelineRow(_ exam: ExamItem, isFirstUpcoming: Bool = false) -> some View {
        let days = exam.liveDaysUntil(referenceDate: model.now) ?? 0
        let isPast = exam.isCompleted(referenceDate: model.now)
        let isUrgent = !isPast && days <= 1
        let isSoon = !isPast && days > 1 && days <= 7
        let al = model.alias(for: exam.code, fallbackName: exam.title)

        let badgeText: String = {
            if isPast { return "DONE" }
            if isFirstUpcoming, let live = model.liveCountdownText(for: exam, compact: true) {
                return days == 0 ? live : "IN \(days)D • \(live)"
            }
            if days == 0 { return "TODAY" }
            if days == 1 { return "TOMORROW" }
            return "IN \(days)D"
        }()

        let badgeBg: Color = isPast ? CockpitTheme.pendingBg : (isUrgent ? CockpitTheme.dangerBg : (isSoon ? CockpitTheme.warningBg : CockpitTheme.infoBg))
        let badgeFg: Color = isPast ? CockpitTheme.textSecondary : (isUrgent ? CockpitTheme.dangerText : (isSoon ? CockpitTheme.warningText : CockpitTheme.infoText))
        let borderCol: Color = isPast ? CockpitTheme.borderSubtle : (isUrgent ? CockpitTheme.danger.opacity(0.40) : (isSoon ? CockpitTheme.warning.opacity(0.35) : CockpitTheme.borderSubtle))

        return VStack(alignment: .leading, spacing: 5) {
            HStack(alignment: .top, spacing: 8) {
                VStack(alignment: .leading, spacing: 2) {
                    Text("\(al) • \(exam.code)")
                        .font(.system(size: CockpitTheme.textSm, weight: .bold))
                        .foregroundColor(isPast ? CockpitTheme.textSecondary : CockpitTheme.textPrimary)
                        .fixedSize(horizontal: false, vertical: true)
                    if !exam.title.isEmpty && !isPast {
                        Text(exam.title)
                            .font(.system(size: CockpitTheme.textXs))
                            .foregroundColor(CockpitTheme.textSecondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    Text("\(exam.date) • \(exam.time ?? "TBA")")
                        .font(.system(size: CockpitTheme.textXs, weight: .medium).monospacedDigit())
                        .foregroundColor(isPast ? CockpitTheme.textMuted : CockpitTheme.textSecondary)
                }
                Spacer()
                Group {
                    if isFirstUpcoming {
                        AnimatedCountdownText(text: badgeText, reduceMotion: reduceMotion || isStaticPreview)
                    } else {
                        Text(badgeText)
                    }
                }
                    .font(.system(size: 10, weight: .bold).monospacedDigit())
                    .padding(.horizontal, 8)
                    .padding(.vertical, 3.5)
                    .background(badgeBg)
                    .foregroundColor(badgeFg)
                    .clipShape(Capsule())
            }
            if let seating = exam.seating, !seating.isEmpty, !isPast {
                HStack(spacing: 4) {
                    Image(systemName: "mappin.and.ellipse")
                        .font(.system(size: 10))
                        .foregroundColor(CockpitTheme.warningText)
                    Text(seating.replacingOccurrences(of: "Location :- ", with: "").replacingOccurrences(of: "Campus Entry :- ", with: ""))
                        .font(.system(size: CockpitTheme.textXs, weight: .medium))
                        .foregroundColor(CockpitTheme.textSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
        }
        .padding(.horizontal, CockpitTheme.sp3)
        .padding(.vertical, 8)
        .background(isPast ? cardElevatedBg : cardSurfaceBg)
        .opacity(isPast ? 0.72 : 1.0)
        .clipShape(RoundedRectangle(cornerRadius: CockpitTheme.rMd, style: .continuous))
        .overlay(
            RoundedRectangle(cornerRadius: CockpitTheme.rMd, style: .continuous)
                .stroke(borderCol, lineWidth: 1)
        )
        .modifier(CardHoverLiftModifier(id: "ex-\(exam.id)", model: model, isStaticPreview: isStaticPreview, reduceMotion: reduceMotion))
    }

    // MARK: Bottom Action Bar
    private var bottomActionBar: some View {
        HStack(spacing: CockpitTheme.sp2) {
            Button(action: { model.openDashboard() }) {
                Label("Dashboard", systemImage: "macwindow")
                    .font(.system(size: CockpitTheme.textXs, weight: .semibold))
                    .padding(.horizontal, 10)
                    .frame(height: 30)
                    .background(cardElevatedBg)
                    .foregroundColor(CockpitTheme.textPrimary)
                    .clipShape(RoundedRectangle(cornerRadius: CockpitTheme.rSm, style: .continuous))
                    .overlay(
                        RoundedRectangle(cornerRadius: CockpitTheme.rSm, style: .continuous)
                            .stroke(CockpitTheme.borderSubtle, lineWidth: 1)
                    )
            }
            .buttonStyle(.plain)
            .accessibilityLabel("Open local HTML Dashboard")

            Button(action: { model.openPortal() }) {
                Label("Amizone Portal", systemImage: "safari")
                    .font(.system(size: CockpitTheme.textXs, weight: .semibold))
                    .padding(.horizontal, 10)
                    .frame(height: 30)
                    .background(cardElevatedBg)
                    .foregroundColor(CockpitTheme.textPrimary)
                    .clipShape(RoundedRectangle(cornerRadius: CockpitTheme.rSm, style: .continuous))
                    .overlay(
                        RoundedRectangle(cornerRadius: CockpitTheme.rSm, style: .continuous)
                            .stroke(CockpitTheme.borderSubtle, lineWidth: 1)
                    )
            }
            .buttonStyle(.plain)
            .accessibilityLabel("Open Amizone web portal")

            Spacer()

            if let note = model.lastActionNote {
                Text(note)
                    .font(.system(size: CockpitTheme.textXs, weight: .medium))
                    .foregroundColor(model.hasScanError ? CockpitTheme.dangerText : CockpitTheme.safeText)
                    .lineLimit(1)
            }

            Button(action: { NSApp.terminate(nil) }) {
                Image(systemName: "power")
                    .font(.system(size: 11.5, weight: .semibold))
                    .frame(width: 30, height: 30)
                    .background(cardElevatedBg)
                    .foregroundColor(CockpitTheme.textSecondary)
                    .clipShape(Circle())
                    .overlay(Circle().stroke(CockpitTheme.borderSubtle, lineWidth: 1))
            }
            .buttonStyle(.plain)
            .help("Quit AmizoneMenuBar")
            .accessibilityLabel("Quit AmizoneMenuBar")
        }
    }

    private func formatNum(_ val: Double) -> String {
        val.truncatingRemainder(dividingBy: 1) == 0 ? String(Int(val)) : String(format: "%.1f", val)
    }
}

// MARK: - Preview Canvas (Renders macOS Menu Bar + Expanded Popover Showcase)

struct MenuBarPreviewShowcase: View {
    @ObservedObject var model: AuditorWidgetModel
    var scheme: ColorScheme = .dark
    var wallpaper: String = "default"
    var reduceTransparencyPreview: Bool? = nil

    @ViewBuilder
    private var wallpaperBackground: some View {
        if wallpaper == "light" {
            LinearGradient(
                colors: [
                    Color(red: 0.96, green: 0.97, blue: 0.99),
                    Color(red: 0.89, green: 0.93, blue: 0.98),
                    Color(red: 0.98, green: 0.95, blue: 0.92),
                ],
                startPoint: .topLeading,
                endPoint: .bottomTrailing
            )
        } else if wallpaper == "dark" {
            LinearGradient(
                colors: [
                    Color(red: 0.03, green: 0.05, blue: 0.09),
                    Color(red: 0.07, green: 0.09, blue: 0.16),
                    Color(red: 0.04, green: 0.04, blue: 0.08),
                ],
                startPoint: .topLeading,
                endPoint: .bottomTrailing
            )
        } else if wallpaper == "busy" {
            ZStack {
                LinearGradient(
                    colors: [
                        Color(red: 0.95, green: 0.35, blue: 0.45),
                        Color(red: 0.25, green: 0.72, blue: 0.95),
                        Color(red: 0.98, green: 0.85, blue: 0.30),
                    ],
                    startPoint: .topLeading,
                    endPoint: .bottomTrailing
                )
                Circle()
                    .fill(Color.white.opacity(0.85))
                    .frame(width: 240, height: 240)
                    .offset(x: -40, y: -90)
                Circle()
                    .fill(Color.black.opacity(0.80))
                    .frame(width: 220, height: 220)
                    .offset(x: 90, y: 120)
                RoundedRectangle(cornerRadius: 24)
                    .fill(Color.cyan.opacity(0.75))
                    .frame(width: 260, height: 110)
                    .rotationEffect(.degrees(-18))
                    .offset(x: 30, y: -20)
            }
        } else {
            LinearGradient(
                colors: scheme == .light ? [
                    Color(red: 0.86, green: 0.90, blue: 0.96),
                    Color(red: 0.80, green: 0.86, blue: 0.94),
                    Color(red: 0.88, green: 0.92, blue: 0.97),
                ] : [
                    Color(red: 0.06, green: 0.09, blue: 0.17),
                    Color(red: 0.11, green: 0.14, blue: 0.25),
                    Color(red: 0.07, green: 0.10, blue: 0.18),
                ],
                startPoint: .topLeading,
                endPoint: .bottomTrailing
            )
        }
    }

    private static let previewClockFmt: DateFormatter = {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.dateFormat = "E d MMM  h:mm a"
        return f
    }()

    private var previewClockLabel: String {
        if let sim = model.simulatedNow {
            return Self.previewClockFmt.string(from: sim)
        }
        return "Thu Nov 26  10:30 AM"
    }

    var body: some View {
        ZStack(alignment: .topTrailing) {
            wallpaperBackground

            // Ambient glow behind popover
            if wallpaper == "default" {
                Circle()
                    .fill(Color.blue.opacity(scheme == .light ? 0.10 : 0.18))
                    .frame(width: 280, height: 280)
                    .blur(radius: 65)
                    .offset(x: -50, y: 120)
            }

            VStack(alignment: .trailing, spacing: 8) {
                // Realistic macOS Top Menu Bar Strip
                HStack(spacing: 12) {
                    HStack(spacing: 13) {
                        Image(systemName: "apple.logo")
                            .font(.system(size: 13, weight: .semibold))
                        Text("Finder")
                            .font(.system(size: 12.5, weight: .bold))
                        Text("File")
                            .font(.system(size: 12.5, weight: .regular))
                        Text("Edit")
                            .font(.system(size: 12.5, weight: .regular))
                    }
                    .foregroundColor((scheme == .light ? Color.black : Color.white).opacity(0.90))

                    Spacer()

                    // Active highlighted Amizone Menu Bar Widget Pill
                    HStack(spacing: 5) {
                        Image(systemName: model.menuBarSymbol())
                            .font(.system(size: 11.5, weight: .semibold))
                            .foregroundColor(scheme == .light ? Color.orange : Color(red: 1.0, green: 0.72, blue: 0.30))
                        Text(model.menuBarTitle())
                            .font(.system(size: 12, weight: .semibold))
                            .foregroundColor(scheme == .light ? .black : .white)
                    }
                    .padding(.horizontal, 8)
                    .padding(.vertical, 3)
                    .background((scheme == .light ? Color.black : Color.white).opacity(0.14))
                    .clipShape(RoundedRectangle(cornerRadius: 5, style: .continuous))

                    HStack(spacing: 9) {
                        Image(systemName: "wifi")
                            .font(.system(size: 11.5))
                        Image(systemName: "battery.75percent")
                            .font(.system(size: 12))
                        Image(systemName: "switch.2")
                            .font(.system(size: 11.5))
                        Text(previewClockLabel)
                            .font(.system(size: 12, weight: .medium))
                            .fixedSize()
                    }
                    .foregroundColor((scheme == .light ? Color.black : Color.white).opacity(0.90))
                }
                .padding(.horizontal, 16)
                .frame(height: 28)
                .background((scheme == .light ? Color.white : Color.black).opacity(0.58))
                .overlay(
                    Rectangle()
                        .fill((scheme == .light ? Color.black : Color.white).opacity(0.10))
                        .frame(height: 0.5),
                    alignment: .bottom
                )

                // Expanded Popover Widget anchored under the Menu Bar Pill
                PopoverWidgetView(model: model, isStaticPreview: true, forceReduceTransparency: reduceTransparencyPreview)
                    .shadow(color: Color.black.opacity(scheme == .light ? 0.16 : 0.55), radius: 24, x: 0, y: 14)
                    .padding(.trailing, 32)
                    .padding(.bottom, 22)
            }
        }
        .frame(width: 684)
        .environment(\.colorScheme, scheme)
    }
}

// MARK: - AppKit Delegate (NSStatusItem + NSPopover)

@MainActor
final class MenuBarDelegate: NSObject, NSApplicationDelegate {
    private var statusItem: NSStatusItem!
    private var popover: NSPopover!
    private var globalMonitor: Any?
    private var localMonitor: Any?
    private var model: AuditorWidgetModel!
    private var refreshTimer: Timer?
    private var lastTitle: String = ""
    private var lastSymbol: String = ""
    private var lastToggleTime: Date = .distantPast
    private let projectDir: URL

    init(projectDir: URL) {
        self.projectDir = projectDir
        super.init()
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.setActivationPolicy(.accessory)

        model = AuditorWidgetModel(projectDir: projectDir)
        model.startAutoRefresh()

        popover = NSPopover()
        popover.behavior = .applicationDefined
        popover.animates = false

        let rootView = PopoverWidgetView(model: model, isStaticPreview: false)
        let hostingController = NSHostingController(rootView: rootView)
        if #available(macOS 13.0, *) {
            hostingController.sizingOptions = .preferredContentSize
        }
        popover.contentViewController = hostingController
        // Pre-warm SwiftUI view layout so the very first click opens in 0ms
        hostingController.view.layoutSubtreeIfNeeded()

        statusItem = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        if let button = statusItem.button {
            button.target = self
            button.action = #selector(togglePopover(_:))
            button.sendAction(on: [.leftMouseDown, .rightMouseUp])
            updateStatusBarButton()
        }

        refreshTimer = Timer.scheduledTimer(withTimeInterval: 2.0, repeats: true) { [weak self] _ in
            Task { @MainActor in
                self?.updateStatusBarButton()
            }
        }

        // Dismiss cleanly ONLY on clicks strictly outside both the status bar button and popover
        globalMonitor = NSEvent.addGlobalMonitorForEvents(matching: [.leftMouseDown, .rightMouseDown]) { [weak self] _ in
            guard let self, self.popover.isShown else { return }
            if !self.isMouseInsideStatusButtonOrPopover() {
                self.closePopover()
            }
        }
        localMonitor = NSEvent.addLocalMonitorForEvents(matching: [.leftMouseDown, .rightMouseDown]) { [weak self] event in
            guard let self, self.popover.isShown else { return event }
            if !self.isMouseInsideStatusButtonOrPopover() {
                self.closePopover()
            }
            return event
        }

        // Full user wake (lid open) catch-up listener — ignores hidden DarkWakes completely
        let wakeHandler: @Sendable (Notification) -> Void = { [weak self] _ in
            Task { @MainActor [weak self] in
                try? await Task.sleep(nanoseconds: 5_000_000_000)
                guard let self else { return }
                self.model.reloadSnapshot(force: true)
                if !self.model.isScanning && self.model.shouldRunLidOpenCatchup() {
                    self.model.triggerAudit(homeOnly: false)
                }
            }
        }
        NSWorkspace.shared.notificationCenter.addObserver(
            forName: NSWorkspace.didWakeNotification,
            object: nil,
            queue: .main,
            using: wakeHandler
        )
        NSWorkspace.shared.notificationCenter.addObserver(
            forName: NSWorkspace.screensDidWakeNotification,
            object: nil,
            queue: .main,
            using: wakeHandler
        )
    }

    private func updateStatusBarButton() {
        guard let button = statusItem.button else { return }
        let symName = model.menuBarSymbol()
        let titleText = " " + model.menuBarTitle()
        if symName != lastSymbol {
            let symbol = NSImage(systemSymbolName: symName, accessibilityDescription: "Amizone")
            symbol?.isTemplate = true
            button.image = symbol
            button.imagePosition = .imageLeading
            lastSymbol = symName
        }
        if titleText != lastTitle {
            button.title = titleText
            button.font = NSFont.monospacedDigitSystemFont(ofSize: 12.5, weight: .medium)
            lastTitle = titleText
        }
    }

    private func isMouseInsideStatusButtonOrPopover() -> Bool {
        let loc = NSEvent.mouseLocation
        if let btn = statusItem.button, let btnWin = btn.window {
            let rectInWin = btn.convert(btn.bounds, to: nil)
            let screenRect = btnWin.convertToScreen(rectInWin)
            if screenRect.contains(loc) { return true }
        }
        if let popWin = popover.contentViewController?.view.window {
            if popWin.frame.contains(loc) { return true }
        }
        return false
    }

    private func closePopover() {
        model.isPopoverOpen = false
        popover.performClose(nil)
    }

    @objc private func togglePopover(_ sender: AnyObject?) {
        let now = Date()
        guard now.timeIntervalSince(lastToggleTime) > 0.12 else { return }
        lastToggleTime = now

        guard let button = statusItem.button else { return }
        if popover.isShown {
            closePopover()
        } else {
            model.isPopoverOpen = true
            if model.simulatedNow == nil {
                model.now = now
            }
            model.reloadSnapshot(force: false)
            updateStatusBarButton()
            popover.show(relativeTo: button.bounds, of: button, preferredEdge: .minY)
            let rm = NSWorkspace.shared.accessibilityDisplayShouldReduceMotion
            let isUrg = (model.nextExamInfo().map { $0.days <= 1 } ?? false) || model.demoUrgentPulse
            model.syncUrgentPulse(isUrgent: isUrg, reduceMotion: rm)
            let hasClockItem: Bool = {
                switch model.scheduleClockState(referenceDate: model.now) {
                case .inProgress, .upcoming: return true
                case .none: return false
                }
            }()
            model.syncNowPulse(active: model.demoNowMarker || hasClockItem, reduceMotion: rm)
            model.applyDemoSyncIfNeeded(reduceMotion: rm)
            model.triggerTabStaggerIfNeeded(reduceMotion: rm, forceTabSwitch: true)
            if model.selectedTab == .overview {
                model.triggerOverviewEntranceIfNeeded(reduceMotion: rm, forceTabSwitch: true)
            } else if model.selectedTab == .marks {
                model.triggerMarksEntranceIfNeeded(reduceMotion: rm, forceTabSwitch: true)
            }
        }
    }
}

// MARK: - Entry Point

@main
enum AmizoneMenuBarEntry {
    @MainActor
    static func main() {
        let args = CommandLine.arguments
        if CLIArgs.hasFlag("selftest-clock", in: args) {
            Foundation.exit(ScheduleClock.runSelfTests())
        }

        let projectDir = resolveProjectDir(from: args)

        if let outputPath = CLIArgs.value(for: "render-preview", in: args) {
            _ = NSApplication.shared
            let snapOverride = CLIArgs.value(for: "snapshot", in: args).map { URL(fileURLWithPath: $0) }
            let model = AuditorWidgetModel(projectDir: projectDir, snapshotOverrideURL: snapOverride)
            if let tabArg = CLIArgs.value(for: "tab", in: args)?.lowercased() {
                switch tabArg {
                case "timetable": model.selectedTab = .timetable
                case "marks": model.selectedTab = .marks
                case "exams": model.selectedTab = .exams
                case "fees": model.selectedTab = .fees
                default: model.selectedTab = .overview
                }
            }
            var scheme: ColorScheme = .dark
            if CLIArgs.value(for: "scheme", in: args)?.lowercased() == "light" {
                scheme = .light
            }
            let wallpaper = CLIArgs.value(for: "wallpaper", in: args)?.lowercased() ?? "default"
            let rtPreview: Bool? = CLIArgs.hasFlag("reduce-transparency", in: args) ? true : nil
            model.applyDemoSyncIfNeeded(reduceMotion: NSWorkspace.shared.accessibilityDisplayShouldReduceMotion, immediateStatic: true)
            let showcase = MenuBarPreviewShowcase(model: model, scheme: scheme, wallpaper: wallpaper, reduceTransparencyPreview: rtPreview)
            let renderer = ImageRenderer(content: showcase)
            if let scStr = CLIArgs.value(for: "scale", in: args), let scVal = Double(scStr), scVal > 0 {
                renderer.scale = scVal
            } else {
                renderer.scale = 2.0
            }
            if let nsImage = renderer.nsImage,
               let tiffData = nsImage.tiffRepresentation,
               let bitmap = NSBitmapImageRep(data: tiffData),
               let pngData = bitmap.representation(using: .png, properties: [:]) {
                do {
                    try pngData.write(to: URL(fileURLWithPath: outputPath))
                    print("Preview rendered successfully to: \(outputPath)")
                    Foundation.exit(0)
                } catch {
                    fputs("Failed to write preview PNG: \(error)\n", stderr)
                    Foundation.exit(1)
                }
            } else {
                fputs("Failed to render ImageRenderer snapshot\n", stderr)
                Foundation.exit(1)
            }
        }

        let app = NSApplication.shared
        let delegate = MenuBarDelegate(projectDir: projectDir)
        app.delegate = delegate
        app.run()
    }

    private static func resolveProjectDir(from args: [String]) -> URL {
        if let dirArg = CLIArgs.value(for: "project-dir", in: args) {
            return URL(fileURLWithPath: dirArg)
        }
        // Check bundled Info.plist / standard AmizoneAuditor path or current working directory
        let fm = FileManager.default
        let cwd = URL(fileURLWithPath: fm.currentDirectoryPath)
        if fm.fileExists(atPath: cwd.appendingPathComponent("sync_snapshot.json").path) {
            return cwd
        }
        let exeURL = URL(fileURLWithPath: args[0]).resolvingSymlinksInPath()
        // Walk up from AmizoneMenuBar.app/Contents/MacOS/AmizoneMenuBar -> menu_bar -> AmizoneAuditor
        var candidate = exeURL.deletingLastPathComponent()
        for _ in 0..<5 {
            if fm.fileExists(atPath: candidate.appendingPathComponent("sync_snapshot.json").path) {
                return candidate
            }
            candidate = candidate.deletingLastPathComponent()
        }
        let defaultPath = fm.homeDirectoryForCurrentUser
            .appendingPathComponent("Developer/projects/amizone-auditor")
        return defaultPath
    }
}
