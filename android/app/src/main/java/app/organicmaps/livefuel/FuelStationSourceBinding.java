package app.organicmaps.livefuel;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import app.organicmaps.sdk.bookmarks.data.MapObject;
import app.organicmaps.sdk.bookmarks.data.Metadata;

/**
 * Static source binding for the three planned Rosneft AI-95 stops.
 *
 * CoMaps/OSM remains the authority for geometry and routing. Rosneft public
 * sources provide station identity where a current official identifier can be
 * verified. GdeBenz remains a browser-only, crowdsourced live-status layer.
 *
 * OSM object ids are intentionally not frozen here. OSM nodes/ways may be
 * remapped; the route is bound to coordinates plus the OSM fuel-station
 * semantics used by CoMaps.
 */
public final class FuelStationSourceBinding
{
  public static final String ROSNEFT_STATIONS_URL = "https://rosneft-azs.ru/stations";
  public static final String OSM_AMENITY = "fuel";
  public static final String OSM_BRAND = "Роснефть";
  public static final String OSM_AI95_TAG = "fuel:octane_95";
  public static final String OSM_AI95_VALUE = "yes";

  private static final Binding[] ROUTE_STATIONS = {
      new Binding(
          1, 711, "rosneft-50",
          "АЗС №50",
          50.174728,
          40.407089,
          "Воронежская область, Верхний Мамон, ул. Дорожная, 30 / М-4, 711 км",
          false,
          "https://lk.ariscard.com/download/rus_2.pdf",
          "https://gdebenz.ru/trassa/m4-don"),
      new Binding(
          2, 424, "rosneft-281",
          "АЗК №281",
          52.376106,
          38.894249,
          "Липецкая область, Большое Панарино, М-4, 424 км, зд. 94а",
          true,
          "https://rosneft-azs.ru/upload/site1/document_news/2025/Spisok_obnovlennykh_AZK2.pdf",
          "https://gdebenz.ru/trassa/m4-don"),
      new Binding(
          3, 108, "rosneft-mj247",
          "MJ247",
          54.850270,
          38.039720,
          "Московская область, Ступинский район, а/д Москва-Ростов-Дон, 108 км, левая сторона",
          true,
          "https://rosneft-azs.ru/news/169599",
          "https://gdebenz.ru/gde-zapravitsya/stupino")
  };

  private FuelStationSourceBinding() {}

  static Binding[] stops()
  {
    return ROUTE_STATIONS.clone();
  }

  @Nullable
  static Binding find(@NonNull MapObject mapObject)
  {
    if (mapObject.isMyPosition() || mapObject.isTrack())
      return null;
    String brand = mapObject.getMetadata(Metadata.MetadataType.FMD_BRAND);
    if (!brand.isEmpty() && !FuelPolicy.rosneft(brand))
      return null;
    for (Binding binding : ROUTE_STATIONS)
    {
      double meters = matchDistance(binding, mapObject.getLat(), mapObject.getLon(),
                                    mapObject.isFuelStation(), mapObject.isBookmark());
      if (FuelPolicy.matches(meters, mapObject.isFuelStation(), mapObject.isBookmark(),
                             mapObject.getTitle(), brand + " " + mapObject.getSecondaryTitle(),
                             binding.rosneftStationId))
        return binding;
    }
    return null;
  }

  static double matchDistance(Binding stop, double lat, double lon, boolean fuel, boolean bookmark)
  {
    double meters = distanceKm(lat, lon, stop.lat, stop.lon) * 1000;
    // The mapped pump and the GPX waypoint for station 50 are about 210 m apart.
    // Only the fuel POI may use the second anchor, never a generic pin or a bookmark.
    if (fuel && !bookmark && stop.id == 1)
    {
      double pump = distanceKm(lat, lon, 50.175651, 40.4045055) * 1000;
      if (pump <= 30)
        return Math.min(meters, pump);
    }
    return meters;
  }

  private static double distanceKm(double lat1, double lon1, double lat2, double lon2)
  {
    double dLat = Math.toRadians(lat2 - lat1);
    double dLon = Math.toRadians(lon2 - lon1);
    double a = Math.sin(dLat / 2) * Math.sin(dLat / 2)
        + Math.cos(Math.toRadians(lat1)) * Math.cos(Math.toRadians(lat2))
        * Math.sin(dLon / 2) * Math.sin(dLon / 2);
    return 6371.0 * 2.0 * Math.atan2(Math.sqrt(a), Math.sqrt(1.0 - a));
  }

  static final class Binding
  {
    final int id;
    final int kilometer;
    @NonNull final String routeId;
    @NonNull final String rosneftStationId;
    final double lat;
    final double lon;
    @NonNull final String address;
    final boolean officialIdentityVerified;
    @NonNull final String identitySourceUrl;
    @NonNull final String gdeBenzPrimaryUrl;

    Binding(int id, int kilometer, @NonNull String routeId,
            @NonNull String rosneftStationId,
            double lat,
            double lon,
            @NonNull String address,
            boolean officialIdentityVerified,
            @NonNull String identitySourceUrl,
            @NonNull String gdeBenzPrimaryUrl)
    {
      this.id = id;
      this.kilometer = kilometer;
      this.routeId = routeId;
      this.rosneftStationId = rosneftStationId;
      this.lat = lat;
      this.lon = lon;
      this.address = address;
      this.officialIdentityVerified = officialIdentityVerified;
      this.identitySourceUrl = identitySourceUrl;
      this.gdeBenzPrimaryUrl = gdeBenzPrimaryUrl;
    }
  }
}
