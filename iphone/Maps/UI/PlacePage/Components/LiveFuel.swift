import Foundation
#if canImport(FoundationNetworking)
import FoundationNetworking
#endif

struct LiveFuelStop {
  let id: Int
  let routeID: String
  let km: Int
  let label: String
  let latitude: Double
  let longitude: Double
  let verified: Bool
  let area: String

  static let stops = [
    LiveFuelStop(id: 1, routeID: "rosneft-50", km: 711, label: "АЗС №50",
                 latitude: 50.174728, longitude: 40.407089, verified: false, area: "trassa/m4-don"),
    LiveFuelStop(id: 2, routeID: "rosneft-281", km: 424, label: "АЗК №281",
                 latitude: 52.376106, longitude: 38.894249, verified: true, area: "trassa/m4-don"),
    LiveFuelStop(id: 3, routeID: "rosneft-mj247", km: 108, label: "MJ247",
                 latitude: 54.850270, longitude: 38.039720, verified: true, area: "gde-zapravitsya/stupino")
  ]

  var mapURL: URL? {
    var parts = URLComponents()
    parts.scheme = "cm"
    parts.host = "map"
    parts.queryItems = [URLQueryItem(name: "ll", value: "\(latitude),\(longitude)"),
                        URLQueryItem(name: "n", value: "Роснефть " + label)]
    return parts.url
  }

  private static func rosneft(_ text: String) -> Bool {
    text.lowercased().range(of: #"(?:^|[^\p{L}\d])(?:роснефть|rosneft)(?!\p{L})"#,
                            options: .regularExpression) != nil
  }

  static func match(latitude: Double, longitude: Double, title: String, secondary: String?,
                    isFuel: Bool, isBookmark: Bool, brand: String? = nil) -> LiveFuelStop? {
    guard (-90...90).contains(latitude), (-180...180).contains(longitude) else { return nil }
    if let brand, !brand.isEmpty, !rosneft(brand) { return nil }
    let text = [title, secondary ?? "", brand ?? ""].joined(separator: " ").lowercased()
    guard rosneft(text) else { return nil }
    // Use the same great-circle distance and Earth radius as the Android binding.
    let radians = Double.pi / 180
    func meters(toLat y: Double, lon x: Double) -> Double {
      let dLat = sin((latitude - y) * radians / 2)
      let dLon = sin((longitude - x) * radians / 2)
      let a = dLat * dLat + cos(latitude * radians) * cos(y * radians) * dLon * dLon
      return 12_742_000 * asin(sqrt(min(1, a)))
    }
    return stops.first { stop in
      let distance = meters(toLat: stop.latitude, lon: stop.longitude)
      // The pump at OSM node 392895296 is separate from the GPX waypoint.
      let pump = isFuel && !isBookmark && stop.id == 1 && meters(toLat: 50.175651, lon: 40.4045055) <= 30
      guard distance <= 60 || pump else { return false }
      let number = stop.label.filter { $0.isNumber }
      let pattern = #"(?:№|#|аз[ск]|mj|роснефть|rosneft)\s*[-–]?\s*([0-9]+)"#
      guard let regex = try? NSRegularExpression(pattern: pattern) else { return false }
      let matches = regex.matches(in: text, range: NSRange(text.startIndex..., in: text))
      for match in matches {
        guard let range = Range(match.range(at: 1), in: text), String(text[range]) == number else { return false }
      }
      if isBookmark || !isFuel {
        let prefix = "Роснефть " + stop.label
        guard distance <= 20, title.hasPrefix(prefix) else { return false }
        let next = title.dropFirst(prefix.count).first
        return next == nil || next?.isWhitespace == true || next?.isPunctuation == true
      }
      return true
    }
  }
}

struct LiveFuelObservation: Codable {
  let code: String
  let status: String
  let reports: Int
  let priceMedian: Double?
  let priceAt: Date?
  let lastReportAt: Date?

  // The aggregate can change when ANY vote expires, even if the newest vote is fresh.
  var validUntil: Date? = nil
  var supportingReports: Int? = nil

  func isCurrent(at now: Date = Date()) -> Bool {
    if let validUntil, validUntil <= now { return false }
    if status == "unknown" { return reports > 0 && validUntil != nil }
    return reports > 0 && Self.minutes(lastReportAt, now: now) != nil
  }

  static func minutes(_ timestamp: Date?, now: Date = Date()) -> Int? {
    guard let timestamp else { return nil }
    let seconds = now.timeIntervalSince(timestamp)
    guard seconds >= -30, seconds < 3600 else { return nil }
    return max(0, Int(seconds / 60))
  }

  static func price(_ input: String) -> Double? {
    let value = input.trimmingCharacters(in: .whitespacesAndNewlines).replacingOccurrences(of: ",", with: ".")
    guard value.range(of: #"^[0-9]{1,3}(\.[0-9]{1,2})?$"#, options: .regularExpression) != nil,
          let result = Double(value), result > 0, result <= 999.99 else { return nil }
    return result
  }
}

struct LiveFuelResponse: Decodable {
  let id: Int
  let routeStopId: String
  let source: String
  let currency: String
  let fuels: [LiveFuelObservation]

  func matches(_ stop: LiveFuelStop) -> Bool {
    let codes = Set(fuels.map(\.code))
    return id == stop.id && routeStopId == stop.routeID && source == "community" && currency == "RUB"
      && !codes.isEmpty && codes.count == fuels.count && codes.isSubset(of: ["ai95", "ai92", "diesel"])
      && fuels.allSatisfy { row in
        let supporting = row.supportingReports ?? row.reports
        return row.reports >= 0 && supporting >= 0 && supporting <= row.reports
      }
  }
}

private struct Receipt: Decodable {
  let station: LiveFuelResponse
}

private final class BlockFuelRedirects: NSObject, URLSessionTaskDelegate {
  func urlSession(_ session: URLSession, task: URLSessionTask,
                  willPerformHTTPRedirection response: HTTPURLResponse,
                  newRequest request: URLRequest, completionHandler: @escaping (URLRequest?) -> Void) {
    completionHandler(nil)
  }
}

enum LiveFuelService {
  enum Failure: Error { case invalid, rateLimited }
  static let base = "https://comaps-livefuel-m4.onrender.com"
  // Only a selected map object is passed, via a URL fragment that stays in the browser.
  static func directoryURL(grade: String, latitude: Double, longitude: Double) -> URL? {
    guard ["ai95", "ai92", "diesel"].contains(grade),
          (-90...90).contains(latitude), (-180...180).contains(longitude) else { return nil }
    return URL(string: base + "/#view=ru&fuel=\(grade)&near=\(latitude),\(longitude)")
  }

  private static let session: URLSession = {
    let config = URLSessionConfiguration.ephemeral
    config.httpShouldSetCookies = false
    config.urlCache = nil
    config.timeoutIntervalForResource = 90
    return URLSession(configuration: config, delegate: BlockFuelRedirects(), delegateQueue: nil)
  }()

  private static func clientKey(for stop: LiveFuelStop) -> String {
    let defaults = UserDefaults.standard
    let name = "LiveFuel.day.\(stop.id)"
    let day = Int(Date().timeIntervalSince1970 / 86400)
    if defaults.integer(forKey: name) == day, let key = defaults.string(forKey: name + ".code") {
      return key
    }
    let key = UUID().uuidString
    defaults.set(key, forKey: name + ".code")
    defaults.set(day, forKey: name)
    return key
  }

  static func load(_ stop: LiveFuelStop, report: LiveFuelObservation? = nil) async throws -> LiveFuelResponse {
    let path = report == nil ? "/stations/\(stop.id)" : "/reports"
    guard let url = URL(string: base + "/api/v1" + path) else { throw Failure.invalid }
    var request = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 85)
    if let report {
      guard let observed = report.lastReportAt else { throw Failure.invalid }
      var row: [String: Any] = ["type": report.code, "availability": report.status]
      if let price = report.priceMedian { row["price"] = price }
      request.httpMethod = "POST"
      request.setValue(clientKey(for: stop), forHTTPHeaderField: "X-Device-Id")
      request.setValue("application/json", forHTTPHeaderField: "Content-Type")
      let body: [String: Any] = ["platform": "ios", "station_id": stop.id, "route_stop_id": stop.routeID,
                                 "observed_at": ISO8601DateFormatter().string(from: observed),
                                 "general_status": report.status, "fuels": [row]]
      request.httpBody = try JSONSerialization.data(withJSONObject: body)
    }
    let (data, response) = try await session.data(for: request)
    guard let http = response as? HTTPURLResponse else { throw Failure.invalid }
    if http.statusCode == 429 { throw Failure.rateLimited }
    guard http.statusCode == (report == nil ? 200 : 201), data.count <= 32768 else { throw Failure.invalid }
    let decoder = JSONDecoder()
    decoder.dateDecodingStrategy = .iso8601
    decoder.keyDecodingStrategy = .convertFromSnakeCase
    let station: LiveFuelResponse
    if report == nil {
      station = try decoder.decode(LiveFuelResponse.self, from: data)
    } else {
      station = try decoder.decode(Receipt.self, from: data).station
    }
    guard station.matches(stop) else { throw Failure.invalid }
    return station
  }
}
