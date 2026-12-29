package app.organicmaps.livefuel;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Context;
import android.content.Intent;
import android.net.Uri;
import android.widget.Toast;
import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import app.organicmaps.R;

/** External, user-initiated checks only. Opening a browser says nothing about network reachability. */
final class GdeBenzRouteIntegration
{
  static final String ROSNEFT_URL = "https://gdebenz.ru/brand/rosneft";
  static final String AI95_URL = "https://gdebenz.ru/fuel/ai-95";
  static final String RESERVE_ROSNEFT_URL = "https://www.gdebenz.org/brand/rosneft";

  private GdeBenzRouteIntegration() {}

  static void showStop(@NonNull Context context, @NonNull FuelStationSourceBinding.Binding stop)
  {
    Uri point = new Uri.Builder().scheme("cm").authority("map")
        .appendQueryParameter("ll", stop.lat + "," + stop.lon)
        .appendQueryParameter("n", "Роснефть " + stop.rosneftStationId).build();
    if (!launch(context, point))
      Toast.makeText(context, R.string.livefuel_gdebenz_open_failed, Toast.LENGTH_LONG).show();
  }

  static void open(@NonNull Context context, @NonNull String url,
                   @Nullable FuelStationSourceBinding.Binding stop)
  {
    if (launch(context, Uri.parse(url)))
      return;
    if (stop != null)
    {
      String point = stop.lat + "," + stop.lon;
      Uri geo = Uri.parse("geo:" + point + "?q=" + point + "(" + Uri.encode(stop.rosneftStationId) + ")");
      if (launch(context, geo))
        return;
    }
    Toast.makeText(context, R.string.livefuel_gdebenz_open_failed, Toast.LENGTH_LONG).show();
  }

  private static boolean launch(Context context, Uri uri)
  {
    Intent intent = new Intent(Intent.ACTION_VIEW, uri);
    if ("cm".equals(uri.getScheme()))
      intent.setPackage(context.getPackageName());
    if ("https".equals(uri.getScheme()))
      intent.addCategory(Intent.CATEGORY_BROWSABLE);
    if (!(context instanceof Activity))
      intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
    try
    {
      context.startActivity(intent);
      return true;
    }
    catch (ActivityNotFoundException | SecurityException ignored)
    {
      return false;
    }
  }
}
