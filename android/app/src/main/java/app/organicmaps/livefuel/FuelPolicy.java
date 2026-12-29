package app.organicmaps.livefuel;

import java.time.Duration;
import java.time.Instant;
import java.time.format.DateTimeParseException;
import java.util.Locale;
import java.util.regex.Pattern;

/** Keep station matching, expiry and price validation independent of Android. */
final class FuelPolicy
{
  private static final Pattern PRICE = Pattern.compile("[0-9]{1,3}([.,][0-9]{1,2})?");
  private static final Pattern BRAND = Pattern.compile("(?:^|[^\\p{L}\\d])(?:роснефть|rosneft)(?!\\p{L})");
  private static final Pattern STATION_NUMBER =
      Pattern.compile("(?:№|#|аз[ск]|mj|роснефть|rosneft)\\s*[-–]?\\s*([0-9]+)");

  private FuelPolicy() {}

  static boolean rosneft(String name)
  {
    String value = name.toLowerCase(Locale.ROOT);
    return BRAND.matcher(value).find();
  }

  static boolean matches(double meters, boolean fuel, boolean bookmark, String title, String secondary, String expected)
  {
    if (!(meters >= 0 && meters <= 60))
      return false;
    String label = (title + " " + (secondary == null ? "" : secondary)).toLowerCase(Locale.ROOT);
    if (!rosneft(label))
      return false;

    var number = STATION_NUMBER.matcher(label);
    boolean identified = false;
    while (number.find())
    {
      if (!number.group(1).equals(expected.replaceAll("[^0-9]", "")))
        return false;
      identified = true;
    }
    // GPX bookmarks and links opened from the route page carry the exact station label.
    if (bookmark || !fuel)
    {
      String prefix = "Роснефть " + expected;
      if (meters > 20 || !identified || !title.startsWith(prefix))
        return false;
      return title.length() == prefix.length() || !Character.isLetterOrDigit(title.codePointAt(prefix.length()));
    }
    return true;
  }

  static Double price(String value)
  {
    String text = value.trim();
    if (!PRICE.matcher(text).matches())
      return null;
    double parsed = Double.parseDouble(text.replace(',', '.'));
    return parsed > 0 && parsed <= 999.99 ? parsed : null;
  }

  static boolean expired(String validUntil, Instant now)
  {
    if (validUntil == null)
      return false; // Older servers and private notes only have a report timestamp.
    try
    {
      return !now.isBefore(Instant.parse(validUntil));
    }
    catch (DateTimeParseException ignored)
    {
      return true;
    }
  }

  static long ageMinutes(String value, Instant now)
  {
    if (value == null)
      return -1;
    try
    {
      Duration age = Duration.between(Instant.parse(value), now);
      if (age.getSeconds() < -30 || age.getSeconds() >= 3600)
        return -1;
      return Math.max(0, age.toMinutes());
    }
    catch (DateTimeParseException ignored)
    {
      return -1;
    }
  }
}
