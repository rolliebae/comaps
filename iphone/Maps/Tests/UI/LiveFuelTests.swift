import XCTest
#if SWIFT_PACKAGE
@testable import LiveFuelCore
#else
@testable import CoMaps__Debug_
#endif

final class LiveFuelTests: XCTestCase {
  func testStationMatching() {
    for stop in LiveFuelStop.stops {
      func match(_ title: String, _ bookmark: Bool) -> Int? {
        LiveFuelStop.match(latitude: stop.latitude, longitude: stop.longitude, title: title,
                           secondary: nil, isFuel: !bookmark, isBookmark: bookmark)?.id
      }
      XCTAssertEqual(match("Роснефть " + stop.label + " — М-4", true), stop.id)
      XCTAssertEqual(match("Rosneft", false), stop.id)
      XCTAssertNil(match("Дом", true))
      XCTAssertNil(match("Другая сеть", false))
      XCTAssertNil(match("Роснефть АЗС №990", false))
    }
  }

  func testPumpAndDirectory() throws {
    func match(_ title: String, fuel: Bool = true, bookmark: Bool = false) -> Int? {
      LiveFuelStop.match(latitude: 50.175651, longitude: 40.4045055, title: title, secondary: nil,
                         isFuel: fuel, isBookmark: bookmark)?.id
    }
    XCTAssertEqual(match("Роснефть"), 1)
    XCTAssertNil(match("Роснефть АЗС №51"))
    XCTAssertNil(match("Роснефть АЗС №50", bookmark: true))
    XCTAssertNil(match("Роснефть АЗС №50", fuel: false))
    let url = try XCTUnwrap(LiveFuelService.directoryURL(grade: "diesel", latitude: 55.8, longitude: 37.6))
    XCTAssertNil(url.query)
    XCTAssertEqual(url.fragment, "view=ru&fuel=diesel&near=55.8,37.6")
    XCTAssertNil(LiveFuelService.directoryURL(grade: "bad", latitude: 55, longitude: 37))
    XCTAssertNil(LiveFuelService.directoryURL(grade: "ai95", latitude: .nan, longitude: 37))
  }

  func testDistancesAndOppositeSide() {
    let stop = LiveFuelStop.stops[1]
    func lookup(_ latitude: Double, _ title: String, bookmark: Bool = false) -> Int? {
      LiveFuelStop.match(latitude: latitude, longitude: stop.longitude, title: title,
                         secondary: nil, isFuel: !bookmark, isBookmark: bookmark)?.id
    }
    XCTAssertEqual(lookup(stop.latitude + 0.0005, "Роснефть"), stop.id)
    XCTAssertNil(lookup(stop.latitude + 0.0006, "Роснефть"))
    XCTAssertNil(lookup(stop.latitude, "Роснефть АЗК №280"))
    XCTAssertNil(lookup(stop.latitude + 0.0002, "Роснефть АЗК №281", bookmark: true))
    XCTAssertNil(lookup(.nan, "Роснефть"))
    XCTAssertNil(lookup(91, "Роснефть"))
  }

  func testRouteLinksAndStationIdentity() throws {
    for s in LiveFuelStop.stops {
      let link = try XCTUnwrap(s.mapURL)
      let parts = try XCTUnwrap(URLComponents(url: link, resolvingAgainstBaseURL: false))
      XCTAssertEqual(parts.scheme, "cm")
      XCTAssertEqual(parts.host, "map")
      XCTAssertEqual(parts.queryItems?.first?.value, "\(s.latitude),\(s.longitude)")
      XCTAssertEqual(parts.queryItems?.last?.value, "Роснефть " + s.label)
      func match(_ title: String, _ brand: String? = nil, bookmark: Bool = false) -> Int? {
        LiveFuelStop.match(latitude: s.latitude, longitude: s.longitude, title: title, secondary: nil,
                           isFuel: !bookmark, isBookmark: bookmark, brand: brand)?.id
      }
      XCTAssertEqual(match(s.label, "Rosneft"), s.id)
      XCTAssertNil(match("Роснефть", "Другая сеть"))
      XCTAssertNil(match("NotRosneft"))
      XCTAssertNil(match("Роснефть 280"))
      XCTAssertNil(match("Роснефть " + s.label + "А", bookmark: true))
    }
  }

  func testAggregateExpiresBeforeLastReport() {
    let now = Date()
    var row = LiveFuelObservation(code: "ai95", status: "available", reports: 3, priceMedian: 64,
                                  priceAt: now, lastReportAt: now)
    row.validUntil = now.addingTimeInterval(10)
    XCTAssertTrue(row.isCurrent(at: now))
    XCTAssertFalse(row.isCurrent(at: now.addingTimeInterval(10)))
  }

  func testRubles() {
    XCTAssertEqual(LiveFuelObservation.price("64,50"), 64.5)
    XCTAssertEqual(LiveFuelObservation.price("0.01"), 0.01)
    for input in ["0", "1.333", "1000", "-1", "nan", "1e2"] {
      XCTAssertNil(LiveFuelObservation.price(input))
    }
  }

  func testExpiry() {
    let now = Date()
    XCTAssertEqual(LiveFuelObservation.minutes(now.addingTimeInterval(-3599), now: now), 59)
    XCTAssertNil(LiveFuelObservation.minutes(now.addingTimeInterval(-3600), now: now))
    XCTAssertNil(LiveFuelObservation.minutes(now.addingTimeInterval(31), now: now))
    XCTAssertNil(LiveFuelObservation.minutes(nil, now: now))
  }

  func testWireFormat() throws {
    let json = """
      {"id":1,"route_stop_id":"rosneft-50","source":"community","currency":"RUB",
       "fuels":[{"code":"ai95","status":"queue","reports":1,"price_median":64.50,
                 "last_report_at":"2026-01-03T11:00:00Z","price_at":"2026-01-03T10:54:00Z"}]}
      """
    let decoder = JSONDecoder()
    decoder.dateDecodingStrategy = .iso8601
    decoder.keyDecodingStrategy = .convertFromSnakeCase
    let response = try decoder.decode(LiveFuelResponse.self, from: Data(json.utf8))
    XCTAssertTrue(response.matches(LiveFuelStop.stops[0]))
    XCTAssertFalse(response.matches(LiveFuelStop.stops[1]))
    XCTAssertEqual(response.fuels.first?.priceMedian, 64.5)
    XCTAssertNotNil(response.fuels.first?.lastReportAt)
    XCTAssertNotEqual(response.fuels.first?.priceAt, response.fuels.first?.lastReportAt)
  }
}
