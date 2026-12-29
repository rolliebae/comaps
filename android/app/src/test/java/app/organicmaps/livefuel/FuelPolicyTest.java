package app.organicmaps.livefuel;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

import java.time.Instant;
import org.junit.Test;

public class FuelPolicyTest
{
  @Test
  public void actualPumpAndWaypointAreSeparateAnchors()
  {
    var stop = FuelStationSourceBinding.stops()[0];
    double y = 50.175651, x = 40.4045055;
    assertEquals(0, FuelStationSourceBinding.matchDistance(stop, y, x, true, false), 0.1);
    assertTrue(FuelStationSourceBinding.matchDistance(stop, y, x, true, true) > 200);
    assertTrue(FuelStationSourceBinding.matchDistance(stop, y, x, false, false) > 200);
    assertTrue(FuelStationSourceBinding.matchDistance(stop, y + 0.0004, x, true, false) > 60);
  }

  @Test
  public void validRublesOnly()
  {
    assertEquals(65.10, FuelPolicy.price(" 65,10 "), 0.0001);
    assertEquals(0.01, FuelPolicy.price("0.01"), 0.0001);
    assertEquals(999.99, FuelPolicy.price("999.99"), 0.0001);
    for (String value : new String[] {"", "-1", "12,345", "NaN", "0", "1e2", "1000", "1.1.1"})
      assertNull(FuelPolicy.price(value));
  }

  @Test
  public void expiration()
  {
    Instant now = Instant.parse("2026-01-10T10:00:00Z");
    assertTrue(FuelPolicy.expired(now.toString(), now));
    assertTrue(FuelPolicy.expired("malformed", now));
    assertFalse(FuelPolicy.expired(now.plusSeconds(1).toString(), now));
    assertFalse(FuelPolicy.expired(null, now));
    assertEquals(59, FuelPolicy.ageMinutes(now.minusSeconds(3599).toString(), now));
    assertEquals(-1, FuelPolicy.ageMinutes(now.minusSeconds(3600).toString(), now));
    assertEquals(-1, FuelPolicy.ageMinutes(now.plusSeconds(31).toString(), now));
    assertEquals(-1, FuelPolicy.ageMinutes(null, now));
    assertEquals(-1, FuelPolicy.ageMinutes("bad", now));
    assertEquals(0, FuelPolicy.ageMinutes("2026-01-10T13:00:00+03:00", now));
  }

  @Test
  public void rejectNearbyUnrelatedPlaces()
  {
    String label = "АЗС №50";
    assertTrue(FuelPolicy.matches(35, true, false, "Rosneft", null, label));
    assertTrue(FuelPolicy.matches(1, false, true, "Роснефть АЗС №50 — М-4, 711 км", null, label));
    assertTrue(FuelPolicy.matches(1, false, false, "Роснефть MJ247", null, "MJ247"));
    assertFalse(FuelPolicy.matches(1, false, false, "Кафе", "Роснефть", label));
    assertFalse(FuelPolicy.matches(1, false, true, "Дом", null, label));
    assertFalse(FuelPolicy.matches(1, true, false, "Лукойл", null, label));
    assertFalse(FuelPolicy.matches(10, true, false, "Роснефть АЗС №501", null, label));
    assertFalse(FuelPolicy.matches(1, true, false, "NotRosneft", null, label));
    assertFalse(FuelPolicy.matches(1, true, false, "Роснефть 280", null, "АЗК №281"));
    assertFalse(FuelPolicy.matches(1, false, true, "Роснефть АЗС №50А", null, label));
    assertFalse(FuelPolicy.matches(80, true, false, "Роснефть", null, label));
    assertFalse(FuelPolicy.matches(25, false, true, "Роснефть АЗС №50", null, label));
    assertFalse(FuelPolicy.matches(Double.NaN, true, false, "Роснефть", null, label));
  }
}
