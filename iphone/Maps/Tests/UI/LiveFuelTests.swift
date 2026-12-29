import CoreLocation
import XCTest
@testable import CoMaps__Debug_

final class LiveFuelTests: XCTestCase {
  func testStationMatching() {
    for stop in LiveFuelStop.stops {
      let coordinate = CLLocationCoordinate2D(latitude: stop.latitude, longitude: stop.longitude)
      func match(_ title: String, _ bookmark: Bool) -> Int? {
        LiveFuelStop.match(at: coordinate, title: title, secondary: nil, isFuel: !bookmark,
                           isBookmark: bookmark)?.id
      }
      XCTAssertEqual(match("Роснефть " + stop.label + " — М-4", true), stop.id)
      XCTAssertEqual(match("Rosneft", false), stop.id)
      XCTAssertNil(match("Дом", true))
      XCTAssertNil(match("Другая сеть", false))
      XCTAssertNil(match("Роснефть АЗС №990", false))
    }
    let away = CLLocationCoordinate2D(latitude: 50.178, longitude: 40.407089)
    XCTAssertNil(LiveFuelStop.match(at: away, title: "Роснефть", secondary: nil, isFuel: true, isBookmark: false))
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
